"""Offline cross-repository test against the pinned Tools server and desk fixtures."""

from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_vp_qemu_desk as tools_desk
from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
from tools import vp_admission_events as events, vp_fc_wire as wire, vp_tools

import qemu_desk
from fc_boot import write_record
from fc_boot_owner import owned
from qemu_desk import DeskContract, DeskCustody, DeskRefusal


class MainDeskCustody(unittest.TestCase):
    def setUp(self):
        self.tools = tools_desk.QemuDesk()
        self.addCleanup(self.tools.doCleanups)
        self.tools.setUp()
        self.fx = self.tools.fx
        self.profile = self.tools.profile
        self.boot = self.tools.root / "client-boot-id"
        self.boot.write_text(self.fx.boot + "\n", encoding="ascii")
        self.enterContext(patch.object(qemu_desk, "BOOT_ID", self.boot))
        self.contract = DeskContract(wire.SCHEMA_ROOT)
        self.journal = self.tools.root / "main-owner"
        self.journal.mkdir(mode=0o700)
        self.client = self.make_client()

    def make_client(self):
        return DeskCustody(
            self.contract, self.fx.endpoint, host_id=self.fx.config["host_id"],
            tools_key=(*TOOLS_SIGNER, self.fx.keys["tools"].public_key()),
            main_key=(*MAIN_SIGNER, self.fx.keys["main"].public_key()), clock=lambda: self.fx.now,
            journal_root=self.journal,
        )

    def refused(self, code, tx, method, *args):
        with self.assertRaises(DeskRefusal) as failure:
            method(*args, tx)
        reply = failure.exception.reply
        self.assertEqual(reply["code"], code)
        self.assertEqual(reply["reason"], code.lower())
        self.assertEqual(reply["retry_after"], 1 if code == "FCBOOTL_UNAVAILABLE" else None)
        recovery = reply["next_command"]
        self.assertEqual(recovery["scope"], "current_lane")
        self.assertEqual(recovery["argv"][0], "vp-tools")
        flags = vp_tools.parse_args(recovery["argv"][1:])
        self.assertEqual((flags.command, flags.transaction, flags.json), ("events", [tx], True))
        return reply

    def test_signed_lifecycle_and_transaction_replay(self):
        grant_tx, claim_tx, release_tx = "a" * 32, "b" * 32, "c" * 32
        with self.tools.server() as server:
            grant = self.client.reserve(self.profile, self.tools.pin, grant_tx)
            self.assertEqual(grant, self.client.reserve(self.profile, self.tools.pin, grant_tx))
            self.assertGreater(self.fx.total_charge(), 0)
            create, result = self.client.claim(grant, self.profile, claim_tx)
            self.assertEqual(result["outcome"], "claimed")
            self.assertEqual((create, result), self.client.claim(grant, self.profile, claim_tx))
            self.refused("GRANT_UNAVAILABLE", "d" * 32, self.client.claim, grant, self.profile)
            claim = self.tools.claim(grant)
            self.assertEqual(result["create_request_sha256"], wire.digest(create))
            self.assertEqual({k: result[k] for k in claim}, claim)

            # Tools' fixture owns the launch fence. MAIN only has a claim
            # until Tools verifies the independent inventory under that fence.
            self.assertTrue(self.fx.service.begin_desk_launch(claim, self.tools.peer))
            self.assertFalse(self.fx.service.begin_desk_launch(claim, self.tools.peer))
            with self.tools.fake_launch(claim) as launch:
                artifact = self.tools.artifact("main-desk-launch", launch)
                self.assertTrue(self.fx.service.register_desk_launch(claim, self.tools.peer, artifact))
                witness = self.tools.witness(grant, claim, launch)
                self.refused("CUSTODY_UNPROVED", "e" * 32, self.client.release, grant, witness)
                self.assertGreater(self.fx.total_charge(), 0)

            with self.tools.drop_reply(server, "release", release_tx, "vp.slot_release_receipt/v1"):
                self.refused("OUTCOME_UNKNOWN", release_tx, self.client.release, grant, witness)
        self.tools.reopen()
        self.client = self.make_client()
        with self.tools.server():
            receipt = self.client.replay_pending()
            self.assertEqual(receipt, self.client.release(grant, witness, release_tx))
            self.refused("REPLAY_SUPERSEDED", claim_tx, self.client.claim, grant, self.profile)
            self.refused("STALE_EPOCH", "f" * 32, self.client.claim, grant, self.profile)
        self.assertEqual(receipt["ram_released_bytes"], grant["ram_reservation_bytes"])
        self.assertEqual(receipt["prior_admission_receipt_ref"], grant["receipt_ref"])
        self.assertEqual(receipt["proof_ref"]["sha256"], wire.digest(witness))
        self.assertEqual(self.fx.total_charge(), 0)
        with self.fx.service.store.transaction() as (db, _):
            decision = self.fx.service.store.decision_receipt(db, grant["receipt_ref"])
            self.assertEqual(wire.digest(decision), grant["receipt_ref"]["sha256"])
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)
        with events.connect() as (db, mode, epoch):
            _, _, rows = events.LocalSnapshot(db, mode, epoch).reader_snapshot(os.geteuid(), (mode,), 50)
        release_refs = [frame["evidence_refs"] for _, frame, _, _ in rows if frame["code"] == events.codes.RELEASE]
        expected = {wire.digest(witness), wire.digest(receipt), grant["receipt_ref"]["sha256"]}
        self.assertTrue(any(expected <= {ref["sha256"] for ref in links} for links in release_refs))

    def owner_process(self, operation, arguments=()):
        # Pass only provisioned public configuration to a fresh Python owner.
        # Operation arguments travel separately, and recovery sends an empty list.
        script = """
import json, os, sys
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import qemu_desk

operation, endpoint, host, boot, schema_root, journal, tools, main = sys.argv[1:]
qemu_desk.BOOT_ID = Path(boot)
keys = [Ed25519PublicKey.from_public_bytes(bytes.fromhex(value)) for value in (tools, main)]
client = qemu_desk.DeskCustody(qemu_desk.DeskContract(schema_root), endpoint, host_id=host,
    tools_key=('tools', 'local-tools', keys[0]), main_key=('main', 'local-main', keys[1]),
    journal_root=journal)
try:
    result = getattr(client, operation)(*json.load(sys.stdin))
except qemu_desk.DeskRefusal as failure:
    if failure.reply['code'] == 'OUTCOME_UNKNOWN':
        os._exit(19)
    raise
print(json.dumps(result))
"""
        keys = [self.fx.keys[role].public_key().public_bytes_raw().hex() for role in ("tools", "main")]
        return subprocess.run(
            [sys.executable, "-c", script, operation, str(self.fx.endpoint), self.fx.config["host_id"],
             str(self.boot), str(wire.SCHEMA_ROOT), str(self.journal), *keys],
            input=json.dumps(arguments), text=True, capture_output=True,
        )

    def use_kernel_boot(self):
        self.fx.boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        self.boot.write_text(self.fx.boot + "\n", encoding="ascii")
        self.tools.headroom = replace(self.tools.headroom, boot_id=self.fx.boot)

    def native_owner_command(self):
        config_path = self.journal / "desk-replay-config.json"
        write_record(config_path, {
            "mode": "TOOLS_SOCKET",
            "host_id": self.fx.config["host_id"],
            "journal_root": str(self.journal),
            "socket_path": self.fx.endpoint,
            "contract_root": str(wire.SCHEMA_ROOT),
            "tools_signer": {"iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1],
                             "key_path": str(self.fx.private_keys["tools"][1])},
            "main_signer": {"iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1],
                            "key_path": str(self.fx.private_keys["main"][1])},
        })
        owner = Path(__file__).resolve().parents[2] / "tools" / "fcbootl"
        return [str(owner), "--config", str(config_path), "--replay-desk"]

    def test_owner_exit_recovers_signed_debit_without_original_arguments(self):
        self.use_kernel_boot()
        release_tx = "c" * 32
        released = []
        with self.tools.server() as server:
            grant = self.client.reserve(self.profile, self.tools.pin, "a" * 32)
            self.client.claim(grant, self.profile, "b" * 32)
            claim = self.tools.claim(grant)
            self.assertTrue(self.fx.service.begin_desk_launch(claim, self.tools.peer))
            with self.tools.fake_launch(claim) as launch:
                reference = self.tools.artifact("crashed-owner-desk-launch", launch)
                self.assertTrue(self.fx.service.register_desk_launch(claim, self.tools.peer, reference))
                witness = self.tools.witness(grant, claim, launch)
            self.assertGreater(self.fx.total_charge(), 0)
            send = server.send_reply

            def drop_debit(channel, frame, op, transaction_id):
                if (op, transaction_id) == ("release", release_tx):
                    released.append(wire.decode(frame))
                    raise BrokenPipeError("fixture drops the committed debit")
                send(channel, frame, op, transaction_id)

            with patch.object(server, "send_reply", drop_debit):
                exited = self.owner_process("release", (grant, witness, release_tx))
            self.assertEqual(exited.returncode, 19, exited.stderr)
            self.assertEqual(len(released), 1)
            self.assertEqual(released[0]["schema"], "vp.slot_release_receipt/v1")
            self.assertEqual(self.fx.total_charge(), 0)
        self.tools.reopen()
        command = self.native_owner_command()
        with self.tools.server():
            mismatch = subprocess.run([*command, "--socket", str(self.journal / "foreign.sock")],
                                      text=True, capture_output=True, check=False)
            recovered = subprocess.run([*command, "--socket", self.fx.endpoint],
                                       text=True, capture_output=True, check=False)
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            self.assertEqual(json.loads(recovered.stdout), released[0])
            self.assertEqual(mismatch.returncode, 3, mismatch.stderr)
            self.assertIn("socket must match the private owner configuration", mismatch.stderr)
            self.assertEqual(self.client.replay_pending(), released[0])
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)

    def test_wrong_profile_create_digest_and_transaction_body(self):
        with self.tools.server():
            self.refused("INVALID_REQUEST", "1" * 32, self.client.reserve, self.profile, "0" * 64)
            unregistered = {**self.profile, "profile_id": "unregistered"}
            self.refused("OWNERSHIP_REFUSED", "2" * 32, self.client.reserve, unregistered, wire.digest(unregistered))
            self.assertEqual(self.fx.total_charge(), 0)
            grant = self.client.reserve(self.profile, self.tools.pin, "3" * 32)
            claim = self.tools.claim(grant)
            wrong = {**claim, "create_request_sha256": "0" * 64}
            first = self.refused("LEASE_CONFLICT", "4" * 32, self.client._request, "claim", wrong)
            self.assertEqual(first, self.refused("LEASE_CONFLICT", "4" * 32, self.client._request, "claim", wrong))
            self.refused("TRANSACTION_ID_CONFLICT", "4" * 32, self.client.claim, grant, self.profile)
            _, result = self.client.claim(grant, self.profile, "5" * 32)
            self.assertEqual(result["outcome"], "claimed")

    def test_unsigned_and_forged_witness_leave_the_reservation_charged(self):
        with self.tools.server():
            grant = self.client.reserve(self.profile, self.tools.pin, "1" * 32)
            self.client.claim(grant, self.profile, "2" * 32)
            charge = self.fx.total_charge()
            witness = self.tools.witness(grant, self.tools.claim(grant))
            unsigned = {k: v for k, v in witness.items() if k != "signer"}
            forged = {**witness, "observed_mono_ns": str(self.fx.now + 1)}
            for sub, attack, server_code in (("unsigned", unsigned, "INVALID_REQUEST"),
                                              ("forged", forged, "WITNESS_INVALID")):
                with self.subTest(sub=sub):
                    self.refused("WITNESS_INVALID", "3" * 32, self.client.release, grant, attack)
                    self.refused(server_code, "4" * 32, self.client._request, "release", attack)
                    self.assertEqual(self.fx.total_charge(), charge)
            self.client.release(grant, witness, "5" * 32)
            self.assertEqual(self.fx.total_charge(), 0)

    def test_expiry_at_the_tools_fence_and_on_a_claim_replay(self):
        with self.tools.server():
            grant = self.client.reserve(self.profile, self.tools.pin, "1" * 32)
            self.fx.now = int(grant["expires_mono_ns"])
            self.refused("GRANT_EXPIRED", "2" * 32, self.client.claim, grant, self.profile)
            self.assertFalse(self.fx.service.begin_desk_launch(self.tools.claim(grant), self.tools.peer))
            receipt = self.client.fence_unclaimed(grant, "5" * 32)
            self.assertEqual(receipt, self.client.fence_unclaimed(grant, "5" * 32))
            self.assertEqual(self.fx.total_charge(), 0)
            self.tools.headroom = tools_desk.scale.Headroom(
                self.fx.boot, self.fx.now, self.tools.headroom.available, True, True, vision_slots=1,
            )
            grant = self.client.reserve(self.profile, self.tools.pin, "3" * 32)
            self.client.claim(grant, self.profile, "4" * 32)
            self.fx.now = int(grant["expires_mono_ns"])
            self.refused("GRANT_EXPIRED", "4" * 32, self.client.claim, grant, self.profile)
            self.refused("NOT_FENCEABLE", "6" * 32, self.client.fence_unclaimed, grant)
            self.assertFalse(self.fx.service.begin_desk_launch(self.tools.claim(grant), self.tools.peer))
            self.assertGreater(self.fx.total_charge(), 0)

    def test_pinned_schema_private_socket_and_signed_replies(self):
        root = Path(self.tools.root) / "schema-copy"
        shutil.copytree(wire.SCHEMA_ROOT, root)
        path = root / "qemu-v1" / "admission_grant.schema.json"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "desk schema pin differs: admission_grant"):
            DeskContract(root)
        with self.tools.server() as server:
            endpoint = Path(self.fx.endpoint)
            endpoint.chmod(0o660)
            self.refused("FCBOOTL_UNAVAILABLE", "1" * 32, self.client.reserve, self.profile, self.tools.pin)
            self.assertEqual(self.fx.total_charge(), 0)
            endpoint.chmod(0o600)
            grant = self.client.reserve(self.profile, self.tools.pin, "1" * 32)
            wrong_key = (*TOOLS_SIGNER, self.fx.keys["main"].public_key())
            with patch.object(self.client, "tools_key", wrong_key):
                self.refused("GRANT_INVALID", "1" * 32, self.client.reserve, self.profile, self.tools.pin)
            self.client.claim(grant, self.profile, "2" * 32)
            witness = self.tools.witness(grant, self.tools.claim(grant))
            send_reply = server.send_reply

            def substitute_debit(channel, frame, op, transaction_id):
                reply = wire.decode(frame)
                if op == "release":
                    reply = deepcopy(reply)
                    reply["ram_released_bytes"] += 1
                send_reply(channel, wire.canonical(reply) + b"\n", op, transaction_id)

            with patch.object(server, "send_reply", substitute_debit):
                self.refused("OUTCOME_UNKNOWN", "3" * 32, self.client.release, grant, witness)
            with self.assertRaises(DeskRefusal) as blocked:
                self.client.release(grant, witness, "4" * 32)
            self.assertEqual(blocked.exception.reply["code"], "OUTCOME_UNKNOWN")
            self.assertEqual(blocked.exception.reply["next_command"]["argv"][-1], "3" * 32)
            self.assertEqual(self.client.release(grant, witness, "3" * 32)["disposition"], "released")

    def test_expired_lost_grant_can_be_fenced_after_owner_restart(self):
        tx = "a" * 32
        with self.tools.server() as server:
            with self.tools.drop_reply(server, "grant", tx, "vp.admission_grant/v1"):
                self.refused("OUTCOME_UNKNOWN", tx, self.client.reserve, self.profile, self.tools.pin)
        self.assertGreater(self.fx.total_charge(), 0)
        self.fx.now += self.fx.config["grant_ttl_ns"]
        self.tools.reopen()
        client = self.make_client()
        with self.tools.server():
            with self.assertRaises(DeskRefusal) as refusal:
                client.replay_pending()
            self.assertEqual(refusal.exception.reply["code"], "GRANT_EXPIRED")
            retirement = refusal.exception.reply["retirement"]
            self.assertIsNone(retirement["claim"])
            grant = retirement["grant"]
            receipt = client.fence_unclaimed(grant, "b" * 32)
            self.assertEqual(receipt["release_basis"], "unclaimed_fenced")
            self.assertEqual(receipt["ram_released_bytes"], grant["ram_reservation_bytes"])
            self.assertEqual(client.replay_pending(), receipt)
        self.assertEqual(self.fx.total_charge(), 0)

    def test_expired_lost_claim_can_be_retired_after_owner_restart(self):
        tx = "b" * 32
        with self.tools.server() as server:
            grant = self.client.reserve(self.profile, self.tools.pin, "a" * 32)
            with self.tools.drop_reply(server, "claim", tx, "claimed"):
                self.refused("OUTCOME_UNKNOWN", tx, self.client.claim, grant, self.profile)
        self.fx.now = int(grant["expires_mono_ns"])
        self.tools.reopen()
        client = self.make_client()
        with self.tools.server():
            with self.assertRaises(DeskRefusal) as refusal:
                client.replay_pending()
            self.assertEqual(refusal.exception.reply["code"], "GRANT_EXPIRED")
            retirement = refusal.exception.reply["retirement"]
            claim = self.tools.claim(grant)
            self.assertEqual(retirement["grant"], grant)
            self.assertEqual(retirement["claim"], {"outcome": "claimed", **claim,
                                                  "expires_mono_ns": grant["expires_mono_ns"]})
            self.assertFalse(self.fx.service.begin_desk_launch(claim, self.tools.peer))
            self.refused("NOT_FENCEABLE", "c" * 32, client.fence_unclaimed, grant)
            receipt = client.release(grant, self.tools.witness(grant, claim), "d" * 32)
            self.assertEqual(receipt["release_basis"], "never_started")
            self.assertEqual(client.replay_pending(), receipt)
        self.assertEqual(self.fx.total_charge(), 0)

    def test_native_owner_recovery_command_fences_expired_reservation(self):
        self.use_kernel_boot()
        tx = "a" * 32
        with self.tools.server() as server:
            with self.tools.drop_reply(server, "grant", tx, "vp.admission_grant/v1"):
                self.refused("OUTCOME_UNKNOWN", tx, self.client.reserve, self.profile, self.tools.pin)
        self.fx.now += self.fx.config["grant_ttl_ns"]
        self.tools.reopen()
        command = [*self.native_owner_command(), "--socket", self.fx.endpoint]
        with self.tools.server():
            with owned(self.journal):
                busy = subprocess.run([*command, "--desk-transaction", tx], capture_output=True, check=False)
            self.assertEqual(busy.returncode, 1, busy.stderr)
            refusal = json.loads(busy.stdout)
            self.assertEqual((refusal["code"], refusal["reason"], refusal["retry_after"]),
                             ("OWNER_BUSY", "owner_busy", 1))
            recovered = subprocess.run(refusal["next_command"]["argv"], capture_output=True, check=False)
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            receipt = json.loads(recovered.stdout)
            self.assertEqual(receipt["release_basis"], "unclaimed_fenced")
            self.assertEqual(self.client.replay_pending(), receipt)
        self.assertEqual(self.fx.total_charge(), 0)

    def test_unverified_fresh_admission_does_not_block_independent_retirement(self):
        self.check_independent_retirement("GRANT_INVALID")

    def test_mismatched_fresh_admission_does_not_block_independent_retirement(self):
        self.check_independent_retirement("GRANT_MISMATCH")

    def check_independent_retirement(self, code):
        tx = "c" * 32
        with self.tools.server():
            grant = self.client.reserve(self.profile, self.tools.pin, "a" * 32)
            self.client.claim(grant, self.profile, "b" * 32)
            witness = self.tools.witness(grant, self.tools.claim(grant))
            response = {**grant, "admission_request_id": tx,
                        "ram_reservation_bytes": self.profile["resources"]["memory_max_bytes"] - 1}
            if code == "GRANT_MISMATCH":
                response = wire.sign(response, self.fx.keys["tools"], TOOLS_SIGNER)
            # Exercise a first-time reply independently of the only vision slot.
            with patch.object(self.fx.service, "grant", return_value=response):
                self.refused(code, tx, self.client.reserve, self.profile, self.tools.pin)
            debit = self.client.release(grant, witness, "d" * 32)
            self.assertEqual(debit["ram_released_bytes"], grant["ram_reservation_bytes"])
            with self.assertRaises(DeskRefusal) as failure:
                self.make_client().reserve(self.profile, self.tools.pin, "e" * 32)
            self.assertEqual(failure.exception.reply["code"], "OUTCOME_UNKNOWN")
        self.assertEqual(self.fx.total_charge(), 0)

    def test_stock_tools_authority_refuses_desk_without_a_charge(self):
        # fcbootl-serve does not inject the capacity and fence used by the
        # positive desk fixture. Keep the rest of its provisioning in place.
        service = self.fx.service
        capacity, fence = service.desk_capacity, service.custody.desk_fence
        with self.tools.server():
            for cause, missing_capacity, missing_fence, tx in (
                ("stock service", None, None, "1" * 32),
                ("capacity only", capacity, None, "2" * 32),
                ("fence only", None, fence, "3" * 32),
            ):
                with self.subTest(cause=cause), patch.object(service, "desk_capacity", missing_capacity), patch.object(
                    service.custody, "desk_fence", missing_fence
                ):
                    self.refused("OWNERSHIP_REFUSED", tx, self.client.reserve, self.profile, self.tools.pin)
                    self.assertEqual(self.fx.total_charge(), 0)


if __name__ == "__main__":
    unittest.main()
