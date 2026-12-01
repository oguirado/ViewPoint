# SPDX-License-Identifier: AGPL-3.0-only
"""Verify deferred Q1 capture against the pinned stage export."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from slot_host.adapters.rea import adapter_gate as gate


# Both CLI modes at 661c41ef1828edcbe623d95728af890913c15c86.
PINNED_STAGE_HASH = '2dd77480ef7d7aee556e50e891af66509620813e9ed993677dae151e9c54b48e'
CRASH = """
import os
import signal
import sys
from slot_host.adapters.rea import adapter_gate as gate

def kill():
    os.kill(os.getpid(), signal.SIGKILL)

def first_case_only(kit):
    results = kit.run(next(iter(gate.oracle.CASE_IDS)))
    if not all(result['passed'] for result in results.values()):
        raise ValueError('crash fixture failed before the kill point')
    if sys.argv[1] == 'gate':
        kill()
    return {'passed': True}

gate.OfflineKit.gate = first_case_only
if sys.argv[1] == 'publish':
    def stop_before_replace(source, destination):
        kill()
    os.replace = stop_before_replace
raise SystemExit(gate.main([]))
"""


def invoke(options, stage_path=None):
    output = BytesIO()
    with patch.dict(os.environ):
        os.environ.pop(gate.STAGE_PATH_ENV, None)
        if stage_path is not None:
            os.environ[gate.STAGE_PATH_ENV] = str(stage_path)
        with redirect_stdout(SimpleNamespace(buffer=output)):
            rc = gate.main(options)
    return rc, output.getvalue()


class QStampBufferTests(unittest.TestCase):
    def test_full_bank_buffers_each_attempt_and_atomically_appends_the_pinned_pairs(self):
        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            target = Path(directory) / 'stages.jsonl'
            original_gate = gate.OfflineKit.gate
            original_replace = os.replace
            prefix = b'{"previous_capture":true}\n'
            target.write_bytes(prefix)

            def inspect_at_gate_exit(kit):
                with patch.object(type(kit.stamps), '_point', side_effect=AssertionError('encoded in gate')):
                    result = original_gate(kit)
                self.assertEqual(target.read_bytes(), prefix)
                self.assertEqual(len(kit.stamps.records), 2 * len(gate.oracle.CASE_IDS))
                return result

            def inspect_at_publication(staged, destination):
                self.assertEqual(destination, target)
                self.assertEqual(target.read_bytes(), prefix)
                self.assertTrue(Path(staged).read_bytes().startswith(prefix))
                original_replace(staged, destination)

            for options, fixture in (([], 'offline-receipts.json'), (['--projections'], 'projections.json')):
                with self.subTest(fixture=fixture):
                    with patch.object(gate.OfflineKit, 'gate', inspect_at_gate_exit):
                        with patch.object(os, 'replace', side_effect=inspect_at_publication) as publish:
                            self.assertEqual(invoke(options, target), (0, (gate.PACKAGE / fixture).read_bytes()))
                    publish.assert_called_once()
                    export = target.read_bytes()
                    self.assertTrue(export.startswith(prefix))
                    rows = []
                    for line in export[len(prefix):].splitlines():
                        row = json.loads(line)
                        self.assertEqual(line, json.dumps(row).encode('utf-8'))
                        if row['stage'] not in ('outer_verify_begin', 'outer_verify_end'):
                            continue
                        for field in ('boot_id', 'time_namespace_id', 'pid', 'tid', 'start_ns', 'end_ns'):
                            del row[field]
                        row['join_id'] = row['join_id'].split(':', 1)[1]
                        rows.append(row)
                    self.assertEqual(sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(), PINNED_STAGE_HASH)
                    prefix = export

        benchmark = subprocess.run(
            [sys.executable, '-B', 'slot_host/measure/bench_q1_outer_verify.py',
             '--samples', '2', '--warmups', '1'],
            cwd=gate.PACKAGE.parents[2], capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(benchmark.returncode, 0, benchmark.stderr)

    def test_opt_out_preserves_stdout_and_opt_in_does_not_open_the_file_during_cases(self):
        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            target = Path(directory) / 'stages.jsonl'
            original_run = gate.OfflineKit.run

            def inspect_during_cases(kit, test_id):
                self.assertFalse(target.exists())
                return original_run(kit, test_id)

            with patch.object(gate.OfflineKit, 'run', inspect_during_cases):
                for options, fixture in (([], 'offline-receipts.json'), (['--projections'], 'projections.json')):
                    with self.subTest(fixture=fixture):
                        expected = (0, (gate.PACKAGE / fixture).read_bytes())
                        self.assertEqual(invoke(options), expected)
                        self.assertFalse(target.exists())
                        self.assertEqual(invoke(options, target), expected)
                        self.assertTrue(target.is_file())
                        target.unlink()

    def test_killed_writer_cannot_create_a_partial_export_or_mutate_the_prefix(self):
        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            target = Path(directory) / 'stages.jsonl'
            env = {**os.environ, gate.STAGE_PATH_ENV: str(target)}
            for site in ('gate', 'publish'):
                for existing in (False, True):
                    with self.subTest(site=site, existing=existing):
                        target.unlink(missing_ok=True)
                        prefix = b'{"previous_capture":true}\n'
                        if existing:
                            target.write_bytes(prefix)
                        wait = 'import subprocess, sys; print(subprocess.run(sys.argv[1:]).returncode)'
                        child = subprocess.run(['unshare', '-Urpf', sys.executable, '-B', '-c', wait,
                                                sys.executable, '-B', '-c', CRASH, site],
                                               env=env, capture_output=True, timeout=30, check=True)
                        self.assertEqual(child.stdout, f'{-signal.SIGKILL}\n'.encode(), child.stderr)
                        if existing:
                            self.assertEqual(target.read_bytes(), prefix)
                        else:
                            self.assertFalse(target.exists())

    def test_invalid_stage_rejects_the_whole_batch_before_publication(self):
        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            target = Path(directory) / 'stages.jsonl'
            prefix = b'{"previous_capture":true}\n'
            target.write_bytes(prefix)
            with patch.object(gate, 'OUTER_VERIFY_END', 'outer_verify_end\n', create=True):
                rc, output = invoke([], target)
            self.assertEqual(rc, 1)
            self.assertIn('invalid external stage name', json.loads(output)['error'])
            self.assertEqual(target.read_bytes(), prefix)


if __name__ == '__main__':
    unittest.main()
