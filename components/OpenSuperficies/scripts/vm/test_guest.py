#!/usr/bin/env python3
"""Offline guest recipe checks. Never invokes Docker, QEMU, a GUI or the network."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import struct
import tarfile
import uuid
import zlib
import sys
import tempfile
import unittest
from unittest.mock import patch

import guest_builder

REPO = Path(__file__).resolve().parents[2]
SCRATCH = REPO / 'build/room_GUEST_BOOT'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda: f.read(1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()


ROOT_PARTUUID = 'c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001'


def check_root_disk(path):
    """Validate GPT copies and partition bounds without loading the disk image."""
    with Path(path).open('rb') as disk:
        total = disk.seek(0, 2)
        if total % 512 or total < (2048 + 34) * 512:
            raise ValueError('invalid GPT disk size')
        disk.seek(0)
        mbr = disk.read(512)
        if mbr[510:512] != b'\x55\xaa' or mbr[450] != 0xee:
            raise ValueError('missing protective MBR')
        tables = []
        for lba, other, table_lba in ((1, total//512-1, 2),
                                    (total//512-1, 1, total//512-33)):
            disk.seek(lba * 512)
            header = bytearray(disk.read(512))
            if (header[:8] != b'EFI PART'
                    or struct.unpack_from('<II', header, 8) != (0x10000, 92)
                    or struct.unpack_from('<QQ', header, 24) != (lba, other)
                    or struct.unpack_from('<QII', header, 72) != (table_lba, 128, 128)):
                raise ValueError('invalid GPT header')
            checksum = struct.unpack_from('<I', header, 16)[0]
            header[16:20] = bytes(4)
            if zlib.crc32(header[:92]) != checksum:
                raise ValueError('GPT header checksum mismatch')
            disk.seek(table_lba * 512)
            table = disk.read(128 * 128)
            if zlib.crc32(table) != struct.unpack_from('<I', header, 88)[0]:
                raise ValueError('GPT entries checksum mismatch')
            tables.append(table)
        entries = tables[0]
        if (tables[1] != entries or entries[128:] != bytes(len(entries)-128)
                or uuid.UUID(bytes_le=entries[:16]) != uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4')
                or uuid.UUID(bytes_le=entries[16:32]) != uuid.UUID(ROOT_PARTUUID)):
            raise ValueError('invalid root partition identity')
        first, last = struct.unpack_from('<QQ', entries, 32)
        if first != 2048 or last < first or last != total//512-34:
            raise ValueError('invalid root partition bounds')
        return (last-first+1)*512


def check_artifacts(directory):
    directory = Path(directory)
    manifest = (directory / 'MANIFEST.sha256').read_text().splitlines()
    names = set()
    for line in manifest:
        match = re.fullmatch(r'([0-9a-f]{64})  (Image|root.raw)', line)
        if not match or match[2] in names:
            raise ValueError('invalid manifest entry')
        names.add(match[2])
        path = directory / match[2]
        if path.is_symlink() or digest(path) != match[1]:
            raise ValueError('artifact hash mismatch')
    if names != {'Image', 'root.raw'}:
        raise ValueError('incomplete manifest')
    provenance = json.loads((directory / 'PROVENANCE.json').read_text())
    if (provenance['schema'] != 'opensuperficies.vm-guest-provenance/v1'
            or provenance['network'] != 'none' or provenance['cgo_enabled'] is not False
            or provenance['arch'] != 'arm64' or provenance['root_readonly'] is not True
            or provenance['kernel_sha256'] != digest(directory / 'Image')
            or provenance['root_partuuid'] != ROOT_PARTUUID
            or provenance['root_fs_bytes'] != 3 * 1024**3
            or check_root_disk(directory / 'root.raw') != provenance['root_fs_bytes']
            or (directory / 'root.raw').stat().st_size != provenance['root_bytes']
            or (directory / 'root.raw').stat().st_mode & 0o222):
        raise ValueError('guest provenance or permissions mismatch')
    return provenance


class GuestRecipe(unittest.TestCase):
    def test_assembly_installs_fbread_and_profile_in_read_only_root(self):
        assembly = (REPO / 'docker/vm/guest/assemble.sh').read_text()
        prepare, separator, _ = assembly.partition('cp /input/srf-guest-init')
        self.assertTrue(separator)
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            root = Path(tmp)
            inputs = root / 'input'
            inputs.mkdir()
            helper = inputs / 'srf-fbread'
            with tarfile.open(inputs / 'rootfs.tar', 'w') as archive:
                stale_helper = tarfile.TarInfo('usr/local/libexec/srf-fbread')
                stale_helper.type = tarfile.SYMTYPE
                stale_helper.linkname = '/usr/local/bin/identity-entrypoint.sh'
                archive.addfile(stale_helper)
            stage = root / 'stage'
            script = prepare.replace('/stage', str(stage)).replace('/input', str(inputs))
            shell = ['fakeroot', 'sh'] if os.getuid() != 0 else ['sh']
            missing = subprocess.run([*shell, '-c', script], capture_output=True, timeout=5)
            self.assertEqual(missing.returncode, 3, missing.stderr)
            helper.write_bytes(b'fixture framebuffer helper')
            # Observe modes and ownership in the same fakeroot process as install.
            verify = '''
test "$(stat -c '%a:%u:%g' "$1/profile")" = 700:0:0
test "$(stat -c '%a' "$1/usr/local/libexec/srf-fbread")" = 555
'''
            subprocess.run([*shell, '-c', script + verify, 'check-staging', str(stage)],
                           check=True, timeout=5)
            mountpoint = stage / 'profile'
            self.assertTrue(mountpoint.is_dir())
            self.assertFalse(mountpoint.is_symlink())
            self.assertEqual(mountpoint.stat().st_mode & 0o777, 0o700)
            self.assertEqual(list(mountpoint.iterdir()), [])
            installed = stage / 'usr/local/libexec/srf-fbread'
            self.assertFalse(installed.is_symlink())
            self.assertEqual(installed.read_bytes(), helper.read_bytes())

    def test_snapshot_indexes_coexist_and_arm64_legacy_fallback(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            cache = Path(tmp)
            suite = 'bookworm'
            suite_dir = cache / suite
            suite_dir.mkdir()
            indexes = {'arm64': b'arm64 index', 'amd64': b'amd64 index'}
            release = b'Codename: bookworm\nSHA256:\n' + b''.join(
                f' {hashlib.sha256(data).hexdigest()} {len(data)} main/binary-{arch}/Packages.xz\n'.encode()
                for arch, data in indexes.items()
            )
            sha = {}
            for name, data in (('InRelease', b'inline'), ('Release', release), ('Release.gpg', b'detached')):
                path = suite_dir / name
                path.write_bytes(data)
                sha[name] = digest(path)
            keyring = cache / guest_builder.KEYRING
            keyring.write_bytes(b'keyring')
            pin = {'sha256': sha, 'signers': []}
            snapshot = {'keyring_sha256': digest(keyring), 'archives': {suite: pin}}
            paths = {}
            for arch, data in indexes.items():
                paths[arch] = suite_dir / 'main' / f'binary-{arch}' / 'Packages.xz'
                paths[arch].parent.mkdir(parents=True)
                paths[arch].write_bytes(data)

            with patch.object(guest_builder, 'verify_release', return_value=release):
                for arch, data in indexes.items():
                    sha['Packages.xz'] = hashlib.sha256(data).hexdigest()
                    self.assertEqual(guest_builder.snapshot_indexes(cache, snapshot, arch, {suite}),
                                     {suite: data})
                legacy = suite_dir / 'Packages.xz'
                paths['arm64'].rename(legacy)
                sha['Packages.xz'] = digest(legacy)
                self.assertEqual(guest_builder.snapshot_indexes(cache, snapshot, 'arm64', {suite}),
                                 {suite: indexes['arm64']})
                paths['arm64'].write_bytes(b'invalid preferred index')
                with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                    guest_builder.snapshot_indexes(cache, snapshot, 'arm64', {suite})
                paths['amd64'].unlink()
                sha['Packages.xz'] = hashlib.sha256(indexes['amd64']).hexdigest()
                with self.assertRaisesRegex(ValueError, 'missing regular input'):
                    guest_builder.snapshot_indexes(cache, snapshot, 'amd64', {suite})

    def test_duplicate_package_names_across_suites_are_refused(self):
        row = dict(suite='bookworm', name='example', version='1', arch='arm64',
                   path='pool/example.deb')
        duplicate = dict(row, suite='bookworm-updates', version='2')
        with self.assertRaisesRegex(ValueError, 'duplicate package pin: example'):
            guest_builder.verify_package_rows({}, [row, duplicate], 'arm64')

    def test_root_gpt_same_assembly_function(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            fs, disk = Path(tmp) / 'fs', Path(tmp) / 'root.raw'
            blob = bytes(range(256)) * 16
            fs.write_bytes(blob)
            result = subprocess.run(['sh', '-c',
                '. "$1"; create_root_disk "$2" "$3"', 'gpt-test',
                str(REPO / 'docker/vm/guest/root_disk.sh'), str(fs), str(disk)],
                capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(check_root_disk(disk), len(blob))
            data = disk.read_bytes()
            self.assertEqual(data[510:512], b'\x55\xaa')
            self.assertEqual(data[450], 0xee)
            header = data[512:1024]
            self.assertEqual(header[:8], b'EFI PART')
            size, checksum = struct.unpack_from('<II', header, 12)
            zeroed = bytearray(header[:size])
            zeroed[16:20] = bytes(4)
            self.assertEqual(zlib.crc32(zeroed), checksum)
            backup = struct.unpack_from('<Q', header, 32)[0]
            self.assertEqual(data[backup*512:backup*512+8], b'EFI PART')
            table, count, stride, crc = struct.unpack_from('<QIII', header, 72)
            entries = data[table*512:table*512+count*stride]
            self.assertEqual(zlib.crc32(entries), crc)
            self.assertEqual(uuid.UUID(bytes_le=entries[:16]),
                             uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4'))
            self.assertEqual(uuid.UUID(bytes_le=entries[16:32]),
                             uuid.UUID('c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001'))
            first, last = struct.unpack_from('<QQ', entries, 32)
            self.assertEqual(first, 2048)
            self.assertEqual((last-first+1)*512, len(blob))
            self.assertEqual(entries[stride:], bytes(len(entries)-stride))
            self.assertEqual(data[first*512:(last+1)*512], blob)
            for offset in (512, 512+16, table*512+16, backup*512, 510):
                corrupted = bytearray(data)
                corrupted[offset] ^= 1
                disk.write_bytes(corrupted)
                with self.assertRaises(ValueError):
                    check_root_disk(disk)
            fs.write_bytes(b'bad sector size')
            bad = subprocess.run(['sh', '-c', '. "$1"; create_root_disk "$2" "$3"',
                'gpt-test', str(REPO / 'docker/vm/guest/root_disk.sh'), str(fs),
                str(Path(tmp) / 'bad.raw')], capture_output=True, timeout=10)
            self.assertNotEqual(bad.returncode, 0)

    def test_shell_syntax_and_offline_contract(self):
        for relative in ('scripts/vm/build_guest_rootfs.sh', 'docker/vm/guest/assemble.sh',
                         'docker/vm/guest/root_disk.sh'):
            subprocess.run(['sh', '-n', str(REPO / relative)], check=True, timeout=5)
        script = (REPO / 'scripts/vm/build_guest_rootfs.sh').read_text()
        self.assertIn('CGO_ENABLED=0 GOOS=linux GOARCH=arm64', script)
        self.assertIn('GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local', script)
        self.assertIn('docker create --network none "$base_id"', script)
        self.assertIn('docker run --rm --network none --cpuset-cpus 10-14', script)
        self.assertNotRegex(script, r'(?m)^\s*(?:docker pull|apt-get|curl|wget)\b')
        self.assertIn('mv -T "$work/stage-out" "$out"', script)
        assembly = (REPO / 'docker/vm/guest/assemble.sh').read_text()
        self.assertIn('truncate -s 3G', assembly)
        self.assertIn('-d /stage', assembly)
        self.assertIn('/stage/init', assembly)
        self.assertIn('/stage/usr/local/bin/srf-guest-agent', assembly)
        self.assertIn('e2fsck', assembly)

    def test_adapted_entrypoint_retains_program_mapping(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            stage = REPO / 'scripts/vm/stage_guest_program.py'
            subprocess.run([sys.executable, '-I', stage, REPO, tmp], check=True, timeout=5)
            path = Path(tmp) / 'identity-entrypoint.sh'
            entry = path.read_text()
            python = entry.split("<<'PYTHON'\n", 1)[1].rsplit('\nPYTHON', 1)[0]
            body = ast.parse(python)
            body.body.pop()  # Omit the final sys.exit(main()) so no desktop starts.
            scope = {}
            exec(compile(body, str(path), 'exec'), scope)
            stub = Path(tmp) / 'python3'
            stub.write_text('#!/bin/sh\nprintf "%s" "$SRF_PROGRAM"\n')
            stub.chmod(0o700)
            for source, expected_id in [('notepad-vm', 'notepad'), ('notepad', 'notepad'),
                                        ('other', 'other')]:
                with self.subTest(program=source):
                    result = subprocess.run(['/bin/sh', path], check=True, capture_output=True,
                                            timeout=5, text=True,
                                            env={'PATH': tmp, 'SRF_PROGRAM': source})
                    self.assertEqual(result.stdout, expected_id)
                    if expected_id == 'notepad':
                        program = scope['PROGRAMS'][result.stdout]
                        self.assertEqual(scope['program_argv'](result.stdout, program, 'w2'),
                                         ['python3', '-I', '/usr/local/libexec/srf-notepad.py',
                                          '--tile', 'w2'])
            # The taken-XID rule is identical in the guest copy.
            original = (REPO / 'docker/program/entrypoint.sh').read_text()
            for line in original.splitlines():
                if 'taken =' in line or 'if xid not in taken' in line:
                    self.assertIn(line, entry)
            self.assertNotIn("'/srfview'", entry)
            xpra = (Path(tmp) / 'identity-xpra-layer.sh').read_text()
            self.assertIn('XPRA_SOCKET=/run/srfview/xpra.sock', xpra)
            self.assertNotIn('/srfview', xpra.replace('/run/srfview', ''))

    def test_incomplete_manifest_refused(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            root = Path(tmp)
            (root / 'MANIFEST.sha256').write_text('')
            with self.assertRaises(ValueError):
                check_artifacts(root)

    def test_corrupt_and_traversal_manifest_refused(self):
        for line in ('0' * 64 + '  Image\n', '0' * 64 + '  ../Image\n'):
            with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
                root = Path(tmp)
                (root / 'Image').write_bytes(b'kernel')
                (root / 'MANIFEST.sha256').write_text(line)
                with self.assertRaises(ValueError):
                    check_artifacts(root)


if __name__ == '__main__':
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) == 3 and sys.argv[1] == '--artifacts':
        try:
            check_artifacts(sys.argv[2])
        except (OSError, ValueError, KeyError) as exc:
            print('AUSENTE — invalid guest artifacts: ' + str(exc), file=sys.stderr)
            sys.exit(3)
        print('guest artifacts verified')
    elif len(sys.argv) == 1:
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(GuestRecipe))
        sys.exit(0 if result.wasSuccessful() else 3)
    else:
        print('AUSENTE — invalid guest test arguments', file=sys.stderr)
        sys.exit(2)
