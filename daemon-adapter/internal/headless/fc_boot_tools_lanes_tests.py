"""Run MAIN against the pinned Tools B4 server in private offline fixtures."""

import os
from pathlib import Path
import secrets
import shlex
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from fc_boot import (BINDING, Contract, Refusal, decode, digest, hash_bytes, make_witness, selected,
                     verify_release, write_record)
from fc_boot_owner import (OutcomeUnknown, ReconciliationRequired, SocketTools, ToolsRefusal,
                           released_lane_witnesses, signing_key)
from fc_boot_tier1 import Tier1Policy, identity, read_pin


TOOLS_PIN = "9373c8f30c126c7967e01d72702af17a4b5a2bee"
TOOLS = Path(os.environ["FC_BOOT_TOOLS_ROOT"]).resolve(strict=True)
if subprocess.check_output(["git", "-C", str(TOOLS), "rev-parse", "HEAD"], text=True).strip() != TOOLS_PIN:
    raise ValueError("FC_BOOT_TOOLS_ROOT must name the pinned Tools worktree")
if subprocess.check_output(["git", "--no-optional-locks", "-C", str(TOOLS), "status", "--porcelain"]):
    raise ValueError("The pinned Tools test sources must be clean")
sys.path[:0] = [str(TOOLS), str(TOOLS / "tests")]

import fc_lanes_native
import test_vp_fc_lanes as fixtures
from tools import vp_admission_events, vp_event_core, vp_fc_custody, vp_fc_wire as wire


