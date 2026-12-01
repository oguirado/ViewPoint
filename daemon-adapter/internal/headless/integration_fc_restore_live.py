"""C7 driver acceptance against Tools' integrated Unix server and fixture custody."""

import json
import os
from argparse import Namespace
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import shlex
import subprocess
import tempfile
import time
import tracemalloc
import unittest
from unittest.mock import patch

import fc_restore_live
from fc_boot import (Contract, IsolationUnverified, canonical, decode, digest, hash_bytes, verify_signature,
                     write_record)
from fc_boot_owner import OutcomeUnknown, read_record, signing_key
from fc_restore_live import (FAILURES, TOOLS_PIN, TOOLS_READY_EVIDENCE, Episode, LiveRestoreSocket, publish,
                             qualified_peer, ready_record, refusal, run_driver)
from fc_restore_live_native import pack_point, point_nonce, unpack_point
from fc_restore_owner import RestoreRefused

from tests.test_vp_fcbootl import MAIN_SIGNER, private_test_parent
from tests.test_vp_restore import LocalFixture


INVOCATION = "a" * 32
NOTE = "socket={socket} unit=vp-fcbootl-next pin=" + TOOLS_PIN + " invocation={invocation}"
TOOLS_TEST_REVISION = "1a821c2bd168743859cfa44d6f25758748b7f865"


class FixtureRuntime:
    """Acts on bytes independently read from the live fixture instance."""

    def __init__(self, fixture):
        self.fixture = fixture
        self.launches = []
        self.seeds = {}
        self.writes = []
        self.reaps = []
        self.wrong_readback = False
        self.tamper_after_fence = False
        self.scope_survives = False
        self.unstarted = set()

    def prepare(self, grant, _journal):
        return FixtureInstance(self, grant)


class FixtureInstance:
    """Guest custody as files; Mark and restore use the driver's real sealed envelope."""

    def __init__(self, fixture, grant):
        self.runtime = fixture
        self.fixture = fixture.fixture
        self.grant = grant
        self.role = grant["admission_request_id"].split("-")[-1]
        self.marker = self.fixture.runtime / grant["attempt_id"]
        self.point = None

    def launch(self, point, seed):
        self.runtime.launches.append(self.role)
        if self.role in self.runtime.unstarted:
            # NativeTier1.before_boot refused, so no VMM was ever started for this attempt.
            raise IsolationUnverified("Tier 1 preflight could not be proved")
        self.runtime.seeds[self.role] = seed
        self.marker.mkdir()
        if point:
            self.point = self.fixture.evidence / (point["id"] + ".disk")
            unpack_point(self.point, self.marker, read_record(self.point.with_suffix(".json")), seed)
            (self.marker / "checkpoint.state").rename(self.marker / "marker")
            (self.marker / "marker").chmod(0o600)
            (self.marker / "checkpoint.mem").unlink()

    def act(self, value):
        self.runtime.writes.append(self.role)
        (self.marker / "marker").write_text(value, encoding="ascii")

    def read(self):
        value = (self.marker / "marker").read_text(encoding="ascii")
        if self.role == "replacement" and self.runtime.wrong_readback:
            value = "0" * 64
        return {"value": value, "observation_id": secrets.token_hex(32)}

    def mark(self, destination):
        state, memory = self.marker / "state", self.marker / "memory"
        state.write_bytes((self.marker / "marker").read_bytes())
        memory.write_bytes(b"guest ram " + secrets.token_bytes(32))
        pack_point(destination, (state, memory), self.runtime.seeds[self.role])
        state.unlink()
        memory.unlink()

    def retire(self):
        self.runtime.reaps.append(self.role)
        if self.role in self.runtime.unstarted:
            # Nothing was spawned, so NativeTier1 proves the attempt never started without a roster.
            return ({"kind": "never_started", "launch_fenced": True, "spawn_count": 0,
                     "runtime_inventory_absent": True, "sockets_absent": True},
                    {"scope_gone": True, "surviving_pids": []})
        (self.marker / "marker").unlink()
        self.marker.rmdir()
        if self.role == "old" and self.runtime.tamper_after_fence:
            self.point.chmod(0o600)
            self.point.write_bytes(b"tampered disk after fence")
            self.point.chmod(0o400)
        if self.role == "old" and self.runtime.scope_survives:
            # Tools' independent inventory still sees the old child's cgroup.
            (self.fixture.cgroups / (self.grant["attempt_id"] + ".scope")).mkdir()
        return self.fixture.witness(self.grant, kind="reaped", registered=False)["proof"], {
            "scope_gone": True, "surviving_pids": []}

    def observe(self, claim, proof, observed):
        return publish(self.fixture.evidence, "driver-reap-" + self.grant["attempt_id"], {
            "schema": "vp.fc_custody/v1", "claim": claim, "proof": proof, "observed_mono_ns": observed,
            "scope_path": str(self.fixture.cgroups / (self.grant["attempt_id"] + ".scope")),
            "runtime_dir": str(self.marker),
        })


class LiveDriverIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools import vp_fc_transport

        cls.tools = Path(vp_fc_transport.__file__).resolve().parents[1]
        revision = subprocess.check_output(["git", "-C", cls.tools, "rev-parse", "HEAD"], text=True).strip()
        if revision != TOOLS_TEST_REVISION:
            raise RuntimeError("C7 driver integration requires the exact Tools-next fixture revision")
        cls.contract = Contract(os.environ["FC_BOOT_CONTRACT_ROOT"])

    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory(prefix="c7-live-", dir=private_test_parent()))
        self.enterContext(patch.dict(os.environ, {"VP_ADMISSION_EVENT_FIXTURE_STATE": root}))
        self.fixture = LocalFixture(root)
        self.fixture.service.clock = time.monotonic_ns
        self.fixture.service.psi = lambda: (time.monotonic_ns(), self.fixture.metrics)
        config = self.fixture.service.config
        config.update(grant_ttl_ns=30_000_000_000, accepted_grant_ttl_ns=[30_000_000_000])
        self.state = Path(root) / "owner"
        self.state.mkdir(mode=0o700)
        self.root = self.state / "attempts"
        self.log = Path(root) / "LIVE_LINES.jsonl"
        self.log.touch(mode=0o600)
        fixture_key = (*self.fixture.service.signer[1], self.fixture.keys["tools"].public_key())
        self.client = LiveRestoreSocket(self.root, self.contract, self.fixture.endpoint,
                                        self.tools / "tools/vp_tools_schemas/restore.schema.json",
                                        fixture_key, peer_pid=os.getpid())
        identity = self.fixture.service.identity()
        self.client.expected_service = {
            **{field: identity[field] for field in
               ("host_id", "boot_id", "auth_mode", "cutover_sha256", "signer")},
            "revision": TOOLS_TEST_REVISION,
        }
        self.main_key, self.sign = signing_key(*MAIN_SIGNER, self.fixture.keys["main"])
        self.runtime = FixtureRuntime(self.fixture)
        admission = self.fixture.request()
        admission.pop("request_id")
        self.admission = admission
        # Tools may answer busy for a while. The tests keep that wait short.
        self.enterContext(patch.object(fc_restore_live, "BUSY_BUDGET", 0.3, create=True))

    def new_episode(self, restore_id="5" * 32):
        self.root.mkdir(mode=0o700, exist_ok=True)
        return Episode(self.root, self.fixture.evidence, restore_id, self.client,
                       self.main_key, self.sign, self.admission, self.runtime)

    def entry(self, mode, *, peer=None, provision=None, real_peer=False):
        """Drive the installed entry point. Only provisioning and the VMM are substituted.

        A failure returns the refusal the CLI prints, shaped against the journal the mode left.
        """
        flag, _, value = mode.partition("=")
        args = Namespace(check=mode == "--check", run=mode == "--run", diagnose=mode == "--diagnose",
                         diagnose_readonly=value if flag == "--diagnose-readonly" else None,
                         reconcile_readonly=fc_restore_live.reconciliation_binding(value)
                         if flag == "--reconcile-readonly" else None,
                         state=self.state, socket=Path(self.fixture.endpoint), live_lines=self.log,
                         contract_root=Path(os.environ["FC_BOOT_CONTRACT_ROOT"]),
                         restore_schema=self.tools / "tools/vp_tools_schemas/restore.schema.json",
                         config=self.state / "owner.json",
                         launcher=Path("/opt/c7-restore"))
        provisioned = (self.client, self.main_key, self.sign, self.admission, self.runtime, self.fixture.evidence)
        def qualify(_socket, _ledger, prepare=None):
            if peer is not None:
                raise peer
            return os.getpid() if prepare is None else prepare(os.getpid(), lambda: None, None)

        with patch.object(fc_restore_live, "validate_scope"), patch.object(
                fc_restore_live, "qualified_peer", side_effect=fc_restore_live.qualified_peer
                if real_peer else qualify) as ready, patch.object(
                fc_restore_live, "setup", return_value=provisioned, side_effect=provision):
            try:
                reply = run_driver(args)
            except FAILURES as error:
                reply = refusal(error, args)
        self.assertEqual(ready.call_args.args[:2], (Path(self.fixture.endpoint), self.log))
        return reply

    def status(self, restore_id):
        return self.client.call("restore-status", {"restore_id": restore_id},
                                transaction_id=secrets.token_hex(16))

    def held(self, mode="--run"):
        """A mode that refuses returns the refusal the CLI prints."""
        reply = self.entry(mode)
        self.assertNotEqual(reply.get("outcome"), "ready" if mode == "--check" else "completed")
        return reply

    def saturated(self, *operations, role=None):
        """Tools refuses the chosen operations as saturated for as long as the patch holds."""
        exchange = self.client._exchange

        def saturated(frame, request):
            if request["op"] in operations and (role is None or request["body"].get("request_id", "").endswith(role)):
                return {"outcome": "refused", "code": "SERVER_BUSY"}
            return exchange(frame, request)
        return patch.object(self.client, "_exchange", side_effect=saturated)

    def follows(self, reply, limit=4, *, provision=None):
        """An unattended caller obeys every next command and must stop before the limit."""
        for _ in range(limit):
            if reply["next_command"] is None:
                return reply
            reply = self.entry(shlex.split(reply["next_command"])[-1], provision=provision)
        self.fail(f"next_command did not terminate: {reply['next_command']}")

    def test_entry_point_check_runs_and_replays_without_a_second_effect(self):
        with self.fixture.server(), patch.object(self.client, "call", side_effect=AssertionError("check called Tools")):
            self.assertEqual(self.entry("--check"), {"outcome": "ready", "code": "C7_PREFLIGHT_OK",
                                                     "resource": "fc", "tools_revision": TOOLS_PIN,
                                                     "service_revision": TOOLS_TEST_REVISION})
        with self.fixture.server():
            done = self.entry("--run")
            self.assertEqual(done["outcome"], "completed")
            self.assertEqual(self.fixture.total_charge(), 0)
            self.assertEqual(self.status(done["restore_id"])["outcome"], "completed")
            with patch.object(self.client, "call", side_effect=AssertionError("completed run called Tools")):
                replay = self.entry("--run")
            self.assertEqual(replay, done)
            report = self.entry("--diagnose")
            self.assertEqual((report["status"], report["restore_id"]), ("completed", done["restore_id"]))
        verify_signature(done, *self.main_key)
        self.assertEqual(self.runtime.launches, ["parent", "old", "replacement"])
        self.assertEqual(self.runtime.writes, ["parent", "old"])
        self.assertEqual(self.runtime.reaps, ["old", "replacement", "parent"])
        self.assertEqual(done["baseline"]["value"], done["restored"]["value"])
        self.assertNotEqual(done["baseline"]["observation_id"], done["restored"]["observation_id"])
        self.assertEqual(len(list(self.root.glob("*/terminal.json"))), 3)
        self.assertEqual(len(list(self.root.glob("*/release.json"))), 3)
        evidence = read_record(self.fixture.evidence / (done["readback"]["id"] + ".json"))
        self.assertEqual((evidence["effect_count"], evidence["effect_sha256"]),
                         (1, digest(read_record(self.root / "effect.json"))))
        start, end = map(decode, self.log.read_bytes().splitlines())
        self.assertEqual((start["event"], end["event"], end["status"]), ("START", "END", "completed"))
        self.assertEqual({row["resource"] for row in (start, end)}, {"fc"})
        self.assertEqual(start["run_id"], end["run_id"])

    def test_completed_replay_closes_an_interrupted_start_only_after_verification(self):
        original = fc_restore_live.log_row

        def start_only(stream, invocation, restore_id, event, **fields):
            if event == "START":
                original(stream, invocation, restore_id, event, **fields)

        with self.fixture.server():
            with patch.object(fc_restore_live, "log_row", start_only):
                done = self.entry("--run")
            restore_id = done["restore_id"]
            start, = map(decode, self.log.read_bytes().splitlines())
            self.assertEqual(start["event"], "START")
            with patch.object(self.client, "call", side_effect=AssertionError("replay called Tools")):
                self.assertEqual(self.entry("--run"), done)
            rows = list(map(decode, self.log.read_bytes().splitlines()))
            self.assertEqual([(row["event"], row.get("status")) for row in rows],
                             [("START", None), ("END", "completed")])
            self.assertEqual(rows[0]["run_id"], rows[1]["run_id"])

            # An edited observation is not MAIN's record, even beside authentic signed releases.
            edited = {**done, "restored": {**done["restored"], "value": "0" * 64}}
            write_record(self.root / "result.json", edited, replace=True)
            tampered = self.entry("--run")
            self.assertEqual((tampered["code"], tampered["reason"]), ("C7_RECONCILIATION_REQUIRED", "InvalidSignature"))
            self.assertEqual(len(self.log.read_bytes().splitlines()), 2)
            write_record(self.root / "result.json", done, replace=True)

            published = self.fixture.evidence / (done["readback"]["id"] + ".json")
            published.chmod(0o600)
            published.write_bytes(b"{}")
            published.chmod(0o400)
            altered = self.entry("--run")
            self.assertEqual(altered["code"], "EVIDENCE_CONFLICT")
            self.assertEqual(len(self.log.read_bytes().splitlines()), 2)
            self.assertEqual(self.status(restore_id)["outcome"], "completed")

    def test_diagnose_never_reports_an_unverified_completion(self):
        with self.fixture.server():
            done = self.entry("--run")
            edited = {**done, "restored": {**done["restored"], "value": "0" * 64}}
            write_record(self.root / "result.json", edited, replace=True)
            # A stored record that fails MAIN's verification is a blocked journal, not a completion.
            report = self.entry("--diagnose")
            self.assertEqual((report["status"], report["completed"]), ("blocked", False))
            self.assertEqual(report["next_action"]["command"], "reconcile_readonly")
            self.assertEqual(report["completion_error"], "InvalidSignature")
            self.assertEqual(report["required_changes"][0]["owner"], "MAIN")
            # Following the run's own refusal reaches the same blocked report and stops there.
            final = self.follows(self.entry("--run"))
            self.assertEqual((final["status"], final["next_command"]), ("blocked", None))
            self.assertEqual(self.fixture.total_charge(), 0)

    def test_bad_readback_through_the_entry_point_retires_custody_and_holds_at_tools(self):
        self.runtime.wrong_readback = True
        with self.fixture.server():
            reply = self.held()
            state = self.status(read_record(self.root / "identity.json")["restore_id"])
            self.assertEqual((reply["code"], reply["outcome"]), ("DISPATCH_PENDING", "held"))
            self.assertEqual(reply["transaction_id"], state["dispatch_transaction_id"])
            self.assertEqual(reply["next_command"], "/opt/c7-restore --diagnose")
            self.assertEqual((reply["reason"], reply["retry_after"]), ("DISPATCH_PENDING", None))
            self.assertEqual(state["outcome"], "dispatch_pending")
            self.assertGreater(self.fixture.total_charge(), 0)
            held_attempts = []
            for binding in (state["parent"], state["child"]):
                attempt = self.root / binding["attempt_id"]
                witness = read_record(attempt / "witness.json")
                verify_signature(witness, *self.main_key)
                self.assertEqual(witness["proof"]["kind"], "reaped")
                self.assertEqual(read_record(attempt / "terminal.json")["outcome"], "reaped")
                self.assertTrue(missing(attempt / "release.json"))
                self.assertFalse((self.fixture.runtime / binding["attempt_id"]).exists())
                held_attempts.append(binding["attempt_id"])
            old = self.root / state["old_child"]["attempt_id"]
            verify_signature(read_record(old / "release.json"), *self.client.tools_key)
            self.assertTrue((self.root / "effect.json").is_file())
            self.assertTrue(missing(self.root / "readback.json"))
            self.assertTrue(missing(self.root / "result.json"))
            self.assertEqual(read_record(self.root / "hold.json"),
                             {"restore_id": state["restore_id"], "outcome": "dispatch_pending",
                              "dispatch_transaction_id": state["dispatch_transaction_id"],
                              "code": "DISPATCH_PENDING"})
            end = list(map(decode, self.log.read_bytes().splitlines()))[-1]
            self.assertEqual((end["event"], end["status"], end["resource"]), ("END", "held", "fc"))

            # A replay neither dispatches again nor invents the missing independent readback.
            again = self.held()
            self.assertEqual(again["transaction_id"], reply["transaction_id"])
            self.assertEqual(self.status(state["restore_id"]), state)
            with patch.object(self.client, "_exchange", wraps=self.client._exchange) as exchange:
                report = self.entry("--diagnose")
                self.assertEqual([entry.args[1]["op"] for entry in exchange.call_args_list],
                                 ["identity", "restore-status"])
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["next_action"], {"command": "reconcile_readonly",
                                                 "args": {"transaction_id": state["dispatch_transaction_id"]}})
        self.assertEqual((report["tools_outcome"], report["held_attempts"]),
                         ("dispatch_pending", sorted(held_attempts)))
        self.assertEqual(report["dispatch_transaction_id"], state["dispatch_transaction_id"])
        self.assertEqual(report["required_changes"][0]["owner"], "Tools")
        self.assertEqual(self.runtime.launches, ["parent", "old", "replacement"])
        self.assertEqual(self.runtime.writes, ["parent", "old"])
        self.assertEqual(self.runtime.reaps, ["old", "replacement", "parent"])
        self.assertEqual(len(list(self.root.glob("*/launch-intent.json"))), 3)
        self.assertEqual(len(list(self.root.glob("*-dispatch.json"))), 1)

    def test_changed_disk_cancels_the_fence_and_releases_every_attempt(self):
        self.runtime.tamper_after_fence = True
        with self.fixture.server():
            failed = self.held()
            self.assertEqual(failed["code"], "RESTORE_DISK_UNVERIFIED")
            restore_id = read_record(self.root / "identity.json")["restore_id"]
            state = self.status(restore_id)
            self.assertEqual(state["outcome"], "canceled")
            self.assertEqual(self.fixture.total_charge(), 0)
            verify_signature(state["release_receipt"], *self.client.tools_key)
            self.assertEqual(state["release_receipt"]["attempt_id"], state["old_child"]["attempt_id"])
            for binding in (state["parent"], state["old_child"]):
                attempt = self.root / binding["attempt_id"]
                verify_signature(read_record(attempt / "witness.json"), *self.main_key)
                verify_signature(read_record(attempt / "release.json"), *self.client.tools_key)
            self.assertTrue(missing(self.root / "hold.json"))
            self.assertTrue(missing(self.root / "result.json"))
            report = self.entry("--diagnose")
        self.assertEqual((report["status"], report["next_command"]), ("terminal", None))
        self.assertEqual(report["required_changes"][0]["owner"], "MAIN")
        self.assertEqual(self.runtime.launches, ["parent", "old"])
        self.assertEqual(self.runtime.reaps, ["old", "parent"])

    def test_launch_that_never_started_releases_its_reservation_behind_a_witness(self):
        self.runtime.unstarted.add("old")
        with self.fixture.server():
            failed = self.held()
            self.assertEqual(failed["code"], "ISOLATION_UNVERIFIED")
            # No VMM ever ran for the old child. MAIN proves that from the empty leaf, so Tools
            # releases the reservation as it does for a reaped one, and no claim waits for a recovery.
            self.assertEqual(self.fixture.total_charge(), 0)
            for role, kind in (("parent", "reaped"), ("old", "never_started")):
                attempt = self.root / read_record(self.root / (role + "-grant.json"))["attempt_id"]
                witness = read_record(attempt / "witness.json")
                verify_signature(witness, *self.main_key)
                self.assertEqual(witness["proof"]["kind"], kind)
                terminal = read_record(attempt / "terminal.json")
                self.assertEqual((terminal["outcome"], terminal["witness_sha256"]), (kind, digest(witness)))
                verify_signature(read_record(attempt / "release.json"), *self.client.tools_key)
                self.assertTrue(missing(attempt / "custody-hold.json"))
            self.assertTrue(missing(self.root / "hold.json"))
            self.assertTrue(missing(self.root / (
                read_record(self.root / "identity.json")["restore_id"] + "-intent.json")))
            report = self.follows(failed)
            self.assertEqual((report["status"], report["next_command"]), ("terminal", None))
        self.assertEqual(self.runtime.launches, ["parent", "old"])
        self.assertEqual(self.runtime.reaps, ["old", "parent"])

    def test_replacement_that_never_started_leaves_a_signed_witness_with_the_hold(self):
        self.runtime.unstarted.add("replacement")
        with self.fixture.server():
            reply = self.held()
            self.assertEqual(reply["code"], "ISOLATION_UNVERIFIED")
            restore_id = read_record(self.root / "identity.json")["restore_id"]
            state = self.status(restore_id)
            # The transfer already happened, so Tools keeps both reservations. The custody it holds
            # is now proved: the replacement carries MAIN's witness that nothing was ever spawned.
            self.assertEqual(state["outcome"], "dispatch_pending")
            self.assertGreater(self.fixture.total_charge(), 0)
            for binding, kind in ((state["child"], "never_started"), (state["parent"], "reaped")):
                attempt = self.root / binding["attempt_id"]
                witness = read_record(attempt / "witness.json")
                verify_signature(witness, *self.main_key)
                self.assertEqual((witness["proof"]["kind"], read_record(attempt / "terminal.json")["outcome"]),
                                 (kind, kind))
                self.assertTrue(missing(attempt / "custody-hold.json"))
                self.assertTrue(missing(attempt / "release.json"))
            self.assertEqual(read_record(self.root / "hold.json")["code"], "ISOLATION_UNVERIFIED")
            old = self.root / state["old_child"]["attempt_id"]
            verify_signature(read_record(old / "release.json"), *self.client.tools_key)
            self.assertTrue(missing(self.root / "readback.json"))
            self.assertTrue(missing(self.root / "result.json"))
            report = self.follows(reply)
            self.assertEqual((report["status"], report["tools_outcome"], report["next_command"]),
                             ("blocked", "dispatch_pending", None))
            self.assertEqual(report["held_attempts"], sorted([state["child"]["attempt_id"],
                                                             state["parent"]["attempt_id"]]))
            self.assertEqual(report["required_changes"][0]["owner"], "Tools")
        self.assertEqual(self.runtime.launches, ["parent", "old", "replacement"])
        self.assertEqual(self.runtime.reaps, ["old", "replacement", "parent"])
        self.assertEqual(self.runtime.writes, ["parent", "old"])

    def test_unproved_old_custody_holds_the_fence_without_a_release(self):
        self.runtime.tamper_after_fence = True
        self.runtime.scope_survives = True
        with self.fixture.server():
            failed = self.held()
            self.assertEqual(failed["code"], "RESTORE_DISK_UNVERIFIED")
            restore_id = read_record(self.root / "identity.json")["restore_id"]
            state = self.status(restore_id)
            self.assertEqual(state["outcome"], "fenced")
            self.assertNotIn("release_receipt", state)
            self.assertGreater(self.fixture.total_charge(), 0)
            for binding in (state["parent"], state["old_child"]):
                attempt = self.root / binding["attempt_id"]
                witness = read_record(attempt / "witness.json")
                verify_signature(witness, *self.main_key)
                self.assertEqual(read_record(attempt / "terminal.json")["outcome"], "reaped")
                self.assertTrue(missing(attempt / "release.json"))
            old = self.root / state["old_child"]["attempt_id"]
            self.assertEqual(read_record(old / "custody-hold.json"),
                             {"reason": "RestoreRefused", "code": "CUSTODY_UNPROVED", "outcome": "held"})
            self.assertEqual(read_record(self.root / "hold.json")["outcome"], "fenced")
            self.assertTrue(missing(self.root / "result.json"))
            with patch.object(self.client, "_exchange", wraps=self.client._exchange) as exchange:
                report = self.entry("--diagnose")
                self.assertEqual([entry.args[1]["op"] for entry in exchange.call_args_list],
                                 ["identity", "restore-status"])
        self.assertEqual((report["status"], report["tools_outcome"]), ("blocked", "fenced"))
        self.assertEqual(report["next_action"], {"command": "diagnose_readonly", "args": {"scope": "this_record"}})
        self.assertEqual(report["held_attempts"], sorted([state["parent"]["attempt_id"],
                                                         state["old_child"]["attempt_id"]]))
        self.assertEqual(self.runtime.reaps, ["old", "parent"])

    def test_lost_authorization_holds_once_and_never_dispatches_twice(self):
        exchange = self.client._exchange
        transactions = []
        with self.fixture.server():
            def drop_first(frame, request):
                reply = exchange(frame, request)
                if request["op"] == "restore-authorize":
                    transactions.append(request["transaction_id"])
                    if len(transactions) == 1:
                        raise OutcomeUnknown(request["transaction_id"])
                return reply

            with patch.object(self.client, "_exchange", side_effect=drop_first):
                reply = self.held()
            restore_id = read_record(self.root / "identity.json")["restore_id"]
            state = self.status(restore_id)
            # Tools committed the authorization and replays it as passive state. No permit reached MAIN.
            self.assertEqual((reply["code"], reply["outcome"]), ("DISPATCH_PENDING", "held"))
            self.assertEqual(transactions, [transactions[0]] * 2)
            self.assertEqual(reply["transaction_id"], state["dispatch_transaction_id"])
            self.assertEqual(state["outcome"], "dispatch_pending")
            self.assertEqual(self.runtime.launches, ["parent", "old"])
            self.assertTrue(missing(self.root / "readback.json"))
            # The parent outlived the lost permit only inside this invocation. Production
            # custody retires it behind MAIN's signed witness; nothing is released without proof.
            attempt = self.root / state["parent"]["attempt_id"]
            verify_signature(read_record(attempt / "witness.json"), *self.main_key)
            self.assertEqual(read_record(attempt / "terminal.json")["outcome"], "reaped")
            self.assertTrue(missing(attempt / "release.json"))
            self.assertFalse((self.fixture.runtime / state["parent"]["attempt_id"]).exists())
            self.assertTrue(missing(self.root / state["child"]["attempt_id"]))
            self.assertEqual(self.runtime.reaps, ["old", "parent"])
            # This Tools pin admits no cancel after a transfer, so Tools keeps both reservations.
            self.assertGreater(self.fixture.total_charge(), 0)
            self.assertEqual(reply["next_command"], "/opt/c7-restore --diagnose")
            report = self.follows(reply)
            self.assertEqual((report["status"], report["tools_outcome"], report["next_command"]),
                             ("blocked", "dispatch_pending", None))
            self.assertEqual(report["held_attempts"], [state["parent"]["attempt_id"]])
            self.assertEqual(report["required_changes"][0]["owner"], "Tools")
            # A replay repeats the hold under the original dispatch identity and dispatches nothing.
            again = self.held()
            self.assertEqual(again["transaction_id"], reply["transaction_id"])
            self.assertEqual(self.status(restore_id), state)
            self.assertEqual(self.runtime.launches, ["parent", "old"])
        self.assertEqual(len(list(self.root.glob("*/launch-intent.json"))), 2)
        self.assertEqual(len(list(self.root.glob("*-dispatch.json"))), 1)

    def test_transient_failure_before_the_fence_ends_the_episode_without_a_stranded_claim(self):
        with self.fixture.server():
            with self.saturated("grant", role="-old"):
                first = self.held()
            self.assertEqual((first["code"], first["reason"]), ("SERVER_BUSY", "SERVER_BUSY"))
            # Custody was settled, so no live parent remains and a second run cannot replay this episode.
            self.assertEqual(first["next_command"], "/opt/c7-restore --diagnose")
            report = self.follows(first)
            self.assertEqual((report["status"], report["next_command"]), ("terminal", None))
            self.assertEqual(self.fixture.total_charge(), 0)
            self.assertEqual(self.runtime.launches, ["parent"])
            self.assertEqual(self.runtime.reaps, ["parent"])
            self.assertTrue(missing(self.root / "old-grant.json"))
            parent = read_record(self.root / "parent-grant.json")["attempt_id"]
            verify_signature(read_record(self.root / parent / "release.json"), *self.client.tools_key)
            self.assertTrue(missing(self.root / "hold.json"))

    def test_transient_failure_after_the_readback_resumes_the_same_transaction_to_completion(self):
        with self.fixture.server():
            with self.saturated("restore-settle"):
                first = self.held()
            restore_id = read_record(self.root / "identity.json")["restore_id"]
            state = self.status(restore_id)
            self.assertEqual(first["code"], "SERVER_BUSY")
            self.assertEqual(state["outcome"], "dispatch_pending")
            self.assertGreater(self.fixture.total_charge(), 0)
            # The dispatch transaction and its independent readback are durable. The next run
            # replays the settlement under that identity and dispatches nothing again.
            self.assertEqual(first["next_command"], "/opt/c7-restore --run")
            report = self.entry("--diagnose")
            self.assertEqual((report["status"], report["next_command"]), ("resumable", "/opt/c7-restore --run"))
            self.assertEqual((report["tools_outcome"], report["dispatch_transaction_id"]),
                             ("dispatch_pending", state["dispatch_transaction_id"]))
            done = self.entry("--run")
            self.assertEqual(done["outcome"], "completed")
            self.assertEqual(self.fixture.total_charge(), 0)
            self.assertEqual(self.status(restore_id)["outcome"], "completed")
            self.assertEqual(self.runtime.launches, ["parent", "old", "replacement"])
            self.assertEqual(self.runtime.writes, ["parent", "old"])
            self.assertEqual(self.runtime.reaps, ["old", "replacement", "parent"])
            self.assertEqual(self.entry("--diagnose")["status"], "completed")
            rows = list(map(decode, self.log.read_bytes().splitlines()))
            self.assertEqual([row["event"] for row in rows], ["START", "END", "START", "END"])
            self.assertEqual(rows[-1]["status"], "completed")
        verify_signature(done, *self.main_key)
        self.assertEqual(len(list(self.root.glob("*/launch-intent.json"))), 3)
        self.assertEqual(len(list(self.root.glob("*-dispatch.json"))), 1)
        self.assertEqual(len(list(self.root.glob("*/release.json"))), 3)

    def test_lost_settlement_reply_replays_one_durable_effect(self):
        episode = self.new_episode()
        exchange = self.client._exchange
        transactions = []
        with self.fixture.server():
            def drop_first(frame, request):
                reply = exchange(frame, request)
                if request["op"] == "restore-settle":
                    transactions.append(request["transaction_id"])
                    if len(transactions) == 1:
                        raise OutcomeUnknown(request["transaction_id"])
                return reply

            with patch.object(self.client, "_exchange", side_effect=drop_first):
                done = episode.run()
            self.assertEqual(done["outcome"], "completed")
            self.assertEqual(len(transactions), 2)
            self.assertEqual(transactions[0], transactions[1])
            self.assertEqual(self.fixture.total_charge(), 0)
            self.assertEqual(episode.run(), done)
        self.assertEqual(self.runtime.launches, ["parent", "old", "replacement"])
        self.assertEqual(self.runtime.writes, ["parent", "old"])

    def test_peer_pid_mismatch_refuses_before_grant(self):
        episode = self.new_episode()
        self.client.peer_pid = os.getpid() + 1
        with self.fixture.server():
            with self.assertRaises(RestoreRefused) as failed:
                episode.run()
            self.assertEqual(failed.exception.reply["code"], "FCBOOTL_UNAVAILABLE")
            self.assertEqual(self.fixture.total_charge(), 0)
        self.assertEqual(self.runtime.launches, [])

    def test_check_authenticates_current_tools_revision_and_signer(self):
        ready = self.fixture.service.identity()
        with self.fixture.server():
            with patch.object(self.client, "call", side_effect=AssertionError("check called a mutation")):
                self.assertEqual(self.entry("--check").get("service_revision"), TOOLS_TEST_REVISION)
            for changed in ({"revision": TOOLS_PIN}, {"signer": {**ready["signer"], "kid": "0" * 64}}):
                with self.subTest(changed=tuple(changed)), patch.object(
                        self.fixture.service, "identity", return_value={**ready, **changed}):
                    self.assertEqual(self.entry("--run")["code"], "TOOLS_NEXT_IDENTITY_UNVERIFIED")
                    self.assertEqual(self.entry("--check")["code"], "TOOLS_NEXT_IDENTITY_UNVERIFIED")
                    report = self.entry("--diagnose")
                    self.assertEqual((report["status"], report["tools_ready"], report["tools_blocker"]),
                                     ("blocked", False, "TOOLS_NEXT_IDENTITY_UNVERIFIED"))
                    self.assertFalse(self.root.exists())
                    self.assertEqual(self.log.read_bytes(), b"")
                    self.assertEqual(self.fixture.total_charge(), 0)

    def test_point_secret_stays_out_of_the_published_artifact(self):
        episode = self.new_episode()
        with self.fixture.server():
            episode.run()
            parent = episode.claims["parent"][0]
            seed = read_record(self.root / parent["attempt_id"] / "seed.json")["seed"]
            point = self.fixture.evidence / ("c7-" + episode.restore_id + ".disk")
            data = point.read_bytes()
        self.assertNotIn(bytes.fromhex(seed), data)
        self.assertNotIn(bytes.fromhex(point_nonce(bytes.fromhex(seed))), data)
        self.assertNotIn(bytes.fromhex(read_record(self.root / "baseline.json")["value"]), data)
        for path in self.fixture.evidence.iterdir():
            self.assertNotIn(seed.encode(), path.read_bytes())
        self.assertEqual(self.runtime.seeds, {role: seed for role in ("parent", "old", "replacement")})
        self.assertEqual(os.stat(self.root / parent["attempt_id"] / "seed.json").st_mode & 0o777, 0o400)

    ACTIVATED = 1_800_000_000.0

    def units(self, *identities):
        """systemd answers for the Tools unit. Each identity (main PID, invocation ID) is used in turn."""
        def run(command, **options):
            pid, invocation = identities[min(run.calls, len(identities) - 1)]
            run.calls += 1
            return subprocess.CompletedProcess(
                [], 0, f"MainPID={pid}\nActiveState=active\nInvocationID={invocation}\n")
        run.calls = 0
        return patch("fc_restore_live.subprocess.run", side_effect=run)

    def note(self, **changes):
        words = dict(part[:3:2] for part in (word.partition("=") for word in NOTE.format(
            socket=self.fixture.endpoint, invocation=INVOCATION).split()))
        return " ".join(f"{key}={value}" for key, value in {**words, **changes}.items() if value is not None)

    def test_preflight_absent_service_or_socket_refuses_without_a_request(self):
        with self.units((1, "0" * 32)), patch(
                "socket.socket.connect", side_effect=AssertionError("preflight connected")):
            with self.assertRaises(RestoreRefused) as failed:
                qualified_peer(Path(self.fixture.endpoint), self.log)
        self.assertEqual(failed.exception.reply["code"], "TOOLS_NEXT_NOT_READY")
        with self.units((os.getpid(), INVOCATION)):
            with self.assertRaises(RestoreRefused) as failed:
                qualified_peer(Path(self.fixture.endpoint), self.log)
        self.assertEqual(failed.exception.reply["code"], "TOOLS_NEXT_NOT_READY")
        self.assertEqual(self.log.read_bytes(), b"")

    def test_ready_note_binds_the_running_invocation_without_a_request(self):
        original = canonical({"event": "READY", "front": "Tools", "what": "vp-fcbootl-next", "rc": 0,
                              "note": self.note()}) + b"\n"
        self.log.write_bytes(original)
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)) as systemd, patch(
                "socket.socket.connect", side_effect=AssertionError("preflight connected")):
            self.assertEqual(qualified_peer(Path(self.fixture.endpoint), self.log), os.getpid())
            self.assertEqual([call.args[0][0] for call in systemd.call_args_list],
                             ["systemctl"] * 2)
            self.assertEqual(self.fixture.total_charge(), 0)
        self.assertEqual(self.log.read_bytes(), original)

    def test_ready_note_of_an_earlier_invocation_is_refused_at_the_same_pin(self):
        # Tools restarted at the pinned revision. Its previous note still names this pin.
        self.log.write_bytes(canonical({"event": "READY", "front": "Tools", "rc": 0,
                                        "note": self.note(invocation="b" * 32)}) + b"\n")
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)):
            with self.assertRaises(RestoreRefused) as failed:
                qualified_peer(Path(self.fixture.endpoint), self.log)
        self.assertEqual(failed.exception.reply["code"], "TOOLS_NEXT_READY_UNBOUND")

    def test_restart_during_the_ledger_read_is_refused(self):
        self.log.write_bytes(canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n")
        with self.fixture.server(), self.units((os.getpid(), INVOCATION), (os.getpid() + 1, "c" * 32)):
            with self.assertRaises(RestoreRefused) as failed:
                qualified_peer(Path(self.fixture.endpoint), self.log)
        self.assertEqual(failed.exception.reply["code"], "TOOLS_NEXT_INVOCATION_CHANGED")

    def test_entry_points_reject_restart_after_peer_qualification(self):
        row = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        self.log.write_bytes(row)
        active = os.getpid(), INVOCATION
        replacement = os.getpid(), "c" * 32
        original_scan = fc_restore_live.unfinished

        with self.fixture.server(), self.units(active):
            self.assertEqual(self.entry("--check", real_peer=True)["code"], "C7_PREFLIGHT_OK")

        for mode in ("--check", "--run"):
            with self.subTest(mode=mode):
                current = active

                def current_service():
                    return current

                def scan(stream, restore_id, matches_ready):
                    nonlocal current
                    # Check has a shared ledger scan. Run must survive the final scan under the write lock.
                    if mode == "--check" or stream.writable():
                        current = replacement
                    yield from original_scan(stream, restore_id, matches_ready)

                with self.fixture.server(), patch.object(fc_restore_live, "service", current_service), \
                        patch.object(fc_restore_live, "unfinished", side_effect=scan), \
                        patch.object(Episode, "run", return_value={"code": "FIXTURE_REACHED_DISPATCH"}) as dispatch:
                    report = self.entry(mode, real_peer=True)
                self.assertEqual(report["code"], "TOOLS_NEXT_INVOCATION_CHANGED", report)
                self.assertEqual((report["reason"], report["retry_after"]),
                                 ("TOOLS_NEXT_INVOCATION_CHANGED", None))
                self.assertEqual(report["next_command"], "/opt/c7-restore --diagnose" if mode == "--run" else None)
                self.assertEqual(self.log.read_bytes(), row)
                dispatch.assert_not_called()

    def test_entry_points_require_ready_in_the_final_ledger_scan(self):
        ready = {"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}
        stale = canonical({**ready, "note": self.note(invocation="b" * 32)}) + b"\n"
        ledger_file = fc_restore_live.ledger_file

        for mode in ("--check", "--run"):
            with self.subTest(mode=mode):
                self.log.write_bytes(canonical(ready) + b"\n")
                scans = 0

                @contextmanager
                def open_ledger(path, write=False):
                    nonlocal scans
                    if (mode == "--check" and scans == 1) or write:
                        self.log.write_bytes(stale)
                    scans += 1
                    with ledger_file(path, write=write) as stream:
                        yield stream

                with self.fixture.server(), self.units((os.getpid(), INVOCATION)), \
                        patch.object(fc_restore_live, "ledger_file", side_effect=open_ledger), \
                        patch.object(Episode, "run", return_value={"code": "FIXTURE_REACHED_DISPATCH"}) as dispatch:
                    report = self.entry(mode, real_peer=True)

                self.assertEqual(report["code"], "TOOLS_NEXT_READY_UNBOUND", report)
                self.assertEqual((report["reason"], report["retry_after"]), ("TOOLS_NEXT_READY_UNBOUND", None))
                self.assertEqual(report["next_command"], "/opt/c7-restore --diagnose" if mode == "--run" else None)
                self.assertEqual(self.log.read_bytes(), stale)
                dispatch.assert_not_called()

    def test_diagnosis_requires_current_peer_in_final_ledger_scan(self):
        ready = {"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}
        original = canonical(ready) + b"\n"
        stale = canonical({**ready, "note": self.note(invocation="b" * 32)}) + b"\n"
        ledger_file = fc_restore_live.ledger_file
        active = os.getpid(), INVOCATION

        self.log.write_bytes(original)
        with self.fixture.server(), self.units(active):
            report = self.entry("--diagnose", real_peer=True)
        self.assertEqual((report["status"], report["next_command"]), ("ready", "/opt/c7-restore --run"))

        for expected in ("TOOLS_NEXT_READY_UNBOUND", "TOOLS_NEXT_INVOCATION_CHANGED"):
            with self.subTest(expected=expected):
                self.log.write_bytes(original)
                current = active
                scans = 0

                @contextmanager
                def open_ledger(path, write=False):
                    nonlocal scans, current
                    self.assertFalse(write)
                    if scans == 1:
                        if expected == "TOOLS_NEXT_READY_UNBOUND":
                            self.log.write_bytes(stale)
                        else:
                            current = os.getpid(), "b" * 32
                    scans += 1
                    with ledger_file(path, write=write) as stream:
                        yield stream

                with self.fixture.server(), patch.object(fc_restore_live, "service", side_effect=lambda: current), \
                        patch.object(fc_restore_live, "ledger_file", side_effect=open_ledger):
                    report = self.entry("--diagnose", real_peer=True)
                self.assertEqual((report["status"], report.get("tools_blocker"), report["tools_ready"]),
                                 ("blocked", expected, False), report)
                self.assertEqual((report["reason"], report["retry_after"]), (expected, None))
                self.assertEqual(report["next_action"], {"command": "diagnose_readonly",
                                                         "args": {"scope": "this_record"}})
                self.assertEqual(shlex.split(report["next_command"])[-1], "--diagnose-readonly=this_record")
                self.assertEqual(self.log.read_bytes(), stale if current == active else original)

    def test_diagnosis_requalifies_tools_after_reading_restore_status(self):
        active = os.getpid(), INVOCATION
        replacement = os.getpid(), "b" * 32
        ready = {"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}
        initial = canonical(ready) + b"\n"
        superseded = canonical({**ready, "note": self.note(invocation=replacement[1])}) + b"\n"
        self.log.write_bytes(initial)
        read_status = Episode.status

        with self.fixture.server():
            with self.saturated("restore-settle"):
                self.assertEqual(self.held()["code"], "SERVER_BUSY")
            for status in ("resumable", "completed"):
                if status == "completed":
                    self.assertEqual(self.entry("--run")["outcome"], "completed")
                original = self.log.read_bytes()
                with self.units(active):
                    report = self.entry("--diagnose", real_peer=True)
                self.assertEqual((report["status"], report["next_command"]), (status, "/opt/c7-restore --run"))
                for reason, ledger_after, service_after in (
                    ("TOOLS_NEXT_READY_UNBOUND", superseded + original[len(initial):], active),
                    ("TOOLS_NEXT_INVOCATION_CHANGED", original, replacement),
                ):
                    with self.subTest(status=status, reason=reason):
                        self.log.write_bytes(original)
                        current = active

                        def change_after_reply(episode):
                            nonlocal current
                            state = read_status(episode)
                            self.log.write_bytes(ledger_after)
                            current = service_after
                            return state

                        with patch.object(fc_restore_live, "service", side_effect=lambda: current), \
                                patch.object(Episode, "status", autospec=True, side_effect=change_after_reply):
                            report = self.entry("--diagnose", real_peer=True)
                        self.assertEqual(self.log.read_bytes(), ledger_after)
                        self.log.write_bytes(original)
                        self.assertEqual((report["status"], report["reason"], report["retry_after"]),
                                         ("blocked", reason, None), report)
                        self.assertFalse(report["tools_ready"])
                        self.assertFalse(report["completed"])
                        self.assertNotIn("service_revision", report)
                        transaction_id = report["dispatch_transaction_id"]
                        self.assertIsNotNone(transaction_id)
                        self.assertEqual(report["next_action"], {"command": "reconcile_readonly",
                                                                 "args": {"transaction_id": transaction_id}})
                        self.assertEqual(shlex.split(report["next_command"])[-1],
                                         f"--reconcile-readonly=transaction_id:{transaction_id}")

    def test_ready_note_needs_success_the_unit_the_socket_and_the_pin(self):
        socket = Path("/run/user/1000/viewpoint-tools/fcbootl-next.sock")
        active = (os.getpid(), INVOCATION)
        ready = {"event": "READY", "front": "Tools", "rc": 0,
                 "note": NOTE.format(socket=socket, invocation=INVOCATION)}
        self.assertTrue(ready_record(ready, socket, active))
        for changed in ({**ready, "rc": 1}, {**ready, "rc": False}, {**ready, "rc": "0"},
                        {**ready, "front": "tools"}, {**ready, "event": "START"},
                        {**ready, "note": {"socket": str(socket)}}):
            self.assertFalse(ready_record(changed, socket, active), changed)
        for field, value in (("pin", "0" * 40), ("unit", "vp-fcbootl"), ("invocation", "d" * 32),
                             ("socket", "/run/user/1000/viewpoint-tools/fcbootl.sock")):
            note = dict(part[:3:2] for part in (word.partition("=") for word in ready["note"].split()))
            changed = " ".join(f"{key}={item}" for key, item in {**note, field: value}.items())
            self.assertFalse(ready_record({**ready, "note": changed}, socket, active), field)
        # A repeated token with another value never counts, whichever one comes last.
        twice = ready["note"] + " pin=" + "0" * 40
        self.assertFalse(ready_record({**ready, "note": twice}, socket, active))
        # An explicit token decides even when the row carries no time at all.
        self.assertTrue(ready_record({**ready, "note": ready["note"]}, socket, active))
        self.assertFalse(ready_record({**ready, "note": ready["note"]}, socket,
                                      (os.getpid(), "e" * 32)))

    def test_unparsable_scoped_ledger_row_refuses(self):
        self.log.write_bytes(b'{"event":"READY","front":"Tools","note":"fcbootl-next\n')
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)):
            with self.assertRaises(RestoreRefused) as failed:
                qualified_peer(Path(self.fixture.endpoint), self.log)
        self.assertEqual(failed.exception.reply["code"], "LIVE_LINES_INVALID")

    def test_invocationless_ready_in_the_activation_second_is_ambiguous(self):
        # The two invocations can publish the exact same timestamp at producer precision.
        socket = Path(self.fixture.endpoint)
        row = {"at": stamp(self.ACTIVATED), "event": "READY", "front": "Tools", "rc": 0,
               "note": self.note(invocation=None)}
        current = {**row, "note": self.note()}
        with self.fixture.server(), patch("socket.socket.connect", side_effect=AssertionError("preflight connected")):
            with self.units((os.getpid(), INVOCATION)):
                for at in (row["at"], stamp(self.ACTIVATED + 40)):
                    self.log.write_bytes(json.dumps({**row, "at": at}).encode() + b"\n")
                    with self.assertRaises(RestoreRefused) as failed:
                        qualified_peer(socket, self.log)
                    self.assertEqual(failed.exception.reply["code"], "TOOLS_NEXT_READY_UNBOUND")
                self.log.write_bytes(json.dumps(current).encode() + b"\n")
                self.assertEqual(qualified_peer(socket, self.log), os.getpid())
            with self.units((os.getpid(), "b" * 32)), self.assertRaises(RestoreRefused) as failed:
                qualified_peer(socket, self.log)
            self.assertEqual(failed.exception.reply["code"], "TOOLS_NEXT_READY_UNBOUND")

    def test_oversized_unrelated_records_cannot_mask_a_qualified_ready(self):
        ready = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        foreign = json.dumps({"detail": {"payload": 'escaped " text ' + "x" * (1 << 20), "resource": "fc",
                                         "note": self.note()},
                              "resource": "vm-desk:other", "front": "Tools", "event": "READY",
                              "note": "unit=vp-qemu-desk"}).encode() + b"\n"
        long_note = json.dumps({"front": "Tools", "event": "READY",
                                "note": "unit=vp-qemu-desk " + "x" * (1 << 20)}).encode() + b"\n"
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)), patch(
                "socket.socket.connect", side_effect=AssertionError("preflight connected")):
            for row in (foreign, long_note):
                for ledger in (row + ready, ready + row):
                    self.log.write_bytes(ledger)
                    self.assertEqual(qualified_peer(Path(self.fixture.endpoint), self.log), os.getpid())
                    self.assertEqual(self.log.read_bytes(), ledger)

    def test_oversized_foreign_ledger_requires_a_complete_json_object(self):
        ready = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        foreign = b'{"detail":"' + b"x" * (1 << 20) + b'","resource":"vm-desk:other"}'
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)):
            with self.subTest(record="complete at EOF"):
                self.log.write_bytes(ready + foreign)
                self.assertEqual(qualified_peer(Path(self.fixture.endpoint), self.log), os.getpid())
            malformed = {
                "missing comma": foreign.replace(b',"resource"', b'"resource"'),
                "truncated": foreign[:-2],
                "duplicate scope": foreign[:-1] + b',"res\\u006furce":"gpu"}',
                "trailing comma": foreign[:-1] + b',"detail2":[true,]}',
                "bad escape": foreign.replace(b'","resource"', b'\\q","resource"'),
            }
            for defect, row in malformed.items():
                for ready_first, ledger in ((False, row + b"\n" + ready), (True, ready + row)):
                    with self.subTest(defect=defect, ready_first=ready_first):
                        self.log.write_bytes(ledger)
                        with self.assertRaisesRegex(RestoreRefused, "LIVE_LINES_INVALID"):
                            qualified_peer(Path(self.fixture.endpoint), self.log)
                        self.assertEqual(self.log.read_bytes(), ledger)

    def test_open_firecracker_front_blocks_start_without_appending(self):
        record = {"front": "Tools", "event": "LIVE_START", "resource": "fc", "what": "other", "run": "other-run"}
        original = canonical(record) + b"\n"
        self.log.write_bytes(original)
        with self.fixture.server(), patch.object(self.client, "call", side_effect=AssertionError("unexpected mutation")):
            self.assertEqual(self.entry("--check")["code"], "LIVE_FRONT_BUSY")
            diagnosis = self.entry("--diagnose")
            self.assertEqual((diagnosis["status"], diagnosis["ledger_blocker"]), ("blocked", "LIVE_FRONT_BUSY"))
            self.assertEqual(self.entry("--run")["code"], "LIVE_FRONT_BUSY")
        self.assertEqual(self.log.read_bytes(), original)
        self.assertEqual(self.runtime.launches, [])

    def test_run_preserves_an_existing_dispatch_if_the_identity_disappears(self):
        self.root.mkdir(mode=0o700)
        restore_id = "a" * 32
        dispatch = self.record_dispatch(restore_id)
        original = dispatch.read_bytes()
        with self.fixture.server(), patch.object(self.client, "call", side_effect=AssertionError("unexpected mutation")):
            checked = self.entry("--check")
            run = self.entry("--run")
        self.assertEqual(list(self.root.iterdir()), [dispatch])
        self.assertEqual(dispatch.read_bytes(), original)
        self.assertEqual(self.log.read_bytes(), b"")
        self.assertEqual(self.runtime.launches, [])
        self.assertEqual((checked["code"], run["code"]), ("OWNER_JOURNAL_UNVERIFIED", "OWNER_JOURNAL_UNVERIFIED"))

    def record_dispatch(self, restore_id):
        child = {"host_id": "fixture-host", "boot_id": "11111111-1111-1111-1111-111111111111",
                 "slot_id": "slot", "lease_id": "lease", "epoch": 1, "attempt_id": "replacement"}
        body = {"restore_id": restore_id, "child": child, "channel_sha256": "c" * 64}
        path = self.root / (restore_id + "-dispatch.json")
        write_record(path, {"transaction_id": digest(["vp.restore_owner/v1", "restore-authorize", body])[:32],
                            "body": body})
        return path

    def test_diagnosis_rejects_a_damaged_retirement_receipt(self):
        self.runtime.unstarted.add("old")
        with self.fixture.server():
            self.assertEqual(self.held()["code"], "ISOLATION_UNVERIFIED")
            self.assertEqual(self.entry("--diagnose")["status"], "terminal")
            grant = read_record(self.root / "old-grant.json")
            release = self.root / grant["attempt_id"] / "release.json"
            document = read_record(release)
            write_record(release, {**document, "ram_released_bytes": 0}, replace=True)
            damaged = release.read_bytes()
            report = self.entry("--diagnose")
            self.assertEqual(report["status"], "blocked")
            self.assertIn("journal_error", report)
            self.assertEqual(release.read_bytes(), damaged)
            self.assertEqual(self.fixture.total_charge(), 0)

    def test_diagnosis_reconciles_a_surviving_dispatch_before_reporting_retirement(self):
        self.runtime.unstarted.add("old")
        with self.fixture.server():
            self.assertEqual(self.held()["code"], "ISOLATION_UNVERIFIED")
            self.assertEqual(self.entry("--diagnose")["status"], "terminal")
            dispatch = self.record_dispatch(read_record(self.root / "identity.json")["restore_id"])
            original = dispatch.read_bytes()
            with patch.object(self.client, "call", wraps=self.client.call) as call:
                report = self.entry("--diagnose")
            self.assertNotEqual(report["status"], "terminal")
            self.assertEqual(report["dispatch_transaction_id"], read_record(dispatch)["transaction_id"])
            self.assertEqual([entry.args[0] for entry in call.call_args_list], ["restore-status"])
            self.assertEqual(dispatch.read_bytes(), original)
            mode = shlex.split(report["next_command"])[-1]
            reconciled = self.entry(mode)
            self.assertEqual(reconciled["reconciliation_binding"], report["next_action"]["args"])
            self.assertIsNone(reconciled["next_command"])
            wrong = self.entry("--reconcile-readonly=transaction_id:" + "0" * 32)
            self.assertEqual(wrong["code"], "C7_RECONCILIATION_BINDING_UNVERIFIED")
            self.assertEqual(dispatch.read_bytes(), original)

    def test_oversized_deep_foreign_row_is_validated_to_eof(self):
        depth = 16384
        ready = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        nested = b'{"detail":' + b"[{\"x\":" * depth + b'0' + b"}]" * depth + b',"resource":"other"}'
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)), patch.object(
                fc_restore_live, "MAX_LIVE_LINE_BYTES", 256):
            for ledger in (ready + nested, nested + b"\n" + ready):
                self.log.write_bytes(ledger)
                self.assertEqual(qualified_peer(Path(self.fixture.endpoint), self.log), os.getpid())
            self.log.write_bytes(ready + nested[:-1])
            with self.assertRaisesRegex(RestoreRefused, "LIVE_LINES_INVALID"):
                qualified_peer(Path(self.fixture.endpoint), self.log)

    def test_many_unmatched_starts_have_bounded_python_memory(self):
        count = 40000
        row = b'{"front":"Tools","event":"LIVE_START","resource":"fc","what":"other","run":"%d"}\n'
        with self.log.open("wb") as stream:
            for run in range(count):
                stream.write(row % run)
        tracemalloc.start()
        try:
            with self.log.open("rb") as stream, self.assertRaisesRegex(RestoreRefused, "LIVE_FRONT_BUSY"):
                list(fc_restore_live.unfinished(stream, None))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 4 << 20, f"peak Python allocation: {peak} bytes for {count} open runs")

    def test_a_ready_row_cannot_mask_later_unreadable_ledger_evidence(self):
        ready = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        nested = b'{"resource":"fc","detail":' + b"[" * 20000 + b"0" + b"]" * 20000 + b"}\n"
        oversized = b'{"resource":"fc","detail":"' + b"x" * (1 << 20) + b'"}\n'
        escaped = b'{"detail":"' + b"x" * (1 << 20) + b'","resource":"\\u0066\\u0063"}\n'
        ready_oversized = ready[:-2] + b',"detail":"' + b"x" * (1 << 20) + b'"}\n'
        split = b'{"front":"Tools","event":"READY","note":"unit='
        split += b"x" * ((1 << 20) - len(split)) + b'\\u0066cbootl-next"}\n'
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)), patch(
                "socket.socket.connect", side_effect=AssertionError("preflight connected")):
            for row in (nested, oversized, escaped, ready_oversized, split):
                for ledger in (row + ready, ready + row):
                    with self.subTest(nested=row is nested, ready_first=ledger.startswith(ready)):
                        self.log.write_bytes(ledger)
                        with self.assertRaises(RestoreRefused) as failed:
                            qualified_peer(Path(self.fixture.endpoint), self.log)
                        self.assertEqual(failed.exception.reply["code"], "LIVE_LINES_INVALID")
                        self.assertEqual(self.log.read_bytes(), ledger)

    def test_refusal_next_command_never_repeats_a_permanent_refusal(self):
        args = Namespace(check=False, run=False, diagnose=False, launcher=Path("/opt/c7-restore"))
        blocked = {"status": "blocked", "required_changes": [{"owner": "Tools", "evidence": "reconcile"}]}
        resumable = {"status": "resumable", "required_changes": []}
        ready = {"status": "ready", "required_changes": []}
        tx = secrets.token_hex(16)
        held = refusal(RestoreRefused("DISPATCH_PENDING", outcome="held", transaction_id=tx), args, blocked)
        self.assertEqual((held["code"], held["reason"], held["retry_after"], held["next_command"]),
                         ("DISPATCH_PENDING", "DISPATCH_PENDING", None, "/opt/c7-restore --diagnose"))
        self.assertEqual(held["required_changes"], blocked["required_changes"])
        # A transient refusal names --run only while the journal can resume the episode.
        unknown = refusal(RestoreRefused("OUTCOME_UNKNOWN", outcome="unknown", transaction_id=tx), args, resumable)
        self.assertEqual((unknown["next_command"], unknown["transaction_id"]), ("/opt/c7-restore --run", tx))
        self.assertEqual(unknown["retry_after"], fc_restore_live.BUSY_BUDGET)
        busy = RestoreRefused("SERVER_BUSY")
        for value in (None, 0, -1, True, "1", float("inf"), float("nan")):
            with self.subTest(retry_after=value):
                busy.reply["retry_after"] = value
                delayed = refusal(busy, args, ready)
                self.assertEqual((delayed["next_command"], delayed["retry_after"]),
                                 ("/opt/c7-restore --run", fc_restore_live.BUSY_BUDGET))
        busy.reply["retry_after"] = 1.5
        self.assertEqual(refusal(busy, args, ready)["retry_after"], 1.5)
        for spent in (blocked, {"status": "terminal", "required_changes": []},
                      {"status": "interrupted", "required_changes": []}):
            self.assertEqual(refusal(RestoreRefused("SERVER_BUSY"), args, spent)["next_command"],
                             "/opt/c7-restore --diagnose")
        vanished = refusal(OSError("journal vanished"), args, blocked)
        self.assertEqual((vanished["code"], vanished["reason"]), ("C7_RECONCILIATION_REQUIRED", "OSError"))
        self.assertTrue(vanished["next_command"].endswith(" --diagnose"))
        # A failure the journal cannot explain names no command, only the front that must act.
        unexplained = refusal(RestoreRefused("LIVE_LINES_INVALID"), args, ready)
        self.assertEqual((unexplained["next_command"], unexplained["required_changes"][0]["owner"]), (None, "MAIN"))
        self.assertEqual(refusal(RestoreRefused("OUTCOME_UNKNOWN"), args, {"status": "unavailable",
                                                                          "required_changes": []})["next_command"], None)
        check = Namespace(check=True, run=False, diagnose=False, launcher=Path("/opt/c7-restore"))
        refused = refusal(RestoreRefused("TOOLS_NEXT_NOT_READY"), check, blocked)
        self.assertEqual((refused["next_command"], refused["retry_after"]), (None, None))
        self.assertEqual(refused["required_changes"][0]["owner"], "Tools")
        # Only a refusal that names a delay is worth repeating.
        later = RestoreRefused("SERVER_BUSY")
        later.reply["retry_after"] = 1.5
        self.assertEqual(refusal(later, check, ready)["next_command"], "/opt/c7-restore --check")

    def test_sealed_point_hides_guest_bytes_and_the_reset_token(self):
        workspace = self.root / "workspace"
        workspace.mkdir(parents=True)
        state, memory = self.root / "state", self.root / "memory"
        state.write_bytes(b"state")
        memory.write_bytes(b"ram contents")
        path = self.root / "checkpoint.disk"
        seed = "f" * 64
        pack_point(path, (state, memory), seed)
        data = path.read_bytes()
        manifest = {"disk_bytes": len(data), "disk_sha256": hash_bytes(data)}
        unpack_point(path, workspace, manifest, seed)
        self.assertEqual((workspace / "checkpoint.state").read_bytes(), state.read_bytes())
        self.assertEqual((workspace / "checkpoint.mem").read_bytes(), memory.read_bytes())
        for block in (b"state", b"ram contents", bytes.fromhex(seed), bytes.fromhex(point_nonce(bytes.fromhex(seed)))):
            self.assertNotIn(block, data)
        other = self.root / "other"
        other.mkdir()
        with self.assertRaisesRegex(ValueError, "ISOLATION_UNVERIFIED"):
            unpack_point(path, other, manifest, "e" * 64)
        self.assertEqual(list(other.iterdir()), [])
        altered = self.root / "altered.disk"
        altered.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        altered.chmod(0o400)
        with self.assertRaisesRegex(ValueError, "ISOLATION_UNVERIFIED"):
            unpack_point(altered, other, manifest, seed)
        # The first section had already verified. Its plaintext must not stay beside the VMM.
        self.assertEqual(list(other.iterdir()), [])
        # A failure after every section verified removes them all the same way.
        replaced = self.root / "replaced.disk"
        replaced.write_bytes(data)
        replaced.chmod(0o400)
        with self.assertRaisesRegex(ValueError, "ISOLATION_UNVERIFIED"):
            unpack_point(replaced, other, {**manifest, "disk_sha256": "0" * 64}, seed)
        self.assertEqual(list(other.iterdir()), [])
        sized = self.root / "sized.disk"
        sized.write_bytes(data)
        sized.chmod(0o400)
        with self.assertRaisesRegex(ValueError, "ISOLATION_UNVERIFIED"):
            unpack_point(sized, other, {**manifest, "disk_bytes": len(data) - 1}, seed)
        self.assertEqual(list(other.iterdir()), [])

    def test_diagnose_without_a_journal_authenticates_the_same_peer_as_check(self):
        row = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        self.log.write_bytes(row)
        with self.fixture.server():
            with self.units((os.getpid(), INVOCATION)), patch.object(
                    self.client, "_exchange", wraps=self.client._exchange) as exchange:
                report = self.entry("--diagnose", real_peer=True)
                checked = self.entry("--check", real_peer=True)
        self.assertEqual([entry.args[1]["op"] for entry in exchange.call_args_list], ["identity", "identity"])
        self.assertEqual(report["service_revision"], checked["service_revision"])
        self.assertEqual((report["status"], report["next_command"]), ("ready", "/opt/c7-restore --run"))
        self.assertEqual(report["tools_ready"], True)
        self.assertEqual(report["required_changes"], [])
        self.assertFalse(self.root.exists())
        self.assertEqual(self.log.read_bytes(), row)

    def test_orphaned_readback_refuses_before_run_and_preserves_evidence(self):
        row = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        self.log.write_bytes(row)
        self.root.mkdir(mode=0o700)
        identity = self.root / "identity.json"
        restore_id = "a" * 32
        write_record(identity, {"restore_id": restore_id})
        readback = self.root / "readback.json"
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)):
            fresh = self.entry("--diagnose", real_peer=True)
            self.assertEqual((fresh["status"], fresh["next_command"]), ("ready", "/opt/c7-restore --run"), fresh)
            write_record(readback, {"schema": "vp.restore_effect/v1", "restore_id": restore_id,
                                    "dispatch_transaction_id": "b" * 32})
            records = {path.name: path.read_bytes() for path in self.root.iterdir()}
            with patch.object(Episode, "run", side_effect=AssertionError("orphaned readback reached execution")):
                with self.subTest(mode="--diagnose"):
                    report = self.entry("--diagnose", real_peer=True)
                    self.assertTrue(report["tools_ready"])
                    self.assertTrue(report["readback_present"])
                    self.assertEqual((report["status"], report["reason"], report["retry_after"]),
                                     ("blocked", "OWNER_JOURNAL_UNVERIFIED", None))
                    self.assertEqual(report["next_action"], {"command": "diagnose_readonly",
                                                            "args": {"scope": "this_record"}})
                    scoped = shlex.split(report["next_command"])[-1]
                    self.assertEqual(scoped, "--diagnose-readonly=this_record")
                    final = self.entry(scoped, real_peer=True)
                    self.assertEqual((final["status"], final["next_command"]), ("blocked", None))
                for mode in ("--check", "--run"):
                    with self.subTest(mode=mode):
                        report = self.entry(mode, real_peer=True)
                        self.assertEqual((report["code"], report["reason"], report["retry_after"]),
                                         ("OWNER_JOURNAL_UNVERIFIED", "OWNER_JOURNAL_UNVERIFIED", None))
                        self.assertEqual(report["next_command"],
                                         "/opt/c7-restore --diagnose" if mode == "--run" else None)
        self.assertEqual({path.name: path.read_bytes() for path in self.root.iterdir()}, records)
        self.assertEqual(self.log.read_bytes(), row)
        self.assertEqual(self.runtime.launches, [])

    def test_diagnose_names_broken_provisioning_instead_of_ready(self):
        absent = RestoreRefused("C7_PROVISIONING_ABSENT")
        with self.fixture.server():
            with patch.object(self.client, "_exchange", side_effect=AssertionError("provisioning contacted Tools")):
                first = self.entry("--run", provision=absent)
                report = self.entry("--diagnose", provision=absent)
                final = self.follows(report, provision=absent)
        self.assertEqual((first["code"], first["next_command"]), ("C7_PROVISIONING_ABSENT", "/opt/c7-restore --diagnose"))
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["next_action"], {"command": "diagnose_readonly", "args": {"scope": "this_record"}})
        self.assertEqual(report["provisioning_blocker"], "C7_PROVISIONING_ABSENT")
        self.assertEqual(report["required_changes"][0]["owner"], "MAIN")
        self.assertIsNone(final["next_command"])
        self.assertFalse(self.root.exists())

    def test_diagnose_reports_an_unready_tools_and_broken_provisioning_together(self):
        report = self.entry("--diagnose", peer=RestoreRefused("TOOLS_NEXT_NOT_READY"),
                            provision=RestoreRefused("C7_PROVISIONING_ABSENT"))
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["next_action"], {"command": "diagnose_readonly", "args": {"scope": "this_record"}})
        self.assertEqual([change["owner"] for change in report["required_changes"]], ["Tools", "MAIN"])

    def test_malformed_ledger_names_main_repair_without_claiming_tools_is_unready(self):
        ready = canonical({"event": "READY", "front": "Tools", "rc": 0, "note": self.note()}) + b"\n"
        foreign = b'{"note":"' + b"x" * fc_restore_live.MAX_LIVE_LINE_BYTES + b'"}\n'
        malformed = ready + foreign + b'{"front":"MAIN" "resource":"fc"}\n'
        self.log.write_bytes(malformed)
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)), patch.object(
                self.client, "_exchange") as exchange:
            absent = RestoreRefused("C7_PROVISIONING_ABSENT")
            check = self.entry("--check", provision=absent, real_peer=True)
            report = self.entry("--diagnose", provision=absent, real_peer=True)
            exchange.assert_not_called()

        self.assertEqual((check["code"], check["reason"], check["retry_after"], check["next_command"]),
                         ("LIVE_LINES_INVALID", "LIVE_LINES_INVALID", None, None))
        self.assertEqual((report["status"], report["ledger_blocker"], report["provisioning_blocker"]),
                         ("blocked", "LIVE_LINES_INVALID", "C7_PROVISIONING_ABSENT"))
        self.assertFalse(report["tools_ready"])
        self.assertNotIn("tools_blocker", report)
        self.assertEqual(check.get("ledger_line"), 3, check)
        self.assertEqual(report.get("ledger_line"), 3, report)
        self.assertEqual(check["required_changes"], report["required_changes"])
        self.assertCountEqual(report["required_changes"], [
            {"owner": "MAIN", "evidence": fc_restore_live.DRIVER_EVIDENCE["LIVE_LINES_INVALID"]},
            {"owner": "MAIN", "evidence": fc_restore_live.PROVISIONING_EVIDENCE.format("C7_PROVISIONING_ABSENT")},
        ])
        self.assertEqual(self.log.read_bytes(), malformed)
        self.assertFalse(self.root.exists())

    def test_missing_ledger_names_main_repair_before_contacting_tools(self):
        self.log.unlink()
        with self.fixture.server(), self.units((os.getpid(), INVOCATION)), patch.object(
                self.client, "_exchange") as exchange:
            check = self.entry("--check", real_peer=True)
            report = self.entry("--diagnose", real_peer=True)
            exchange.assert_not_called()

        self.assertEqual((check["code"], check["reason"], check["retry_after"], check["next_command"]),
                         ("LIVE_LINES_SCAN_UNAVAILABLE", "LIVE_LINES_SCAN_UNAVAILABLE", None, None))
        self.assertEqual((report["status"], report["ledger_blocker"]),
                         ("blocked", "LIVE_LINES_SCAN_UNAVAILABLE"))
        self.assertFalse(report["tools_ready"])
        self.assertNotIn("tools_blocker", report)
        self.assertNotIn("ledger_line", report)
        self.assertEqual(check["required_changes"], report["required_changes"])
        self.assertEqual([change["owner"] for change in report["required_changes"]], ["MAIN"])
        self.assertFalse(self.log.exists())
        self.assertFalse(self.root.exists())

    def test_diagnose_surfaces_a_damaged_hold_journal_without_repairing_it(self):
        self.root.mkdir(mode=0o700)
        write_record(self.root / "identity.json", {"restore_id": "a" * 32})
        hold = self.root / "hold.json"
        raw = b'{"outcome":"transferred",'
        hold.write_bytes(raw)
        hold.chmod(0o600)
        report = self.entry("--diagnose", peer=RestoreRefused("TOOLS_NEXT_NOT_READY"))
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["next_action"], {"command": "diagnose_readonly", "args": {"scope": "this_record"}})
        self.assertIn("Expecting property name", report["journal_error"])
        self.assertEqual([change["owner"] for change in report["required_changes"]], ["Tools", "MAIN"])
        self.assertEqual(hold.read_bytes(), raw)

    def test_diagnose_distinguishes_absent_and_damaged_dispatch_records(self):
        self.root.mkdir(mode=0o700)
        restore_id = "a" * 32
        write_record(self.root / "identity.json", {"restore_id": restore_id})
        blocker = RestoreRefused("TOOLS_NEXT_NOT_READY")
        absent = self.entry("--diagnose", peer=blocker)
        self.assertIsNone(absent.get("journal_error"))
        dispatch = self.root / (restore_id + "-dispatch.json")
        hold = self.root / "hold.json"
        valid_hold = {"restore_id": restore_id, "outcome": "fenced", "code": "SERVER_BUSY",
                      "dispatch_transaction_id": None}
        for broken in ({"outcome": "unexpected"}, {"restore_id": "b" * 32}):
            write_record(hold, {**valid_hold, **broken}, replace=True)
            before = hold.read_bytes()
            report = self.entry("--diagnose", peer=blocker)
            self.assertEqual(report.get("journal_error"), "OWNER_JOURNAL_UNVERIFIED")
            self.assertEqual(report["tools_blocker"], "TOOLS_NEXT_NOT_READY")
            self.assertEqual(hold.read_bytes(), before)
        write_record(hold, valid_hold, replace=True)
        self.assertEqual(self.entry("--diagnose", peer=blocker)["tools_outcome"], "fenced")
        for tx in (None, ""):
            write_record(dispatch, {"transaction_id": tx, "body": {"restore_id": restore_id}}, replace=True)
            before = dispatch.read_bytes()
            report = self.entry("--diagnose", peer=blocker)
            self.assertEqual(report.get("journal_error"), "OWNER_JOURNAL_UNVERIFIED")
            self.assertEqual(report["tools_blocker"], "TOOLS_NEXT_NOT_READY")
            self.assertEqual(dispatch.read_bytes(), before)
        hold.unlink()
        child = {"host_id": "fixture-host", "boot_id": "11111111-1111-1111-1111-111111111111",
                 "slot_id": "slot", "lease_id": "lease", "epoch": 1, "attempt_id": "replacement"}
        body = {"restore_id": restore_id, "child": child, "channel_sha256": "c" * 64}
        transaction = digest(["vp.restore_owner/v1", "restore-authorize", body])[:32]
        write_record(dispatch, {"transaction_id": transaction, "body": body}, replace=True)
        before = dispatch.read_bytes()
        with self.fixture.server():
            report = self.entry("--diagnose")
        self.assertEqual((report["status"], report["dispatch_transaction_id"]), ("interrupted", transaction))
        self.assertEqual(dispatch.read_bytes(), before)
        claim = self.root / "replacement" / "claim.json"
        claim.parent.mkdir(mode=0o700)
        write_record(claim, {**child, "attempt_id": "different-attempt", "boot_owner": "local-user",
                             "create_request_sha256": body["channel_sha256"]})
        claim_bytes = claim.read_bytes()
        report = self.entry("--diagnose", peer=blocker)
        self.assertEqual(report.get("journal_error"), "OWNER_JOURNAL_UNVERIFIED")
        self.assertEqual(report["tools_blocker"], "TOOLS_NEXT_NOT_READY")
        self.assertEqual(claim.read_bytes(), claim_bytes)
        self.assertEqual(dispatch.read_bytes(), before)

    def test_check_refusal_names_who_must_change_and_never_repeats_itself(self):
        refused = self.entry("--check", peer=RestoreRefused("TOOLS_NEXT_NOT_READY"))
        self.assertEqual((refused["code"], refused["retry_after"], refused["next_command"]),
                         ("TOOLS_NEXT_NOT_READY", None, None))
        self.assertEqual(refused["required_changes"], [{"owner": "Tools", "evidence": TOOLS_READY_EVIDENCE}])
        unverified = self.entry("--check", provision=RestoreRefused("C7_SIGNER_UNVERIFIED"))
        self.assertEqual((unverified["code"], unverified["next_command"]), ("C7_SIGNER_UNVERIFIED", None))
        self.assertEqual(unverified["required_changes"][0]["owner"], "MAIN")


def missing(path):
    return not os.path.lexists(path)


def stamp(moment):
    """A ledger timestamp as Tools writes it: ISO 8601 with a numeric UTC offset."""
    return datetime.fromtimestamp(moment, timezone(timedelta(hours=1))).isoformat()


if __name__ == "__main__":
    unittest.main()
