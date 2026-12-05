# @module {"id":"wa.perceive.vision_bridge_vserve_tests","layer":2,"owner":"PERCEIVE","deps":["wa.perceive.vision_bridge"],"book":"HB-WA-s1-perceive"}
"""Opt-in bridge parity, failure reporting, and custody controls."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from tests.test_vserve_client_unit import ServerFixture
from wender.perceive import vision_bridge as bridge, vserve_client


RING_STUB = r'''
import json, os, sys

for line in sys.stdin:
    request = json.loads(line)
    op = request['op']
    reply = dict(schema='ve.vserve.reply/v1', request_id=request['request_id'], op=op,
                 ok=True, rc=0, code='OK', detail={})
    if op == 'hello':
        reply['result'] = dict(schema='ve.vserve.hello/v1',
                               capabilities=['describe', 'frame_raw', 'leased_ring'],
                               raw_shm=True, frame_raw=True, ring=True,
                               max_control_line_bytes=65536, max_frame_bytes=33554432,
                               max_sessions=16)
    else:
        assert os.path.isfile(request['ring']['path'])
        with open('mode') as flags:
            mode = flags.read()
        if mode == 'crash':
            os._exit(9)
        rc, code, reason = {
            'schema': (2, 'E_SCHEMA', 'invalid fields'),
            'lease': (2, 'E_SCHEMA', 'lease mismatch'),
            'generation': (4, 'E_STALE', 'generation mismatch'),
            'stale': (4, 'E_STALE', 'slot stale'),
            'peer_unavailable': (5, 'E_UNAVAILABLE', 'server refusal'),
        }[mode]
        reply.update(ok=False, rc=rc, code=code, detail={'reason': reason}, result=None)
    print(json.dumps(reply), flush=True)
'''

C2_STUB = r'''import hashlib, json, pathlib, sys
path = sys.argv[sys.argv.index('--frame') + 1]
assert pathlib.Path(path).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
print(json.dumps(dict(schema='ve.cu_describe/v1', frame_sha256=hashlib.sha256(bytes(range(12))).hexdigest(),
                     width=2, height=2, changed=None, changed_regions=[], crops=[], timing_us=1)))
'''


class BridgeVServeTests(ServerFixture):
    def engine(self, **options):
        engine = bridge.select_vision_engine('persistent', ve_root=self.root, python=sys.executable,
                                             **options)
        self.addCleanup(engine.close)
        return engine

    def test_explicit_backend_raw_and_contract(self):
        self.assertIsInstance(bridge.select_vision_engine(), bridge.FakeVisionEngine)
        engine = self.engine()
        result = engine.describe(self.frame)
        self.assertEqual(result.frame_sha256, hashlib.sha256(self.frame.data).hexdigest())
        self.assertEqual((result.width, result.height), (2, 2))
        self.assertEqual(engine.last_transport, 'vserve')
        self.assertIsNone(engine.last_fallback_reason)
        self.assertIn('frame_raw', self.requests()[-1])
        self.assertFalse(engine.describe(self.frame, self.frame).changed)
        self.assertEqual(engine.screen_identity(self.frame), result.frame_sha256[:16])

    def test_configuration_never_falls_back(self):
        (self.root / 'vadapt/vserve.py').unlink()
        with patch.object(bridge.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                self.engine()
            run.assert_not_called()

    def test_runtime_fallback_reported(self):
        self.mode('badhello')
        engine = self.engine()
        row = dict(schema='ve.cu_describe/v1', frame_sha256=hashlib.sha256(self.frame.data).hexdigest(),
                   width=2, height=2, changed=None, changed_regions=[], crops=[], timing_us=1)
        completed = bridge._subprocess.CompletedProcess([], 0, json.dumps(row).encode(), b'')
        with patch.object(bridge.subprocess, 'run', return_value=completed) as run:
            with self.assertWarnsRegex(RuntimeWarning, 'falling back'):
                engine.describe(self.frame)
        self.assertEqual(engine.last_transport, 'c2')
        self.assertIn('hello', engine.last_fallback_reason)
        self.assertIn('vadapt.cu_describe', run.call_args.args[0])
        self.assertIsNone(engine._client._proc)

    def test_real_c2_stub_fallback(self):
        self.mode('badhello')
        (self.root / 'vadapt/cu_describe.py').write_text(C2_STUB)
        engine = self.engine()
        with self.assertWarnsRegex(RuntimeWarning, 'falling back'):
            result = engine.describe(self.frame)
        self.assertEqual(result.frame_sha256, hashlib.sha256(self.frame.data).hexdigest())
        self.assertEqual(engine.last_transport, 'c2')

    def test_deadline_exhaustion_never_starts_fallback(self):
        self.mode('timeout')
        engine = self.engine()
        engine.timeout = engine._client.timeout = 0.2
        with patch.object(bridge.subprocess, 'run') as run:
            with self.assertWarns(RuntimeWarning):
                with self.assertRaisesRegex(bridge.VisionBridgeError, 'deadline expired'):
                    engine.describe(self.frame)
            run.assert_not_called()
        self.assertIsNone(engine._client._proc)

    def test_parser_caps_score_order_and_custody(self):
        for mode in ('caps', 'badorder', 'baddigest'):
            with self.subTest(mode=mode):
                self.mode(mode)
                with self.assertRaises(bridge.VisionBridgeError):
                    self.engine().describe(self.frame)

    def test_input_validation_before_spawn(self):
        engine = self.engine()
        for kwargs in ({'masks': [(0, 0, 0, 1)]}, {'masks': [(0, 0, 1)]}, {'ocr_marks': True},
                       {'marks_out': str(self.root / 'marks.png')}):
            with self.assertRaises(ValueError):
                engine.describe(self.frame, **kwargs)
        self.assertIsNone(engine._client._proc)

    def test_scope_still_refuses_unrelated_path(self):
        from tests.test_vision_bridge_ocr_unit import OCRTransportTests
        scope = OCRTransportTests()._scope
        paths = ['wender/perceive/vserve_client.py', 'tests/test_vserve_client_unit.py',
                 'tests/test_vision_bridge_vserve_unit.py']
        self.assertTrue(scope(paths, '', [], True))
        self.assertFalse(scope(paths + ['wender/learn/cu_loop.py'], '', [], True))

    def test_fallback_retains_vserve_cause(self):
        """MUT-CAUSE-LOST: C2 failure must leave the original vserve error inspectable."""
        from wender.perceive.vserve_client import VServeError
        for failure in ('oserror', 'timeout', 'exit', 'parse'):
            with self.subTest(failure=failure):
                engine = self.engine()
                original = VServeError('original transport failure', unavailable=True)
                completed = bridge._subprocess.CompletedProcess([], int(failure == 'exit'), b'bad json', b'failed')
                error = {'oserror': OSError('C2 launch'),
                         'timeout': bridge.subprocess.TimeoutExpired('C2', 1)}.get(failure)
                with patch.object(engine._client, 'describe', side_effect=original):
                    with patch.object(bridge.subprocess, 'run', side_effect=error, return_value=completed):
                        with self.assertWarns(RuntimeWarning):
                            with self.assertRaises(bridge.VisionBridgeError):
                                engine.describe(self.frame)
                self.assertIs(engine.last_vserve_error, original)
                self.assertEqual(engine.last_fallback_reason, str(original))

    def test_shm_failure_reaches_fallback(self):
        engine = self.engine()
        row = dict(schema='ve.cu_describe/v1', frame_sha256=hashlib.sha256(self.frame.data).hexdigest(),
                   width=2, height=2, changed=None, changed_regions=[], crops=[], timing_us=1)
        completed = bridge._subprocess.CompletedProcess([], 0, json.dumps(row).encode(), b'')
        with patch('wender.perceive.vserve_client.tempfile.mkstemp', side_effect=OSError('full')):
            with patch.object(bridge.subprocess, 'run', return_value=completed):
                with self.assertWarns(RuntimeWarning):
                    engine.describe(self.frame)
        self.assertEqual(engine.last_transport, 'c2')
        self.assertTrue(engine.last_vserve_error.unavailable)

    def test_custody_mismatch_is_terminal(self):
        self.mode('baddigest')
        engine = self.engine()
        with self.assertRaisesRegex(bridge.VisionBridgeError, 'custody'):
            engine.describe(self.frame)
        self.mode('ok')
        with patch.object(bridge.subprocess, 'run') as run:
            with self.assertRaisesRegex(bridge.VisionBridgeError, 'closed'):
                engine.describe(self.frame)
            run.assert_not_called()
        self.assertTrue(engine._client._closed)

    def test_adapter_advertises_bridge_persistent_mode(self):
        from wender.perceive import vision_adapter
        self.assertEqual(vision_adapter.PERSISTENT_MODE, bridge.PERSISTENT_MODE)
        self.assertEqual(vision_adapter.PERSISTENT_MODE, 'vserve')


class RingFallbackTests(ServerFixture):
    def setUp(self):
        super().setUp()
        (self.root / 'vadapt/vserve.py').write_text(RING_STUB)
        (self.root / 'vadapt/cu_describe.py').write_text(C2_STUB)
        self.mode('crash')
        self.children = []
        self.ring_dirs = []
        self.replies = []
        self.fd_count = len(os.listdir('/proc/self/fd'))
        spawn = subprocess.Popen
        run_c2 = bridge.subprocess.run

        def tracked_spawn(command, **kwargs):
            ring_dir = kwargs['env'].get('VQA_VSERVE_RING_DIR')
            if ring_dir is not None:
                self.ring_dirs.append(Path(ring_dir))
                if self.spawn_error:
                    raise FileNotFoundError('injected vserve spawn failure')
            child = spawn(command, **kwargs)
            self.children.append(child)
            return child

        def tracked_c2(*args, **kwargs):
            reply = run_c2(*args, **kwargs)
            self.replies.append(reply.stdout)
            return reply

        self.spawn_error = False
        self.enterContext(patch.object(vserve_client.subprocess, 'Popen', side_effect=tracked_spawn))
        self.c2 = self.enterContext(patch.object(bridge.subprocess, 'run', side_effect=tracked_c2))

    def ring_engine(self, *, fallback):
        engine = bridge.SubprocessVisionEngine(self.root, python=sys.executable, persistent=True,
                                               raw_ring=True, fallback_to_c2=fallback)
        self.addCleanup(engine.close)
        return engine

    def assert_reaped(self, engine, ring_count):
        self.assertIsNone(engine._client._proc)
        self.assertIsNone(engine._client._ring)
        self.assertEqual(len(self.ring_dirs), ring_count)
        self.assertTrue(all(not path.exists() for path in self.ring_dirs))
        for child in self.children:
            self.assertIsNotNone(child.returncode)
            with self.assertRaises(ChildProcessError):
                os.waitpid(child.pid, os.WNOHANG)
            for stream in (child.stdin, child.stdout, child.stderr):
                self.assertTrue(stream is None or stream.closed)
        self.assertEqual(len(os.listdir('/proc/self/fd')), self.fd_count)

    def test_crash_past_restart_budget_falls_back_once_to_identical_c2(self):
        standalone = bridge.SubprocessVisionEngine(self.root, python=sys.executable)
        expected = standalone.describe(self.frame)
        expected_bytes = self.replies.pop()
        self.c2.reset_mock()
        engine = self.ring_engine(fallback=True)
        with self.assertWarnsRegex(RuntimeWarning, 'falling back to C2'):
            self.assertEqual(engine.describe(self.frame), expected)
        self.c2.assert_called_once()
        self.assertEqual(self.replies, [expected_bytes])
        self.assertEqual(engine._client.restarts, 1)
        self.assertEqual([child.returncode for child in self.children[1:3]], [9, 9])
        self.assertEqual(engine.last_transport, 'c2')
        self.assert_reaped(engine, 2)

    def test_crash_with_fallback_disabled_preserves_ring_refusal(self):
        engine = self.ring_engine(fallback=False)
        with self.assertRaisesRegex(bridge.VisionBridgeError, 'vserve ring call refused: vserve EOF'):
            engine.describe(self.frame)
        self.c2.assert_not_called()
        self.assertEqual(engine._client.restarts, 0)
        self.assertIsNone(engine.last_transport)
        self.assert_reaped(engine, 1)

    def test_spawn_failure_falls_back_after_restart(self):
        self.spawn_error = True
        engine = self.ring_engine(fallback=True)
        with self.assertWarns(RuntimeWarning):
            engine.describe(self.frame)
        self.c2.assert_called_once()
        self.assertEqual(engine._client.restarts, 1)
        self.assert_reaped(engine, 2)

    def test_broken_pipe_falls_back_after_restart(self):
        engine = self.ring_engine(fallback=True)
        with patch.object(vserve_client.os, 'write', side_effect=BrokenPipeError('child stdin closed')):
            with self.assertWarns(RuntimeWarning):
                engine.describe(self.frame)
        self.c2.assert_called_once()
        self.assertEqual(engine._client.restarts, 1)
        self.assert_reaped(engine, 2)

    def test_ring_server_refusals_never_retry_or_fall_back(self):
        for index, mode in enumerate(('schema', 'lease', 'generation', 'stale'), 1):
            with self.subTest(mode=mode):
                self.mode(mode)
                engine = self.ring_engine(fallback=True)
                with self.assertRaisesRegex(bridge.VisionBridgeError, 'vserve ring call refused: vserve E_'):
                    engine.describe(self.frame)
                self.c2.assert_not_called()
                self.assertEqual(engine._client.restarts, 0)
                self.assert_reaped(engine, index)

    def test_peer_unavailable_retries_then_surfaces_refusal_without_c2(self):
        self.mode('peer_unavailable')
        engine = self.ring_engine(fallback=True)
        with self.assertRaisesRegex(bridge.VisionBridgeError,
                                    'vserve ring call refused: vserve E_UNAVAILABLE') as error:
            engine.describe(self.frame)
        cause = error.exception.__cause__
        self.assertEqual(cause.code, 'E_UNAVAILABLE')
        self.assertTrue(cause.unavailable)
        self.assertFalse(cause.transport_unavailable)
        self.assertEqual(engine._client.restarts, 1)
        self.c2.assert_not_called()
        self.assertIsNone(engine.last_fallback_reason)
        self.assertIsNone(engine.last_transport)
        self.assert_reaped(engine, 2)

    def test_local_ring_io_failure_stays_terminal(self):
        engine = self.ring_engine(fallback=True)
        with patch.object(vserve_client._RingPublisher, 'publish', side_effect=OSError('ring write failed')):
            with self.assertRaisesRegex(bridge.VisionBridgeError, 'vserve ring call refused'):
                engine.describe(self.frame)
        self.c2.assert_not_called()
        self.assert_reaped(engine, 2)

    def test_c2_is_skipped_if_png_preparation_consumes_the_deadline(self):
        engine = self.ring_engine(fallback=True)
        write_png = bridge._write_png
        remaining = 0
        monotonic = time.monotonic

        def write_png_then_expire(stream, frame):
            nonlocal remaining
            write_png(stream, frame)
            remaining = engine.timeout

        with patch.object(bridge, '_write_png', side_effect=write_png_then_expire):
            with patch.object(bridge.time, 'monotonic', side_effect=lambda: monotonic() + remaining):
                with self.assertWarns(RuntimeWarning):
                    with self.assertRaisesRegex(bridge.VisionBridgeError, 'deadline expired'):
                        engine.describe(self.frame)
        self.c2.assert_not_called()
        self.assertIsNone(engine.last_transport)
        self.assert_reaped(engine, 2)
