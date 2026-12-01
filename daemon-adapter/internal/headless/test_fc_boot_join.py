"""Offline GB-JOIN controls and explicit replay of the accepted live R7 records."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace
import fcntl
from io import StringIO
import os
from pathlib import Path
import socket
from sqlite3 import OperationalError
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fc_boot import (BINDING, Boot, Contract, IsolationUnverified, Refusal, canonical, decode, digest, hash_bytes,
                     make_witness, selected, write_record)
from fc_boot_owner import TOOLS_SOCKET, live_markers, main, native_complete, read_record
from fc_boot_tier1 import CELL_IMAGE, NativeTier1, Tier1Policy, identity
from test_fc_boot import ToolsFixture, ticks


class DecisionJoinTest(unittest.TestCase):
    def prepare_join(self, claim_outcome="claimed"):
        from fc_boot_join import DecisionClaim, DecisionJoin

        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.contract = Contract(os.environ["FC_BOOT_CONTRACT_ROOT"])
        self.tools = ToolsFixture(self.contract)
        self.tools.boot_owner = self.tools.expected["principal_id"]
        self.keys = {role: (role, "fixture-" + role, key.public_key()) for role, key in self.tools.keys.items()}
        self.request = self.tools.create()
        self.attempt_id = self.request["grant"]["attempt_id"]
        self.attempt = self.root / self.attempt_id
        observer = {"run_id": "join-test", "cell_id": "join-cell", "block_id": "offline", "arm": "A"}
        self.boot = Boot(self.contract, self.tools, None, self.attempt, observer, self.keys,
                         self.tools.sign_witness, authority=TOOLS_SOCKET, psi_mode="shadow", accepted_ttl_ns=None)
        grant = self.request["grant"]
        self.boot.write("request.json", self.request)
        claim = self.tools.claim

        def tools_claim(call):
            reply = claim(call)
            self.assertEqual(reply["outcome"], "claimed")
            return {**reply, "outcome": claim_outcome}

        with patch.object(self.tools, "claim", side_effect=tools_claim):
            self.boot.claim(self.request, grant)
        proof = self.contract.schemas["reap_witness"].schema["examples"][0]["proof"]
        witness = make_witness(self.contract, grant, proof, {"id": "teardown", "sha256": "a" * 64},
                               str(time.monotonic_ns()), self.tools.sign_witness, self.keys["main"])
        write_record(self.attempt / "witness.json", witness)
        self.receipt = self.tools.release(witness)
        write_record(self.attempt / "release.json", self.receipt)
        bus = {"room_id": "room", "owner_principal": "owner", "binding_id": "binding", "binding_revision": 1,
               "seat_id": "seat", "fence": {"generation": 1, "holder_fence": "holder"}}
        self.decision = {**bus, "decision_id": "decision", "call_id": "call", "scope": "single_request",
                         "state": "handled", "expires_at": "2030-01-01T00:00:00Z",
                         "effective_request_sha256": digest({"operation": "sumsq", "n": 10})}
        self.claim = DecisionClaim(digest(self.decision), deepcopy(bus), self.attempt_id, digest(self.request),
                                   self.tools.boot_owner)
        self.current_claim = Mock(return_value=self.claim)
        self.join = DecisionJoin(self.contract, self.root, self.keys, self.current_claim)

    def test_joins_exact_decision_attempt_and_signed_release(self):
        self.prepare_join()
        joined = self.join.release(self.decision)
        self.assertEqual(joined["attempt_id"], self.attempt_id)
        self.assertEqual(joined["decision_sha256"], digest(self.decision))
        self.assertEqual(joined["create_request_sha256"], digest(self.request))
        self.assertEqual(joined["release_ref"], {"id": self.receipt["receipt_id"], "sha256": digest(self.receipt)})
        self.current_claim.assert_called_with(self.decision["decision_id"])

    def test_joins_owner_replayed_claim_without_accepting_altered_custody(self):
        self.prepare_join("already_claimed")
        path = self.attempt / "claim.json"
        claim = read_record(path)
        self.assertEqual(claim["outcome"], "already_claimed")
        for change in ({"outcome": "refused"}, {"attempt_id": "other-attempt"},
                       {"create_request_sha256": "b" * 64}, {"expires_mono_ns": "0"}):
            with self.subTest(change=change):
                write_record(path, {**claim, **change}, replace=True)
                with self.assertRaisesRegex(Refusal, "^CUSTODY_UNPROVED$"):
                    self.join.release(self.decision)
        write_record(path, claim, replace=True)
        self.assertEqual(self.join.release(self.decision)["release_ref"],
                         {"id": self.receipt["receipt_id"], "sha256": digest(self.receipt)})

    def test_rejects_stale_bus_and_changed_decision(self):
        self.prepare_join()
        for update in ({"binding_revision": 2}, {"seat_id": "replacement"},
                       {"fence": {"generation": 1, "holder_fence": "replacement"}},
                       {"fence": {"generation": 2, "holder_fence": "holder"}}):
            with self.subTest(update=update):
                self.current_claim.return_value = replace(self.claim, bus={**self.claim.bus, **update})
                with self.assertRaisesRegex(Refusal, "^STALE_BINDING$") as refused:
                    self.join.release(self.decision)
                self.assertEqual(set(refused.exception.action), {"reason", "retry_after", "next_command"})
        self.current_claim.return_value = self.claim
        with self.assertRaisesRegex(Refusal, "^STALE_BINDING$"):
            self.join.release({**self.decision, "effective_request_sha256": "b" * 64})

    def test_rejects_replacement_during_read(self):
        self.prepare_join()
        self.current_claim.side_effect = [self.claim, None]
        with self.assertRaisesRegex(Refusal, "^STALE_BINDING$"):
            self.join.release(self.decision)

    def test_unavailable_authority_store_refuses_even_after_valid_custody_readback(self):
        self.prepare_join()
        for reads in ([OperationalError("database is locked")],
                      [self.claim, OperationalError("database is locked")]):
            with self.subTest(reads=len(reads)):
                self.current_claim.side_effect = reads
                with self.assertRaisesRegex(Refusal, "^STALE_BINDING$") as refused:
                    self.join.release(self.decision)
                self.assertEqual(set(refused.exception.action), {"reason", "retry_after", "next_command"})

    def test_rejects_foreign_signed_release_or_different_create(self):
        self.prepare_join()
        self.current_claim.return_value = replace(self.claim, create_request_sha256="b" * 64)
        with self.assertRaisesRegex(Refusal, "^CUSTODY_UNPROVED$"):
            self.join.release(self.decision)
        self.current_claim.return_value = self.claim
        other_receipt = self.tools.sign({**self.receipt, "attempt_id": "other-attempt"}, "tools")
        write_record(self.attempt / "release.json", other_receipt, replace=True)
        with self.assertRaisesRegex(Refusal, "^CUSTODY_UNPROVED$"):
            self.join.release(self.decision)


class NativeLiveAdmissionTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ledger = root / "LIVE_LINES.jsonl"
        self.jobs = [{"stage_identity": {"run_id": arm}} for arm in ("n1", "a1", "a2")]

    def test_open_foreign_run_prevents_dispatch_and_leaves_ledger_unchanged(self):
        for identity, start, end in (({"run_id": "foreign"}, "START", "END"),
                                     ({"run": "foreign"}, "LIVE_START", "LIVE_END"),
                                     ({"what": "foreign"}, "START", "END")):
            with self.subTest(identity=identity):
                record = {"front": "Medicion", **identity}
                initial = canonical({**record, "event": start}) + b"\n"
                initial += canonical({**record, "front": "MAIN", "event": end}) + b"\n"
                self.ledger.write_bytes(initial)
                with self.assertRaisesRegex(Refusal, "^HOLD$") as refused:
                    with live_markers(self.ledger, self.jobs):
                        self.fail("launched despite an open foreign run")
                self.assertEqual(set(refused.exception.action), {"reason", "retry_after", "next_command"})
                self.assertEqual(self.ledger.read_bytes(), initial)

                self.ledger.write_bytes(initial + canonical({**record, "event": end}) + b"\n")
                with live_markers(self.ledger, self.jobs):
                    pass
                began, finished = map(decode, self.ledger.read_bytes().splitlines()[-2:])
                self.assertEqual((began["event"], finished["event"], finished["status"]),
                                 ("LIVE_START", "LIVE_END", "failed"))
                self.assertEqual(began["run"], finished["run"])

    def test_locked_or_unreadable_ledger_prevents_dispatch(self):
        self.ledger.write_bytes(b"")
        with self.ledger.open("rb") as holder:
            fcntl.flock(holder, fcntl.LOCK_EX)
            with self.assertRaisesRegex(Refusal, "^HOLD$"):
                with live_markers(self.ledger, self.jobs):
                    self.fail("launched without acquiring the shared file lock")
        self.assertEqual(self.ledger.read_bytes(), b"")
        for raw in (b"{\n", b'{"front":"Medicion","event":"START"}\n',
                    b'{"front":"Medicion","event":"START","run_id":"torn"}'):
            with self.subTest(raw=raw):
                self.ledger.write_bytes(raw)
                with self.assertRaisesRegex(Refusal, "^HOLD$"):
                    with live_markers(self.ledger, self.jobs):
                        self.fail("launched without a readable ledger")
                self.assertEqual(self.ledger.read_bytes(), raw)

    def test_live_label_cannot_append_or_dispatch_while_a_foreign_run_is_open(self):
        initial = canonical({"front": "3D", "event": "START", "what": "foreign",
                             "at": "2026-11-27T08:18:00+00:00"}) + b"\n"
        self.ledger.write_bytes(initial)
        with self.assertRaisesRegex(Refusal, "^HOLD$") as refused:
            with live_markers(self.ledger, self.jobs, live_label="SCALER-B3-LIVE"):
                self.fail("dispatched after a foreign start")
        self.assertEqual(refused.exception.action["next_command"], "verify_readback")
        self.assertEqual(self.ledger.read_bytes(), initial)

    def qualification_jobs(self):
        jobs = []
        for job in self.jobs:
            run_id = job["stage_identity"]["run_id"]
            jobs.append({
                **job, "create_request_id": run_id,
                "admission": {"request_id": run_id, "profile": {"image": CELL_IMAGE},
                              "host_id": "host", "boot_id": "boot", "backend": "firecracker",
                              "profile_sha256": "1" * 64},
            })
        return jobs

    def native_cli_args(self):
        root = self.ledger.parent
        jobs = self.qualification_jobs()
        policy, config, endpoint = root / "policy.json", root / "owner.json", root / "tools.sock"
        write_record(policy, {})
        write_record(config, {"mode": TOOLS_SOCKET, "contract_root": os.environ["FC_BOOT_CONTRACT_ROOT"],
                              "journal_root": str(root), "socket_path": str(endpoint),
                              "tier1_policy": {"path": str(policy), "sha256": digest({})},
                              "single": jobs[0], "pair": {"reservation": {}, "jobs": jobs[1:]}})
        return ["fcbootl", "--inside-owner", "--config", str(config), "--socket", str(endpoint),
                "--live-lines", str(self.ledger)]

    def test_denied_ledger_open_returns_actionable_cli_hold(self):
        argv = self.native_cli_args()
        self.ledger.touch()
        real_open = os.open

        def deny_ledger(path, *args, **kwargs):
            if path == self.ledger:
                raise PermissionError("injected ledger open refusal")
            return real_open(path, *args, **kwargs)

        with patch.object(Contract, "validate_pair"), patch("fc_boot_owner.authorize_job"), patch(
                "fc_boot_owner.run_jobs") as dispatch, patch("fc_boot_owner.os.open", side_effect=deny_ledger), \
                redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as errors:
            rc = main(argv)
        self.assertEqual(rc, 1, errors.getvalue())
        self.assertEqual(decode(output.getvalue().encode()), {
            "outcome": "refused", "code": "HOLD", "reason": "The live ledger could not be opened safely",
            "retry_after": None, "next_command": "diagnose_readonly",
        })
        dispatch.assert_not_called()
        self.assertEqual(self.ledger.read_bytes(), b"")

    def test_failed_start_sync_closes_visible_markers_and_allows_cli_retry(self):
        label = "SCALER-B3-LIVE"
        argv = [*self.native_cli_args(), "--live-label", label]
        initial = canonical({"event": "END", "front": "3D", "what": "prior"}) + b"\n"
        cases = {"START": ["START", "END"],
                 "LIVE_START": ["START", "LIVE_START", "LIVE_END", "END"]}
        real_sync = os.fsync

        for failed_event, expected_events in cases.items():
            with self.subTest(failed_event=failed_event):
                self.ledger.write_bytes(initial)
                ledger = self.ledger.stat()

                def fail_after_append(fd):
                    info = os.fstat(fd)
                    if os.path.samestat(info, ledger):
                        last = decode(os.pread(fd, info.st_size, 0).splitlines()[-1])
                        if last["event"] == failed_event:
                            raise OSError(f"injected {failed_event} sync failure")
                    real_sync(fd)

                with patch.object(Contract, "validate_pair"), patch("fc_boot_owner.authorize_job"), patch(
                        "fc_boot_owner.run_jobs") as dispatch, redirect_stdout(StringIO()), \
                        redirect_stderr(StringIO()) as errors:
                    with patch("fc_boot_owner.os.fsync", side_effect=fail_after_append):
                        self.assertEqual(main(argv), 3, errors.getvalue())
                    self.assertIn(f"injected {failed_event} sync failure", errors.getvalue())
                    dispatch.assert_not_called()
                    raw = self.ledger.read_bytes()
                    self.assertTrue(raw.startswith(initial))
                    records = [decode(row) for row in raw[len(initial):].splitlines()]
                    self.assertEqual([record["event"] for record in records], expected_events)
                    self.assertEqual((records[0]["what"], records[-1]["what"], records[-1]["rc"]),
                                     (label, label, 3))
                    if failed_event == "LIVE_START":
                        self.assertEqual(records[1]["run"], records[2]["run"])
                        self.assertEqual(records[2]["status"], "failed")
                        self.assertNotIn("release_refs", records[2])

                    # An incomplete workload reaches dispatch on retry and still records failure.
                    dispatch.return_value = {"single": ({}, None, None)}
                    self.assertEqual(main(argv), 1)
                    dispatch.assert_called_once()
                    all_rows = self.ledger.read_bytes()
                    self.assertTrue(all_rows.startswith(raw))
                    retried = [decode(row) for row in all_rows[len(raw):].splitlines()]
                    self.assertEqual([record["event"] for record in retried], cases["LIVE_START"])
                    self.assertEqual((retried[2]["status"], retried[3]["rc"]), ("failed", 1))

    def test_invalid_live_label_returns_actionable_cli_hold(self):
        argv = self.native_cli_args()
        self.ledger.touch()
        for flags in (["--live-label", " "], ["--live-label", "SCALER-B3-LIVE", "--replay-pending"]):
            with self.subTest(flags=flags), patch("fc_boot_owner.run_config") as run, redirect_stdout(
                    StringIO()) as output:
                self.assertEqual(main([*argv, *flags]), 1)
                self.assertEqual(decode(output.getvalue().encode()), {
                    "outcome": "refused", "code": "HOLD", "reason": "A nonempty live label requires a new native run",
                    "retry_after": None, "next_command": "diagnose_readonly",
                })
                run.assert_not_called()
                self.assertEqual(self.ledger.read_bytes(), b"")

    def test_native_completion_rejects_foreign_duplicate_and_nonreaped_retirements(self):
        attempts = []
        jobs = self.qualification_jobs()
        for job in jobs:
            arm = job["stage_identity"]["run_id"]
            binding = {"attempt_id": arm, "lease_id": "lease-" + arm, "slot_id": "slot-" + arm, "epoch": 1}
            response = {"request_id": job["create_request_id"], "outcome": "known", "state": "reaped",
                        "operation_state": "completed", "binding": binding}
            receipt = {**binding, "receipt_id": "receipt-" + arm, "release_basis": "reaped", "disposition": "released",
                       **selected(job["admission"], ("host_id", "boot_id", "backend", "profile_sha256"))}
            attempts.append((response, 385, receipt))
        single, first, second = attempts
        self.assertTrue(native_complete({"single": single, "pair": {"pair_state": "closed", "attempts": [first, second]}}, jobs))
        for wrong in (first, (second[0], second[1], first[2]),
                      (second[0], second[1], {**second[2], "release_basis": "never_started"})):
            with self.subTest(incorrect=wrong):
                self.assertFalse(native_complete({
                    "single": single, "pair": {"pair_state": "closed", "attempts": [first, wrong]},
                }, jobs))


class GuestChannelTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/dev/shm")))
        contract = Contract(os.environ["FC_BOOT_CONTRACT_ROOT"])
        request = ToolsFixture(contract).create()
        policy = Tier1Policy(dict.fromkeys(("cgroup_root", "runtime_root", "evidence_root"), str(self.root)))
        self.runtime = NativeTier1(policy, request["grant"], self.root)
        self.runtime.workspace.mkdir(mode=0o700)
        self.runtime.workspace_id = identity(self.runtime.workspace)
        self.runtime.runtime = {"pid": os.getpid(), "start_ticks": ticks(os.getpid())}
        self.listener()
        self.enterContext(patch.object(self.runtime, "_spawn"))
        self.enterContext(patch.object(self.runtime, "configure"))
        self.enterContext(patch.object(self.runtime, "check_vmm", return_value={}))
        self.enterContext(patch.object(self.runtime.harness, "wait_socket"))
        self.sent = self.enterContext(patch.object(self.runtime.harness, "exchange", side_effect=self.reply))
        close_guest = getattr(self.runtime, "_close_guest", None)
        if close_guest is not None:
            self.addCleanup(close_guest)
        self.profile = request["profile"]

    def listener(self):
        listener = self.enterContext(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
        listener.bind(str(self.runtime.vsock))
        self.runtime.vsock.chmod(0o600)
        listener.listen()

    def reply(self, sock, command, deadline):
        op = command.split()[0]
        nonce = self.runtime.nonce
        if op == "SUMSQ":
            result = {"10": 385, "3": 14}[command.split()[-1]]
            return f"{command} {result}"
        return {"CONNECT": "OK 12345", "HELLO": command, "PING": f"PONG {nonce}",
                "UNAME": f"UNAME {nonce} Linux test aarch64"}[op]

    def test_readiness_and_work_use_one_authenticated_connection(self):
        self.runtime.launch(self.profile, Mock())
        self.assertEqual(self.runtime.sumsq(10), 385)
        self.assertEqual(self.runtime.sumsq(3), 14)
        commands = [(args[0], args[1].split()[0]) for args, _ in self.sent.call_args_list]
        self.assertEqual([op for _, op in commands], ["CONNECT", "HELLO", "PING", "UNAME", "SUMSQ", "SUMSQ"])
        self.assertEqual(len({channel for channel, _ in commands}), 1)

    def test_work_cannot_open_an_unready_channel(self):
        with self.assertRaises(IsolationUnverified):
            self.runtime.sumsq(10)
        self.sent.assert_not_called()

    def test_failed_final_isolation_check_does_not_publish_channel(self):
        self.runtime.check_vmm.side_effect = [{}, IsolationUnverified("Final isolation check failed")]
        with self.assertRaises(IsolationUnverified):
            self.runtime.launch(self.profile, Mock())
        count = self.sent.call_count
        with self.assertRaises(IsolationUnverified):
            self.runtime.sumsq(10)
        self.assertEqual(self.sent.call_count, count)
        self.assertEqual(self.sent.call_args.args[0].fileno(), -1)

    def test_replacement_socket_receives_no_work_or_reconnect(self):
        self.runtime.launch(self.profile, Mock())
        self.runtime.vsock.rename(self.runtime.vsock.with_suffix(".old"))
        self.listener()
        count = self.sent.call_count
        for _ in range(2):
            with self.assertRaises(IsolationUnverified):
                self.runtime.sumsq(10)
            self.assertEqual(self.sent.call_count, count)


def replay_r7(owner_path, acceptance_path, log_path, live_lines_path):
    """Replay production custody bytes with a synthetic handled bus decision."""
    from fc_boot_join import DecisionClaim, DecisionJoin
    from fc_boot_owner import load_signers, read_record

    check = unittest.TestCase()
    acceptance_raw, log_raw = acceptance_path.read_bytes(), log_path.read_bytes()
    check.assertEqual(hash_bytes(acceptance_raw), "fa82f454294f22c5ae10bbc6182d124290629888589a2d388a7d21e8568d440c")
    check.assertEqual(hash_bytes(log_raw), "144dfe01ad97d53715e158c6dd4be42ea4f60ed555bba0dd3c6b363a23a74ff2")
    acceptance = decode(acceptance_raw)
    rows = [decode(line) for line in live_lines_path.read_bytes().splitlines() if line.strip()]
    start, end = [row for row in rows if row.get("run") == acceptance["run"]]
    check.assertEqual((start["event"], start["attempts"]), ("LIVE_START", acceptance["attempts"]))
    check.assertEqual((end["event"], end["status"]), ("LIVE_END", "completed"))
    log, = [decode(line) for line in log_raw.splitlines() if line.startswith(b"{")]
    check.assertEqual(log["pair"]["pair_state"], "closed")
    output = {response["request_id"]: (response, value, receipt)
              for response, value, receipt in [log["single"], *log["pair"]["attempts"]]}
    check.assertEqual(len(output), len(acceptance["attempts"]))

    config = read_record(owner_path)
    contract = Contract(config["contract_root"])
    tools_key, main_key, _ = load_signers(config)
    journal = Path(config["journal_root"])
    bus = {"room_id": "r7-fixture-room", "owner_principal": "r7-fixture-owner",
           "binding_id": "r7-fixture-binding", "binding_revision": 1,
           "seat_id": "r7-fixture-seat", "fence": {"generation": 1, "holder_fence": "r7-fixture-holder"}}
    claims = {}
    service = DecisionJoin(contract, journal, {"tools": tools_key, "main": main_key}, claims.get)
    for suffix, stage_run in acceptance["attempts"].items():
        response, value, receipt = output["create-" + stage_run]
        contract.validate("boot_response", response)
        check.assertEqual((response["state"], response["operation_state"], value), ("reaped", "completed", 385))
        check.assertEqual(response["binding"], selected(receipt, BINDING))
        attempt_id = receipt["attempt_id"]
        root = journal / attempt_id
        request = read_record(root / "request.json")
        claim = read_record(root / "claim.json")
        check.assertEqual(request["request_id"], response["request_id"])
        check.assertEqual(read_record(root / "release.json"), receipt)
        check.assertEqual(read_record(root / "terminal.json")["result"], value)
        stages = [decode(line) for line in (root / "stages.jsonl").read_bytes().splitlines()]
        check.assertEqual({(row["run_id"], row["attempt_id"]) for row in stages}, {(stage_run, attempt_id)})
        check.assertEqual([row["stage"] for row in stages[-3:]], ["reap", "release", "terminal"])

        decision = {**bus, "decision_id": f"r7-fixture-decision-{suffix}", "call_id": f"r7-fixture-call-{suffix}",
                    "scope": "single_request", "state": "handled", "expires_at": acceptance["at"],
                    "effective_request_sha256": digest({"create_request_id": request["request_id"]})}
        claim_id = decision["decision_id"]
        authority = DecisionClaim(digest(decision), bus, attempt_id, claim["create_request_sha256"], claim["boot_owner"])
        claims[claim_id] = authority
        joined = service.release(decision)
        check.assertEqual(joined["attempt_id"], attempt_id)
        check.assertEqual(joined["release_ref"], {"id": receipt["receipt_id"], "sha256": digest(receipt)})
        claims[claim_id] = replace(authority, bus={**bus, "binding_revision": 2})
        with check.assertRaisesRegex(Refusal, "^STALE_BINDING$"):
            service.release(decision)
        foreign = next(row[2]["attempt_id"] for row in output.values() if row[2]["attempt_id"] != attempt_id)
        claims[claim_id] = replace(authority, attempt_id=foreign)
        with check.assertRaisesRegex(Refusal, "^CUSTODY_UNPROVED$"):
            service.release(decision)
        print(f"{suffix} {attempt_id} {receipt['receipt_id']} {digest(receipt)}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("owner", "acceptance", "log", "live_lines"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    replay_r7(args.owner, args.acceptance, args.log, args.live_lines)
