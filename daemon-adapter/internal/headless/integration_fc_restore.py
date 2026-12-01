"""Offline acceptance against the pinned T-RESTORE checkout and its custody fixture."""

import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from jsonschema import ValidationError

from fc_boot import Contract, decode, digest, hash_bytes, selected, verify_signature, write_record
from fc_boot_owner import OutcomeUnknown, record_once
from fc_restore_owner import BINDING, CHANNEL, FENCE, ManagedRestore, RestoreRefused, RestoreSocket, mark_checkpoint

from tests.test_vp_fcbootl import MAIN_SIGNER, private_test_parent
from tests.test_vp_restore import LocalFixture
from tools import vp_fc_wire as wire


TOOLS_PIN = "19603ce2980ae37efb1e8a052f7219b8208ceb96"
POINT = "checkpoint"
RESTORE = {"restore_id": "a" * 32}
DISK = b"synthetic immutable checkpoint\n"


class ManagedRestoreIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools import vp_fc_transport

        cls.tools = Path(vp_fc_transport.__file__).resolve().parents[1]
        revision = subprocess.check_output(["git", "-C", cls.tools, "rev-parse", "HEAD"], text=True).strip()
        if revision != TOOLS_PIN:
            raise RuntimeError("integration requires the delivered T-RESTORE pin")
        cls.contract = Contract(os.environ["FC_BOOT_CONTRACT_ROOT"])

    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="c7-", dir=private_test_parent())
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        env = patch.dict(os.environ, {"VP_ADMISSION_EVENT_FIXTURE_STATE": work.name})
        env.start()
        self.addCleanup(env.stop)
        self.fixture = LocalFixture(self.root)
        self.journal = self.root / "owner"
        self.journal.mkdir(mode=0o700)
        self.effect = self.root / "effects.json"
        self.client = self.new_client()
        self.calls = 0
        self.witnesses = {}
        with self.fixture.server():
            self.parent, _ = self.attempt("parent")
            self.old, self.old_claim = self.attempt("old")
        self.parent_runtime = self.fixture.runtime / self.parent["attempt_id"]
        self.parent_runtime.mkdir()
        self.parent_marker = self.parent_runtime / "running"
        self.parent_marker.write_bytes(b"parent live")
        self.disk = self.fixture.evidence / (POINT + ".disk")
        self.disk.write_bytes(DISK)
        self.disk.chmod(0o444)
        self.checkpoint = mark_checkpoint(self.client, self.fixture.evidence, POINT, self.parent)
        self.fence = {**RESTORE, "parent": selected(self.parent, BINDING), "old_child": selected(self.old, BINDING),
                      "checkpoint": self.checkpoint, "old_claim_sha256": digest(self.old_claim)}
        self.replacement = self.fixture.request("replacement")
        self.baseline = self.charges()
        self.old_attempt = self.journal / self.old["attempt_id"]
        self.old_attempt.mkdir(mode=0o700)

    def new_client(self):
        key = (*self.fixture.service.signer[1], self.fixture.keys["tools"].public_key())
        return RestoreSocket(self.journal, self.contract, self.fixture.endpoint,
                             self.tools / "tools/vp_tools_schemas/restore.schema.json", key)

    def attempt(self, name):
        grant = self.call("grant", self.fixture.request(name))
        claim = self.fixture.claim(grant)
        result = self.call("claim", claim)
        self.assertEqual(result, {"outcome": "claimed", **claim, "expires_mono_ns": grant["expires_mono_ns"]})
        return grant, claim

    def call(self, op, body, tx=None):
        self.calls += 1
        return self.client.call(op, body, transaction_id=tx or f"{self.calls:032x}")

    def refuse(self, code, op, body, tx=None, next_command="diagnose_readonly"):
        with self.assertRaises(RestoreRefused) as context:
            self.call(op, body, tx)
        reply = context.exception.reply
        self.assertEqual((reply["code"], reply["reason"], reply["retry_after"], reply["next_command"]),
                         (code, code, None, next_command))
        return reply

    def charges(self):
        with sqlite3.connect(f"file:{self.fixture.service.store.path}?mode=ro", uri=True) as db:
            return db.execute("SELECT SUM(charge) FROM attempts WHERE state!='released'").fetchone()[0]

    def witness(self, grant, channel=None):
        binding = (grant["attempt_id"], channel)
        if binding not in self.witnesses:
            witness = self.fixture.witness(grant, kind="reaped")
            if channel is not None:
                custody = self.fixture.service.custody._artifact(witness["evidence_ref"])
                custody["claim"]["create_request_sha256"] = channel
                ref = self.artifact("replacement-reap", custody)
                witness = wire.sign({**witness, "evidence_ref": ref}, self.fixture.keys["main"], MAIN_SIGNER)
            self.witnesses[binding] = witness
        return self.witnesses[binding]

    def artifact(self, name, record):
        path = self.fixture.evidence / (name + ".json")
        write_record(path, record, mode=0o400)
        return {"id": name, "sha256": digest(record)}

    def dispatch(self, permit):
        self.assertEqual(permit["outcome"], "dispatch_authorized")
        self.assertTrue(self.parent_marker.is_file())
        self.assertEqual(self.disk.read_bytes(), DISK)
        write_record(self.effect, selected(permit, (*CHANNEL, "dispatch_transaction_id")))

    def readback(self, permit):
        if not self.effect.is_file():
            return None
        raw = self.effect.read_bytes()
        effect = decode(raw)
        self.assertEqual(effect, selected(permit, (*CHANNEL, "dispatch_transaction_id")))
        record = {"schema": "vp.restore_effect/v1", **selected(permit, FENCE), **effect,
                  "effect_count": 1, "effect_sha256": hash_bytes(raw)}
        path = self.fixture.evidence / "readback.json"
        if path.exists():
            self.assertEqual(decode(path.read_bytes()), record)
            return {"id": "readback", "sha256": digest(record)}
        return self.artifact("readback", record)

    def reap_old(self):
        witness = self.witness(self.old)
        write_record(self.old_attempt / "witness.json", witness)
        return witness

    def back(self, dispatch, **overrides):
        args = {**RESTORE, "checkpoint": self.checkpoint, "parent": self.parent, "old_child": self.old,
                "old_claim": self.old_claim, "replacement": self.replacement, "reap_old": self.reap_old,
                "dispatch": dispatch, "readback": self.readback}
        return self.owner().back(**(args | overrides))

    def owner(self):
        return ManagedRestore(self.client, (*MAIN_SIGNER, self.fixture.keys["main"].public_key()),
                              clock=lambda: self.fixture.now)

    def assert_local_refusal(self, code, **overrides):
        reap, dispatch, readback = Mock(), Mock(), Mock()
        with patch.object(self.client, "call", wraps=self.client.call) as call:
            with self.assertRaises(RestoreRefused) as refusal:
                self.back(dispatch, reap_old=reap, readback=readback, **overrides)
        self.assertEqual(refusal.exception.reply, {"outcome": "refused", "code": code, "reason": code,
                                                   "retry_after": None, "next_command": "diagnose_readonly"})
        for callback in (call, reap, dispatch, readback):
            callback.assert_not_called()
        self.assertFalse(any(self.journal.glob(RESTORE["restore_id"] + "-*.json")))
        self.assertEqual(self.charges(), self.baseline)

    def test_back_refuses_untrusted_parent_grant_before_custody_changes(self):
        forged = wire.sign(self.parent, self.fixture.keys["main"], self.fixture.service.signer[1])
        self.assert_local_refusal("GRANT_INVALID", parent=forged)

    def test_back_refuses_malformed_fence_before_custody_changes(self):
        self.assert_local_refusal("INVALID_REQUEST", checkpoint={**self.checkpoint, "sha256": "invalid"})

    def test_back_recovers_original_witness_after_reap_interruption(self):
        old_runtime = self.fixture.runtime / self.old["attempt_id"]
        old_runtime.mkdir()
        marker = old_runtime / "running"
        marker.write_bytes(b"old child live")

        def reap():
            marker.unlink()
            old_runtime.rmdir()
            return self.reap_old()

        def interrupt_record(path, record):
            if path.name == RESTORE["restore_id"] + "-reap.json":
                raise SystemExit("owner interrupted before recording the restore witness")
            record_once(path, record)

        reap_old = Mock(side_effect=reap)
        dispatch = Mock(wraps=self.dispatch)
        with self.fixture.server():
            with patch("fc_restore_owner.record_once", side_effect=interrupt_record):
                with self.assertRaisesRegex(SystemExit, "owner interrupted"):
                    self.back(dispatch, reap_old=reap_old)
            self.assertEqual(self.call("restore-status", RESTORE)["outcome"], "fenced")
            self.assertFalse((self.journal / (RESTORE["restore_id"] + "-reap.json")).exists())
            self.refuse("LEASE_CONFLICT", "release", self.witness(self.parent))
            self.assertEqual(self.charges(), self.baseline)
            dispatch.assert_not_called()

        original = decode((self.old_attempt / "witness.json").read_bytes())
        self.witnesses.clear()
        self.fixture.service = self.fixture.make_service()
        self.client = self.new_client()
        reap_again = Mock(side_effect=AssertionError("restarted owner attempted a second reap"))
        with self.fixture.server():
            done = self.back(dispatch, reap_old=reap_again)
            self.assertEqual(done["outcome"], "completed")
            self.assertEqual(self.back(dispatch, reap_old=reap_again), done)
            old_receipt = done["release_receipt"]
            verify_signature(old_receipt, *self.client.tools_key)
            self.assertEqual(old_receipt["proof_ref"], {"id": original["witness_id"], "sha256": digest(original)})
        reap_old.assert_called_once_with()
        reap_again.assert_not_called()
        dispatch.assert_called_once()
        self.assertTrue(self.parent_marker.is_file())
        self.assertFalse(old_runtime.exists())
        self.assertEqual(self.charges(), self.baseline)

    def test_back_holds_without_witness_after_reap_interruption(self):
        reap = Mock(side_effect=SystemExit("owner interrupted before publishing custody evidence"))
        dispatch = Mock(wraps=self.dispatch)
        with self.fixture.server():
            with self.assertRaisesRegex(SystemExit, "owner interrupted"):
                self.back(dispatch, reap_old=reap)
            self.client = self.new_client()
            with self.assertRaisesRegex(RestoreRefused, "^CUSTODY_UNPROVED$") as refusal:
                self.back(dispatch, reap_old=reap)
            self.assertEqual(refusal.exception.reply,
                             {"outcome": "held", "code": "CUSTODY_UNPROVED", "reason": "CUSTODY_UNPROVED",
                              "retry_after": None, "next_command": "reconcile_readonly"})
            self.assertEqual(self.call("restore-status", RESTORE)["outcome"], "fenced")
            self.refuse("LEASE_CONFLICT", "release", self.witness(self.parent))
        reap.assert_called_once_with()
        dispatch.assert_not_called()
        self.assertTrue(self.parent_marker.is_file())
        self.assertEqual(self.charges(), self.baseline)

    def test_mark_back_preserves_parent_and_reconciles_an_interrupted_effect(self):
        def interrupted(permit):
            self.dispatch(permit)
            raise InterruptedError("owner interruption after one durable effect")

        with self.fixture.server():
            with self.assertRaisesRegex(RestoreRefused, "^OUTCOME_UNKNOWN$") as interrupted_reply:
                self.back(interrupted)
            self.assertIsInstance(interrupted_reply.exception.__cause__, InterruptedError)
            pending = self.call("restore-status", RESTORE)
            self.assertEqual(pending["outcome"], "dispatch_pending")
            self.assertEqual(self.charges(), self.baseline)
            self.refuse("LEASE_CONFLICT", "release", self.witness(self.parent))
        original = self.effect.read_bytes()
        self.fixture.service = self.fixture.make_service()
        self.client = self.new_client()
        with self.fixture.server():
            done = self.back(self.dispatch)
            self.assertEqual(self.back(self.dispatch), done)
            self.assertEqual(done["outcome"], "completed")
            self.assertEqual(done["dispatch_transaction_id"], pending["dispatch_transaction_id"])
            self.assertEqual(self.effect.read_bytes(), original)
            self.assertTrue(self.parent_marker.is_file())
            self.assertEqual(self.charges(), self.baseline)
            old_receipt = done["release_receipt"]
            verify_signature(old_receipt, *self.client.tools_key)
            self.assertEqual(old_receipt["attempt_id"], self.old["attempt_id"])
            receipt = self.owner().retire(done["grant"], self.witness(done["grant"], done["channel_sha256"]))
            self.assertEqual(receipt["release_basis"], "reaped")
            self.assertEqual(receipt["attempt_id"], done["child"]["attempt_id"])
            self.assertEqual(self.charges(), self.parent["ram_reservation_bytes"])
            self.parent_marker.unlink()
            self.parent_runtime.rmdir()
            self.owner().retire(self.parent, self.witness(self.parent))
            self.assertIsNone(self.charges())

    def test_lost_one_time_permit_reconciles_without_dispatching(self):
        original = self.client._exchange

        def drop_permit(frame, request):
            response = original(frame, request)
            if response.get("outcome") == "dispatch_authorized":
                raise OutcomeUnknown(request["transaction_id"])
            return response

        with self.fixture.server():
            with patch.object(self.client, "_exchange", side_effect=drop_permit):
                with self.assertRaisesRegex(RestoreRefused, "^OUTCOME_UNKNOWN$") as dropped:
                    self.back(self.dispatch)
            with self.assertRaisesRegex(RestoreRefused, "^DISPATCH_PENDING$") as pending:
                self.back(self.dispatch)
            self.assertEqual(dropped.exception.reply["transaction_id"], pending.exception.reply["transaction_id"])
            self.assertEqual(pending.exception.reply["next_command"], "reconcile_readonly")
            self.assertFalse(self.effect.exists())
            self.assertEqual(self.charges(), self.baseline)

    def test_readback_failure_holds_custody_and_restart_reconciles_one_dispatch(self):
        dispatch = Mock(wraps=self.dispatch)
        unavailable = OSError("independent reader unavailable")
        readback = Mock(side_effect=[unavailable, {"id": "readback", "sha256": "invalid"}])
        with self.fixture.server():
            for cause in (OSError, ValidationError):
                self.client = self.new_client()
                with patch.object(self.client, "call", wraps=self.client.call) as call:
                    with self.assertRaises(RestoreRefused) as held:
                        self.back(dispatch, readback=readback)
                self.assertIsInstance(held.exception.__cause__, cause)
                pending = self.call("restore-status", RESTORE)
                self.assertEqual(pending["outcome"], "dispatch_pending")
                self.assertEqual(held.exception.reply, {
                    "outcome": "held", "code": "DISPATCH_PENDING", "reason": "DISPATCH_PENDING",
                    "retry_after": None, "next_command": "reconcile_readonly",
                    "transaction_id": pending["dispatch_transaction_id"],
                })
                self.assertNotIn("restore-settle", [args[0] for args, _ in call.call_args_list])
                self.refuse("LEASE_CONFLICT", "release",
                            self.witness(pending["grant"], pending["channel_sha256"]))
                self.assertEqual(self.charges(), self.baseline)

        self.fixture.service = self.fixture.make_service()
        self.client = self.new_client()
        with self.fixture.server():
            done = self.back(dispatch)
            self.assertEqual(done["outcome"], "completed")
            self.assertEqual(done["dispatch_transaction_id"], pending["dispatch_transaction_id"])
            self.assertEqual(self.back(dispatch), done)
            receipt = self.owner().retire(done["grant"], self.witness(done["grant"], done["channel_sha256"]))
            self.assertEqual(receipt["attempt_id"], done["child"]["attempt_id"])
            self.assertEqual(self.charges(), self.parent["ram_reservation_bytes"])
        dispatch.assert_called_once()

    def test_stale_readback_refusal_tracks_the_original_dispatch(self):
        dispatch = Mock(wraps=self.dispatch)

        def stale_readback(permit):
            self.readback(permit)
            evidence = decode((self.fixture.evidence / "readback.json").read_bytes())
            evidence["dispatch_transaction_id"] = "0" * 32
            self.assertNotEqual(evidence["dispatch_transaction_id"], permit["dispatch_transaction_id"])
            return self.artifact("stale-readback", evidence)

        with self.fixture.server():
            with self.assertRaises(RestoreRefused) as held:
                self.back(dispatch, readback=stale_readback)
            pending = self.call("restore-status", RESTORE)
            self.assertEqual(pending["outcome"], "dispatch_pending")
            self.assertEqual(held.exception.reply, {
                "outcome": "held", "code": "CUSTODY_UNPROVED", "reason": "CUSTODY_UNPROVED",
                "retry_after": None, "next_command": "reconcile_readonly",
                "transaction_id": pending["dispatch_transaction_id"],
            })
            self.refuse("LEASE_CONFLICT", "release",
                        self.witness(pending["grant"], pending["channel_sha256"]))
            self.assertEqual(self.charges(), self.baseline)

        self.fixture.service = self.fixture.make_service()
        self.client = self.new_client()
        with self.fixture.server():
            done = self.back(dispatch)
            self.assertEqual(done["outcome"], "completed")
            self.assertEqual(done["dispatch_transaction_id"], pending["dispatch_transaction_id"])
            witness = self.witness(done["grant"], done["channel_sha256"])
            receipt = self.owner().retire(done["grant"], witness)
            verify_signature(receipt, *self.client.tools_key)
            self.assertEqual(receipt["proof_ref"], {"id": witness["witness_id"], "sha256": digest(witness)})
            self.assertEqual(selected(receipt, BINDING), done["child"])
            self.assertEqual(self.charges(), self.parent["ram_reservation_bytes"])
        dispatch.assert_called_once()

    def test_tools_denies_unsafe_custody_and_emits_registered_events(self):
        with self.fixture.server():
            self.refuse("INVALID_REQUEST", "grant", {**self.fixture.request("digest"), "profile_sha256": "0" * 64})
            unregistered = {**self.fixture.profile, "priority_class": "agent_foreground"}
            self.assertNotEqual(digest(unregistered), self.fixture.profile_digest)
            self.refuse("OWNERSHIP_REFUSED", "grant", self.fixture.request("unregistered", unregistered))
            stale = {**self.old_claim, "epoch": self.old_claim["epoch"] + 1}
            self.refuse("STALE_EPOCH", "claim", stale)
            wrong = {**self.fence, "checkpoint": {**self.checkpoint, "sha256": "0" * 64}}
            self.refuse("RESTORE_DISK_UNVERIFIED", "restore-fence", wrong)
            witness = self.witness(self.old)
            unsigned = {key: value for key, value in witness.items() if key != "signer"}
            forged = wire.sign(witness, self.fixture.keys["tools"], MAIN_SIGNER)
            self.refuse("INVALID_REQUEST", "release", unsigned)
            self.refuse("WITNESS_INVALID", "release", forged)
            self.assertEqual(self.charges(), self.baseline)
            tx = "f" * 32
            self.assertEqual(self.call("restore-fence", self.fence, tx)["outcome"], "fenced")
            self.refuse("TRANSACTION_ID_CONFLICT", "restore-fence", wrong, tx, "reconcile_readonly")
            self.assertEqual(self.call("restore-fence", self.fence, tx)["outcome"], "fenced")

            old_runtime = self.fixture.runtime / self.old["attempt_id"]
            old_runtime.mkdir()
            transfer = {**RESTORE, "request": self.replacement, "reap_witness": witness}
            self.refuse("CUSTODY_UNPROVED", "restore-transfer", transfer, next_command="reconcile_readonly")
            self.assertEqual(self.charges(), self.baseline)
            old_runtime.rmdir()

            # The runtime marker is gone, but independent PID inventory still sees the old child.
            member = next(member for member in witness["proof"]["members"] if member["role"] == "runtime")
            pid = member["pid"]
            old_process = self.fixture.proc / str(pid)
            old_process.mkdir()
            old_stat = old_process / "stat"
            old_stat.write_text(f"{pid} (old child) S " + "0 " * 18 + member["start_ticks"] + "\n")
            held = self.refuse("CUSTODY_UNPROVED", "restore-transfer", transfer, next_command="reconcile_readonly")
            self.assertEqual(held["outcome"], "held")
            self.assertEqual(self.call("restore-status", RESTORE)["outcome"], "fenced")
            self.assertEqual(self.charges(), self.baseline)
            self.assertFalse(self.effect.exists())
            old_stat.unlink()
            old_process.rmdir()

            moved = self.call("restore-transfer", transfer)
            stale_channel = {**selected(moved, CHANNEL), "channel_sha256": self.old_claim["create_request_sha256"]}
            self.refuse("RESTORE_STALE_CHANNEL", "restore-authorize", stale_channel)

            # Tamper after transfer so the server must re-open the checkpoint before permitting a send.
            altered = self.disk.with_suffix(".new")
            altered.write_bytes(b"x" * len(DISK))
            altered.chmod(0o444)
            altered.replace(self.disk)
            self.refuse("RESTORE_DISK_UNVERIFIED", "restore-authorize", selected(moved, CHANNEL))
            self.assertEqual(self.call("restore-status", RESTORE)["outcome"], "transferred")
            self.assertFalse(self.effect.exists())
            self.assertTrue(self.parent_marker.is_file())

            extra = self.call("grant", self.fixture.request("expires"))
            self.fixture.now = int(extra["expires_mono_ns"])
            self.refuse("GRANT_EXPIRED", "claim", self.fixture.claim(extra))

        events = self.root / "viewpoint-tools/events/fixture.sqlite3"
        with sqlite3.connect(f"file:{events}?mode=ro", uri=True) as db:
            frames = [decode(row[0].encode()) if isinstance(row[0], str) else decode(row[0])
                      for row in db.execute("SELECT frame FROM events")]
        self.assertTrue(frames)
        self.assertTrue(all(frame["schema"] == "vp.event/v1-core" and "next_action" in frame for frame in frames))
        for code in ("STALE_EPOCH", "RESTORE_DISK_UNVERIFIED", "TRANSACTION_ID_CONFLICT",
                     "WITNESS_INVALID", "RESTORE_STALE_CHANNEL", "GRANT_EXPIRED"):
            self.assertTrue(any(frame["cause_code"] == code and frame["next_action"]["effect_class"] == "read_only"
                                for frame in frames), code)


if __name__ == "__main__":
    unittest.main()
