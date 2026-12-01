# SPDX-License-Identifier: AGPL-3.0-only
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch

from factory.re_factory import toro_bridge
from source import queue


SURFACE = Path(__file__).parent
ARMS = ("direct", "bridge")


class FallbackLeaseAccountingTests(unittest.TestCase):
    def setUp(self):
        # Keep each test discoverable when exercising the pre-change baseline.
        from factory.re_factory.toro_bridge import fallback_lease_accounting

        self.accounting = fallback_lease_accounting

    def test_matches_hand_enumerated_history_and_reopens(self):
        oracle = json.loads((SURFACE / "FALLBACK_LEASE_ORACLE.json").read_text(encoding="utf-8"))
        record = self.accounting.replay_fixture_accounting()
        for arm in ARMS:
            self.assertEqual(record[arm], oracle)
        reopened = json.loads((SURFACE / "FALLBACK_LEASE_RECORD.json").read_text(encoding="utf-8"))
        self.accounting.verify_fixture_accounting(reopened)
        self.assertEqual(reopened, record)
        self.assertEqual(record, self.accounting.replay_fixture_accounting())

    def test_opens_matched_ordinary_and_fixture_arms(self):
        with (
            patch.dict(os.environ, {"VIEWPOINT_TORO": "on"}),
            patch.object(queue, "open_frame_source", wraps=queue.open_frame_source) as ordinary,
            patch.object(toro_bridge, "open_frame_source", wraps=toro_bridge.open_frame_source)
            as bridge,
            patch.object(toro_bridge, "open_toro", wraps=toro_bridge.open_toro) as private,
        ):
            self.accounting.replay_fixture_accounting()
        bridge.assert_called_once_with("observe", origin="fixture", latest=True)
        self.assertEqual(
            ordinary.call_args_list,
            [call("observe", latest=True), call("observe", latest=True)],
        )
        private.assert_not_called()

    def test_rejects_missing_release_callback(self):
        record = self.accounting.replay_fixture_accounting()
        for arm in ARMS:
            record[arm]["history"][-1]["release_callbacks"].clear()
        with self.assertRaisesRegex(ValueError, "differs from the lease accounting oracle"):
            self.accounting.verify_fixture_accounting(record)

    def test_rejects_duplicate_release_callback(self):
        record = self.accounting.replay_fixture_accounting()
        for arm in ARMS:
            callbacks = record[arm]["history"][-1]["release_callbacks"]
            callbacks.extend(callbacks[:])
        with self.assertRaisesRegex(ValueError, "differs from the lease accounting oracle"):
            self.accounting.verify_fixture_accounting(record)

    def test_rejects_substituted_equal_pixel_occurrence(self):
        record = self.accounting.replay_fixture_accounting()
        for arm in ARMS:
            first, second = [step for step in record[arm]["history"] if step["action"] == "borrow"]
            self.assertEqual(first["delivered"]["pixel_sha256"], second["delivered"]["pixel_sha256"])
            self.assertNotEqual(first["delivered"]["index"], second["delivered"]["index"])
            second["delivered"] = first["delivered"].copy()
        with self.assertRaisesRegex(ValueError, "differs from the lease accounting oracle"):
            self.accounting.verify_fixture_accounting(record)

    def test_rejects_drain_claim_while_a_borrow_is_active(self):
        record = self.accounting.replay_fixture_accounting()
        for arm in ARMS:
            expiry = next(step for step in record[arm]["history"] if step["action"] == "expire")
            self.assertIsNotNone(expiry["active_borrow"])
            self.assertEqual(expiry["outstanding"], [expiry["active_borrow"]])
            self.assertFalse(expiry["drained"])
            expiry["drained"] = True
        with self.assertRaisesRegex(ValueError, "differs from the lease accounting oracle"):
            self.accounting.verify_fixture_accounting(record)

    def test_rejects_delivered_pixel_quality_loss(self):
        record = self.accounting.replay_fixture_accounting()
        for arm in ARMS:
            borrow = next(step for step in record[arm]["history"] if step["action"] == "borrow")
            borrow["delivered"]["pixel_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "differs from the lease accounting oracle"):
            self.accounting.verify_fixture_accounting(record)

    def test_detects_a_missing_callback_from_the_bridge_queue(self):
        buffer = queue.open_frame_source("observe", latest=True)
        real_offer = buffer.offer

        def offer(epoch, frame, release):
            if frame.index == 12:
                release = Mock()
            return real_offer(epoch, frame, release)

        with (
            patch.object(toro_bridge, "open_frame_source", return_value=buffer),
            patch.object(buffer, "offer", side_effect=offer),
            patch.object(
                self.accounting, "verify_fixture_accounting",
                wraps=self.accounting.verify_fixture_accounting,
            ) as verify,
            self.assertRaisesRegex(ValueError, "bridge differs from the lease accounting oracle"),
        ):
            self.accounting.replay_fixture_accounting()
        observed = verify.call_args.args[0]
        replacement = next(step for step in observed["bridge"]["history"] if step.get("offered") == 13)
        self.assertEqual(replacement["replaced"], [12])
        self.assertEqual(replacement["release_callbacks"], [])
        self.assertIn(12, replacement["outstanding"])

    def test_reports_a_bridge_queue_failure(self):
        buffer = queue.open_frame_source("observe", latest=True)
        error = OSError("fixture offer failed")
        with (
            patch.object(toro_bridge, "open_frame_source", return_value=buffer),
            patch.object(buffer, "offer", side_effect=error),
            self.assertRaises(OSError) as caught,
        ):
            self.accounting.replay_fixture_accounting()
        self.assertIs(caught.exception, error)

    def test_fixture_accounting_preserves_the_open_disposition_and_live_refusals(self):
        record = self.accounting.replay_fixture_accounting()
        disposition = json.loads((SURFACE / "DISPOSITION.json").read_text(encoding="utf-8"))
        self.assertEqual(record["question_id"], disposition["question_id"])
        self.assertEqual(record["origin"], "fixture")
        self.assertEqual(record["status"], "OPEN")
        self.assertIs(record["promotion"], False)
        for gate in ("aa_floor", "physical_readiness", "signed_live_baseline"):
            self.assertEqual(disposition[gate], "AUSENTE — no inventar")
        with self.assertRaises(toro_bridge.BridgeRefused) as disabled:
            toro_bridge.open_toro()
        self.assertIs(disabled.exception.reason, toro_bridge.RefusalReason.DISABLED)
        with self.assertRaises(toro_bridge.BridgeRefused) as parked:
            toro_bridge.open_frame_source("observe", origin="live", latest=True)
        self.assertIs(parked.exception.reason, toro_bridge.RefusalReason.LIVE_EXECUTION_PARKED)
        record["promotion"] = True
        with self.assertRaisesRegex(ValueError, "promotion differs from the lease accounting oracle"):
            self.accounting.verify_fixture_accounting(record)
