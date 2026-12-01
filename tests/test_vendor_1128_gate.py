"""Offline release controls for the Vision Engine and Wender vendor pair."""

import errno
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
VISION = ROOT / 'components/vision-engine'
WENDER = ROOT / 'components/wender-agent'


class VendorReleaseGate(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, 'path', [str(VISION), str(WENDER), *sys.path]))

    def test_lv_tap_release_pins(self):
        entries = json.loads((ROOT / 'deps.lock').read_text(encoding='utf-8'))['components']
        pins = {entry['name']: (entry.get('version'), entry['commit']) for entry in entries}
        approved = {
            'vision-engine': ('v0.2.3-rc8', '4cf8468f3d23f9d803efb953ae812be096ac0c3d'),
            'wender-agent': ('v0.3.6-rc3', '1c04f1d71eae8a8d7e74e50ed71eb1200306ff35'),
        }
        for name, pin in approved.items():
            with self.subTest(component=name):
                self.assertEqual(pins.get(name), pin)

    def test_lv_tap_ring_and_fallback(self):
        from wender.perceive import vision_bridge as bridge
        from wender.perceive.vserve_client import VServeError

        self.assertTrue(Path(bridge.__file__).resolve().is_relative_to(WENDER))
        frame = bridge.Frame(16, 16, bytes(range(256)) * 3)
        engine = bridge.SubprocessVisionEngine(VISION, python=sys.executable, timeout=10,
                                              persistent=True, raw_ring=True, fallback_to_c2=True)
        self.addCleanup(engine.close)
        nominal = engine.describe(frame)
        self.assertEqual(engine.last_transport, 'vserve-ring')
        self.assertEqual(nominal.frame_sha256, hashlib.sha256(frame.data).hexdigest())

        with (patch.object(engine._client, 'describe',
                           side_effect=VServeError('fixture custody refusal', code='E_STALE')),
              patch.object(bridge.subprocess, 'run') as c2):
            with self.assertRaisesRegex(bridge.VisionBridgeError, 'ring call refused'):
                engine.describe(frame)
        c2.assert_not_called()
        self.assertIsNone(engine.last_transport)

        with patch.object(engine._client, 'describe', side_effect=VServeError(
                'fixture pipe unavailable', unavailable=True, transport_unavailable=True)):
            with self.assertWarnsRegex(RuntimeWarning, 'falling back to C2'):
                fallback = engine.describe(frame)
        self.assertEqual(engine.last_transport, 'c2')
        self.assertEqual(engine.last_fallback_reason, 'fixture pipe unavailable')
        self.assertEqual((fallback.frame_sha256, fallback.width, fallback.height),
                         (nominal.frame_sha256, nominal.width, nominal.height))

    def test_lv_tap_ring_is_opt_in_and_fallback_obeys_deadline(self):
        from wender.perceive import vision_bridge as bridge
        from wender.perceive.vserve_client import VServeError

        frame = bridge.Frame(16, 16, bytes(16 * 16 * 3))
        default = bridge.SubprocessVisionEngine(VISION, python=sys.executable)
        self.addCleanup(default.close)
        result = default.describe(frame)
        self.assertEqual(default.last_transport, 'c2')
        self.assertEqual(result.frame_sha256, hashlib.sha256(frame.data).hexdigest())

        for allow_fallback in (False, True):
            with self.subTest(allow_fallback=allow_fallback):
                engine = bridge.SubprocessVisionEngine(
                    VISION, python=sys.executable, timeout=1, persistent=True, raw_ring=True,
                    fallback_to_c2=allow_fallback,
                )
                self.addCleanup(engine.close)
                unavailable = VServeError('fixture pipe unavailable', unavailable=True,
                                          transport_unavailable=True)
                with (patch.object(engine._client, 'describe', side_effect=unavailable),
                      patch.object(bridge.time, 'monotonic', side_effect=[0.0, 2.0]),
                      patch.object(bridge.subprocess, 'run') as c2):
                    if allow_fallback:
                        with self.assertWarnsRegex(RuntimeWarning, 'falling back to C2'):
                            with self.assertRaisesRegex(bridge.VisionBridgeError, 'deadline expired'):
                                engine.describe(frame)
                    else:
                        with self.assertRaisesRegex(bridge.VisionBridgeError, 'ring call refused'):
                            engine.describe(frame)
                c2.assert_not_called()
                self.assertIsNone(engine.last_transport)

    def test_delivery_keeps_vserve_bounded_during_sink_failure(self):
        from vadapt import cu_describe, vserve

        self.assertTrue(Path(vserve.__file__).resolve().is_relative_to(VISION))

        class TrackingBuffer(bytearray):
            peak = 0
            record_size = 0

            def extend(self, record):
                super().extend(record)
                self.peak = max(self.peak, len(self))
                self.record_size = max(self.record_size, len(record))

        with TemporaryDirectory(prefix='vendor-release-', dir='/dev/shm') as scratch:
            frame_path = Path(scratch) / 'frame.rgb'
            frame_path.write_bytes(bytes(16 * 16 * 3))
            sink = Path(scratch) / 'stages.jsonl'
            frame = {'path': str(frame_path), 'width': 16, 'height': 16}
            request = (json.dumps(dict(request_id=1, frame_raw=frame, prev_raw=frame)) + '\n').encode()
            original_open = os.open
            attempts = []
            failing = True
            buffer = TrackingBuffer()

            def open_fixture(path, *args, **kwargs):
                if path == sink.name:
                    attempts.append(path)
                    if failing:
                        raise OSError(errno.ENOSPC, 'fixture sink is full')
                return original_open(path, *args, **kwargs)

            def serve(count):
                output = io.StringIO()
                vserve.serve(vserve.VServeEngine(), io.BytesIO(request * count), output)
                rows = [json.loads(line) for line in output.getvalue().splitlines()]
                self.assertEqual(len(rows), count)
                self.assertEqual({(row['code'], row['result']['changed']) for row in rows},
                                 {('OK', False)})

            with (patch.object(cu_describe, '_DIFF_STAGE_PATH', sink, create=True),
                  patch.object(cu_describe, '_DIFF_STAGE_BUFFER', buffer, create=True),
                  patch.object(cu_describe, '_DIFF_STAGE_RETRY_AT', 0.0, create=True),
                  patch.object(cu_describe, '_DIFF_STAGE_DROPPED', 0, create=True),
                  patch.object(cu_describe.time, 'monotonic', return_value=10.0) as clock,
                  patch.object(os, 'open', side_effect=open_fixture)):
                serve(512)
                self.assertEqual(attempts, [sink.name], 'expected one bounded sink attempt')
                batch_cap = 64 * 1024
                self.assertLessEqual(batch_cap, buffer.peak)
                self.assertLess(buffer.peak, batch_cap + buffer.record_size)
                self.assertFalse(buffer)
                self.assertFalse(sink.exists())

                failing = False
                clock.return_value = 12.0
                try:
                    serve(1)
                finally:
                    cu_describe._close_diff_stages(sink)
                self.assertEqual(attempts, [sink.name, sink.name])
                row, = map(json.loads, sink.read_text(encoding='utf-8').splitlines())
                self.assertEqual(row['stage'], 'diff_result_ready')


if __name__ == '__main__':
    unittest.main()
