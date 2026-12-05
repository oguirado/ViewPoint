"""Kill-guard unit for AC-10: every kill site takes a recorded int pid above one outside the caller's group.

The reference predicate mirrors ui/electron/coreLauncher.js validateKillTarget;
the directly tested audit predicate and the static audit enforce the strict-int,
above-one, never-own-group rule; the token classes match the guarded site in
tools/gate.sh stop_process_tree.

No test signals a host process: allowed paths record through a stub, refused
paths raise before signalling, and audit fixtures call the predicate directly without installing global hooks.
No negative control can reach a host signal primitive.
"""
import ast
import hashlib
import os
import re
import signal
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tools.ownership import root_owned_paths

ROOT = Path(__file__).resolve().parents[1]


class KillRefused(PermissionError):
    """A kill request failed the AC-10 guard."""


def kill_target_allowed(pid, self_pid, self_pgid):
    """True only for a strict int pid above one that is neither self nor own group."""
    if type(pid) is not int or type(self_pid) is not int or type(self_pgid) is not int:
        return False
    if pid <= 1:
        return False
    return pid != self_pid and pid != self_pgid


def checked_kill(pid, sig, *, send, self_pid=None, self_pgid=None):
    """Signal exactly one recorded pid after the guard; never a name or group."""
    caller = os.getpid() if self_pid is None else self_pid
    group = os.getpgid(0) if self_pgid is None else self_pgid
    if not kill_target_allowed(pid, caller, group):
        raise KillRefused('refused kill of %r (self=%r group=%r)' % (pid, caller, group))
    return send(pid, sig)


# [TARGET, unit decision] Exercise the audit predicate directly: negative
# controls must remain harmless even if installing an audit hook regresses.
def signal_audit_guard(event, args):
    """Reject reserved ids and the caller's process/group before signalling."""
    if event == 'os.kill' and args:
        target = args[0]
        if not kill_target_allowed(target, os.getpid(), os.getpgid(0)):
            raise PermissionError('kill guard refused')
    elif event == 'os.killpg' and args:
        target = args[0]
        if not kill_target_allowed(target, os.getpid(), os.getpgid(0)):
            raise PermissionError('kill guard refused')



KILL_FUNCS = ('kill', 'killpg')
LOWER_TOKENS = ('> 1', '>= 2', '<= 1', '< 2', '>1', '>=2', '<=1', '<2')
GROUP_TOKENS = ('getpgid', 'getpgrp')
TYPE_RE = re.compile(r'\btype\s*\(.+?\)\s+is\s+(not\s+)?int\b|\bisinstance\s*\(')
KILL_BY_NAME = re.compile(r'\b(pkill|killall|taskkill|killbyname)\b')
CODE_SUFFIXES = ('.py', '.js', '.mjs', '.cjs', '.go', '.rs', '.sh')

# Existing AC-10 debt only, not a directory exemption or a claim of safety.
# Exact coordinates are frozen below; new sites must be guarded, never added.
# Ownership filtering for components/ remains in tools.ownership.
PINNED_UNGUARDED_KILL_SITES = {
    'hackathon/mcp/vp_mcp/vp_mcp.py:514': 'Legacy MCP timeout cleanup signals the spawned subprocess group.',
    'hackathon/swarm/overlay/test_overlay.py:963': 'Legacy recorder fixture stops its returned recorder PID with INT.',
    'hackathon/swarm/overlay/test_overlay.py:966': 'Legacy recorder fixture polls exit with signal zero.',
    'hackathon/swarm/overlay/test_overlay.py:1008': 'Legacy recorder fixture finally block retries INT cleanup.',
    'hackathon/swarm/overlay/test_overlay.py:1392': 'Legacy sidecar fixture finally block stops its recorder with INT.',
    'hackathon/swarm/overlay/test_overlay.py:1397': 'Legacy sidecar fixture polls recorder exit with signal zero.',
    'hackathon/swarm/overlay/test_overlay.py:1499': 'Legacy display fixture finally block stops its recorder with TERM.',
    'hackathon/swarm/overlay/test_overlay.py:1504': 'Legacy display fixture polls recorder exit with signal zero.',
}


def _guarded(body):
    return (any(token in body for token in LOWER_TOKENS)
            and any(token in body for token in GROUP_TOKENS)
            and TYPE_RE.search(body) is not None)


def unguarded_kill_lines(source):
    """Sorted line numbers of os.kill/os.killpg calls outside a guarded function body."""
    tree = ast.parse(source)
    os_aliases = {'os'}
    bare = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == 'os':
                    os_aliases.add(alias.asname or 'os')
        elif isinstance(node, ast.ImportFrom) and node.module == 'os' and node.level == 0:
            for alias in node.names:
                if alias.name in KILL_FUNCS:
                    bare.add(alias.asname or alias.name)

    def is_kill_call(node):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in KILL_FUNCS:
            return isinstance(func.value, ast.Name) and func.value.id in os_aliases
        return isinstance(func, ast.Name) and func.id in bare

    missing = set()
    nested = set()
    for func in (node for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))):
        guarded = _guarded(ast.get_source_segment(source, func) or '')
        for node in ast.walk(func):
            if isinstance(node, ast.Call):
                nested.add(node)
                if is_kill_call(node) and not guarded:
                    missing.add(node.lineno)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and is_kill_call(node) and node not in nested:
            missing.add(node.lineno)
    return sorted(missing)


