# SPDX-License-Identifier: AGPL-3.0-only
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from factory.re_factory import toro_bridge
from source import queue


FIXTURE_RGB = bytes.fromhex("0055ff102030")
SURFACE = Path(__file__).parent


def frame(buffer, pixels=FIXTURE_RGB):
    return queue.FrameBlock(
        pixels, index=3, pts=120, width=2, height=1, epoch=buffer.epoch, end=True
    )


def drain_fixture(buffer):
    released = Mock()
    block = frame(buffer)
    buffer.offer(buffer.epoch, block, released)
    with buffer.borrow(buffer.epoch) as read:
        actual = read()
        released.assert_not_called()
    released.assert_called_once_with()
    buffer.expire()
    return actual


class ToroBridgeTests(unittest.TestCase):
    def test_stub_refuses_every_role_without_consuming_arguments(self):
        unused = Mock(side_effect=AssertionError("private callback ran"))
        with patch("builtins.__import__", side_effect=AssertionError("stub imported a backend")):
            for role in ("telemetry", "ingress", "copy", object()):
                with self.subTest(role=role):
                    with self.assertRaises(toro_bridge.BridgeRefused) as caught:
                        toro_bridge.open_toro(role, unused, clearance=unused, decision="INTEGRATE")
                    self.assertIs(caught.exception.reason, toro_bridge.RefusalReason.DISABLED)
                    self.assertEqual(str(caught.exception), "DISABLED")
        unused.assert_not_called()

    def test_explicit_private_route_refuses_before_opening_fallback(self):
        with patch.object(queue, "open_frame_source") as ordinary:
            with patch.dict(os.environ, {"VIEWPOINT_TORO": "on"}):
                with self.assertRaises(toro_bridge.BridgeRefused) as caught:
                    toro_bridge.open_frame_source(origin="fixture")
                self.assertIs(caught.exception.reason, toro_bridge.RefusalReason.DISABLED)
            with patch.dict(os.environ, {"VIEWPOINT_TORO": "off"}):
                with self.assertRaises(toro_bridge.BridgeRefused) as caught:
                    toro_bridge.open_frame_source("on")
                self.assertIs(caught.exception.reason, toro_bridge.RefusalReason.DISABLED)
        ordinary.assert_not_called()

    def test_off_reopens_exact_ordinary_output_without_processes_or_sockets(self):
        expected = drain_fixture(queue.open_frame_source("off"))
        with patch.dict(os.environ, {"VIEWPOINT_TORO": "off"}):
            with (
                patch.object(queue, "open_frame_source", wraps=queue.open_frame_source) as ordinary,
                patch("subprocess.Popen", side_effect=AssertionError("process started")) as spawn,
                patch("socket.socket", side_effect=AssertionError("socket opened")) as socket,
                patch("socket.create_connection", side_effect=AssertionError("connection opened"))
                as connect,
            ):
                buffer = toro_bridge.open_frame_source(origin="fixture")
                self.assertIs(type(buffer), queue.FrameQueue)
                actual = drain_fixture(buffer)
        ordinary.assert_called_once_with("off", latest=False)
        for operation in (spawn, socket, connect):
            operation.assert_not_called()
        self.assertEqual(sha256(actual.pixels).digest(), sha256(expected.pixels).digest())
        self.assertEqual(replace(actual, epoch=expected.epoch), expected)
        self.assertIsNone(buffer.fallback_reason)

    def test_observe_preserves_latest_buffer_and_copy_ownership(self):
        with patch.dict(os.environ, {"VIEWPOINT_TORO": "observe"}):
            buffer = toro_bridge.open_frame_source(origin="fixture", latest=True)
        self.assertEqual(buffer.mode, "observe")
        old, new = Mock(), Mock()
        buffer.offer(buffer.epoch, frame(buffer, bytes(6)), old)
        buffer.offer(buffer.epoch, frame(buffer), new)
        old.assert_called_once_with()
        with buffer.borrow(buffer.epoch) as read:
            new.assert_not_called()
            self.assertEqual(read().pixels, FIXTURE_RGB)
            self.assertIs(type(read().pixels), bytes)
        new.assert_called_once_with()

    def test_live_and_unverified_origins_are_parked(self):
        with patch.object(queue, "open_frame_source") as ordinary:
            for origin in (None, "live", "native", "offline_fixture", object()):
                with self.subTest(origin=origin):
                    with self.assertRaises(toro_bridge.BridgeRefused) as caught:
                        toro_bridge.open_frame_source("off", origin=origin)
                    self.assertIs(caught.exception.reason, toro_bridge.RefusalReason.LIVE_EXECUTION_PARKED)
        ordinary.assert_not_called()

    def test_invalid_mode_and_provider_injection_never_open_a_queue(self):
        provider = Mock()
        with patch.object(queue, "open_frame_source") as ordinary:
            with self.assertRaisesRegex(ValueError, "invalid Toro mode"):
                toro_bridge.open_frame_source("unknown", origin="fixture")
            with self.assertRaises(TypeError):
                toro_bridge.open_frame_source("off", origin="fixture", toro_open=provider)
        ordinary.assert_not_called()
        provider.assert_not_called()

    def test_ordinary_open_failure_is_reported_unchanged(self):
        error = OSError("ordinary fixture open failed")
        with patch.object(queue, "open_frame_source", side_effect=error) as ordinary:
            with self.assertRaises(OSError) as caught:
                toro_bridge.open_frame_source("off", origin="fixture")
        self.assertIs(caught.exception, error)
        ordinary.assert_called_once_with("off", latest=False)

    def test_bad_quality_payload_is_refused_and_released(self):
        buffer = toro_bridge.open_frame_source("off", origin="fixture")
        released = Mock()
        with self.assertRaisesRegex(ValueError, "RGB block extent"):
            buffer.offer(buffer.epoch, frame(buffer, FIXTURE_RGB[:-1]), released)
        released.assert_called_once_with()
        with self.assertRaisesRegex(BufferError, "frame unavailable"):
            with buffer.borrow(buffer.epoch):
                self.fail("truncated fixture became visible")

    def test_expiry_fences_an_active_borrow_until_its_release(self):
        buffer = toro_bridge.open_frame_source("off", origin="fixture")
        active, waiting = Mock(), Mock()
        buffer.offer(buffer.epoch, frame(buffer), active)
        with buffer.borrow(buffer.epoch) as read:
            buffer.offer(buffer.epoch, frame(buffer), waiting)
            buffer.expire()
            waiting.assert_called_once_with()
            active.assert_not_called()
            with self.assertRaisesRegex(ValueError, "expired or foreign frame epoch"):
                read()
        active.assert_called_once_with()
        waiting.assert_called_once_with()

    def test_stage_disposition_reopens_without_a_floor_or_live_admission(self):
        disposition = json.loads((SURFACE / "DISPOSITION.json").read_text(encoding="utf-8"))
        sealed = json.loads(
            (SURFACE.parent / "measure_pilot2" / "sealed" / "receipt.json").read_text(encoding="utf-8")
        )
        cell = sealed["cells"]["Q-TORO-3"]
        self.assertEqual(disposition["stage_id"], "toro_bridge")
        self.assertEqual(disposition["question_id"], cell["question_ids"][0])
        self.assertEqual(disposition["reason"], cell["reason"])
        self.assertEqual(disposition["origin"], cell["origin"])
        self.assertIs(disposition["promotion"], False)
        self.assertEqual(disposition["status"], "OPEN")
        self.assertNotIn("value_id", disposition)
        self.assertEqual(cell["run_status"], "queued")
        self.assertIsNone(cell["aa_floor"]["strata"]["offline-standby"]["interval"])
        self.assertIs(cell["stop_policy"]["physical_connection_permitted"], False)
        for gate in ("aa_floor", "physical_readiness", "signed_live_baseline"):
            self.assertEqual(disposition[gate], "AUSENTE — no inventar")
        with self.assertRaises(toro_bridge.BridgeRefused):
            toro_bridge.open_frame_source("off", origin="live")


if __name__ == "__main__":
    unittest.main()
