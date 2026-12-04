"""Provenance and write-scope checks for the shared C2 crop writer."""
from contextlib import contextmanager, redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import select
import stat
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns
import unittest
from unittest import mock

import numpy as np

from tests.test_cu_describe_unit import png_bytes
from vadapt import cu_describe, cu_marks, vserve


def file_identity(path):
    entry = path.lstat()
    content = os.readlink(path) if path.is_symlink() else path.read_bytes()
    return (entry.st_ino, entry.st_mtime_ns, entry.st_ctime_ns, entry.st_nlink, content)


def inventory(root, outputs=(), output_parents=(), *, shallow_prefixes=None):
    """Track inode, byte size, timestamps and xattrs without following links."""
    device = root.stat().st_dev
    pending = [root]
    entries = {}
    while pending:
        path = pending.pop()
        if path in outputs:
            continue
        try:
            entry = path.lstat()
            if entry.st_dev != device:
                entries[path] = (entry.st_dev, entry.st_ino, entry.st_mode)
                continue
            attrs = None
            try:
                attrs = tuple((name, os.getxattr(path, name, follow_symlinks=False))
                              for name in sorted(os.listxattr(path, follow_symlinks=False)))
            except PermissionError:
                if os.access(path, os.R_OK):
                    raise
            is_dir = stat.S_ISDIR(entry.st_mode)
            shared_dir = is_dir and shallow_prefixes is not None
            expected_dir = is_dir and path in output_parents
            metadata = () if shared_dir or expected_dir else (
                entry.st_size, entry.st_mtime_ns, entry.st_ctime_ns)
            entries[path] = (entry.st_dev, entry.st_ino, entry.st_mode, *metadata, attrs)
            if is_dir and (shallow_prefixes is None or path == root):
                try:
                    children = path.iterdir()
                    if shallow_prefixes is not None:
                        children = (child for child in children if child.name.startswith(shallow_prefixes))
                    pending.extend(children)
                except PermissionError:
                    if os.access(path, os.R_OK | os.X_OK):
                        raise
        except FileNotFoundError:
            continue
    return entries


def changed_entries(before, after):
    return {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}