def _first_party(root, suffix):
    """Select indexed MetaViewer code only; unavailable Git/index evidence fails closed."""
    try:
        result = subprocess.run(['git', '-C', str(root), 'ls-files', '-z', '--cached'],
                                check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError('kill guard: cannot enumerate git-tracked files: %s' % error) from error
    names = result.stdout.split(b'\0')
    if not any(names):
        raise RuntimeError('kill guard: git-tracked file manifest is empty')
    for name in root_owned_paths(root, [os.fsdecode(n) for n in sorted(set(names) - {b''})]):
        path = root / name
        if path.suffix != suffix:
            continue
        if path == root / 'tests/test_kill_guard.py':
            # Own refusal fixtures exercise the runtime hook, not the static rule.
            continue
        yield path


def _fixture_git_index(root, sources):
    """Write a minimal Git index fixture without any mutating Git command."""
    git = root / '.git'
    (git / 'objects').mkdir(parents=True)
    (git / 'refs' / 'heads').mkdir(parents=True)
    (git / 'HEAD').write_text('ref: refs/heads/fixture\n', encoding='ascii')
    index = b'DIRC' + struct.pack('!II', 2, len(sources))
    for name, source in sorted(sources.items()):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = source.encode('utf-8')
        path.write_bytes(data)
        blob = hashlib.sha1(b'blob %d\0' % len(data) + data).digest()
        encoded = os.fsencode(name)
        entry = (struct.pack('!10I', 0, 0, 0, 0, 0, 0, 0o100644, 0, 0, len(data))
                 + blob + struct.pack('!H', len(encoded)) + encoded + b'\0')
        index += entry + b'\0' * (-len(entry) % 8)
    (git / 'index').write_bytes(index + hashlib.sha1(index).digest())


def read_gate_python(root):
    """Extract the quoted-heredoc Python runner from tools/gate.sh with its first line number."""
    lines = (root / 'tools' / 'gate.sh').read_text(encoding='utf-8').splitlines(keepends=True)
    start = next(index for index, line in enumerate(lines) if "<<'PY'" in line) + 1
    end = next(index for index in range(len(lines) - 1, start - 1, -1)
               if lines[index] in ('PY\n', 'PY'))
    return ''.join(lines[start:end]), start + 1


def kill_by_name_hits(root):
    """Repo-relative coordinates of kill-by-name primitives in first-party code."""
    hits = []
    for suffix in CODE_SUFFIXES:
        for path in _first_party(root, suffix):
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if KILL_BY_NAME.search(line):
                    hits.append('%s:%d' % (path.relative_to(root), number))
    return sorted(hits)


def python_kill_hits(root):
    """Audit all owned Python code, including the hackathon tree."""
    hits = []
    for path in _first_party(root, '.py'):
        for line in unguarded_kill_lines(path.read_text(encoding='utf-8')):
            hits.append('%s:%d' % (path.relative_to(root), line))
    return sorted(hits)


def unexpected_python_kill_hits(root):
    return sorted(set(python_kill_hits(root)) - PINNED_UNGUARDED_KILL_SITES.keys())


class KillGuardTests(unittest.TestCase):
    def test_allowed_recorded_pid(self):
        pid = os.getpid() + os.getpgid(0) + 2
        self.assertTrue(kill_target_allowed(pid, os.getpid(), os.getpgid(0)))

    def test_refuses_reserved_pids(self):
        for pid in (0, 1, -1):
            with self.subTest(pid=pid):
                self.assertFalse(kill_target_allowed(pid, os.getpid(), os.getpgid(0)))
                with self.assertRaises(KillRefused):
                    checked_kill(pid, signal.SIGKILL, send=MagicMock())

    def test_refuses_self_and_own_group(self):
        for pid in (os.getpid(), os.getpgid(0)):
            with self.subTest(pid=pid):
                self.assertFalse(kill_target_allowed(pid, os.getpid(), os.getpgid(0)))
                with self.assertRaises(KillRefused):
                    checked_kill(pid, signal.SIGKILL, send=MagicMock())

    def test_refuses_non_int_pid(self):
        caller, group = os.getpid(), os.getpgid(0)
        for pid in (True, False, 2.0, '4242', None, object()):
            with self.subTest(pid=pid):
                self.assertFalse(kill_target_allowed(pid, caller, group))
        for probe in (MagicMock(), MagicMock(spec=int)):
            with self.subTest(probe=repr(probe)):
                # spec=int fools isinstance but not the strict type identity check.
                self.assertFalse(kill_target_allowed(probe, caller, group))
                self.assertEqual(probe.mock_calls, [])

    def test_self_ids_must_be_int(self):
        pid = os.getpid() + os.getpgid(0) + 2
        self.assertFalse(kill_target_allowed(pid, 'self', os.getpgid(0)))
        self.assertFalse(kill_target_allowed(pid, os.getpid(), None))
        self.assertFalse(kill_target_allowed(pid, True, os.getpgid(0)))

    def test_checked_kill_records_without_signalling(self):
        sent = []
        pid = os.getpid() + os.getpgid(0) + 2
        checked_kill(pid, signal.SIGTERM, send=lambda p, s: sent.append((p, s)))
        self.assertEqual(sent, [(pid, signal.SIGTERM)])

    def test_checked_kill_never_sends_on_refusal(self):
        sent = []

        def send(pid, sig):
            sent.append((pid, sig))

        for pid in (0, 1, -1, os.getpid(), os.getpgid(0), '4242', None, MagicMock()):
            with self.subTest(pid=repr(pid)):
                with self.assertRaises(KillRefused):
                    checked_kill(pid, signal.SIGKILL, send=send)
        self.assertEqual(sent, [])

    def test_hook_refuses_dangerous_calls(self):
        for event, target in (('os.killpg', MagicMock()),
                              ('os.kill', 1), ('os.kill', -1),
                              ('os.kill', 0), ('os.killpg', os.getpgid(0)),
                              ('os.kill', os.getpid())):
            with self.subTest(event=event, target=repr(target)):
                with self.assertRaises(PermissionError):
                    signal_audit_guard(event, (target, signal.SIGKILL))

    def test_hook_allows_recorded_child_shape_without_signalling(self):
        pid = os.getpid() + os.getpgid(0) + 2
        signal_audit_guard('os.kill', (pid, signal.SIGTERM))

    def test_every_python_kill_site_is_guarded(self):
        missing = unexpected_python_kill_hits(ROOT)
        source, first = read_gate_python(ROOT)
        for line in unguarded_kill_lines(source):
            missing.append('tools/gate.sh:%d' % (first + line - 1))
        self.assertEqual(missing, [])

    def test_pinned_kill_debt_cannot_grow_or_go_stale(self):
        coordinates = '\n'.join(sorted(PINNED_UNGUARDED_KILL_SITES)) + '\n'
        self.assertEqual(hashlib.sha256(coordinates.encode()).hexdigest(),
                         '514959d33b930860a5e997731db1045b28655d74e61573dcffde7f54a77e547b')
        self.assertTrue(all(reason.strip() and '\n' not in reason
                            for reason in PINNED_UNGUARDED_KILL_SITES.values()))
        self.assertEqual(python_kill_hits(ROOT), sorted(PINNED_UNGUARDED_KILL_SITES))

    def test_gate_python_extracts(self):
        source, first = read_gate_python(ROOT)
        ast.parse(source)
        self.assertGreater(first, 1)
        self.assertIn('os.kill(', source)

    def test_auditor_rejects_unguarded_snippets(self):
        cases = {
            'import os\ndef stop(pid):\n    os.kill(pid, 9)\n': [3],
            'import os\ndef stop(pgid):\n    os.killpg(pgid, 9)\n': [3],
            'from os import kill\ndef stop(pid):\n    kill(pid, 9)\n': [3],
            'import os as o\ndef stop(pid):\n    o.killpg(pid, 9)\n': [3],
            'import os\nos.kill(pid, 9)\n': [2],
        }
        for source, lines in cases.items():
            with self.subTest(source=source):
                self.assertEqual(unguarded_kill_lines(source), lines)

    def test_auditor_accepts_guarded_snippet(self):
        source = ('import os\ndef stop(pid):\n'
                  '    if type(pid) is not int or pid <= 1:\n'
                  '        raise ValueError("unsafe child pid")\n'
                  '    if os.getpgid(pid) == os.getpgrp():\n'
                  '        raise ValueError("child shares caller process group")\n'
                  '    os.kill(pid, 9)\n')
        self.assertEqual(unguarded_kill_lines(source), [])

    def test_auditor_ignores_handle_kill(self):
        # Recorded-handle signals are single-pid by construction, not kill sites.
        self.assertEqual(unguarded_kill_lines('def stop(child):\n    child.kill()\n'), [])
        self.assertEqual(unguarded_kill_lines('def stop(proc):\n    proc.terminate()\n'), [])

    def test_no_kill_by_name(self):
        self.assertEqual(kill_by_name_hits(ROOT), [])

    def test_by_name_scanner_fixture(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _fixture_git_index(root, {
                'clean.py': 'import os\nos.kill(pid, 9)\n',
                'dirty.sh': '#!/bin/sh\npkill -f worker\n',
            })
            self.assertEqual(kill_by_name_hits(root), ['dirty.sh:2'])

    def test_index_excludes_untracked_dependencies_but_audits_tracked_code(self):
        with tempfile.TemporaryDirectory(prefix='kill-Música-') as temp:
            root = Path(temp)
            tracked = 'src/owned space\nfile.py'
            _fixture_git_index(root, {tracked: 'pass\n'})
            dependency = root / '_deps/wender-agent/tests/x.py'
            dependency.parent.mkdir(parents=True)
            dependency.write_text('import os\nos.killpg(pid, 9)\n# pkill worker\n',
                                  encoding='utf-8')

            def missing():
                return [(path.relative_to(root).as_posix(), line)
                        for path in _first_party(root, '.py')
                        for line in unguarded_kill_lines(path.read_text(encoding='utf-8'))]

            self.assertEqual(list(_first_party(root, '.py')), [root / tracked])
            self.assertEqual(missing(), [])
            self.assertEqual(kill_by_name_hits(root), [])
            # The indexed path is scanned from the working tree, even when modified.
            (root / tracked).write_text(dependency.read_text(encoding='utf-8'), encoding='utf-8')
            self.assertEqual(missing(), [(tracked, 2)])
            self.assertEqual(kill_by_name_hits(root), [tracked + ':3'])

    def test_index_enumeration_fails_closed(self):
        failures = (FileNotFoundError('git unavailable'),
                    subprocess.CalledProcessError(128, ['git']))
        for error in failures:
            with self.subTest(error=error), patch('subprocess.run', side_effect=error):
                with self.assertRaisesRegex(RuntimeError, 'cannot enumerate git-tracked files'):
                    list(_first_party(ROOT, '.py'))
        with patch('subprocess.run', return_value=subprocess.CompletedProcess(['git'], 0, b'')):
            with self.assertRaisesRegex(RuntimeError, 'manifest is empty'):
                list(_first_party(ROOT, '.py'))

    def test_new_kill_sites_fail_inside_and_outside_hackathon(self):
        for relative in ('hackathon/swarm/new.py', 'src/new.py',
                         'src/hackathon/new.py', 'hackathon_evil/new.py',
                         'hackathon/test_kill_guard.py'):
            with self.subTest(path=relative), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                _fixture_git_index(root, {
                    relative: 'import os\nos.kill(pid, 9)\n# pkill worker\n',
                })
                self.assertEqual(list(_first_party(root, '.py')), [root / relative])
                self.assertEqual(unexpected_python_kill_hits(root), [relative + ':2'])
                self.assertEqual(kill_by_name_hits(root), [relative + ':3'])

    def test_pinned_path_does_not_exempt_new_lines_or_kill_by_name(self):
        relative = 'hackathon/mcp/vp_mcp/vp_mcp.py'
        pinned, = (coordinate for coordinate in PINNED_UNGUARDED_KILL_SITES
                   if coordinate.startswith(relative + ':'))
        pinned_line = int(pinned.rsplit(':', 1)[1])
        next_coordinate = f'{relative}:{pinned_line + 1}'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # Retain a pinned hit, then add a fresh hit in that same file.
            source = 'import os\n' + '\n' * (pinned_line - 2) + 'os.kill(pid, 0)\nos.kill(pid, 9)\n'
            _fixture_git_index(root, {relative: source})
            self.assertEqual(python_kill_hits(root), sorted([pinned, next_coordinate]))
            self.assertEqual(unexpected_python_kill_hits(root), [next_coordinate])
            # Even a pinned Python coordinate cannot exempt kill-by-name.
            (root / relative).write_text(source.replace('os.kill(pid, 0)', '# pkill worker'),
                                         encoding='utf-8')
            self.assertEqual(kill_by_name_hits(root), [pinned])

    def test_b5_scoped_pidfd_ownership_predicates_refuse_before_signal(self):
        import sys
        headless = str(ROOT / 'daemon-adapter' / 'internal' / 'headless')
        tools = str(ROOT / 'daemon-adapter' / 'tools')
        for entry in (headless, tools):
            if entry not in sys.path:
                sys.path.insert(0, entry)
        import qemu_desk_launch as qdl

        boot = Path('/proc/sys/kernel/random/boot_id').read_text(encoding='ascii').strip()
        safe_pid = os.getpid() + os.getpgid(0) + 100
        sent = []

        def fake_send(pfd, sig):
            sent.append((pfd, sig))

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            scope = base / 'attempt.scope'
            proc = base / 'proc'
            scope.mkdir()
            (proc / str(safe_pid)).mkdir(parents=True)
            (proc / str(safe_pid) / 'stat').write_text(
                f'{safe_pid} (holder) S ' + '0 ' * 18 + '777\n', encoding='ascii'
            )
            (scope / 'cgroup.procs').write_text(f'{safe_pid}\n', encoding='ascii')
            scope_fd = os.open(scope, os.O_RDONLY | os.O_DIRECTORY)
            try:
                scope_st = os.fstat(scope_fd)
                scope_id = (scope_st.st_dev, scope_st.st_ino)

                # 1. Reserved, self, group, and non-int PIDs raise before touching send.
                for bad_pid in (0, 1, -1, os.getpid(), os.getpgid(0), True, '42', None, MagicMock(spec=int)):
                    with self.assertRaises(PermissionError):
                        qdl.ac10_pidfd_signal_scoped(
                            pid=bad_pid, expected_ticks='777', expected_boot_id=boot,
                            pidfd=9, scope_fd=scope_fd, scope_identity=scope_id,
                            proc_root=proc, sig=signal.SIGKILL, send_pidfd=fake_send,
                        )

                # 2. Invalid pidfd, stale boot_id, and wrong scope inode each raise before send.
                with self.assertRaises(PermissionError):
                    qdl.ac10_pidfd_signal_scoped(
                        pid=safe_pid, expected_ticks='777', expected_boot_id=boot,
                        pidfd=-1, scope_fd=scope_fd, scope_identity=scope_id,
                        proc_root=proc, sig=signal.SIGKILL, send_pidfd=fake_send,
                    )
                with self.assertRaises(PermissionError):
                    qdl.ac10_pidfd_signal_scoped(
                        pid=safe_pid, expected_ticks='777', expected_boot_id='00000000-0000-0000-0000-000000000000',
                        pidfd=9, scope_fd=scope_fd, scope_identity=scope_id,
                        proc_root=proc, sig=signal.SIGKILL, send_pidfd=fake_send,
                    )
                with self.assertRaises(PermissionError):
                    qdl.ac10_pidfd_signal_scoped(
                        pid=safe_pid, expected_ticks='777', expected_boot_id=boot,
                        pidfd=9, scope_fd=scope_fd, scope_identity=(scope_st.st_dev, scope_st.st_ino + 1),
                        proc_root=proc, sig=signal.SIGKILL, send_pidfd=fake_send,
                    )

                # 3. PID reuse (changed start_ticks) or migration outside scope raises PermissionError before send.
                with self.assertRaises(PermissionError):
                    qdl.ac10_pidfd_signal_scoped(
                        pid=safe_pid, expected_ticks='888', expected_boot_id=boot,
                        pidfd=9, scope_fd=scope_fd, scope_identity=scope_id,
                        proc_root=proc, sig=signal.SIGKILL, send_pidfd=fake_send,
                    )
                (scope / 'cgroup.procs').write_text('', encoding='ascii')
                with self.assertRaises(PermissionError):
                    qdl.ac10_pidfd_signal_scoped(
                        pid=safe_pid, expected_ticks='777', expected_boot_id=boot,
                        pidfd=9, scope_fd=scope_fd, scope_identity=scope_id,
                        proc_root=proc, sig=signal.SIGKILL, send_pidfd=fake_send,
                    )
                self.assertEqual(sent, [])

                # 4. Positive control: matching pidfd + boot + start_ticks + current scope membership sends once.
                (scope / 'cgroup.procs').write_text(f'{safe_pid}\n', encoding='ascii')
                self.assertTrue(qdl.ac10_pidfd_signal_scoped(
                    pid=safe_pid, expected_ticks='777', expected_boot_id=boot,
                    pidfd=9, scope_fd=scope_fd, scope_identity=scope_id,
                    proc_root=proc, sig=signal.SIGTERM, send_pidfd=fake_send,
                ))
                self.assertEqual(sent, [(9, signal.SIGTERM)])
            finally:
                os.close(scope_fd)

    def test_b5_unshare_urpf_substituted_control_peer_and_reused_desk_name_survives(self):
        """Under unshare -Urpf, substitute ctl.sock peer and reuse the desk name; prove the foreign desk survives."""
        harness = r"""
import json, os, pathlib, selectors, shutil, socket, subprocess, sys, tempfile, time

root_repo = pathlib.Path(sys.argv[1])
for entry in (
    str(root_repo / "daemon-adapter/internal/headless"),
    str(root_repo / "daemon-adapter/tools"),
):
    if os.path.isdir(entry) and entry not in sys.path:
        sys.path.insert(0, entry)

import qemu_desk_launch as qdl
from fc_boot import BOOT_ID, write_record

boot_id = BOOT_ID.read_text(encoding="ascii").strip()
reused_attempt_id = "a1b2c3d4" * 4
reused_capsule_name = "srf-vm-reuseddesk01"

with tempfile.TemporaryDirectory(prefix="kg-unshare-") as tmp:
    ws = pathlib.Path(tmp).resolve()
    os.chmod(ws, 0o700)
    cgroup_root = ws / "cgroups"
    runtime_root = ws / "runtime"
    shm_dir = ws / "shm-desk"
    attempt_dir = ws / f"desk-{reused_attempt_id}"
    foreign_scope = cgroup_root / "foreign-desk.scope"
    owned_scope = cgroup_root / f"{reused_attempt_id}.scope"
    owned_rt = runtime_root / reused_attempt_id
    capsule_dir = runtime_root / f"c-{reused_capsule_name}"
    for d in (cgroup_root, runtime_root, shm_dir, attempt_dir, foreign_scope, owned_scope, owned_rt, capsule_dir):
        d.mkdir(parents=True, mode=0o700, exist_ok=True)
    for cg in (owned_scope, foreign_scope):
        (cg / "cgroup.procs").write_text("", encoding="ascii")
        (cg / "cgroup.events").write_text("populated 0\nfrozen 0\n", encoding="ascii")

    # Spawn a short-lived placeholder to record genuine prior Custodian (pid, start_ticks), then let it exit.
    old_cust = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", "import time; time.sleep(0.05)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    old_cust_pid = old_cust.pid
    old_cust_ticks = qdl._safe_read_stat(pathlib.Path("/proc"), old_cust_pid)[1]
    old_cust.wait(timeout=5)

    # Spawn a live FOREIGN desk (supervisor + runtime) reusing the desk/capsule name and substituting ctl.sock!
    ctl_sock_path = capsule_dir / "ctl.sock"
    received_file = ws / "foreign_ctl_received.bin"
    foreign_listener_py = ws / "foreign_desk_peer.py"
    foreign_listener_py.write_text(
        "import os, pathlib, selectors, socket, sys\n"
        "sock_p, rec_p, ready_p = sys.argv[1:4]\n"
        "if os.path.lexists(sock_p):\n"
        "    os.unlink(sock_p)\n"
        "srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
        "srv.bind(sock_p)\n"
        "os.chmod(sock_p, 0o600)\n"
        "srv.listen(4)\n"
        "srv.setblocking(False)\n"
        "sel = selectors.DefaultSelector()\n"
        "sel.register(srv, selectors.EVENT_READ, 'srv')\n"
        "pathlib.Path(ready_p).write_text('ready', encoding='ascii')\n"
        "while True:\n"
        "    for key, _ in sel.select(timeout=0.1):\n"
        "        if key.data == 'srv':\n"
        "            c, _ = srv.accept()\n"
        "            data = c.recv(4096)\n"
        "            if data:\n"
        "                with open(rec_p, 'ab') as f:\n"
        "                    f.write(data)\n"
        "            c.close()\n",
        encoding="utf-8",
    )
    ready_flag = ws / "foreign_ready"
    foreign_sup = subprocess.Popen(
        [sys.executable, "-I", "-B", str(foreign_listener_py), str(ctl_sock_path), str(received_file), str(ready_flag)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    foreign_qemu = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        (foreign_scope / "cgroup.procs").write_text(f"{foreign_sup.pid}\n{foreign_qemu.pid}\n", encoding="ascii")
        for _ in range(100):
            if ready_flag.exists():
                break
            time.sleep(0.02)
        assert ready_flag.exists()

        s_st = owned_scope.lstat()
        r_st = owned_rt.lstat()
        sh_st = shm_dir.lstat()
        c_st = capsule_dir.lstat()
        ovl_p = owned_rt / "private.qcow2"
        ovl_p.write_bytes(b"ovl")
        os.chmod(ovl_p, 0o600)
        o_st = ovl_p.lstat()

        claim = {
            "attempt_id": reused_attempt_id,
            "boot_id": boot_id,
            "slot_id": "desk-0",
            "lease_id": "lease-0",
            "epoch": 1,
            "host_id": "local",
            "boot_owner": "local-user",
            "create_request_sha256": "c" * 64,
        }
        # Adversarial overlap: inventory lists foreign_qemu.pid with mismatched start_ticks/scope,
        # and ctl.sock is bound by foreign_sup!
        fq_ticks = qdl._safe_read_stat(pathlib.Path("/proc"), foreign_qemu.pid)[1]
        inventory = {
            "schema": "vp.qemu_desk_launch/v1",
            "claim": claim,
            "incarnation": "inc-reused-01",
            "scope": {
                "path": str(owned_scope),
                "device": str(s_st.st_dev),
                "inode": str(s_st.st_ino),
                "invocation_id": "inv-reused-01",
            },
            "members": [
                {"pid": foreign_qemu.pid, "role": "runtime", "start_ticks": str(int(fq_ticks) + 999)},
                {"pid": old_cust_pid, "role": "supervisor", "start_ticks": str(old_cust_ticks)},
            ],
            "sockets": qdl.SOCKETS_SPEC,
            "overlay_path": "private.qcow2",
        }
        secret = "ab" * 32
        custody_rec = {
            "schema": "vp.qemu_desk_custody/v2",
            "phase": "ready",
            "boot_id": boot_id,
            "attempt_id": reused_attempt_id,
            "claim": claim,
            "incarnation": "inc-reused-01",
            "launch_token": "cd" * 16,
            "control_secret": secret,
            "probe_token": "ef" * 8,
            "cgroup_root": str(cgroup_root),
            "cgroup_mount_root": str(cgroup_root),
            "runtime_root": str(runtime_root),
            "proc_root": "/proc",
            "real_cgroupfs": False,
            "guardian_limits": {
                "memory_high": 6 * 1024 ** 3, "memory_max": 8 * 1024 ** 3,
                "memory_swap_max": 0, "cpu_quota_us": 400000, "cpu_period_us": 100000, "pids_max": 256,
            },
            "scope": inventory["scope"],
            "runtime": {"path": str(owned_rt), "device": str(r_st.st_dev), "inode": str(r_st.st_ino)},
            "shm": {"path": str(shm_dir), "device": str(sh_st.st_dev), "inode": str(sh_st.st_ino)},
            "capsule_dir": {"path": str(capsule_dir), "device": str(c_st.st_dev), "inode": str(c_st.st_ino)},
            "overlay": {"name": "private.qcow2", "device": str(o_st.st_dev), "inode": str(o_st.st_ino)},
            "custodian": {"pid": old_cust_pid, "start_ticks": str(old_cust_ticks), "ctl_socket": str(ctl_sock_path)},
            "capsule": {
                "identity_id": "mv-arm64-reused01",
                "container_name": reused_capsule_name,
                "image_id": "sha256:" + ("1" * 64),
                "capsule_root": str(capsule_dir),
                "store_root": str(capsule_dir / "st"),
                "srf_state_dir": str(capsule_dir / "v"),
                "plan_path": str(capsule_dir / "v/direct-vm-plan.json"),
                "view_socket_path": str(capsule_dir / "v/view" / reused_capsule_name / "s/xpra.sock"),
                "core_socket_path": str(capsule_dir / "r/metaviewer/core.sock"),
                "core_state_dir": str(attempt_dir / "core-state"),
                "core_session_id": "b5-reused01",
                "core_regs": {},
                "surface_id": "surface-reused01",
                "srf_surface_path": "/bin/false",
            },
            "inventory": inventory,
        }
        custody_rec["custody_hmac"] = qdl._custody_seal(secret, custody_rec)
        write_record(attempt_dir / "desk-custody.json", custody_rec, replace=True)

        env = qdl.LaunchEnv(
            cgroup_root=cgroup_root,
            cgroup_mount_root=cgroup_root,
            runtime_root=runtime_root,
            proc_root=pathlib.Path("/proc"),
            allow_synthetic_cgroup_for_tests=True,
        )

        # Subtest A: Substituted control peer on ctl.sock -> stop() refuses BEFORE sending RETIRE/secret!
        try:
            qdl.stop(inventory, attempt_dir, env=env)
        except qdl.LaunchRefusal as err:
            assert err.reply["code"] == "DESK_CUSTODY_UNPROVED", err.reply
        else:
            raise AssertionError("Expected DESK_CUSTODY_UNPROVED on substituted control peer")
        assert not received_file.exists() or received_file.stat().st_size == 0, "Foreign peer received control bytes!"
        assert foreign_sup.poll() is None and foreign_qemu.poll() is None, "Foreign desk was killed!"

        # Subtest B: Reused desk/capsule directory name with substituted directory inode -> refused untouched!
        reused_backup = ws / "orig_capsule_backup"
        capsule_dir.rename(reused_backup)
        capsule_dir.mkdir(mode=0o700)
        foreign_marker = capsule_dir / "foreign-desk-live.marker"
        foreign_marker.write_text("keep-alive", encoding="ascii")
        try:
            qdl.stop(inventory, attempt_dir, env=env)
        except qdl.LaunchRefusal as err2:
            assert err2.reply["code"] == "DESK_CUSTODY_UNPROVED", err2.reply
        else:
            raise AssertionError("Expected DESK_CUSTODY_UNPROVED on reused capsule_dir inode mismatch")
        assert foreign_marker.is_file(), "Foreign desk directory was modified!"
        assert foreign_sup.poll() is None and foreign_qemu.poll() is None, "Foreign desk processes did not survive!"

        print(json.dumps({
            "ok": True,
            "foreign_ctl_bytes": 0,
            "foreign_sup_alive": foreign_sup.poll() is None,
            "foreign_qemu_alive": foreign_qemu.poll() is None,
            "reused_dir_untouched": foreign_marker.is_file(),
        }))
    finally:
        foreign_sup.terminate()
        foreign_qemu.terminate()
        foreign_sup.wait(timeout=5)
        foreign_qemu.wait(timeout=5)
"""
        res = subprocess.run(
            ['unshare', '-Urpf', '--mount-proc', os.sys.executable, '-B', '-c',
             'import os, sys; code = sys.stdin.read(); '
             'pid = os.fork();\n'
             'if pid > 0:\n'
             '    _, st = os.waitpid(pid, 0)\n'
             '    raise SystemExit(os.WEXITSTATUS(st) if os.WIFEXITED(st) else 1)\n'
             'sys.argv = ["harness", sys.argv[1]]\n'
             'exec(compile(code, "<kg_unshare_urpf>", "exec"), {"__name__": "__main__"})\n',
             str(ROOT)],
            input=harness,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f'STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}')
        import json
        out = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertTrue(out['ok'])
        self.assertEqual(out['foreign_ctl_bytes'], 0)
        self.assertTrue(out['foreign_sup_alive'])
        self.assertTrue(out['foreign_qemu_alive'])
        self.assertTrue(out['reused_dir_untouched'])

    def test_native_opensuperficies_has_zero_numeric_pgid_kills(self):
        """Native Go VM supervisor and direct controller must never signal numeric process groups."""
        targets = [
            ROOT / 'components/OpenSuperficies/cmd/srf-vm-entry/runtime.go',
            ROOT / 'components/OpenSuperficies/src/browserid/surface/vm_direct.go',
            ROOT / 'components/OpenSuperficies/src/vmsurface/resolvedplan/killguard.go',
        ]
        forbidden = re.compile(r'\b(?:syscall|unix)\.Kill\s*\(')
        hits = []
        for path in targets:
            for lineno, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if forbidden.search(line):
                    hits.append(f'{path.relative_to(ROOT)}:{lineno}:{line.strip()}')
        self.assertEqual(hits, [])

    def test_b5_real_delegated_cgroup_unshare_urpf_native_and_python_retirement_keeps_foreign_desk_alive(self):
        """Exercise native retirement and Python qdl.stop() in delegated cgroup v2 under unshare -Urpf."""
        out = self._run_real_cgroup_retirement()
        self.assertTrue(out['native_retire_populated_zero'])
        self.assertTrue(out['python_real_cgroup_populated_zero'])
        self.assertTrue(out['python_recovery_dirfd_and_enoent_verified'])

    def test_b5_real_delegated_cgroup_unshare_urpf_native_reaped_child_keeps_foreign_desk_alive(self):
        """Exercise native cleanup after a child has exited in the KVM-capable launch namespace."""
        out = self._run_real_cgroup_retirement(reaped_child=True)
        self.assertTrue(out['native_reaped_child_no_pgid_kill'])

    def _run_real_cgroup_retirement(self, *, reaped_child=False):
        harness = r"""
import hashlib, json, os, pathlib, shutil, signal, socket, subprocess, sys, tempfile, time

repo_root = pathlib.Path(sys.argv[1]).resolve()
desks_cg = pathlib.Path(sys.argv[2]).resolve()
compiled_entry = pathlib.Path(sys.argv[3]).resolve(strict=True)
sys.path.insert(0, str(repo_root / "daemon-adapter/internal/headless"))
sys.path.insert(0, str(repo_root / "daemon-adapter/tools"))

import qemu_desk_launch as qdl
from fc_boot import BOOT_ID, canonical, hash_bytes, write_record
from fc_boot_owner import read_record

assert qdl._fs_magic(desks_cg) == qdl.CGROUP2_SUPER_MAGIC, "Expected real cgroup2fs"
boot_id = BOOT_ID.read_text(encoding="ascii").strip()

def _read_ticks(pid):
    raw = pathlib.Path(f"/proc/{pid}/stat").read_text(encoding="latin1")
    return raw[raw.rindex(") ") + 2:].split()[19]

def _populated(cg_path):
    for line in (cg_path / "cgroup.events").read_text(encoding="ascii").splitlines():
        if line.startswith("populated "):
            return int(line.split()[1])
    return -1

with tempfile.TemporaryDirectory(prefix="kg-realcg-") as tmp:
    ws = pathlib.Path(tmp).resolve()
    os.chmod(ws, 0o700)
    entry_bin = ws / "srf-vm-entry"
    shutil.copy2(compiled_entry, entry_bin)
    os.chmod(entry_bin, 0o755)
    entry_sha = hash_bytes(entry_bin.read_bytes())

    # Spawn a live foreign desk inside a sibling real delegated cgroup v2 leaf.
    foreign_parent = desks_cg / "desk-foreign"
    foreign_scope = foreign_parent / "attempt.scope"
    foreign_scope.mkdir(parents=True, mode=0o755)
    foreign_sup = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    foreign_qemu = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    (foreign_scope / "cgroup.procs").write_text(f"{foreign_sup.pid}\n", encoding="ascii")
    (foreign_scope / "cgroup.procs").write_text(f"{foreign_qemu.pid}\n", encoding="ascii")
    assert _populated(foreign_scope) == 1

    try:
        def _file_pin(p_obj):
            st_p = os.stat(p_obj)
            return {
                "path": str(p_obj),
                "sha256": hash_bytes(p_obj.read_bytes()),
                "device": str(st_p.st_dev),
                "inode": str(st_p.st_ino),
                "size_bytes": st_p.st_size,
            }

        def _make_min_plan(plan_file, scope_path, scope_dev, scope_ino, *,
                           kvm_gid, loader_bin=None, qemu_bin=None):
            rtd = ws / f"rt-{plan_file.stem}"
            rtd.mkdir(parents=True, mode=0o700, exist_ok=True)
            attd = ws / f"att-{plan_file.stem}"
            attd.mkdir(parents=True, mode=0o700, exist_ok=True)
            gdir = ws / f"guest-{plan_file.stem}"
            gdir.mkdir(parents=True, mode=0o755, exist_ok=True)
            vdir = ws / f"view-{plan_file.stem}"
            vdir.mkdir(parents=True, mode=0o700, exist_ok=True)
            pdir = ws / f"prof-{plan_file.stem}"
            pdir.mkdir(parents=True, mode=0o700, exist_ok=True)
            for gname, gbytes in (("Image", b"KERNEL_IMG"), ("root.raw", b"ROOT_RAW")):
                gf = gdir / gname
                gf.write_bytes(gbytes)
                os.chmod(gf, 0o600)
            man_f = gdir / "MANIFEST.sha256"
            man_f.write_bytes(
                f"{hash_bytes(b'KERNEL_IMG')}  Image\n{hash_bytes(b'ROOT_RAW')}  root.raw\n".encode("ascii")
            )
            os.chmod(man_f, 0o600)
            disk_p = rtd / "private.qcow2"
            rtd_fd = os.open(rtd, qdl.DIRECTORY_FLAGS)
            try:
                ov_fd, disk_info = qdl.create_verified_private_overlay(
                    rtd_fd, rtd, 64 * 1024 * 1024,
                    pathlib.Path("/usr/sbin/mke2fs"), pathlib.Path("/usr/bin/qemu-img"), ["stop"],
                )
                os.close(ov_fd)
            finally:
                os.close(rtd_fd)
            disk_st_size = 64 * 1024 * 1024
            disk_dev = disk_info["device"]
            disk_ino = disk_info["inode"]
            disk_hdr_sha = disk_info["header_sha256"]
            ldr = loader_bin or entry_bin
            qbn = qemu_bin or entry_bin
            ldr_pin = _file_pin(ldr)
            qbn_pin = _file_pin(qbn)
            ent_pin = _file_pin(entry_bin)
            img_pin = _file_pin(gdir / "Image")
            root_pin = _file_pin(gdir / "root.raw")
            man_pin = _file_pin(gdir / "MANIFEST.sha256")
            cap_name = "srf-vm-kg01"
            exp_ns = str(time.monotonic_ns() + 60_000_000_000)
            intent_rec = {
                "schema": "vp.desk_launch_intent_receipt/v1",
                "attempt_id": "1" * 32,
                "boot_id": boot_id,
                "slot_id": "desk-0",
                "lease_id": "lease-0",
                "epoch": 1,
                "host_id": "local",
                "boot_owner": "local-user",
                "create_request_sha256": "c" * 64,
                "transaction_id": "d" * 32,
                "launch_token": "ab" * 16,
                "begun_mono_ns": str(time.monotonic_ns()),
                "expires_mono_ns": exp_ns,
                "signer": {"alg": "Ed25519", "iss": "viewpoint-tools", "kid": "tools-1", "sig": "aa" * 64},
            }
            intent_sha = hashlib.sha256(canonical(intent_rec)).hexdigest()
            intent_path = attd / "launch-intent.json"
            min_claim = {"attempt_id": "1" * 32, "boot_id": boot_id}
            write_record(
                intent_path,
                {
                    "claim": min_claim,
                    "intent_receipt": intent_rec,
                },
                replace=True,
            )
            min_sec = "ef" * 32
            min_cust = {
                "schema": "vp.qemu_desk_custody/v2",
                "phase": "birthing",
                "boot_id": boot_id,
                "attempt_id": "1" * 32,
                "claim": min_claim,
                "incarnation": "inc-kg",
                "intent_transaction_id": "d" * 32,
                "intent_receipt_sha256": intent_sha,
                "launch_token": "ab" * 16,
                "gate_hmac_key": "cd" * 32,
                "control_secret": min_sec,
                "scope": {
                    "path": str(scope_path),
                    "device": str(scope_dev),
                    "inode": str(scope_ino),
                    "invocation_id": "2" * 32,
                },
            }
            min_cust["custody_hmac"] = qdl._custody_seal(min_sec, min_cust)
            write_record(attd / "desk-custody.json", min_cust, replace=True)
            tiles_json = '[{"id":"w1","x":0,"y":0,"w":1280,"h":900}]'
            exp_entry_argv = [
                str(entry_bin), "--native-vm-capsule", cap_name,
                "--resolved-plan", str(plan_file),
                "--scope", str(scope_path),
                "--writable-disk", str(disk_p),
                "--profile-dir", str(pdir),
                "--view-dir", str(vdir),
                "--kvm-gid", kvm_gid,
                "--env", "SRF_PROGRAM=notepad-vm",
                "--env", "SRF_WINDOWS=1",
                "--env", f"SRF_TILES={tiles_json}",
                "--env", "SRF_GUEST_CPUS=2",
                "--env", "SRF_GUEST_MEM_MIB=512",
                "--env", "SRF_PROFILE_DISK_MIB=64",
                "--env", "NO_AT_BRIDGE=0",
            ]
            exp_qemu_argv = [
                ldr_pin["path"], "--inhibit-cache", "--library-path", str(ws),
                "--argv0", "qemu-system-aarch64", qbn_pin["path"],
                "-machine", "virt-8.2,accel=kvm,gic-version=host", "-cpu", "host,pmu=off",
                "-smp", "2", "-m", "512", "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none",
                "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny",
                "-L", str(ws),
                "-kernel", "/proc/self/fd/5",
                "-append", "console=ttyAMA0 root=PARTUUID=c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001 ro init=/init",
                "-add-fd", f"fd=6,set=1,opaque={disk_p}",
                "-add-fd", f"fd=7,set=1,opaque={disk_p}",
                "-drive", "file=/dev/fdset/1,if=none,format=qcow2,id=profile",
                "-device", "virtio-blk-device,drive=profile",
                "-add-fd", f"fd=8,set=2,opaque={gdir / 'root.raw'}",
                "-drive", "file=/dev/fdset/2,if=none,format=raw,readonly=on,id=root",
                "-device", "virtio-blk-device,drive=root",
                "-device", "virtio-serial-device",
                "-chardev", f"socket,id=control,path={rtd}/control.sock,server=on,wait=off",
                "-device", "virtserialport,chardev=control,name=opensuperficies.control",
                "-chardev", f"socket,id=agent,path={rtd}/agent.sock,server=on,wait=off",
                "-device", "virtserialport,chardev=agent,name=opensuperficies.agent",
                "-chardev", f"socket,id=view,path={rtd}/view.sock,server=on,wait=off",
                "-device", "virtserialport,chardev=view,name=opensuperficies.view",
            ]
            pdoc = {
                "schema": "vp.srf_vm_resolved_plan/v1",
                "program_id": "notepad-vm",
                "capsule_name": cap_name,
                "arch": "aarch64",
                "source_image_id": "sha256:" + ("1" * 64),
                "boot_id": boot_id,
                "attempt_id": "1" * 32,
                "incarnation": "inc-kg",
                "kvm_gid": kvm_gid,
                "guest_cpus": 2,
                "guest_mem_mib": 512,
                "profile_disk_mib": 64,
                "scope": {
                    "path": str(scope_path),
                    "device": str(scope_dev),
                    "inode": str(scope_ino),
                    "invocation_id": "2" * 32,
                },
                "guest_dir": str(gdir),
                "guest_digests": {
                    "Image": img_pin["sha256"],
                    "root.raw": root_pin["sha256"],
                    "MANIFEST.sha256": man_pin["sha256"],
                },
                "guest_files": {
                    "Image": img_pin,
                    "root.raw": root_pin,
                    "MANIFEST.sha256": man_pin,
                },
                "qemu": {
                    "loader_path": ldr_pin["path"],
                    "loader_sha256": ldr_pin["sha256"],
                    "loader_device": ldr_pin["device"],
                    "loader_inode": ldr_pin["inode"],
                    "loader_size_bytes": ldr_pin["size_bytes"],
                    "library_path": str(ws),
                    "binary_path": qbn_pin["path"],
                    "binary_sha256": qbn_pin["sha256"],
                    "binary_device": qbn_pin["device"],
                    "binary_inode": qbn_pin["inode"],
                    "binary_size_bytes": qbn_pin["size_bytes"],
                    "data_dir": str(ws),
                },
                "entry_binary": ent_pin,
                "writable_disk": {
                    "path": str(disk_p),
                    "format": "qcow2",
                    "size_bytes": disk_st_size,
                    "device": disk_dev,
                    "inode": disk_ino,
                    "header_sha256": disk_hdr_sha,
                },
                "runtime_dir": str(rtd),
                "view_socket": str(vdir / "xpra.sock"),
                "ready_log": str(rtd / "ready.log"),
                "holders_path": str(rtd / "vm-holders.json"),
                "exit_path": str(rtd / "vm-exit.json"),
                "spawn_gate": {
                    "lock_path": str(attd / "spawn-gate.lock"),
                    "outcome_path": str(attd / "spawn-gate-outcome.json"),
                    "stop_fences": [str(attd / "stop-request.json")],
                    "grant_expires_mono_ns": exp_ns,
                    "intent_expires_mono_ns": exp_ns,
                    "intent_journal_path": str(intent_path),
                    "intent_transaction_id": "d" * 32,
                    "intent_receipt_sha256": intent_sha,
                    "launch_token": "ab" * 16,
                    "gate_hmac_key": "cd" * 32,
                    "pause_ready_path": "",
                    "pause_release_path": "",
                    "after_start_ready_path": "",
                    "after_start_release_path": "",
                },
                "input_gate": {
                    "lock_path": str(attd / "input-gate.lock"),
                    "evidence_path": str(attd / "guest-input-gate.json"),
                    "active_incarnation_path": "",
                    "core_session_dir": "",
                    "pause_arm_path": "",
                    "pause_ready_path": "",
                    "pause_release_path": "",
                },
                "expected_entry_argv": exp_entry_argv,
                "expected_qemu_argv": exp_qemu_argv,
                "allowed_scope_pids": [],
            }
            write_record(plan_file, pdoc, replace=True)
            return pdoc, rtd, attd
"""
        if reaped_child:
            harness += r"""
        import errno
        import stat

        # Probe the same device, access mode and namespace as the native launch.
        # Running the retirement-only controls does not require opening this device.
        try:
            kvm_stat = os.stat("/dev/kvm")
            if not stat.S_ISCHR(kvm_stat.st_mode):
                raise OSError(errno.ENODEV, "KVM path is not a character device")
            fd = os.open("/dev/kvm", os.O_RDWR | os.O_CLOEXEC)
        except OSError as error:
            if error.errno not in (errno.ENOENT, errno.EACCES, errno.EPERM, errno.ENODEV, errno.ENXIO):
                raise
            print(f"launcher_prerequisite:/dev/kvm ({errno.errorcode[error.errno]})", file=sys.stderr)
            raise SystemExit(77)
        else:
            os.close(fd)

        reap_parent = desks_cg / "desk-reaped"
        reap_scope = reap_parent / "attempt.scope"
        reap_scope.mkdir(parents=True, mode=0o755)
        reap_st = os.stat(reap_scope)
        fast_loader = ws / "fast-loader.sh"
        fast_loader.write_text("#!/bin/sh\nexit 0\n", encoding="ascii")
        os.chmod(fast_loader, 0o755)
        reap_plan_f = ws / "reap-plan.json"
        reap_plan, reap_rt, _ = _make_min_plan(
            reap_plan_f, reap_scope, reap_st.st_dev, reap_st.st_ino,
            kvm_gid=str(kvm_stat.st_gid or os.getgid() or 1), loader_bin=fast_loader, qemu_bin=fast_loader,
        )
        reap_runner = subprocess.Popen(
            [
                sys.executable, "-B", "-c",
                "import os, sys\n"
                f"open({str(reap_scope / 'cgroup.procs')!r}, 'w').write(f'{{os.getpid()}}\\n')\n"
                f"argv = {reap_plan['expected_entry_argv']!r}\n"
                "os.execv(argv[0], argv)\n",
            ],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for _ in range(250):
            if (reap_rt / "vm-exit.json").is_file() or reap_runner.poll() is not None:
                break
            time.sleep(0.02)
        if reap_runner.poll() is None:
            pfd_rr = os.pidfd_open(reap_runner.pid, 0)
            try:
                signal.pidfd_send_signal(pfd_rr, signal.SIGTERM)
            finally:
                os.close(pfd_rr)
        _, reap_err = reap_runner.communicate(timeout=10)
        assert (reap_rt / "vm-exit.json").is_file(), f"Expected vm-exit.json on reaped child: {reap_err}"
        exit_doc = read_record(reap_rt / "vm-exit.json")
        assert exit_doc["observed"] is True and exit_doc["exit_code"] == 0, exit_doc
        for _ in range(50):
            if _populated(reap_scope) == 0:
                break
            time.sleep(0.02)
        assert _populated(reap_scope) == 0
        reap_scope.rmdir()
        reap_parent.rmdir()
        print(json.dumps({
            "native_reaped_child_no_pgid_kill": True,
            "foreign_sup_alive": foreign_sup.poll() is None,
            "foreign_qemu_alive": foreign_qemu.poll() is None,
        }))
"""
        else:
            harness += r"""
        # Native retirement verifies the owned scope, independently of VM launch.
        nat_parent = desks_cg / "desk-native"
        nat_scope = nat_parent / "attempt.scope"
        nat_scope.mkdir(parents=True, mode=0o755)
        nat_st = os.stat(nat_scope)
        nat_holder1 = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        nat_holder2 = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        (nat_scope / "cgroup.procs").write_text(f"{nat_holder1.pid}\n", encoding="ascii")
        (nat_scope / "cgroup.procs").write_text(f"{nat_holder2.pid}\n", encoding="ascii")
        assert _populated(nat_scope) == 1

        # Supply a well-formed plan field. The retirement entry point never opens KVM.
        retirement_kvm_gid = "1"

        # Mismatched scope inode against foreign_scope MUST be refused without touching foreign_scope!
        bad_plan_f = ws / "bad-scope-plan.json"
        _make_min_plan(bad_plan_f, foreign_scope, nat_st.st_dev, nat_st.st_ino, kvm_gid=retirement_kvm_gid)
        bad_ret = subprocess.run(
            [str(entry_bin), "--retire-scope", "--resolved-plan", str(bad_plan_f)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
        )
        assert bad_ret.returncode != 0, f"Expected mismatch refusal, got rc=0: {bad_ret.stdout} {bad_ret.stderr}"
        assert foreign_sup.poll() is None and foreign_qemu.poll() is None

        # Verified owned scope retirement kills all owned holders to populated=0 while foreign desk survives!
        ok_plan_f = ws / "ok-scope-plan.json"
        _, _, ok_attd = _make_min_plan(ok_plan_f, nat_scope, nat_st.st_dev, nat_st.st_ino,
                                       kvm_gid=retirement_kvm_gid)
        ok_ret = subprocess.run(
            [str(entry_bin), "--retire-scope", "--resolved-plan", str(ok_plan_f)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
        )
        assert ok_ret.returncode == 0, f"Native retire-scope failed: {ok_ret.stdout} {ok_ret.stderr}"
        nat_holder1.wait(timeout=5)
        nat_holder2.wait(timeout=5)
        for _ in range(50):
            if _populated(nat_scope) == 0:
                break
            time.sleep(0.02)
        assert _populated(nat_scope) == 0
        assert (ok_attd / "scope-populated-zero.json").is_file()
        nat_scope.rmdir()
        nat_parent.rmdir()
        # Absent scope WITH bound scope-populated-zero.json AND authenticated desk-custody.json succeeds (rc == 0)!
        ok_enoent_ret = subprocess.run(
            [str(entry_bin), "--retire-scope", "--resolved-plan", str(ok_plan_f)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
        )
        assert ok_enoent_ret.returncode == 0, f"Expected rc=0 with bound populated-zero: {ok_enoent_ret.stderr}"
        # Lost desk-custody.json WITH valid scope-populated-zero.json still present MUST fail closed (rc != 0)!
        saved_cust_bytes = (ok_attd / "desk-custody.json").read_bytes()
        (ok_attd / "desk-custody.json").unlink()
        lost_cust_ret = subprocess.run(
            [str(entry_bin), "--retire-scope", "--resolved-plan", str(ok_plan_f)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
        )
        assert lost_cust_ret.returncode != 0, "Expected --retire-scope ENOENT without desk-custody.json to fail closed!"
        (ok_attd / "desk-custody.json").write_bytes(saved_cust_bytes)
        os.chmod(ok_attd / "desk-custody.json", 0o600)
        # Absent scope WITHOUT bound scope-populated-zero.json MUST fail closed (rc != 0)!
        (ok_attd / "scope-populated-zero.json").unlink()
        bad_enoent_ret = subprocess.run(
            [str(entry_bin), "--retire-scope", "--resolved-plan", str(ok_plan_f)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
        )
        assert bad_enoent_ret.returncode != 0, "Expected --retire-scope ENOENT without populated-zero to fail closed!"
        assert foreign_sup.poll() is None and foreign_qemu.poll() is None

        # Python qdl.stop() on real owned delegated cgroup (no synthetic cgroup).
        py_att_id = "5" * 32
        py_scope = desks_cg / f"{py_att_id}.scope"
        py_scope.mkdir(mode=0o755)
        py_st = os.stat(py_scope)
        py_rt_root = ws / "py-runtime"
        py_rt = py_rt_root / py_att_id
        py_rt.mkdir(parents=True, mode=0o700)
        py_shm = py_rt / "shm"
        py_shm.mkdir(mode=0o700)
        py_cap = py_rt / "capsule"
        py_cap.mkdir(mode=0o700)
        py_ov = py_rt / "private.qcow2"
        py_ov.write_bytes(b"QCOW2")
        os.chmod(py_ov, 0o600)
        py_att_dir = ws / f"desk-{py_att_id}"
        py_att_dir.mkdir(mode=0o700)

        py_holder_q = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        py_holder_c = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        (py_scope / "cgroup.procs").write_text(f"{py_holder_q.pid}\n", encoding="ascii")
        (py_scope / "cgroup.procs").write_text(f"{py_holder_c.pid}\n", encoding="ascii")
        hq_ticks = _read_ticks(py_holder_q.pid)
        hc_ticks = _read_ticks(py_holder_c.pid)
        # Reap py_holder_c first so custodian socket falls back to direct kernel cgroup retirement while py_holder_q is live in py_scope!
        pfd_hc = os.pidfd_open(py_holder_c.pid, 0)
        try:
            signal.pidfd_send_signal(pfd_hc, signal.SIGTERM)
        finally:
            os.close(pfd_hc)
        py_holder_c.wait(timeout=5)
        # Write authentic vm-exit.json for py_holder_q? No: let qdl.stop() kill py_holder_q in real cgroup2fs and verify populated=0 + unobserved refusal while foreign desk survives!
        py_claim = {
            "attempt_id": py_att_id, "boot_id": boot_id, "slot_id": "desk-0",
            "lease_id": "lease-py", "epoch": 1, "host_id": "local",
            "boot_owner": "local-user", "create_request_sha256": "c" * 64,
        }
        py_inv = {
            "schema": "vp.qemu_desk_launch/v1",
            "claim": py_claim,
            "incarnation": "inc-py",
            "scope": {"path": str(py_scope), "device": str(py_st.st_dev), "inode": str(py_st.st_ino), "invocation_id": "6" * 32},
            "members": [
                {"pid": py_holder_q.pid, "role": "runtime", "start_ticks": hq_ticks},
                {"pid": py_holder_c.pid, "role": "supervisor", "start_ticks": hc_ticks},
            ],
            "sockets": qdl.SOCKETS_SPEC,
            "overlay_path": "private.qcow2",
        }
        py_sec = "cd" * 32
        py_cust = {
            "schema": "vp.qemu_desk_custody/v2",
            "phase": "ready",
            "boot_id": boot_id,
            "attempt_id": py_att_id,
            "claim": py_claim,
            "incarnation": "inc-py",
            "launch_token": "ef" * 16,
            "control_secret": py_sec,
            "probe_token": "12" * 8,
            "cgroup_root": str(desks_cg),
            "cgroup_mount_root": "/sys/fs/cgroup",
            "runtime_root": str(py_rt_root),
            "proc_root": "/proc",
            "real_cgroupfs": True,
            "guardian_limits": {
                "memory_high": 6 * 1024 ** 3, "memory_max": 8 * 1024 ** 3,
                "memory_swap_max": 0, "cpu_quota_us": 400000, "cpu_period_us": 100000, "pids_max": 256,
            },
            "scope": py_inv["scope"],
            "runtime": {"path": str(py_rt), "device": str(os.stat(py_rt).st_dev), "inode": str(os.stat(py_rt).st_ino)},
            "shm": {"path": str(py_shm), "device": str(os.stat(py_shm).st_dev), "inode": str(os.stat(py_shm).st_ino)},
            "capsule_dir": {"path": str(py_cap), "device": str(os.stat(py_cap).st_dev), "inode": str(os.stat(py_cap).st_ino)},
            "overlay": {"name": "private.qcow2", "device": str(os.stat(py_ov).st_dev), "inode": str(os.stat(py_ov).st_ino)},
            "custodian": {"pid": py_holder_c.pid, "start_ticks": hc_ticks, "ctl_socket": str(py_rt / "ctl.sock")},
            "capsule": {
                "identity_id": "mv-arm64-py", "container_name": "cap-py",
                "image_id": "sha256:" + ("1" * 64), "capsule_root": str(py_cap),
                "store_root": str(py_cap / "st"), "srf_state_dir": str(py_cap / "v"),
                "plan_path": str(py_cap / "v/direct-vm-plan.json"),
                "view_socket_path": str(py_cap / "v/xpra.sock"),
                "core_socket_path": str(py_cap / "core.sock"),
                "core_state_dir": str(py_att_dir / "core-state"),
                "core_session_id": "b5-py", "core_regs": {},
                "surface_id": "surf-py", "srf_surface_path": "/bin/false",
            },
            "inventory": py_inv,
        }
        py_cust["custody_hmac"] = qdl._custody_seal(py_sec, py_cust)
        write_record(py_att_dir / "desk-custody.json", py_cust, replace=True)
        real_env = qdl.LaunchEnv(
            cgroup_root=desks_cg,
            cgroup_mount_root=pathlib.Path("/sys/fs/cgroup"),
            runtime_root=py_rt_root,
            proc_root=pathlib.Path("/proc"),
            allow_synthetic_cgroup_for_tests=False,
        )
        stop_res = qdl.stop(py_inv, py_att_dir, env=real_env)
        assert isinstance(stop_res, dict), stop_res
        py_holder_q.wait(timeout=5)
        assert (py_att_dir / "scope-populated-zero.json").is_file()
        assert read_record(py_att_dir / "scope-populated-zero.json")["populated"] == 0
        assert not py_scope.exists()
        assert foreign_sup.poll() is None and foreign_qemu.poll() is None

        # === 4. Python interrupted-birth recovery: ENOENT without populated=0, substituted control peer, reused name, and mid-recovery pathname swap ===
        import threading
        # 4A: Absent scope without scope-populated-zero.json during birthing recovery MUST fail closed even with sealed closed outcome!
        eno_att_id = "6" * 32
        eno_att_dir = ws / f"desk-{eno_att_id}"
        eno_att_dir.mkdir(mode=0o700)
        eno_rt = py_rt_root / eno_att_id
        eno_rt.mkdir(mode=0o700)
        eno_shm = eno_rt / "shm"
        eno_shm.mkdir(mode=0o700)
        eno_cap = eno_rt / "capsule"
        (eno_cap / "vmrt").mkdir(parents=True, mode=0o700)
        eno_claim = {
            "attempt_id": eno_att_id, "boot_id": boot_id, "slot_id": "desk-0",
            "lease_id": "lease-eno", "epoch": 1, "host_id": "local",
            "boot_owner": "local-user", "create_request_sha256": "c" * 64,
        }
        eno_grant = {**eno_claim, "issued_mono_ns": "100", "expires_mono_ns": "9999999999999999999"}
        eno_sec = "ab" * 32
        eno_gkey = "bc" * 32
        eno_scope_meta = {
            "path": str(desks_cg / f"{eno_att_id}-absent.scope"),
            "device": str(py_st.st_dev),
            "inode": "999999999",
            "invocation_id": "7" * 32,
        }
        eno_out = {
            "schema": "vp.spawn_gate_outcome/v1",
            "attempt_id": eno_att_id, "boot_id": boot_id, "incarnation": "inc-eno",
            "scope_invocation_id": "7" * 32,
            "intent_transaction_id": "d" * 32, "intent_receipt_sha256": "e" * 64,
            "launch_token": "f" * 32, "decided_mono_ns": "200",
            "gate_closed": True, "spawn_in_progress": False, "spawned": False,
            "reason": "stop_fence", "entry_pid": 0, "entry_start_ticks": "",
            "qemu_pid": 0, "qemu_start_ticks": "",
        }
        eno_out["gate_hmac"] = qdl._seal_gate_outcome_python(eno_gkey, eno_out)
        write_record(eno_att_dir / "spawn-gate-outcome.json", eno_out, replace=True)
        eno_cust = {
            "schema": "vp.qemu_desk_custody/v2",
            "phase": "birthing",
            "boot_id": boot_id, "attempt_id": eno_att_id, "claim": eno_claim,
            "incarnation": "inc-eno",
            "intent_transaction_id": "d" * 32, "intent_receipt_sha256": "e" * 64,
            "launch_token": "f" * 32, "gate_hmac_key": eno_gkey, "control_secret": eno_sec,
            "cgroup_root": str(desks_cg), "cgroup_mount_root": "/sys/fs/cgroup",
            "runtime_root": str(py_rt_root), "proc_root": "/proc", "real_cgroupfs": True,
            "scope": eno_scope_meta,
            "runtime": {"path": str(eno_rt), "device": str(os.stat(eno_rt).st_dev), "inode": str(os.stat(eno_rt).st_ino)},
            "shm": {"path": str(eno_shm), "device": str(os.stat(eno_shm).st_dev), "inode": str(os.stat(eno_shm).st_ino)},
            "capsule_dir": {"path": str(eno_cap), "device": str(os.stat(eno_cap).st_dev), "inode": str(os.stat(eno_cap).st_ino)},
        }
        eno_cust["custody_hmac"] = qdl._custody_seal(eno_sec, eno_cust)
        write_record(eno_att_dir / "desk-custody.json", eno_cust, replace=True)
        try:
            qdl.recover_custody_inventory(eno_grant, eno_claim, eno_att_dir, env=real_env)
            raise AssertionError("Expected ENOENT birthing recovery without populated=0 to fail closed!")
        except qdl.LaunchRefusal as eno_ref:
            assert eno_ref.reply["code"] == "DESK_CUSTODY_UNPROVED", eno_ref.reply

        # 4B: Concurrent mid-recovery pathname swap (triggered on cgroup.freeze write) while foreign sibling runs!
        swap_cg_root = ws / "swap-cgroups"
        swap_cg_root.mkdir(mode=0o700)
        swap_att_id = "7" * 32
        swap_scope = swap_cg_root / f"{swap_att_id}.scope"
        swap_scope.mkdir(mode=0o700)
        swap_foreign = swap_cg_root / "foreign-sibling.scope"
        swap_foreign.mkdir(mode=0o700)
        foreign_sib_proc = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        owned_birthing_proc = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", "import time; time.sleep(120)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            (swap_scope / "cgroup.freeze").write_text("0\n", encoding="ascii")
            (swap_scope / "cgroup.kill").write_text("0\n", encoding="ascii")
            (swap_scope / "cgroup.procs").write_text(f"{owned_birthing_proc.pid}\n", encoding="ascii")
            (swap_scope / "cgroup.events").write_text("populated 1\nfrozen 0\n", encoding="ascii")

            (swap_foreign / "cgroup.freeze").write_text("0\n", encoding="ascii")
            (swap_foreign / "cgroup.kill").write_text("0\n", encoding="ascii")
            (swap_foreign / "cgroup.procs").write_text(f"{foreign_sib_proc.pid}\n", encoding="ascii")
            (swap_foreign / "cgroup.events").write_text("populated 1\nfrozen 0\n", encoding="ascii")

            swap_st = os.stat(swap_scope)
            swap_att_dir = ws / f"desk-{swap_att_id}"
            swap_att_dir.mkdir(mode=0o700)
            swap_rt = py_rt_root / swap_att_id
            swap_rt.mkdir(mode=0o700)
            swap_shm = swap_rt / "shm"
            swap_shm.mkdir(mode=0o700)
            swap_cap = swap_rt / "capsule"
            (swap_cap / "vmrt").mkdir(parents=True, mode=0o700)
            swap_claim = {
                "attempt_id": swap_att_id, "boot_id": boot_id, "slot_id": "desk-0",
                "lease_id": "lease-swap", "epoch": 1, "host_id": "local",
                "boot_owner": "local-user", "create_request_sha256": "c" * 64,
            }
            swap_grant = {**swap_claim, "issued_mono_ns": "100", "expires_mono_ns": "9999999999999999999"}
            swap_cust = {
                "schema": "vp.qemu_desk_custody/v2",
                "phase": "birthing",
                "boot_id": boot_id, "attempt_id": swap_att_id, "claim": swap_claim,
                "incarnation": "inc-swap",
                "intent_transaction_id": "d" * 32, "intent_receipt_sha256": "e" * 64,
                "launch_token": "f" * 32, "gate_hmac_key": eno_gkey, "control_secret": eno_sec,
                "cgroup_root": str(swap_cg_root), "cgroup_mount_root": str(swap_cg_root),
                "runtime_root": str(py_rt_root), "proc_root": "/proc", "real_cgroupfs": False,
                "scope": {
                    "path": str(swap_scope), "device": str(swap_st.st_dev),
                    "inode": str(swap_st.st_ino), "invocation_id": "8" * 32,
                },
                "runtime": {"path": str(swap_rt), "device": str(os.stat(swap_rt).st_dev), "inode": str(os.stat(swap_rt).st_ino)},
                "shm": {"path": str(swap_shm), "device": str(os.stat(swap_shm).st_dev), "inode": str(os.stat(swap_shm).st_ino)},
                "capsule_dir": {"path": str(swap_cap), "device": str(os.stat(swap_cap).st_dev), "inode": str(os.stat(swap_cap).st_ino)},
            }
            swap_cust["custody_hmac"] = qdl._custody_seal(eno_sec, swap_cust)
            write_record(swap_att_dir / "desk-custody.json", swap_cust, replace=True)

            moved_owned = swap_cg_root / "owned-moved.scope"
            freeze_watch = swap_scope / "cgroup.freeze"
            def _cooperative_swap():
                deadline_sw = time.monotonic() + 3.0
                while time.monotonic() < deadline_sw:
                    try:
                        if freeze_watch.read_text(encoding="ascii").strip() == "1":
                            os.rename(swap_scope, moved_owned)
                            os.rename(swap_foreign, swap_scope)
                            return
                    except OSError:
                        pass
            sw_th = threading.Thread(target=_cooperative_swap, daemon=True)
            sw_th.start()
            swap_env = qdl.LaunchEnv(
                cgroup_root=swap_cg_root, cgroup_mount_root=swap_cg_root,
                runtime_root=py_rt_root, proc_root=pathlib.Path("/proc"),
                allow_synthetic_cgroup_for_tests=True,
            )
            try:
                qdl.recover_custody_inventory(swap_grant, swap_claim, swap_att_dir, env=swap_env)
                raise AssertionError("Expected mid-recovery pathname swap to refuse rmdir on substituted scope!")
            except qdl.LaunchRefusal as sw_ref:
                assert sw_ref.reply["code"] == "DESK_CUSTODY_UNPROVED", sw_ref.reply
            sw_th.join(timeout=3)
            owned_birthing_proc.wait(timeout=5)
            assert foreign_sib_proc.poll() is None, "Foreign sibling process was killed by pathname reopen!"
            assert (swap_scope / "cgroup.procs").is_file(), "Foreign sibling cgroup leaves were unlinked!"
            assert foreign_sup.poll() is None and foreign_qemu.poll() is None
        finally:
            for sp in (foreign_sib_proc, owned_birthing_proc):
                if sp.poll() is None:
                    pfd_s = os.pidfd_open(sp.pid, 0)
                    try:
                        signal.pidfd_send_signal(pfd_s, signal.SIGKILL)
                    finally:
                        os.close(pfd_s)
                    sp.wait(timeout=5)

        print(json.dumps({
            "native_retire_populated_zero": True,
            "python_real_cgroup_populated_zero": True,
            "python_recovery_dirfd_and_enoent_verified": True,
            "foreign_sup_alive": foreign_sup.poll() is None,
            "foreign_qemu_alive": foreign_qemu.poll() is None,
        }))
"""
        harness += r"""
    finally:
        for fp in (foreign_sup, foreign_qemu):
            if fp.poll() is None:
                pfd_f = os.pidfd_open(fp.pid, 0)
                try:
                    signal.pidfd_send_signal(pfd_f, signal.SIGKILL)
                finally:
                    os.close(pfd_f)
                fp.wait(timeout=5)
        for d in (foreign_scope, foreign_parent):
            try:
                d.rmdir()
            except OSError:
                pass
"""
        shell_runner = (
            "set -euo pipefail\n"
            'cg_rel=$(awk -F: "/^0::/{print \\$3}" /proc/self/cgroup)\n'
            'cg_dir="/sys/fs/cgroup${cg_rel}"\n'
            'mkdir "$cg_dir/runner.leaf" "$cg_dir/desks"\n'
            'echo $$ > "$cg_dir/runner.leaf/cgroup.procs"\n'
            "for c in cpuset cpu memory pids; do\n"
            '  grep -qw "$c" "$cg_dir/cgroup.controllers" && echo "+$c" > "$cg_dir/cgroup.subtree_control"\n'
            '  grep -qw "$c" "$cg_dir/desks/cgroup.controllers" && echo "+$c" > "$cg_dir/desks/cgroup.subtree_control"\n'
            "done\n"
            'exec unshare -Urpf --mount-proc "$@"\n'
        )
        clean_env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        run_user_dir = f'/run/user/{os.getuid()}'
        if Path(f'{run_user_dir}/bus').exists():
            clean_env['XDG_RUNTIME_DIR'] = run_user_dir
            clean_env['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={run_user_dir}/bus'
        delegated = os.environ.get("VP_B5_TEST_CGROUP")
        if delegated:
            rel = next(line[3:] for line in Path("/proc/self/cgroup").read_text().splitlines()
                       if line.startswith("0::/"))
            self.assertEqual(Path(delegated).parent, Path("/sys/fs/cgroup" + rel).parent)
            namespace = ["unshare", "-Urpf", "--mount-proc"]
        else:
            namespace = [
                'systemd-run', '--user', '--scope', '--quiet', '--slice=newton-ia.slice',
                '--expand-environment=no',
                '-p', 'Delegate=yes',
                '-p', 'AllowedCPUs=0-15',
                '-p', 'MemoryHigh=6G',
                '-p', 'MemoryMax=8G',
                '-p', 'TasksMax=1024',
                'taskset', '-c', '0-15',
                'bash', '-c', shell_runner, 'kg-real-cgroup',
            ]
        with tempfile.TemporaryDirectory(prefix="kg-native-") as build_dir:
            entry = Path(build_dir) / "srf-vm-entry"
            build_env = dict(
                clean_env, CGO_ENABLED="0", GOENV="off", GOFLAGS="", GOOS="linux",
                GOPROXY="off", GOSUMDB="off", GOTOOLCHAIN="local", GOWORK="off",
            )
            build_env.pop("GOARCH", None)
            build = subprocess.run(
                ["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                 "-ldflags=-buildid=", "-o", str(entry), "./cmd/srf-vm-entry"],
                cwd=ROOT / "components/OpenSuperficies",
                env=build_env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(build.returncode, 0, f"srf-vm-entry build failed:\n{build.stderr}")
            res = subprocess.run(
                [
                    *namespace,
                    os.sys.executable, '-B', '-c',
                    'import os, sys\n'
                    'cg_rel = [l[3:] for l in open("/proc/self/cgroup").read().splitlines() if l.startswith("0::/")][0]\n'
                    'desks = sys.argv[2] or "/sys/fs/cgroup" + cg_rel.rsplit("/", 1)[0] + "/desks"\n'
                    'code = sys.stdin.read()\n'
                    'pid = os.fork()\n'
                    'if pid > 0:\n'
                    '    _, st = os.waitpid(pid, 0)\n'
                    '    raise SystemExit(os.WEXITSTATUS(st) if os.WIFEXITED(st) else 1)\n'
                    'sys.argv = ["harness", sys.argv[1], desks, sys.argv[3]]\n'
                    'exec(compile(code, "<kg_real_cgroup_unshare>", "exec"), {"__name__": "__main__"})\n',
                    str(ROOT), delegated or "", str(entry),
                ],
                input=harness,
                capture_output=True,
                text=True,
                env=clean_env,
                timeout=45,
                check=False,
            )
        if reaped_child and res.returncode == 77:
            prerequisite = res.stderr.strip()
            self.assertRegex(prerequisite, r"^launcher_prerequisite:/dev/kvm \((ENOENT|EACCES|EPERM|ENODEV|ENXIO)\)$")
            self.skipTest(prerequisite)
        self.assertEqual(res.returncode, 0, f'STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}')
        import json
        out = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertTrue(out['foreign_sup_alive'])
        self.assertTrue(out['foreign_qemu_alive'])
        return out


if __name__ == '__main__':
    unittest.main()
