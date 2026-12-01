"""Offline controls for attempt receipts and the paired-run coordinator."""

from contextlib import ExitStack, redirect_stderr
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO, StringIO
import os
from pathlib import Path
import socket
import subprocess
import sys
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fc_boot import Contract, Refusal, canonical, decode, digest, write_record
import fc_boot_medicion as medicion
from fc_boot_owner import OWNER, OutcomeUnknown, SocketTools, run_attempt, run_jobs
from test_fc_boot import RuntimeFixture, ToolsFixture

SPEC = spec_from_file_location("fcbootl_paired", Path(__file__).resolve().parents[2] / "tools/fcbootl-paired.py")
PAIRED = module_from_spec(SPEC)
SPEC.loader.exec_module(PAIRED)
R7_SPEC = spec_from_file_location("fcbootl_r7", Path(__file__).resolve().parents[2] / "tools/fcbootl-r7.py")
R7 = module_from_spec(R7_SPEC)
R7_SPEC.loader.exec_module(R7)


class Medicion(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.tools = {"pid": 31, "starttime": 124, "role": "tools", "cgroup_unit": "vp-fcbootl.service",
                      "cgroup": "/fixture/vp-fcbootl.service"}
        self.identity = {"boot_id": medicion.boot_id(), "build": {"head_sha": "x", "tree_sha": "t"},
                         "pins": {"tools_process": self.tools, "profile_sha256": "fixture"}}
        self.other = {**self.identity, "build": {"head_sha": "y", "tree_sha": "u"}}
        self.scope = "/fixture/mv-fcbootl-fixture.scope"
        self.launcher = {"pid": os.getpid(), "starttime": 10, "role": "launcher",
                         "cgroup": self.scope, "cgroup_unit": Path(self.scope).name}
        self.enterContext(patch.object(medicion, "process_identity",
                                       side_effect=lambda pid, role, **_: self.tools if role == "tools"
                                       else {**self.launcher, "pid": pid, "role": role}))

    def record(self, name, **fields):
        directory = self.root / name
        medicion.assignment(directory, name, self.identity, {"run_id": "fixture", "arm": "A", "ordinal": 1, **fields})
        return medicion.Attempt(directory)

    def live_site(self, revision):
        pins = {**self.identity["pins"], "host_id": "fixture-host", "socket": str(self.root / "tools.sock"),
                "tools_invocation_id": "fixture-invocation", "tools_signer": {"iss": "tools", "kid": "fixture"}}
        site = {"profile_sha256": pins["profile_sha256"], "tools_revision": revision,
                "owner": {"contract_root": str(self.root), "host_id": pins["host_id"],
                          "socket_path": pins["socket"], "tools_signer": pins["tools_signer"]}}
        reply = {"schema": "vp.fc_service_identity/v1", "ready": True, "auth_mode": "same_user",
                 "host_id": pins["host_id"], "boot_id": self.identity["boot_id"],
                 "signer": {**pins["tools_signer"], "alg": "Ed25519"}, "revision": revision}
        site_path = self.root / "site.json"
        write_record(site_path, site)
        identities = [{**identity, "pins": pins} for identity in (self.identity, self.other)]
        return site_path, identities, (self.tools, pins["tools_invocation_id"], reply)

    def test_accept_live_null_revision_emits_r34_refusal(self):
        self.addCleanup(os.umask, os.umask(0o077))
        site, identities, tools = self.live_site(None)
        output = self.root / "output"
        command = ["fcbootl-paired.py", "--build-x", str(site), "--build-y", str(site),
                   "--attempts-per-build", "2", "--output", str(output), "--accept-live", str(site)]
        with (patch.object(sys, "argv", command), patch.object(PAIRED, "describe", side_effect=identities),
              patch.object(PAIRED, "tools_identity", return_value=tools), patch.object(PAIRED, "run") as dispatch,
              redirect_stderr(StringIO()) as stderr):
            status = PAIRED.main()
        self.assertEqual(status, 1)
        response = decode(stderr.getvalue().encode())
        self.assertEqual(response["status"], "MEDICION_REFUSED")
        self.assertEqual(response["reason"], "MEDICION_LIVE_TOOLS_REVISION_MISMATCH")
        self.assertIsNone(response["retry_after"])
        self.assertIn("--accept-live", response["next_command"])
        dispatch.assert_not_called()
        self.assertFalse(output.exists())

    def test_accept_live_bounds_marker_reads_and_projects_receipt(self):
        site, identities, tools = self.live_site("a" * 40)
        tools[2]["diagnostic"] = "private-fixture-sentinel"
        output = self.root / "output"
        log = self.root / "LIVE_LINES.jsonl"
        log.touch()
        expected = []

        def dispatch(directory, _runners, n, *, identities):
            assignments = PAIRED.plan(identities, n, "fixture")
            directory.mkdir()
            write_record(directory / "plan.json", assignments)
            with log.open("ab") as stream:
                # An unrelated oversized row is followed by valid traffic.
                stream.write(b'{"padding":"' + b"x" * (1 << 20) + b'"}\n')
                for index, assignment in enumerate(assignments):
                    common = {"run": f"run-{index}", "front": "MAIN", "resource": "fc"}
                    start = {**common, "event": "LIVE_START", "attempts": {"n1": assignment["join_id"]}}
                    end = {**common, "event": "LIVE_END", "status": "completed"}
                    expected.extend((start, end))
                    stream.write(canonical({**start, "diagnostic": "private-fixture-sentinel"}) + b"\n")
                    stream.write(canonical({**start, "run": "unrelated", "attempts": {"n1": "unrelated"}}) + b"\n")
                    stream.write(canonical({**end, "run": "unrelated"}) + b"\n")
                    stream.write(canonical({**end, "diagnostic": "private-fixture-sentinel"}) + b"\n")
                stream.write(b'{"event":"LIVE_START"')
            return 0

        def verify(_directory, assignments, markers, *_):
            self.assertEqual(markers, expected)
            return [{"join_id": entry["join_id"], "live_start": start, "live_end": end}
                    for entry, start, end in zip(assignments, markers[::2], markers[1::2], strict=True)]

        def read_after_snapshot(path):
            if path == output / "plan.json":
                # A later append would duplicate a start if the scanner read
                # past the end of the completed run's byte window.
                with log.open("ab") as stream:
                    stream.write(b"\n" + canonical(expected[0]) + b"\n")
            return medicion.read(path)

        with (patch.object(PAIRED, "describe", side_effect=identities),
              patch.object(PAIRED, "tools_identity", return_value=tools),
              patch.object(PAIRED, "run", side_effect=dispatch),
              patch.object(PAIRED, "read", side_effect=read_after_snapshot),
              patch.object(PAIRED, "live_evidence", side_effect=verify),
              patch.object(PAIRED, "decode", wraps=decode) as parsed):
            self.assertEqual(PAIRED.accept_live(output, {"A": self.root, "B": self.root}, 2, site), 0)
        self.assertTrue(parsed.call_args_list)
        self.assertLess(max(len(call.args[0]) for call in parsed.call_args_list), 1 << 16)
        receipt = (output / "live-acceptance.json").read_bytes()
        self.assertNotIn(b"private-fixture-sentinel", receipt)
        self.assertEqual(len(decode(receipt)["attempts"]), 4)

    def test_live_markers_reject_unrelated_start_claiming_selected_run(self):
        common = {"run": "shared-run", "front": "MAIN", "resource": "fc"}
        start = {**common, "event": "LIVE_START", "attempts": {"n1": "planned"}}
        end = {**common, "event": "LIVE_END", "status": "completed"}
        for attempts in ({"n1": "unrelated"}, {"n1": "planned", "n2": "unrelated"}):
            conflict = {**start, "attempts": attempts}
            for before in (False, True):
                with self.subTest(attempts=attempts, conflicting_start_first=before):
                    starts = (conflict, start) if before else (start, conflict)
                    log = b"".join(canonical(row) + b"\n" for row in (*starts, end))
                    with self.assertRaisesRegex(ValueError, "^MEDICION_LIVE_MARKER_IDENTITY_INVALID$"):
                        PAIRED.live_markers(BytesIO(log), 0, len(log), [{"join_id": "planned"}])

    def success(self, *args, measurement, **kwargs):
        measurement.attach(self.tools["pid"])
        measurement.attach(self.tools["pid"])
        measurement.grant({"attempt_id": "tools-attempt", "slot_id": "capsule", "lease_id": "fixture-lease",
                           "admission_request_id": "fixture-request", "profile_sha256": "fixture-profile",
                           "receipt_ref": {"id": "fixture-grant", "sha256": "fixture-grant-hash"},
                           "issued_mono_ns": "1000000000", "ram_reservation_bytes": 2**30})
        measurement.process(53, "supervisor", starttime=10)
        measurement.process(54, "runtime", starttime=10)
        measurement.observed["vm_incarnation"] = "vm-fixture"
        for stage in medicion.STAGES[3:-1]:
            measurement.stage(stage)
        fixture_scope = self.root / "cgroup"
        fixture_scope.mkdir(exist_ok=True)
        (fixture_scope / "cpuset.cpus.effective").write_text("0-15\n")
        measurement.workload_scope(Mock(scope=fixture_scope))
        (fixture_scope / "memory.peak").write_text("512\n")
        (fixture_scope / "cpu.stat").write_text("usage_usec 777\nuser_usec 100\n")
        measurement.usage(fixture_scope, final=True)
        measurement.debit({"released_mono_ns": "3000000000", "receipt_id": "signed-release"})
        measurement.result = ("ok", "VERIFIED_AND_DEBIT_SIGNED")
        return object()

    def invoke(self, record, side_effect):
        original_read = medicion.read_kernel
        with (patch("fc_boot_owner.boot_attempt", side_effect=side_effect),
              patch.object(medicion, "read_kernel", side_effect=lambda path: "0-15"
                           if path.name == "cpuset.cpus" else original_read(path))):
            return run_attempt(Mock(), None, None, None, None, None, measurement=record)

    def test_ok_and_failure_terminals_have_same_fields(self):
        ok = self.record("success")
        self.invoke(ok, self.success)
        result = medicion.read(ok.terminal)
        self.assertEqual(result["outcome"], "ok")
        self.assertEqual((result["memory_peak_bytes"], result["cpu_usage_usec"], result["reserved_gib_seconds"]),
                         (512, 777, "2"))
        self.assertEqual({row["cgroup_unit"] for row in result["processes"]},
                         {"mv-fcbootl-fixture.scope", "vp-fcbootl.service"})
        self.assertEqual({row["role"] for row in result["processes"]},
                         {"launcher", "tools", "supervisor", "runtime"})
        self.assertTrue(all(type(row["starttime"]) is int for row in result["processes"]))
        rows = [decode(row) for row in ok.timeline.read_bytes().splitlines()]
        self.assertEqual(tuple(row["stage"] for row in rows), medicion.STAGES)
        self.assertTrue(all(type(row["t_mono_ns"]) is int and row["join_id"] == "success" for row in rows))
        self.assertTrue(all(set(row) == {"stage", "t_mono_ns", "boot_id", "join_id", "role", "attempt_id", "run_id"}
                            for row in rows))
        for outcome, error in [("refused", Refusal("GRANT_UNAVAILABLE")), ("timeout", TimeoutError("deadline")),
                               ("crash", RuntimeError("runner crashed"))]:
            with self.subTest(outcome=outcome):
                record = self.record(outcome)
                with self.assertRaises(type(error)):
                    self.invoke(record, error)
                terminal = medicion.read(record.terminal)
                self.assertEqual(set(terminal), set(result))
                self.assertEqual((terminal["outcome"], terminal["reason"]),
                                 (outcome, str(error) if isinstance(error, Refusal) else type(error).__name__))
                self.assertIsNone(terminal["memory_peak_bytes"])
                self.assertIsNone(terminal["reserved_gib_seconds"])
                self.assertEqual([decode(row)["stage"] for row in record.timeline.read_bytes().splitlines()],
                                 ["pre_attach", "launcher_start"])

    def test_negative_controls_reject_duplicate_terminal_and_stage(self):
        record = self.record("failed")
        record.start()
        with self.assertRaisesRegex(RuntimeError, "strictly ordered"):
            record.stage("launcher_start")
        self.assertEqual(record.finish("ok", "missing evidence"), "held")
        with self.assertRaises(FileExistsError):
            record.finish("crash", "second terminal")
        self.assertEqual(medicion.read(record.terminal)["reason"], "INCOMPLETE_MEDICION_EVIDENCE")

    def test_order_and_nonmatching_pins(self):
        identities = {"A": self.identity, "B": self.other}
        for count, expected in ((1, "AB"), (2, "ABBA"), (3, "ABBAAB"), (4, "ABBAABBA")):
            self.assertEqual("".join(row["fields"]["arm"] for row in PAIRED.plan(identities, count, "run")),
                             expected)
        for override in ({"boot_id": "other"}, {"pins": {"profile_sha256": "other"}}):
            with self.assertRaisesRegex(ValueError, "share a boot"):
                PAIRED.plan({**identities, "B": {**self.other, **override}}, 2, "run")
        with self.assertRaisesRegex(ValueError, "distinct"):
            PAIRED.plan({"A": self.identity, "B": self.identity}, 2, "run")

    def test_paired_identity_binds_provisioned_tools_listener(self):
        path = self.root / "fcbootl-next.sock"
        policy = self.root / "policy.json"
        write_record(policy, {"sandbox": {"sha256": "fixture"}, "guardian": {}, "leaf_caps": {}})
        config = {"single": {"admission": {"boot_id": medicion.boot_id(), "host_id": "fixture",
                                            "profile_sha256": "fixture", "requested_ram_bytes": 1}},
                  "socket_path": str(path), "tier1_policy": {"path": str(policy)},
                  "accepted_grant_ttl_ns": ["10"], "psi_policy_sha256": "fixture",
                  **{role + "_signer": {"iss": role, "kid": role} for role in ("tools", "main")}}
        unit = "vp-fcbootl-next.service"
        peer = {**self.tools, "pid": os.getpid(), "cgroup_unit": unit, "cgroup": f"/fixture/{unit}"}
        main_pid = peer["pid"]

        def show(command, **_):
            if unit not in command:
                return "31\n"
            return f"ActiveState=active\nMainPID={main_pid}\nInvocationID={'a' * 32}\n"

        with (socket.socket(socket.AF_UNIX) as listener,
              patch.object(medicion.subprocess, "check_output", side_effect=show),
              patch.object(medicion, "build_identity", return_value=self.identity["build"]),
              patch.object(medicion, "process_identity", return_value=peer)):
            listener.bind(str(path))
            listener.listen()
            identity = medicion.run_identity(config)
            self.assertEqual(identity["pins"]["tools_process"], peer)
            self.assertEqual(identity["pins"]["tools_invocation_id"], "a" * 32)
            with listener.accept()[0] as connection:
                connection.settimeout(1)
                self.assertEqual(connection.recv(1), b"")
            main_pid += 1
            with self.assertRaisesRegex(Refusal, "MEDICION_TOOLS_IDENTITY_UNAVAILABLE"):
                medicion.run_identity(config)
            path.unlink()
            with self.assertRaisesRegex(Refusal, "MEDICION_TOOLS_IDENTITY_UNAVAILABLE"):
                medicion.run_identity(config)

            with redirect_stderr(StringIO()) as stderr:
                R7.emit_refusal(self.root, Refusal(medicion.TOOLS_IDENTITY_UNAVAILABLE))
            refusal = decode(stderr.getvalue().encode())
            self.assertEqual((refusal["status"], refusal["reason"], refusal["retry_after"]),
                             ("R7_REFUSED", medicion.TOOLS_IDENTITY_UNAVAILABLE, None))
            self.assertTrue(refusal["next_command"].endswith(" --describe"))

    def test_coordinator_keeps_all_assigned_failures_and_holds(self):
        directory = self.root / "pair"
        runners = {"A": "runner-x", "B": "runner-y"}
        with (patch.object(PAIRED, "describe", side_effect=[self.identity, self.other]),
              patch.object(PAIRED, "wait_runner", side_effect=[1, 124, -9, 4]) as calls):
            self.assertEqual(PAIRED.run(directory, runners, 3), 1)
        self.assertEqual([call.args[0][0] for call in calls.call_args_list],
                         ["runner-x", "runner-y", "runner-y", "runner-x"])
        records = medicion.materialize(directory)
        observed = [medicion.read(record.terminal)["outcome"] for record in records.values()]
        self.assertEqual(observed, ["refused", "timeout", "crash", "held", "held", "held"])
        for record in records.values():
            first = record.terminal.read_bytes()
            medicion.finalize_missing(record.directory, "held", "COORDINATOR_INTERRUPTED")
            self.assertEqual(record.terminal.read_bytes(), first)
            self.assertEqual(list(record.directory.glob("terminal*.json")), [record.terminal])

    def test_pair_can_only_start_after_matching_pre_attach(self):
        record = self.record("paired")
        record.stage("pre_attach")
        self.invoke(medicion.Attempt(record.directory), self.success)
        with self.assertRaisesRegex(RuntimeError, "already dispatched"):
            self.invoke(medicion.Attempt(record.directory), self.success)


    def test_failed_runner_cannot_succeed_with_ok_terminals(self):
        directory = self.root / "pair"

        def complete(command, timeout=None):
            record = medicion.Attempt(Path(command[2]))
            self.invoke(record, self.success)
            self.assertEqual(medicion.read(record.terminal)["outcome"], "ok")
            return 3 if command[0] == "runner-x" else 0

        with (patch.object(PAIRED, "describe", side_effect=[self.identity, self.other]),
              patch.object(PAIRED, "wait_runner", side_effect=complete, create=True),
              patch.object(PAIRED.subprocess, "run",
                           side_effect=lambda argv: CompletedProcess(argv, complete(argv)))):
            self.assertEqual(PAIRED.run(directory, {"A": "runner-x", "B": "runner-y"}, 1), 1)

    def test_paired_requires_distinct_attempt_custody(self):
        runners = {"A": "runner-x", "B": "runner-y"}
        for duplicate in (None, "authority_attempt_id", "vm_incarnation", "release_receipt_id"):
            with self.subTest(duplicate=duplicate):
                calls = []

                def complete(command, timeout):
                    calls.append(command[0])
                    record = medicion.Attempt(Path(command[2]))

                    def finish(*args, measurement, **kwargs):
                        result = self.success(*args, measurement=measurement, **kwargs)
                        for field in ("authority_attempt_id", "vm_incarnation", "release_receipt_id"):
                            key = "copied" if field == duplicate else measurement.assigned["join_id"]
                            measurement.observed[field] = f"{field}-{key}"
                        return result

                    self.invoke(record, finish)
                    return 0

                directory = self.root / (duplicate or "matched")
                with (patch.object(PAIRED, "describe", side_effect=[self.identity, self.other]),
                      patch.object(PAIRED, "wait_runner", side_effect=complete),
                      redirect_stderr(StringIO()) as stderr):
                    status = PAIRED.run(directory, runners, 2)
                self.assertEqual(status, int(duplicate is not None))
                self.assertEqual(calls, ["runner-x", "runner-y", "runner-y", "runner-x"])
                if duplicate is not None:
                    for line in stderr.getvalue().splitlines():
                        refusal = decode(line.encode())
                        self.assertEqual(refusal["reason"], "MEDICION_ATTEMPT_CUSTODY_REUSED")
                        self.assertIsNone(refusal["retry_after"])
                        self.assertTrue(refusal["next_command"].endswith(" --check"))
                    self.assertTrue(stderr.getvalue())

    def test_recovery_cannot_lock_a_published_starting_plan(self):
        root = self.root / "medicion"
        config = {"journal_root": str(self.root),
                  "single": {"stage_identity": {"block_id": "run", "run_id": "attempt"}},
                  "pair": {"jobs": []}}
        assignments = PAIRED.plan({"A": self.identity, "B": self.other}, 1, "pair")
        writer = medicion.write_record

        def attempt_recovery(path, record, **kwargs):
            writer(path, record, **kwargs)
            if path.name == "plan.json":
                with self.assertRaises(BlockingIOError):
                    with medicion.lock(path.parent, "run.lock"):
                        medicion.materialize(path.parent)

        with (patch.object(medicion, "write_record", side_effect=attempt_recovery),
              patch.object(medicion, "run_identity", return_value=self.identity),
              patch.object(PAIRED, "describe", side_effect=[self.identity, self.other])):
            with self.subTest(owner="native"):
                with medicion.measure_run(config, True):
                    self.assertTrue((root / "run" / "plan.json").is_file())
            with (self.subTest(owner="paired"),
                  patch.object(PAIRED, "plan", return_value=assignments),
                  patch.object(PAIRED, "wait_runner", return_value=3, create=True),
                  patch.object(PAIRED.subprocess, "run", return_value=CompletedProcess([], 3))):
                self.assertEqual(PAIRED.run(self.root / "pair", {"A": "x", "B": "y"}, 1), 1)

    def test_recovery_preserves_torn_stage_bytes_and_publishes_one_terminal(self):
        directory = self.root / "interrupted"
        entries = PAIRED.plan({"A": self.identity, "B": self.other}, 1, "interrupted")
        with medicion.write_plan(directory, entries) as records:
            first = next(iter(records.values()))
            first.stage("pre_attach")
            prefix = first.timeline.read_bytes()
            torn = prefix + b'{"stage": "launcher_'
            first.timeline.write_bytes(torn)
        self.assertEqual(PAIRED.recover(directory), 0)
        terminal = first.terminal.read_bytes()
        self.assertEqual(medicion.read(first.terminal)["outcome"], "held")
        self.assertEqual(first.timeline.read_bytes(), torn)
        self.assertEqual(first.c03_timeline.read_bytes(), prefix)
        self.assertEqual(PAIRED.recover(directory), 0)
        self.assertEqual(first.terminal.read_bytes(), terminal)

    def test_legacy_plan_recovery_supplies_executable_next_command(self):
        directory = self.root / "legacy"
        entries = PAIRED.plan({"A": self.identity, "B": self.other}, 1, "legacy")
        with medicion.write_plan(directory, entries) as records:
            first = next(iter(records.values()))
        self.assertEqual(PAIRED.recover(directory), 0)
        terminal = medicion.read(first.terminal)
        self.assertEqual(terminal["reason"], "COORDINATOR_INTERRUPTED")
        self.assertEqual(terminal["next_command"], PAIRED.recover_command(directory))

    def test_deadline_does_not_leave_capture_pipes_open(self):
        owner = "import time; time.sleep(2)"
        coordinator = f"""
import importlib.util
import subprocess
import sys
spec = importlib.util.spec_from_file_location("paired", {str(SPEC.origin)!r})
paired = importlib.util.module_from_spec(spec)
spec.loader.exec_module(paired)
try:
    paired.wait_runner([sys.executable, "-c", {owner!r}], 0.05)
except subprocess.TimeoutExpired:
    print("deadline", file=sys.stderr)
    sys.exit(1)
"""
        with subprocess.Popen([sys.executable, "-B", "-c", coordinator], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as process:
            stdout, stderr = process.communicate(timeout=1)
            self.assertEqual((process.returncode, stdout, stderr), (1, b"", b"deadline\n"))

    def test_ok_requires_every_process_and_workload_sample(self):
        samples = (("supervisor", None), ("runtime", None),
                   ("workload_cgroup", None), ("workload_effective_cpus", None),
                   ("workload_cgroup", ""), ("workload_effective_cpus", ""), ("workload_effective_cpus", " "))
        for ordinal, (missing, value) in enumerate(samples):
            with self.subTest(missing=missing, value=value):
                record = self.record(f"missing-{ordinal}")

                def incomplete(*args, measurement, **kwargs):
                    self.success(measurement=measurement)
                    if missing in {"supervisor", "runtime"}:
                        measurement.observed["processes"] = [
                            row for row in measurement.observed["processes"] if row["role"] != missing]
                    else:
                        measurement.observed[missing] = value

                self.invoke(record, incomplete)
                terminal = medicion.read(record.terminal)
                self.assertEqual((terminal["outcome"], terminal["reason"]),
                                 ("held", "INCOMPLETE_MEDICION_EVIDENCE"))

    def test_pending_transaction_takes_precedence_over_timeout(self):
        error = OutcomeUnknown("fixture-transaction")
        error.__cause__ = TimeoutError("socket deadline")
        record = self.record("pending", recovery={"replay": "runner --replay-pending"})
        with self.assertRaises(OutcomeUnknown):
            self.invoke(record, error)
        terminal = medicion.read(record.terminal)
        self.assertEqual(terminal["outcome"], "held")
        self.assertEqual((terminal["reason"], terminal["retry_after"], terminal["next_command"]),
                         ("OUTCOME_UNKNOWN", 0, "runner --replay-pending"))

    def test_deadline_releases_run_lock_and_preserves_active_owner(self):
        directory = self.root / "pair"
        child = Mock()
        with ExitStack() as ownership:
            def spawn(argv, **kwargs):
                ownership.enter_context(medicion.lock(Path(argv[2]), "attempt.lock"))
                child.wait.side_effect = TimeoutExpired(argv, PAIRED.DISPATCH_TIMEOUT)
                return child

            with (patch.object(PAIRED, "describe", side_effect=[self.identity, self.other]),
                  patch.object(PAIRED.subprocess, "Popen", side_effect=spawn) as launch,
                  redirect_stderr(StringIO()) as stderr):
                self.assertEqual(PAIRED.run(directory, {"A": "runner-x", "B": "runner-y"}, 2), 1)
                self.assertEqual(PAIRED.recover(directory), 1)
            launch.assert_called_once()
            child.wait.assert_called_once_with(timeout=PAIRED.DISPATCH_TIMEOUT)
            self.assertEqual(len(child.mock_calls), 1)
            refusal = decode(stderr.getvalue().splitlines()[0].encode())
            self.assertEqual(refusal["reason"], "RUNNER_DISPATCH_DEADLINE")
            self.assertEqual(refusal["next_command"], PAIRED.recover_command(directory))
            first, *later = medicion.materialize(directory).values()
            self.assertFalse(first.terminal.exists())
            for record in later:
                result = medicion.read(record.terminal)
                self.assertEqual((result["outcome"], result["reason"]), ("held", "RUNNER_DISPATCH_DEADLINE"))

        self.assertEqual(PAIRED.recover(directory), 0)
        self.assertEqual(medicion.read(first.terminal)["reason"], "RUNNER_DISPATCH_DEADLINE")
        previous = first.terminal.read_bytes()
        self.assertEqual(PAIRED.recover(directory), 0)
        self.assertEqual(first.terminal.read_bytes(), previous)

    def test_pending_terminal_fences_dispatch_even_when_runner_exits_one(self):
        directory = self.root / "pair"
        replay = "runner-x --run-id original --replay-pending"

        def pending(command, timeout):
            record = medicion.Attempt(Path(command[2]))
            retry = medicion.retry_fields("OUTCOME_UNKNOWN", replay, retry_after=0)
            record.finish("held", retry["reason"], retry=retry)
            return 1

        with (patch.object(PAIRED, "describe", side_effect=[self.identity, self.other]),
              patch.object(PAIRED, "wait_runner", side_effect=pending) as dispatch):
            self.assertEqual(PAIRED.run(directory, {"A": "runner-x", "B": "runner-y"}, 1), 1)
        dispatch.assert_called_once()
        _, right = medicion.materialize(directory).values()
        terminal = medicion.read(right.terminal)
        self.assertEqual((terminal["outcome"], terminal["reason"], terminal["next_command"]),
                         ("held", "TOOLS_TRANSACTION_PENDING", replay))


    def test_single_paired_dispatch_opens_draws_and_closes_its_current_reservation(self):
        contract = Mock()
        socket = SocketTools(self.root, contract, self.root / "unused.sock")
        psi = {"mode": "shadow"}
        policy_path = self.root / "psi.json"
        write_record(policy_path, psi)
        owner = {"accepted_grant_ttl_ns": [1_000_000_000], "host_id": "fixture-host",
                 "psi_policy_path": str(policy_path), "psi_policy_sha256": digest(psi)}
        profile = {"profile_id": "fixture"}
        result = ({"request_id": "fixture"}, 385, {"receipt_id": "fixture"})
        draws = []

        def exchange(operation, value):
            if operation == "paired-open":
                self.assertEqual(medicion.read(socket.reservation)["reservation_id"], value["reservation_id"])
                return {"outcome": "open", "reservation": value}
            if operation == "paired-close":
                return {"outcome": "closed", **value}
            self.assertEqual(operation, "paired-draw")
            draws.append(value["reservation_id"])
            return {}

        def attempt(client, contract, trust, job, root, adapter, reservation_id=None, **kwargs):
            self.assertIsNotNone(reservation_id)
            client.call("paired-draw", {"reservation_id": reservation_id, "request": job["admission"]})
            return result

        with (patch("fc_boot_owner.load_signers", return_value=(None, None, None)),
              patch("fc_boot_owner.run_attempt", side_effect=attempt),
              patch.object(socket, "call", side_effect=exchange) as call):
            for _ in range(2):
                config = R7.config_for(owner, profile, 512)
                self.assertEqual(run_jobs(config, self.root, contract, socket, policy=Mock(), single=True),
                                 {"single": result})
                self.assertFalse(socket.reservation.exists())
        self.assertEqual([args[0][0] for args in call.call_args_list],
                         ["paired-open", "paired-draw", "paired-close"] * 2)
        self.assertNotEqual(*draws)
        self.assertTrue(all(args[0][1]["draw_budget"] == 1 for args in call.call_args_list[::3]))

    def test_r7_refusal_reports_diagnostic_and_pending_replay(self):
        state = self.root / "r7 state"
        for error, reason, delay, flag in (
                (Refusal("MEDICION_PINS_CHANGED"), "MEDICION_PINS_CHANGED", None, "--check"),
                (OutcomeUnknown("fixture-transaction"), "OUTCOME_UNKNOWN", 0, "--replay-pending"),
                (PermissionError("private-details"), "PermissionError", None, "--check")):
            with self.subTest(flag=flag, reason=reason), redirect_stderr(StringIO()) as stderr:
                R7.emit_refusal(state, error)
                refusal = decode(stderr.getvalue().encode())
                self.assertEqual((refusal["reason"], refusal["retry_after"]), (reason, delay))
                self.assertTrue(refusal["next_command"].endswith(flag))
                self.assertNotIn("private-details", stderr.getvalue())


    def test_phase_inventory_rechecks_process_starttime(self):
        record = self.record("phase")
        helper = record.process(42, "supervisor_waiter")
        holder = {"members": [{"pid": helper["pid"], "start_ticks": str(helper["starttime"])}]}
        record.tools_inventory("decision", holder=holder)
        # A reused PID cannot make the original waiter present in teardown.
        with patch.object(medicion, "process_identity", return_value={**helper, "starttime": 999}):
            record.tools_inventory("teardown", holder={**holder, "exit_members": holder["members"]})
        self.assertEqual(medicion.read(record.tools_evidence / "decision/helpers.json")["processes"], [helper])
        teardown = record.tools_evidence / "teardown"
        for name in ("pids.json", "helpers.json"):
            self.assertEqual(medicion.read(teardown / name)["processes"], [])
        self.assertEqual(medicion.read(teardown / "units.json")["units"], [])
        self.assertEqual(medicion.read(teardown / "holder.json")["holder"],
                         {"members": [], "exit_members": holder["members"]})


class NativeMedicion(unittest.TestCase):
    def attempt(self, *, fail_grant_observation=False):
        root = Path(self.enterContext(TemporaryDirectory()))
        directory = root / "medicion"
        tools = ToolsFixture(Contract(os.environ["FC_BOOT_CONTRACT_ROOT"]))
        tools.boot_owner = OWNER
        tools.expected["principal_id"] = OWNER
        request = tools.create()
        grant = request["grant"]
        psi = {"mode": "shadow", "scenario": "fixture"}
        trust = {role + "_key": (role, "fixture-" + role, key.public_key())
                 for role, key in tools.keys.items()}
        trust.update(host_id=grant["host_id"], sign_witness=tools.sign_witness, psi_policy=psi,
                     ttl_ns=(int(grant["expires_mono_ns"]) - int(grant["issued_mono_ns"]),))
        admission = {**{k: grant[k] for k in ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")},
                     "schema": "vp.admission_request/v1", "request_id": grant["admission_request_id"],
                     "requested_ram_bytes": grant["ram_reservation_bytes"], "profile": request["profile"]}
        job = {"admission": admission, "create_request_id": request["request_id"],
               "stage_identity": {"run_id": "fixture", "cell_id": "fixture", "block_id": "fixture", "arm": "A"}}
        peer = {"pid": 31, "starttime": 10, "role": "tools", "cgroup": "/fixture/vp-fcbootl.service",
                "cgroup_unit": "vp-fcbootl.service"}
        identity = {"boot_id": grant["boot_id"], "build": {"head_sha": "fixture", "tree_sha": "fixture"},
                    "pins": {"tools_process": peer}}
        medicion.assignment(directory, "fixture", identity, {"run_id": "fixture", "arm": "A", "ordinal": 1})
        record = medicion.Attempt(directory)
        runtime = RuntimeFixture(root)
        counters = root / "resource-fixture.scope"
        counters.mkdir()
        (counters / "cpuset.cpus.effective").write_text("0-15\n")
        (counters / "memory.peak").write_text("512\n")
        (counters / "cpu.stat").write_text("usage_usec 777\n")
        launch, retire = runtime.launch, runtime.retire

        def capture_identity(pid, role, *, starttime=None):
            if role == "tools":
                return peer
            return {"pid": pid, "starttime": int(starttime or 10), "role": role,
                    "cgroup": str(counters), "cgroup_unit": counters.name}

        def launch_measured(profile, stage):
            launch(profile, stage)
            runtime.measurement.process(41, "supervisor", starttime=10)
            runtime.measurement.process(runtime.vmm.pid, "runtime", starttime=runtime.pid_ticks)
            runtime.measurement.workload_scope(SimpleNamespace(scope=counters))
            runtime.measurement.observed["vm_incarnation"] = "fixture-invocation"
            runtime.measurement.tools_inventory("decision", leaf=counters, holder={"invocation_id": "fixture-invocation"})

        def retire_measured():
            result = retire()
            runtime.measurement.usage(counters, final=True, persist=False)
            runtime.measurement.tools_inventory("teardown", leaf=counters, holder={"invocation_id": "fixture-invocation"})
            return result

        runtime.launch, runtime.retire = launch_measured, retire_measured
        client = Mock()

        def call(operation, body):
            client.measurement.attach(peer["pid"])
            if operation == "grant":
                self.assertEqual(body, admission)
                return grant
            self.assertEqual(operation, "claim")
            return tools.claim(body)

        client.call.side_effect = call
        client.release_claim.side_effect = lambda _, witness: tools.release(witness)
        real_write = medicion.write_record
        faults = []

        def fault(path, value, **kwargs):
            if fail_grant_observation and path == record.detail and value["authority_attempt_id"] and not faults:
                faults.append(path)
                raise PermissionError("injected post-grant checkpoint failure")
            return real_write(path, value, **kwargs)

        original_read = medicion.read_kernel
        with (patch.object(medicion, "process_identity", side_effect=capture_identity),
              patch.object(medicion, "write_record", side_effect=fault),
              patch.object(medicion, "read_kernel", side_effect=lambda path: "0-15"
                           if path.name == "cpuset.cpus" else original_read(path))):
            _, sumsq, release = run_attempt(
                client, tools.contract, trust, job, root, lambda *_: (
                    runtime, lambda *_: {"id": "fixture-custody", "sha256": digest({"retired": True})}),
                measurement=record)
        self.assertEqual(sumsq, 385)
        self.assertEqual(len(faults), int(fail_grant_observation))
        self.assertFalse(runtime.scope.exists())
        tools.verify(release, "tools")
        self.assertEqual(decode((root / release["attempt_id"] / "release.json").read_bytes()), release)
        return record, release

    def test_medicion_c03(self):
        observer_path = Path(os.environ["MEDICION_C03_OBSERVER"])
        self.assertEqual(sha256(observer_path.read_bytes()).hexdigest(),
                         "0261f2fdce88f6f6999ddbe9343f724fa3b941acbb5b7db4f9dc9591d672203c")
        spec = spec_from_file_location("medicion_c03_observer", observer_path)
        observer = module_from_spec(spec)
        spec.loader.exec_module(observer)
        record, receipt = self.attempt()
        export = record.directory / "c03-stages.jsonl"
        raw = (export if export.exists() else record.timeline).read_bytes()
        try:
            stamps, truncated = observer.parse_stages(raw, record.assigned["boot_id"])
        except observer.SourceConflict as error:
            self.fail(f"Medicion rejected native output: {error}")
        self.assertFalse(truncated)
        self.assertTrue(observer.terminal_stage_export(stamps))
        self.assertEqual([row["stage"] for row in stamps],
                         ["pre_attach", "launcher_start", "sdk_attach", "create", "ready",
                          "work_start", "work_end", "stop", "retire"])
        full = [decode(row) for row in record.timeline.read_bytes().splitlines()]
        self.assertEqual(full[7]["stage"], "verify")
        self.assertEqual(full[-1]["stage"], "debit-signed")
        terminal = medicion.read(record.terminal)
        self.assertEqual(terminal["outcome"], "ok")
        self.assertEqual(terminal["release_receipt_id"], receipt["receipt_id"])

    def test_tools_inventory_and_independent_guest_output(self):
        record, release = self.attempt()
        timeline = [decode(row) for row in record.tools_timeline.read_bytes().splitlines()]
        stages = [row["stage"] for row in timeline]
        self.assertEqual(stages[:4], ["client_request", "pre_attach", "launcher_start", "sdk_attach"])
        self.assertEqual(stages[-1], "debit-signed")
        self.assertLess(stages.index("grant_verified"), stages.index("grant_claimed"))
        self.assertLess(stages.index("ready"), stages.index("first_work_verified"))
        self.assertTrue(all(row["clock"] == "CLOCK_MONOTONIC" and row["join_id"] == "fixture"
                            and row["producer"] == "main_owner" for row in timeline))
        self.assertTrue(all(a["t_mono_ns"] < b["t_mono_ns"] for a, b in zip(timeline, timeline[1:])))
        self.assertIsNone(timeline[0]["vm_incarnation"])
        self.assertEqual(timeline[-1]["vm_incarnation"], "fixture-invocation")
        evidence = record.tools_evidence
        slot = medicion.read(evidence / "INDEX/SLOT.json")
        self.assertEqual(slot["authority_attempt_id"], release["attempt_id"])
        self.assertEqual(slot["slot_id"], release["slot_id"])
        profile = medicion.read(evidence / "profile.json")
        self.assertEqual(digest(profile["profile"]), profile["profile_sha256"])
        self.assertEqual(medicion.read(evidence / "guest-output-10.json")["guest_result"], 385)
        for edge in ("decision", "teardown"):
            path = evidence / edge
            self.assertTrue(all(item["starttime"] > 0 for item in medicion.read(path / "pids.json")["processes"]))
            self.assertIn("vp-fcbootl.service", medicion.read(path / "units.json")["units"])
            self.assertEqual(medicion.read(path / "holder.json")["holder"]["invocation_id"], "fixture-invocation")
            self.assertEqual(medicion.read(path / "cgroup.json")["records"]["memory.peak"], "512")
            self.assertEqual(medicion.read(path / "helpers.json")["processes"], [])

    def test_checkpoint_failure_does_not_interrupt_signed_retirement(self):
        try:
            record, receipt = self.attempt(fail_grant_observation=True)
        except PermissionError as error:
            self.fail(f"Telemetry interrupted a granted reservation: {error}")
        terminal = medicion.read(record.terminal)
        self.assertEqual(terminal["outcome"], "held")
        self.assertEqual(terminal["release_receipt_id"], receipt["receipt_id"])