@contextmanager
def warm_server(env):
    with subprocess.Popen([sys.executable, '-B', '-m', 'vadapt.vserve'], env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
        try:
            def request(payload):
                server.stdin.write((json.dumps(payload) + '\n').encode())
                server.stdin.flush()
                if not select.select([server.stdout], [], [], 30)[0]:
                    raise TimeoutError('vserve reply timed out')
                reply = json.loads(server.stdout.readline())
                if not reply['ok']:
                    raise ValueError(reply)
                return reply['result']

            yield request
            server.stdin.close()
            if server.wait(timeout=30):
                raise ValueError('vserve failed at shutdown')
        finally:
            if server.poll() is None:
                server.kill()


class CropCleanup(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'VE_STALE_CROP_CLEANUP': '1'})
        env.start()
        self.addCleanup(env.stop)
        self.tmpfs = Path(self.enterContext(tempfile.TemporaryDirectory(
            prefix='cu-crop-cleanup-', dir='/dev/shm/vqa-cu')))
        self.parent = self.tmpfs / 'parent'
        self.root = self.parent / 'run'
        self.root.mkdir(parents=True)
        self.crops = self.root / 'crops'
        self.crops.mkdir()
        self.rgb = np.zeros((16, 16, 3), dtype=np.uint8)
        self.boxes = [dict(x=0, y=0, w=8, h=8)] * cu_marks.CROP_LIMIT

    def write(self, count):
        return [Path(path) for path in cu_marks.write_crops(self.crops, self.rgb, self.boxes[:count])]

    def test_only_owned_canonical_slots_are_unlinked(self):
        owned = self.write(4)
        sample = owned[3].read_bytes()
        (self.crops / 'foreign').mkdir()
        (self.crops / 'crop_5.png').mkdir()
        foreign = {
            'notes.txt', 'crop_foreign_0.png', 'crop_0_other.png', 'crop_01.png',
            'foreign/notes.txt', 'crop_4.png', 'crop_7.png', 'crop_8.png',
            'crop_99.png', 'crop_5.png/notes.txt',
        }
        for name in foreign:
            (self.crops / name).write_bytes(sample)
        (self.crops / 'crop_6.png').symlink_to('crop_4.png')
        foreign.add('crop_6.png')
        before = {name: file_identity(self.crops / name) for name in foreign}

        self.assertEqual(self.write(2), owned[:2])
        self.assertEqual(self.write(0), [])
        self.assertEqual({name: file_identity(self.crops / name) for name in foreign}, before)
        self.assertEqual({path.name for path in self.crops.iterdir()},
                         {Path(name).parts[0] for name in foreign})

    def test_reclaimed_copied_and_hard_linked_crops_are_preserved(self):
        reclaimed, copied, linked, stale = self.write(4)
        # Keep the original mtime and marker while changing the bytes in place.
        original = reclaimed.stat()
        reclaimed.write_bytes(b'X' + reclaimed.read_bytes()[1:])
        os.utime(reclaimed, ns=(original.st_atime_ns, original.st_mtime_ns))
        # Copy bytes, mtime, and marker back to the same slot on a different inode.
        replacement = self.crops / 'replacement.png'
        entry = copied.stat()
        replacement.write_bytes(copied.read_bytes())
        os.setxattr(replacement, cu_marks._CROP_OWNER_ATTR,
                    os.getxattr(copied, cu_marks._CROP_OWNER_ATTR))
        os.utime(replacement, ns=(entry.st_atime_ns, entry.st_mtime_ns))
        replacement.replace(copied)
        os.link(linked, self.crops / 'alias.png')
        protected = (reclaimed, copied, linked, self.crops / 'alias.png')
        before = [file_identity(path) for path in protected]

        self.assertEqual(self.write(0), [])
        self.assertFalse(stale.exists())
        self.assertEqual([file_identity(path) for path in protected], before)

    def test_off_preserves_stale_outputs_and_png_bytes(self):
        first, stale = self.write(2)
        png = first.read_bytes()
        before = file_identity(stale)
        with (mock.patch.dict(os.environ, {'VE_STALE_CROP_CLEANUP': '0'}),
              mock.patch.object(cu_marks, '_locked_crop_directory') as lock,
              mock.patch.object(os, 'getxattr') as get,
              mock.patch.object(os, 'setxattr') as set_attr):
            self.assertEqual(self.write(1), [first])
            lock.assert_not_called()
            get.assert_not_called()
            set_attr.assert_not_called()
        self.assertEqual(first.read_bytes(), png)
        self.assertEqual(file_identity(stale), before)
        self.assertNotIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(first))

        self.assertEqual(self.write(0), [])
        self.assertTrue(first.exists())
        self.assertFalse(stale.exists())

    def test_eight_crop_tmpfs_cleanup_latency(self):
        off = self.root / 'off'
        off.mkdir()
        destinations = {'0': off, '1': self.crops}
        samples = {'0': [], '1': []}
        for i in range(-4, 81):
            # Warm both paths and alternate the order within each pair.
            order = ('1', '0') if i % 2 else ('0', '1')
            for setting in order:
                os.environ['VE_STALE_CROP_CLEANUP'] = setting
                start = perf_counter_ns()
                cu_marks.write_crops(destinations[setting], self.rgb, self.boxes)
                elapsed = perf_counter_ns() - start
                if i >= 0:
                    samples[setting].append(elapsed)

        def percentiles(values):
            ordered = sorted(values)
            return median(ordered), ordered[(95 * len(ordered) + 99) // 100 - 1]

        added = percentiles([on - off for on, off in zip(samples['1'], samples['0'])])
        off_us, on_us, added_us = (
            tuple(value // 1000 for value in percentiles_ns)
            for percentiles_ns in (percentiles(samples['0']), percentiles(samples['1']), added)
        )
        print(f'tmpfs write_crops 8 crops, {len(samples["0"])} pairs, p50/p95 us: '
              f'OFF={off_us}, ON={on_us}, added={added_us}', flush=True)
        self.assertIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(self.crops / 'crop_0.png'))
        self.assertNotIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(off / 'crop_0.png'))
        self.assertLess(added[1], 1_000_000, 'cleanup p95 overhead reached 1000 us')

    def describe_fixture(self):
        width, height = 256, 192
        frame = self.root / 'frame.rgb'
        previous = self.root / 'prev.rgb'
        rects = [(x, y, 16, 16) for y in (16, 64, 112) for x in (16, 64, 112)]
        previous.write_bytes(png_bytes(width, height)[1])
        cli = ['--frame-raw', f'{frame},{width},{height}',
               '--prev-raw', f'{previous},{width},{height}', '--crop-dir', str(self.crops), '--json']
        request = dict(request_id=1, frame_raw=dict(path=str(frame), width=width, height=height),
                       prev_raw=dict(path=str(previous), width=width, height=height),
                       crop_dir=str(self.crops))

        def write_frame(count):
            frame.write_bytes(png_bytes(width, height, rects=rects[:count])[1])

        return cli, request, write_frame

    def test_failed_marker_write_preserves_replies_pngs_and_stale_slots(self):
        cli, request, write_frame = self.describe_fixture()
        engine = vserve.VServeEngine()

        def replies():
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                rc = cu_describe.main(cli)
            wire = io.StringIO()
            vserve.serve(engine, io.BytesIO((json.dumps(request) + '\n').encode()), wire)
            return rc, stdout.getvalue(), wire.getvalue()

        write_frame(2)
        with (mock.patch.object(cu_describe.time, 'perf_counter_ns', return_value=0),
              mock.patch.dict(os.environ, {'VE_STALE_CROP_CLEANUP': '0'})):
            expected = replies()
        self.assertEqual(expected[0], 0)
        self.assertTrue(json.loads(expected[2])['ok'])
        pngs = [(self.crops / f'crop_{i}.png').read_bytes() for i in range(2)]
        foreign = self.crops / 'crop_7.png'
        foreign.write_bytes(b'caller')
        protected = (*self.write(4)[2:], foreign)
        before = [file_identity(path) for path in protected]
        real_setxattr = os.setxattr
        for error in (errno.EOPNOTSUPP, errno.ENOSPC, errno.EPERM):
            with self.subTest(errno=error):
                # Fail on the second crop, after an earlier marker succeeded.
                calls = 0

                def fail_second(*args):
                    nonlocal calls
                    calls += 1
                    if calls % 2 == 0:
                        raise OSError(error, os.strerror(error))
                    return real_setxattr(*args)

                with (mock.patch.object(os, 'setxattr', side_effect=fail_second),
                      mock.patch.object(cu_describe.time, 'perf_counter_ns', return_value=0)):
                    self.assertEqual(replies(), expected)
                self.assertEqual(calls, 4)
                self.assertEqual([file_identity(path) for path in protected], before)
                self.assertEqual([(self.crops / f'crop_{i}.png').read_bytes() for i in range(2)], pngs)
                self.assertEqual(set(self.crops.glob('.cu-crop-*')), set())
                self.assertNotIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(self.crops / 'crop_1.png'))

    def test_windows_and_macos_without_cleanup_primitives(self):
        code = """
import os, sys
import numpy as np
platform, crop_dir = sys.argv[1:]
if platform == 'win32':
    sys.modules['fcntl'] = None
    os.supports_dir_fd = set()
    for flag in ('O_DIRECTORY', 'O_NOFOLLOW', 'O_NONBLOCK'):
        delattr(os, flag)
for key in ('O_NOATIME', 'setxattr', 'getxattr'):
    delattr(os, key)
from vadapt import cu_marks
rgb = np.zeros((16, 16, 3), dtype=np.uint8)
assert cu_marks.write_crops(crop_dir, rgb, [dict(x=0, y=0, w=8, h=8)]) == [
    os.path.join(crop_dir, 'crop_0.png')]
assert cu_marks.write_crops(crop_dir, rgb, []) == []
"""
        current, stale = self.write(2)
        expected = current.read_bytes()
        before = file_identity(stale)
        for platform in ('win32', 'darwin'):
            with self.subTest(platform=platform):
                subprocess.run([sys.executable, '-B', '-c', code, platform, str(self.crops)],
                               check=True, timeout=30, capture_output=True)
                self.assertEqual(current.read_bytes(), expected)
                self.assertEqual(file_identity(stale), before)
                self.assertNotIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(current))

    def test_directory_open_or_flock_failure_falls_back_to_publication(self):
        first, stale = self.write(2)
        expected = first.read_bytes()
        before = file_identity(stale)
        real_open = os.open

        def write_only_directory(path, flags, *args, **kwargs):
            if path == self.crops and flags & os.O_DIRECTORY:
                raise PermissionError(errno.EACCES, 'simulated write-and-search-only directory')
            return real_open(path, flags, *args, **kwargs)

        faults = {
            'open': mock.patch.object(os, 'open', side_effect=write_only_directory),
            'flock': mock.patch.object(cu_marks.fcntl, 'flock',
                                      side_effect=OSError(errno.EOPNOTSUPP, 'no locking')),
        }
        for operation, patch in faults.items():
            with self.subTest(operation=operation):
                with patch as blocked:
                    self.assertEqual(self.write(1), [first])
                    self.assertGreater(blocked.call_count, 0)
                self.assertEqual(first.read_bytes(), expected)
                self.assertEqual(file_identity(stale), before)
                self.assertNotIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(first))

    def test_filesystem_without_anonymous_inodes_still_cleans(self):
        first, stale = self.write(2)
        expected = first.read_bytes()
        real_open = os.open

        def without_tmpfile(path, flags, *args, **kwargs):
            if flags & os.O_TMPFILE == os.O_TMPFILE:
                raise OSError(errno.EOPNOTSUPP, 'filesystem lacks anonymous inodes')
            return real_open(path, flags, *args, **kwargs)

        with mock.patch.object(os, 'open', side_effect=without_tmpfile):
            self.assertEqual(self.write(1), [first])
        self.assertEqual(first.read_bytes(), expected)
        self.assertFalse(stale.exists())
        self.assertIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(first))

    def test_xattr_read_failure_leaves_the_crop_untouched(self):
        owned, = self.write(1)
        before = file_identity(owned)
        with mock.patch.object(os, 'getxattr', side_effect=OSError(errno.EOPNOTSUPP, 'no xattrs')):
            self.assertEqual(self.write(0), [])
        self.assertEqual(file_identity(owned), before)
        self.assertEqual(self.write(0), [])
        self.assertFalse(owned.exists())

    def test_cleanup_rejects_a_valid_marker_from_another_uid(self):
        owned, = self.write(1)
        before = file_identity(owned)
        with mock.patch.object(os, 'geteuid', return_value=owned.stat().st_uid + 1):
            self.assertEqual(self.write(0), [])
        self.assertEqual(file_identity(owned), before)
        self.assertEqual(self.write(0), [])
        self.assertFalse(owned.exists())

    def test_unchanged_crop_moved_out_and_back_is_retired(self):
        moved, stale = self.write(2)
        original = moved.stat()
        png = moved.read_bytes()
        parking = self.root / 'parked.png'
        moved.rename(parking)
        parking.rename(moved)
        self.assertEqual(moved.stat().st_ino, original.st_ino)
        self.assertEqual(moved.stat().st_mtime_ns, original.st_mtime_ns)
        self.assertEqual(moved.read_bytes(), png)
        self.assertEqual(self.write(0), [])
        self.assertFalse(moved.exists())
        self.assertFalse(stale.exists())

    def test_previous_marker_versions_are_preserved(self):
        for path, version in zip(self.write(2), ('v1', 'v2')):
            marker = os.getxattr(path, cu_marks._CROP_OWNER_ATTR)
            os.removexattr(path, cu_marks._CROP_OWNER_ATTR)
            os.setxattr(path, f'user.vision_engine.crop.{version}', marker)
        before = {path: file_identity(path) for path in self.crops.iterdir()}
        self.assertEqual(self.write(0), [])
        self.assertEqual({path: file_identity(path) for path in self.crops.iterdir()}, before)

    def test_directory_swap_keeps_staging_and_publication_on_locked_inode(self):
        parked = self.root / 'parked'
        original_lock = cu_marks._locked_crop_directory

        @contextmanager
        def swapped_directory(dest):
            with original_lock(dest) as locked:
                dest.rename(parked)
                dest.mkdir()
                yield locked

        replace = os.replace

        def check_staging(source, target, **kwargs):
            self.assertEqual(list(self.crops.iterdir()), [])
            self.assertEqual(len(list(parked.glob('.cu-crop-*'))), 1)
            return replace(source, target, **kwargs)

        with (mock.patch.object(cu_marks, '_locked_crop_directory', swapped_directory),
              mock.patch.object(os, 'replace', side_effect=check_staging)):
            self.assertEqual(self.write(1), [self.crops / 'crop_0.png'])
        self.assertEqual(list(self.crops.iterdir()), [])
        self.assertEqual([path.name for path in parked.iterdir()], ['crop_0.png'])
        self.assertIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(parked / 'crop_0.png'))

    def test_direct_calls_publish_beyond_cap_without_marking_those_slots(self):
        paths = list(map(Path, cu_marks.write_crops(self.crops, self.rgb, self.boxes + self.boxes[:1])))
        overflow = paths[-1]
        self.assertEqual(overflow.name, f'crop_{cu_marks.CROP_LIMIT}.png')
        self.assertNotIn(cu_marks._CROP_OWNER_ATTR, os.listxattr(overflow))
        self.assertEqual(self.write(0), [])
        self.assertEqual(list(self.crops.iterdir()), [overflow])

    def test_cli_and_warm_vserve_write_scope(self):
        cli, request, write_frame = self.describe_fixture()
        private_tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='cu-crop-scope-')))
        env = {key: value for key, value in os.environ.items()
               if key not in ('VE_P2_LOSS_PATH', 'VE_DIFF_STAGE_PATH')}
        env['TMPDIR'] = str(private_tmp)

        def describe():
            return json.loads(subprocess.check_output(
                [sys.executable, '-B', '-m', 'vadapt.cu_describe', *cli], env=env, timeout=30))

        roots = (self.parent, self.tmpfs, private_tmp, Path.cwd())
        shared = {Path('/dev/shm'): ('vqa-', '.cu-'),
                  self.tmpfs.parent: ('vqa-', '.cu-')}
        changed_dir = self.root / 'caller-dir'
        changed_dir.mkdir()
        control = private_tmp / 'existing'
        control.write_bytes(b'initial')
        new_file = private_tmp / 'new'
        grown = self.parent / 'grow'
        grown.write_bytes(b'initial')
        tmpfs_control = self.tmpfs / 'outside-run-parent'
        tmpfs_control.write_bytes(b'initial')

        def verify(describe):
            write_frame(9)
            dense = describe()
            outputs = set(map(Path, dense['crop_pngs']))
            self.assertEqual(len(outputs), cu_marks.CROP_LIMIT)
            write_frame(2)

            def snapshot():
                # Check shared roots and candidate entry names without walking other jobs' trees.
                snapshots = {root: inventory(root, outputs, {self.crops}) for root in roots}
                snapshots.update((root, inventory(root, shallow_prefixes=prefixes))
                                 for root, prefixes in shared.items())
                return snapshots

            before = snapshot()
            sparse = describe()
            self.assertEqual(len(sparse['crop_pngs']), 2)
            self.assertEqual(set(self.crops.iterdir()), set(map(Path, sparse['crop_pngs'])))
            after = snapshot()
            for root in before:
                self.assertEqual(changed_entries(before[root], after[root]), set(), str(root))
            return snapshot

        with self.subTest(route='cli/raw'):
            verify(describe)
        with warm_server(env) as server:
            snapshot = verify(lambda: server(request))

        before = snapshot()
        control.write_bytes(b'rewrite')
        new_file.write_bytes(b'new')
        grown.write_bytes(b'growth!!!')
        tmpfs_control.write_bytes(b'growth!!!')
        os.setxattr(changed_dir, 'user.scope_control', b'directory metadata')
        os.setxattr(self.crops, 'user.scope_control', b'output parent metadata')
        os.setxattr(self.root / 'prev.rgb', 'user.scope_control', b'non-output file metadata')
        after = snapshot()
        local_changes = {grown, changed_dir, self.crops, self.root / 'prev.rgb'}
        self.assertEqual(changed_entries(before[self.parent], after[self.parent]), local_changes)
        self.assertEqual(changed_entries(before[self.tmpfs], after[self.tmpfs]),
                         local_changes | {tmpfs_control})
        self.assertEqual(changed_entries(before[private_tmp], after[private_tmp]),
                         {private_tmp, control, new_file})
