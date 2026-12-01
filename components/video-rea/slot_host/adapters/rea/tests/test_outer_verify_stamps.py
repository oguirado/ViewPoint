# SPDX-License-Identifier: AGPL-3.0-only
"""Q1 boundary capture and its opt-out and malformed-stage contrasts."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from slot_host.adapters.rea import adapter_gate


PACKAGE = Path(__file__).resolve().parents[1]
CLI = [sys.executable, '-B', '-m', 'slot_host.adapters.rea.adapter_gate']
ENV = 'REA_Q1_STAGE_PATH'


class OuterVerifyStampTests(unittest.TestCase):
    def test_cli_exports_every_case_only_with_opt_in_and_preserves_pinned_bytes(self):
        pinned_receipt = json.loads((PACKAGE / 'offline-receipts.json').read_bytes())
        expected_joins = {(case, polarity) for case, pair in pinned_receipt['cases'].items()
                          for polarity in pair}
        boot_id = Path('/proc/sys/kernel/random/boot_id').read_text(encoding='ascii').strip()
        namespace_id = os.readlink('/proc/self/ns/time')
        off_env = os.environ.copy()
        off_env.pop(ENV, None)

        with TemporaryDirectory(dir=PACKAGE) as directory:
            stage_path = Path(directory) / 'q1-stages.jsonl'
            prefix = b''
            all_joins = set()
            for options, fixture in ((['--projections'], 'projections.json'), ([], 'offline-receipts.json')):
                with self.subTest(fixture=fixture):
                    off = subprocess.run(CLI + options, env=off_env, capture_output=True, timeout=30, check=True)
                    self.assertEqual(off.stdout, (PACKAGE / fixture).read_bytes())
                    self.assertEqual(off.stderr, b'')
                    if prefix:
                        self.assertEqual(stage_path.read_bytes(), prefix)
                    else:
                        self.assertFalse(stage_path.exists())

                    t0 = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
                    on = subprocess.run(CLI + options, env={**off_env, ENV: str(stage_path)}, capture_output=True,
                                        timeout=30, check=True)
                    t1 = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
                    self.assertEqual((on.stdout, on.stderr), (off.stdout, off.stderr))
                    self.assertTrue(stage_path.is_file(), 'opt-in did not create the stage export')
                    export = stage_path.read_bytes()
                    self.assertTrue(export.startswith(prefix))
                    self.assertTrue(export.endswith(b'\n'))
                    self.assertLessEqual(len(export), 64 * 1024)
                    rows = [row for row in map(json.loads, export[len(prefix):].splitlines())
                            if row['stage'] in ('outer_verify_begin', 'outer_verify_end')]
                    prefix = export
                    self.assertEqual(len(rows), 2 * len(expected_joins))

                    observed = set()
                    for begin, end in zip(rows[::2], rows[1::2], strict=True):
                        self.assertEqual((begin['stage'], end['stage']), ('outer_verify_begin', 'outer_verify_end'))
                        for row in (begin, end):
                            self.assertRegex(row['stage'], r'\A[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z')
                            self.assertEqual(row['schema'], 'toro.external.stage/v1')
                            self.assertEqual(row['role'], 'rea.adapter_gate')
                            self.assertEqual(row['clock_domain'], 'CLOCK_MONOTONIC')
                            self.assertEqual(row['boot_id'], boot_id)
                            self.assertEqual(row['time_namespace_id'], namespace_id)
                            self.assertEqual(row['status'], 'ok')
                            for field in ('pid', 'tid'):
                                self.assertIs(type(row[field]), int)
                                self.assertGreater(row[field], 0)
                            for field in ('start_ns', 'end_ns'):
                                self.assertIs(type(row[field]), int)
                            self.assertEqual(row['start_ns'], row['end_ns'])
                        for field in ('pid', 'tid', 'join_id'):
                            self.assertEqual(begin[field], end[field])
                        self.assertLessEqual(t0, begin['start_ns'])
                        self.assertLess(begin['start_ns'], end['end_ns'])
                        self.assertLessEqual(end['end_ns'], t1)
                        join_id = begin['join_id']
                        run_id, case, polarity = join_id.split(':')
                        self.assertTrue(run_id)
                        self.assertNotIn(join_id, all_joins)
                        self.assertNotIn((case, polarity), observed)
                        all_joins.add(join_id)
                        observed.add((case, polarity))
                    self.assertEqual(observed, expected_joins)

    def test_malformed_external_stage_names_are_refused(self):
        stamps = adapter_gate.OuterVerifyStamps(PACKAGE / 'unused.jsonl')
        for stage in ('', '-leading', 'outer verify', 'outer/verify', 'outer_verify_end\n', 'vérify', 'A' * 129):
            with self.subTest(stage=stage):
                with self.assertRaisesRegex(ValueError, 'invalid external stage name'):
                    stamps._point(stage, 'test-join', 10, 'ok', 1)
        name = 'a' + '._-' * 42 + '9'
        self.assertEqual(stamps._point(name, 'test-join', 10, 'ok', 1)['stage'], name)

    def test_failed_case_is_stamped_at_the_actual_verification_boundary(self):
        with TemporaryDirectory(dir=PACKAGE) as directory:
            path = Path(directory) / 'stages.jsonl'
            stamps = adapter_gate.OuterVerifyStamps(path)
            kit = adapter_gate.OfflineKit(stamps=stamps)
            case = 'admit-and-project'
            case_id, _ = adapter_gate.oracle.CASE_IDS[case]

            def refuse(_fixture, _kit):
                clock.assert_called_once_with(time.CLOCK_MONOTONIC)
                raise ValueError('planted oracle failure')

            with patch.object(time, 'clock_gettime_ns', side_effect=(10, 20)) as clock:
                with patch.dict(adapter_gate.oracle.CASE_IDS, {case: (case_id, refuse)}):
                    with self.assertRaisesRegex(ValueError, 'planted oracle failure'):
                        kit.run(case)
            self.assertEqual(clock.call_count, 2)
            self.assertFalse(path.exists())
            stamps.flush()
            published = path.read_bytes()
            stamps.flush()
            self.assertEqual(path.read_bytes(), published)
        begin, end = map(json.loads, published.splitlines())
        self.assertEqual((begin['start_ns'], end['end_ns']), (10, 20))
        self.assertEqual((begin['status'], end['status']), ('ok', 'error'))


if __name__ == '__main__':
    unittest.main()
