# SPDX-License-Identifier: AGPL-3.0-only
"""Verify Q1 projection timing at the offline transport call boundaries."""

from collections import defaultdict
from contextlib import ExitStack
from itertools import count
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from slot_host.adapters.rea import adapter_gate as gate
from slot_host.adapters.rea.tests.test_outer_verify_stamps import CLI


FACES = ('router', 'mcp', 'cli', 'json')
PROJECTED_CASES = {
    ('admit-and-project', 'nominal'),
    ('transport-parity-and-retry', 'nominal'),
    ('transport-parity-and-retry', 'negative'),
}


def read_joins(path):
    joins = defaultdict(list)
    for line in path.read_bytes().splitlines():
        row = json.loads(line)
        joins[row['join_id']].append(row)
    return joins


class ProjectionFaceStampTests(unittest.TestCase):
    def test_cli_captures_only_exercised_faces_and_preserves_pinned_output(self):
        receipt = json.loads((gate.PACKAGE / 'offline-receipts.json').read_bytes())
        expected_cases = {(case, polarity) for case, pair in receipt['cases'].items() for polarity in pair}
        env = os.environ.copy()
        env.pop(gate.STAGE_PATH_ENV, None)
        for flags, fixture in (([], 'offline-receipts.json'), (['--projections'], 'projections.json')):
            with self.subTest(fixture=fixture):
                with TemporaryDirectory(dir=gate.PACKAGE) as directory:
                    path = Path(directory) / 'stages.jsonl'
                    off = subprocess.run(CLI + flags, env=env, capture_output=True, timeout=30, check=True)
                    self.assertEqual((off.stdout, off.stderr), ((gate.PACKAGE / fixture).read_bytes(), b''))
                    self.assertEqual(list(path.parent.iterdir()), [])
                    before = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
                    on = subprocess.run(CLI + flags, env={**env, gate.STAGE_PATH_ENV: str(path)},
                                        capture_output=True, timeout=30, check=True)
                    after = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
                    self.assertEqual((on.stdout, on.stderr), (off.stdout, off.stderr))
                    joins = read_joins(path)
                    seen = set()
                    for join_id, rows in joins.items():
                        _, case, polarity = join_id.split(':')
                        key = case, polarity
                        self.assertNotIn(key, seen)
                        seen.add(key)
                        stages = ['outer_verify_begin']
                        if key in PROJECTED_CASES:
                            for face in FACES:
                                stages.extend((f'projection_{face}_begin', f'projection_{face}_end'))
                        stages.append('outer_verify_end')
                        self.assertEqual([row['stage'] for row in rows], stages, key)
                        previous = before
                        for row in rows:
                            self.assertRegex(row['stage'], r'\A[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z')
                            self.assertEqual(row['clock_domain'], 'CLOCK_MONOTONIC')
                            self.assertEqual(row['status'], 'ok')
                            for field in ('schema', 'role', 'boot_id', 'time_namespace_id', 'pid', 'tid'):
                                self.assertEqual(row[field], rows[0][field])
                            self.assertIs(type(row['start_ns']), int)
                            self.assertEqual(row['start_ns'], row['end_ns'])
                            self.assertLess(previous, row['end_ns'])
                            previous = row['end_ns']
                        self.assertLess(previous, after)
                    self.assertEqual(seen, expected_cases)

    def test_timing_brackets_first_transport_call_even_when_the_case_repeats_it(self):
        ticks = count(100)
        calls = defaultdict(list)

        def clock(domain):
            self.assertEqual(domain, time.CLOCK_MONOTONIC)
            return next(ticks)

        def spy(face, invoke):
            def call(*args, **kwargs):
                calls[face].append(next(ticks))
                return invoke(*args, **kwargs)
            return call

        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            path = Path(directory) / 'stages.jsonl'
            stamps = gate.OuterVerifyStamps(path)
            kit = gate.OfflineKit(stamps=stamps)
            with ExitStack() as stack:
                stack.enter_context(patch.object(time, 'clock_gettime_ns', side_effect=clock))
                for face in FACES:
                    name = f'{face}_invoke'
                    stack.enter_context(patch.object(gate.oracle.observers, name,
                                                    spy(face, getattr(gate.oracle.observers, name))))
                result = kit.run('transport-parity-and-retry')
            self.assertTrue(all(row['passed'] for row in result.values()))
            self.assertFalse(path.exists())
            stamps.flush()
            nominal = read_joins(path)[f'{stamps.run_id}:transport-parity-and-retry:nominal']
        points = {row['stage']: row['end_ns'] for row in nominal}
        for face in FACES:
            first = calls[face][0]
            self.assertGreater(len([tick for tick in calls[face] if tick < points['outer_verify_end']]), 1)
            self.assertEqual(points[f'projection_{face}_begin'], first - 1)
            self.assertEqual(points[f'projection_{face}_end'], first + 1)

    def test_unknown_face_is_refused_before_it_can_run(self):
        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            path = Path(directory) / 'stages.jsonl'
            stamps = gate.OuterVerifyStamps(path)
            kit = gate.OfflineKit(stamps=stamps)
            invoke = Mock()
            case = 'admit-and-project'
            case_id, _ = gate.oracle.CASE_IDS[case]

            def observe(_fixture, host):
                return host.projection_invoke('grpc', invoke)

            with patch.dict(gate.oracle.CASE_IDS, {case: (case_id, observe)}):
                with self.assertRaisesRegex(ValueError, 'unknown projection face'):
                    kit.run(case)
            invoke.assert_not_called()
            stamps.flush()
            rows, = read_joins(path).values()
            self.assertEqual([(row['stage'], row['status']) for row in rows],
                             [('outer_verify_begin', 'ok'), ('outer_verify_end', 'error')])

    def test_outside_face_pair_is_rejected_before_publication(self):
        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            path = Path(directory) / 'stages.jsonl'
            prefix = b'{"previous_capture":true}\n'
            path.write_bytes(prefix)
            for begin, end in ((9, 18), (12, 21)):
                with self.subTest(begin=begin, end=end):
                    stamps = gate.OuterVerifyStamps(path)
                    with self.assertRaisesRegex(ValueError, 'projection face pair outside outer verify pair'):
                        stamps.record_pair('admit-and-project', 'nominal', 10, 20, 'ok',
                                           faces={'cli': (begin, end, 'ok')})
                    stamps.flush()
                    self.assertEqual(path.read_bytes(), prefix)

    def test_transport_exception_closes_face_and_outer_pair(self):
        with TemporaryDirectory(dir=gate.PACKAGE) as directory:
            path = Path(directory) / 'stages.jsonl'
            stamps = gate.OuterVerifyStamps(path)
            kit = gate.OfflineKit(stamps=stamps)
            with patch.object(gate.oracle.observers, 'router_invoke', side_effect=ValueError('planted failure')):
                with self.assertRaisesRegex(ValueError, 'planted failure'):
                    kit.run('admit-and-project')
            stamps.flush()
            rows, = read_joins(path).values()
        self.assertEqual([(row['stage'], row['status']) for row in rows],
                         [('outer_verify_begin', 'ok'), ('projection_router_begin', 'ok'),
                          ('projection_router_end', 'error'), ('outer_verify_end', 'error')])