class MainAgainstTools(fixtures.InstalledAcceptance):
    def setUp(self):
        super().setUp()
        self.provision_lanes()
        self.root = self.installed.root
        self.contract = Contract(os.environ["FC_BOOT_CONTRACT_ROOT"])
        self.client = SocketTools(self.root, self.contract, self.installed.socket, tier1=True)
        self.client.config_path = str(self.root / "owner.json")

    def claim_body(self, grant):
        return {**selected(grant, ("host_id", "boot_id", *BINDING)), "boot_owner": "local-user",
                "create_request_sha256": "a" * 64}

    def assert_refusal(self, code, outcome, op, body, *, reconciliation=False):
        error_type = ReconciliationRequired if reconciliation else Refusal
        with self.assertRaisesRegex(error_type, f"^{code}$") as failure:
            self.client.call(op, body)
        reply = failure.exception.reply
        self.assertEqual((reply["code"], reply["outcome"]), (code, outcome))
        self.assertTrue(reply["reason"])
        self.assertTrue(reply["retry_after"])
        self.assertTrue(reply["next_command"])
        if not reconciliation:
            self.assertIn("--check-config", reply["next_command"])
        return reply

    def test_unmapped_tools_refusal_has_retry_condition(self):
        reply = self.client.refusal({"outcome": "refused", "code": "UNMAPPED_FIXTURE_REFUSAL"})
        self.assertIsInstance(reply, ToolsRefusal)
        for field in ("reason", "retry_after", "next_command"):
            self.assertTrue(reply.reply.get(field), field)

    def test_wrong_digest_and_unregistered_digest_have_typed_recovery(self):
        with self.installed.service() as service:
            request = self.installed.request(self.installed.lane)
            self.assert_refusal("INVALID_REQUEST", "refused", "grant", {**request, "profile_sha256": "0" * 64})
            profile = {**self.installed.lane, "profile_id": "unregistered-fixture"}
            unregistered = self.installed.request(profile, "unregistered-request")
            denied = self.assert_refusal("OWNERSHIP_REFUSED", "refused", "grant", unregistered)
            self.assertEqual(denied["next_action"]["command"], "diagnose_readonly")
            self.assertIs(denied["next_action"]["requires_operator"], False)
            self.check_charge(service, 0)

    def test_namespace_mismatch_refuses_before_grant(self):
        with self.installed.service() as service, \
                patch.object(self.client, "_shared_custody_namespaces", return_value=False):
            self.assert_refusal("TOOLS_NAMESPACE_MISMATCH", "refused", "grant",
                                self.installed.request(self.installed.lane))
            self.check_charge(service, 0)
            self.assertFalse(self.client.pending.exists())

    def test_pinned_capture_loads_the_tools_module(self):
        source = self.installed.install / "tools/vp_fc_custody.py"
        source.chmod(0o444)
        policy = Tier1Policy({})
        policy.lane_capture = source, read_pin(source, hash_bytes(source.read_bytes()))
        with self.assertRaisesRegex(Refusal, "^ISOLATION_UNVERIFIED$") as refused:
            policy.capture_lane_sockets(self.root / "absent-runtime")
        stderr = refused.exception.__cause__.stderr.decode()
        self.assertIn("in capture_lane_sockets", stderr)
        self.assertIn("FileNotFoundError", stderr)

    def test_stale_epoch_and_expired_grant_do_not_claim(self):
        with self.installed.service() as service:
            grant = self.client.call("grant", self.installed.request(self.installed.lane))
            claim = self.claim_body(grant)
            self.assert_refusal("STALE_EPOCH", "stale_epoch", "claim", {**claim, "epoch": claim["epoch"] + 1})
            with patch.object(service, "clock", return_value=int(grant["expires_mono_ns"])):
                self.assert_refusal("GRANT_EXPIRED", "expired_unclaimed", "claim", claim)
            with service.store.transaction() as (db, _):
                self.assertIsNone(service.store.load_attempt(db, grant["slot_id"])["claim"])

    def test_only_exact_transaction_replay_is_idempotent(self):
        request = self.installed.request(self.installed.lane)
        frame = {"op": "grant", "body": request, "transaction_id": secrets.token_hex(16)}
        write_record(Path(self.client.config_path), {"mode": "TOOLS_SOCKET", "journal_root": str(self.root),
                                                     "socket_path": str(self.client.path)})
        with self.installed.service() as service:
            self.client._persist(frame)
            grant = self.client.call("grant", request)
            self.assertTrue(wire.verifies(grant, service.signer[0].public_key(), service.signer[1]))
            self.client._persist(frame)
            self.assertEqual(self.client.call("grant", request), grant)
            altered = {**request, "request_id": "different-fixture-request"}
            self.client._persist({**frame, "body": altered})
            conflict = self.assert_refusal("TRANSACTION_ID_CONFLICT", "refused", "grant", altered,
                                           reconciliation=True)
            self.assert_pending_inspection(conflict)
            self.client._persist(frame, replace=True)
            with patch.object(service, "boot", return_value="different-fixture-boot"):
                superseded = self.assert_refusal("REPLAY_SUPERSEDED", "refused", "grant", request,
                                                 reconciliation=True)
                self.assert_pending_inspection(superseded)
            self.check_charge(service, grant["ram_reservation_bytes"])

    def assert_pending_inspection(self, refused):
        request = self.client._load()
        before = self.client.pending.read_bytes()
        command = shlex.split(refused["next_command"])
        inspection = subprocess.run(command, capture_output=True, check=False)
        self.assertEqual(inspection.returncode, 1, (inspection.stdout, inspection.stderr))
        reply = decode(inspection.stdout)
        self.assertEqual((reply["outcome"], reply["code"]), ("refused", "PENDING_TOOLS_TRANSACTION"))
        self.assertEqual(reply["transaction_id"], request["transaction_id"])
        self.assertEqual(reply["op"], request["op"])
        self.assertEqual(reply["request_sha256"], digest(request))
        self.assertNotIn("body", reply)
        self.assertEqual(self.client.pending.read_bytes(), before)

    def test_unsigned_and_forged_release_leave_the_charge(self):
        with self.installed.service() as service:
            grant = self.client.call("grant", self.installed.request(self.installed.lane))
            claim = self.claim_body(grant)
            self.assertEqual(self.client.call("claim", claim)["outcome"], "claimed")
            leaf = "fc-" + wire.digest([grant[key] for key in ("boot_id", "attempt_id", "lease_id")])[:32]
            witness = self.installed.witness(
                grant, claim, service, service.custody.runtime_root / leaf, service.custody.cgroup_root / leaf,
            )
            unsigned = {key: value for key, value in witness.items() if key != "signer"}
            forged = wire.sign(unsigned, Ed25519PrivateKey.generate(), fixtures.WITNESS_SIGNER)
            self.client._finish()  # Isolate each malformed frame from the valid claim journal.
            self.assert_refusal("INVALID_REQUEST", "refused", "release", unsigned)
            self.assert_refusal("WITNESS_INVALID", "refused", "release", forged)
            self.check_charge(service, grant["ram_reservation_bytes"])
            with service.store.transaction() as (db, _):
                self.assertEqual(service.store.load_attempt(db, grant["slot_id"])["state"], "claimed")

    def native_attempt(self, service, grant, *, drop_finish):
        policy = Tier1Policy({"cgroup_root": str(service.custody.cgroup_root),
                              "runtime_root": str(service.custody.runtime_root),
                              "evidence_root": str(service.custody.evidence_root)})
        job = {"admission": self.installed.request(self.installed.lane)}
        with patch.object(policy, "authorize"):
            runtime, _ = policy.prepare(job, grant, self.root)
        runtime.journal.mkdir(mode=0o700)
        runtime.scope.mkdir()
        runtime.workspace.mkdir(mode=0o700)
        runtime.vmm_dir.mkdir(mode=0o700)
        runtime.scope_id = identity(runtime.scope)
        runtime.workspace_id = identity(runtime.workspace)
        runtime.runtime_root_id = identity(runtime.runtime_root)
        runtime.vmm_dir_id = identity(runtime.vmm_dir)
        # Tools' own fixture substitutes tmpfs handle calls and PID visibility.
        # Its real capture, Unix diagnostics, artifact and release checks run.
        with patch.object(policy, "capture_lane_sockets", vp_fc_custody.capture_lane_sockets):
            runtime.open_lane_relays()
        runtime.runtime = {"pid": os.getpid(), "start_ticks": runtime.harness.pid_identity(os.getpid())}
        api = self.listener(runtime.api)
        vsock = self.listener(runtime.vsock)
        runtime.vsock.chmod(0o600)
        mount = runtime.journal / "mount"
        mount.mkdir()

        peer = fc_lanes_native.OfflineB4Peer(self, runtime, mount, vsock)
        if drop_finish:
            exchange = runtime.harness.exchange

            def lose_finish_reply(channel, request, deadline):
                answer = exchange(channel, request, deadline)
                if request.startswith("FINISH ") and channel.getpeername() == str(runtime.workspace / "vsock.sock"):
                    raise ConnectionError("the guest completed FINISH and its reply was lost to the owner")
                return answer

            runtime.harness.exchange = lose_finish_reply
        runtime.guest = peer.guest
        return runtime, peer, (api, vsock)

    def test_native_reap_and_lost_release_reply_join_tools_receipt(self):
        with self.installed.service() as service:
            grant = self.client.call("grant", self.installed.request(self.installed.lane))
            claim = self.claim_body(grant)
            self.assertEqual(self.client.call("claim", claim)["outcome"], "claimed")
            runtime, peer, listeners = self.native_attempt(service, grant, drop_finish=False)
            with listeners[0], listeners[1]:
                runtime.witness_lanes()
            self.assertEqual([row[2].split()[0] for row in peer.observed],
                             ["LANE_DENIED", "LANE_STARTED", "LANE_DENIED", "LANE_STARTED", "LANES"])
            self.assertFalse(peer.handles & fixtures.fd_inventory())
            witness = self.retire(service, runtime, grant, claim)
            ids = []
            exchange = self.client._exchange

            def drop_reply(frame, request):
                ids.append(request["transaction_id"])
                exchange(frame, request)
                raise OutcomeUnknown(request["transaction_id"])

            def record_request(frame, request):
                ids.append(request["transaction_id"])
                return exchange(frame, request)

            with patch.object(vp_fc_custody.Custody, "_lane_dentries_absent", return_value=False), \
                    patch.object(self.client, "_exchange", side_effect=record_request):
                with self.assertRaisesRegex(Refusal, "^CUSTODY_UNPROVED$") as retained:
                    self.client.release_claim(claim, witness)
                self.assertIn("--replay-pending", retained.exception.reply["next_command"])
            self.check_charge(service, grant["ram_reservation_bytes"])
            pending = self.client._load()
            self.assertEqual(pending["body"], witness)
            self.assertNotEqual(ids.pop(), pending["transaction_id"])
            with patch.object(self.client, "_exchange", side_effect=drop_reply):
                with self.assertRaises(OutcomeUnknown):
                    self.client.replay_pending()
            self.check_charge(service, 0)
            self.assertEqual(set(ids), {self.client._load()["transaction_id"]})
            restarted = SocketTools(self.root, self.contract, self.installed.socket, tier1=True)
            public_key = (*service.signer[1], service.signer[0].public_key())

            def settle(replayed_witness, reply):
                self.assertEqual(replayed_witness, witness)
                verified = verify_release(self.contract, reply, grant, witness, public_key)
                write_record(runtime.journal / "release.json", verified)
                restarted._finish()
                return verified

            receipt = restarted.replay_pending(recover_release=settle)
            self.assertFalse(restarted.pending.exists())
            self.check_receipt(grant, witness, receipt, service)
            response = {"state": "reaped", "binding": selected(grant, BINDING)}
            [joined] = released_lane_witnesses(self.root, {"single": (response, 385, receipt)},
                                               evidence_root=service.custody.evidence_root)
            self.assertEqual((joined["clean_lanes"], joined["mount03"], joined["release_receipt_id"]),
                             (2, {"status": "PASS"}, receipt["receipt_id"]))
            self.assertEqual(joined["cross_lane_refusals"], [0, 1])
            self.assertEqual(joined["proof_ref"], receipt["proof_ref"])
            self.assertEqual(joined["evidence_ref"], witness["evidence_ref"])
            self.assertEqual(joined["release_sha256"], digest(receipt))
            with vp_admission_events.connect() as (db, mode, _):
                frames = [vp_event_core.decode_frame(raw) for raw, in db.execute("SELECT frame FROM events")]
            self.assertEqual(mode, "fixture")
            self.assertTrue(any(frame["schema"] == vp_event_core.SCHEMA
                                and frame["code"] == vp_admission_events.codes.RELEASE
                                and frame["subject"].get("transaction_id") == ids[0] for frame in frames))

    def test_lost_guest_finish_reply_leaves_no_completed_lane_witness(self):
        with self.installed.service() as service:
            grant = self.client.call("grant", self.installed.request(self.installed.lane))
            claim = self.claim_body(grant)
            self.client.call("claim", claim)
            runtime, peer, listeners = self.native_attempt(service, grant, drop_finish=True)
            with listeners[0], listeners[1], self.assertRaises(Refusal):
                runtime.witness_lanes()
            self.assertEqual(sum(row[1].startswith("FINISH ") for row in peer.observed), 1)
            self.assertFalse((runtime.journal / "lanes.json").exists())
            witness = self.retire(service, runtime, grant, claim)
            receipt = self.client.release_claim(claim, witness)
            self.check_receipt(grant, witness, receipt, service)
            self.check_charge(service, 0)
            response = {"state": "reaped", "binding": selected(grant, BINDING)}
            self.assertEqual(released_lane_witnesses(self.root, {"single": (response, 385, receipt)},
                                                     evidence_root=service.custody.evidence_root), [])

    def retire(self, service, runtime, grant, claim):
        members = [
            {"role": role, "pid": pid, "start_ticks": "1", "absence": "pid_absent",
             "exit": {"kind": "exit", "code": 0}}
            for role, pid in fixtures.MEMBERS.items()
        ]
        runtime.spawn_attempted = True
        with patch.object(runtime, "_stop", return_value=members), patch.object(runtime, "members", return_value=set()):
            proof, _ = runtime.retire()
        observed = str(time.monotonic_ns())
        reference = runtime.observe(claim, proof, observed)
        key, sign = signing_key(*fixtures.WITNESS_SIGNER, self.installed.witness_key)
        witness = make_witness(self.contract, grant, proof, reference, observed, sign, key)
        write_record(runtime.journal / "witness.json", witness)
        evidence = decode((service.custody.evidence_root / (reference["id"] + ".json")).read_bytes())
        self.assertEqual(evidence["lane_socket_bindings"], runtime.lane_bindings)
        self.assertFalse(runtime.workspace.exists())
        self.assertTrue(all(listener.fileno() == -1 for _, listener, _ in runtime.lane_relays.values()))
        return witness


if __name__ == "__main__":
    unittest.main()
