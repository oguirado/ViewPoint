"""Run the native owner settlement cuts under unshare -Urpf --mount-proc."""

from contextlib import redirect_stderr
import errno
from functools import partial
from io import StringIO
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from traceback import print_exc
import unittest
from unittest.mock import Mock, patch

import fc_boot
import fc_boot_tier1 as tier1
from fc_boot import Contract, canonical, decode, digest, write_record
from fc_boot_owner import OWNER, TOOLS_SOCKET, OutcomeUnknown, SocketTools, main, read_record, run_attempt, run_config
from test_fc_boot import RuntimeFixture, ToolsFixture, ticks


class SettlementCuts(unittest.TestCase):
    def setUp(self):
        # Require a mapped, unprivileged user and a private /proc before forking.
        self.assertEqual(os.getuid(), 0)
        inside, outside, size = map(int, Path("/proc/self/uid_map").read_text().split())
        self.assertTrue(inside == 0 and outside > 0 and size == 1 and os.getpid() > 1)
        self.assertTrue(Path("/proc/1/root").exists())

    def cut(self, boundary):
        root = Path(self.enterContext(TemporaryDirectory()))
        contract = Contract(os.environ["FC_BOOT_CONTRACT_ROOT"])
        tools = ToolsFixture(contract)
        tools.boot_owner = OWNER
        tools.expected["principal_id"] = OWNER
        request = tools.create()
        grant = request["grant"]
        attempt = root / grant["attempt_id"]
        signed = root / "tools-signed.json"
        terminal = attempt / "terminal.json"
        release = attempt / "release.json"
        admission = {**{k: grant[k] for k in ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")},
                     "schema": "vp.admission_request/v1", "request_id": grant["admission_request_id"],
                     "requested_ram_bytes": grant["ram_reservation_bytes"], "profile": request["profile"]}
        job = {"admission": admission, "create_request_id": request["request_id"],
               "stage_identity": {"run_id": "fixture", "cell_id": "fixture", "block_id": "fixture", "arm": "A"}}
        trust = {role + "_key": (role, "fixture-" + role, key.public_key())
                 for role, key in tools.keys.items()}
        trust.update(host_id=grant["host_id"], sign_witness=tools.sign_witness,
                     psi_policy={"mode": "shadow", "scenario": "fixture"},
                     ttl_ns=(int(grant["expires_mono_ns"]) - int(grant["issued_mono_ns"]),))
        config = {"mode": TOOLS_SOCKET, "host_id": trust["host_id"], "journal_root": str(root), "single": job,
                  "contract_root": os.environ["FC_BOOT_CONTRACT_ROOT"], "socket_path": str(root / "unused.sock")}
        observed_release = []
        observed_claim_replays = []
        interrupted = False
        ordinary_137 = boundary == "ordinary_exit_after_force_intent"
        delayed_ack = boundary == "after_delivery_before_checkpoint_with_delayed_exit"
        before_ack = boundary == "after_delivery_before_checkpoint" or delayed_ack
        force_cut = (boundary in {"after_forced_signal", "before_forced_signal"} or ordinary_137 or before_ack)
        bad_wait = boundary == "after_supervisor_report"
        native_cut = force_cut or bad_wait or boundary in {"before_native_exits", "before_native_retirement"}
        policy = Mock(value={name + "_root": str(root / name) for name in ("cgroup", "runtime", "evidence")})
        if native_cut:
            (root / "evidence").mkdir(mode=0o700)
            policy_pin = root / "policy.json"
            write_record(policy_pin, policy.value)
            config["tier1_policy"] = {"path": str(policy_pin), "sha256": digest(policy.value)}

        def prepare(*_):
            native = tier1.NativeTier1(policy, grant, attempt)
            return native, native.observe

        policy.prepare.side_effect = prepare

        def stop(point):
            if interrupted and boundary == point:
                os.write(ready, b"x")
                signal.pause()
                raise AssertionError("interruption did not terminate the owner")

        class FixtureSocket(SocketTools):
            def _exchange(self, frame, message):
                self_test.assertEqual(frame, canonical(message) + b"\n")
                op = message["op"]
                if op == "grant":
                    return grant
                if op == "claim":
                    observed_claim_replays.append(message["transaction_id"])
                    return tools.claim(message["body"])
                self_test.assertEqual(op, "release")
                observed_release.append(message["transaction_id"])
                if signed.exists():
                    settled = read_record(signed)
                    self_test.assertEqual(settled["request"], message)
                else:
                    if boundary != "legacy_signed":
                        self_test.assertTrue(terminal.is_file(), "Tools was asked to sign before the native terminal")
                    tools.claimed = read_record(attempt / "claim-intent.json")
                    settled = {"request": message, "receipt": tools.release(message["body"])}
                    write_record(signed, settled)
                stop("legacy_signed" if boundary == "legacy_signed" else "tools_signed")
                return settled["receipt"]

            def release_claim(self, claim, witness):
                stop("native_terminal")
                return super().release_claim(claim, witness)

            def _finish(self):
                if release.exists():
                    stop("local_debit")
                super()._finish()
                if release.exists():
                    stop("pending_cleared")

        self_test = self
        client = FixtureSocket(root, contract, root / "unused.sock", tier1=True)
        source_write = fc_boot.write_record

        def write_then_cut(path, value, **kwargs):
            if boundary == "legacy_signed" and path.parent == attempt and path.name in {
                    "outcome.json", "retirement.json", "settlement.json", "terminal.json"}:
                # Reproduce the preceding writer's release-before-terminal journal.
                return {"id": path.name, "sha256": digest(value)}
            if path == attempt / "settlement.json":
                stop("before_settlement")
            result = source_write(path, value, **kwargs)
            if path == attempt / "settlement.json":
                stop("settlement_checkpoint")
            return result

        def write_native_then_cut(path, value, **kwargs):
            if path.name == "native-exits.json":
                stop("before_native_exits")
                stop("after_supervisor_report")
            if path.name == "native-retirement.json":
                stop("before_native_retirement")
            result = source_write(path, value, **kwargs)
            if path.name == "native-stop.json" and value.get("signal_delivered"):
                stop("after_forced_signal")
            return result

        if before_ack:
            # This supervisor outlives the owner. Its input gate models a
            # frozen supervisor which cannot reap the runtime until thawed.
            program = """
import json, os, subprocess, sys
from pathlib import Path
attempt = Path(sys.argv[1])
with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"],
                      start_new_session=True) as vm:
    print(vm.pid, flush=True)
    if sys.stdin.readline() != "thaw\\n":
        sys.exit(2)
    result = vm.wait(timeout=3)
    assert result == -9
    code = 128 - result
    (attempt / "native-supervisor-wait.json").write_text(
        json.dumps({"pid": os.getpid(), "returncode": code}) + "\\n")
    sys.exit(code)
"""
            supervisor = self.enterContext(subprocess.Popen(
                [sys.executable, "-I", "-c", program, str(attempt)], start_new_session=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
            self.addCleanup(supervisor.stdin.close)
            self.assertTrue(select.select([supervisor.stdout], [], [], 3)[0])
            runtime_pid = int(supervisor.stdout.readline())
            runtime_ticks, supervisor_ticks = ticks(runtime_pid), ticks(supervisor.pid)

        read_ready, ready = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(read_ready)
            os.setsid()
            interrupted = True
            try:
                runtime = RuntimeFixture(root)
                observe = lambda *_: {"id": "fixture-custody", "sha256": digest({"retired": True})}
                if native_cut:
                    native, observe = prepare()
                    native.scope.mkdir(parents=True)
                    native.workspace.mkdir(parents=True, mode=0o700)
                    native.scope_id, native.cgroup_root_id = tier1.identity(native.scope), tier1.identity(native.root)
                    native.workspace_id = tier1.identity(native.workspace)
                    native.runtime_root_id = tier1.identity(native.runtime_root)
                    native.spawn_attempted = native.bootstrap_released = True
                    native.process = Mock(returncode=0, **{"poll.return_value": 0})
                    native.api_seen = True
                    native.supervisor = {"pid": 2_000_000_000, "start_ticks": "11", "role": "supervisor"}
                    native.runtime = {"pid": 2_000_000_001, "start_ticks": "12", "role": "runtime"}
                    status_path = attempt / "native-sandbox-status.jsonl"
                    policy.harness.pid_identity.side_effect = FileNotFoundError

                    def report(code, supervisor_code):
                        startup = canonical({"child-pid": native.runtime["pid"], "mnt-namespace": 123}) + b"\n"
                        final = b"" if code is None else canonical({"exit-code": code}) + b"\n"
                        status_path.write_bytes(startup + final)
                        status_path.chmod(0o600)
                        native.status_id = tier1.identity(status_path)
                        wait_path = attempt / "native-supervisor-wait.json"
                        wait = b"" if supervisor_code is None else canonical(
                            {"pid": native.supervisor["pid"], "returncode": supervisor_code}) + b"\n"
                        wait_path.write_bytes(wait)
                        wait_path.chmod(0o600)
                        native.wait_id = tier1.identity(wait_path)

                    real_signal = signal.pidfd_send_signal

                    def dispatch_signal(pid, _fd):
                        self.assertEqual(pid, native.runtime["pid"])
                        stop("before_forced_signal")
                        stop("ordinary_exit_after_force_intent")
                        self.assertEqual(pid, runtime_pid if before_ack else runtime.vmm.pid)
                        self.assertTrue(type(pid) is int and pid > 1 and pid not in {os.getpid(), os.getpgrp()})
                        self.assertEqual(os.getpgid(pid), pid)
                        fd = os.pidfd_open(pid)
                        try:
                            real_signal(fd, signal.SIGKILL)
                        finally:
                            os.close(fd)
                        if before_ack:
                            stop(boundary)
                        self.assertEqual(runtime.vmm.wait(timeout=3), -signal.SIGKILL)
                        fixture_retire()
                        report(137, 137)
                        (native.scope / "cgroup.procs").write_text("")
                        return True

                    def freeze(frozen, _deadline):
                        (native.scope / "cgroup.freeze").write_text(f"{int(frozen)}\n")

                    def retire_native():
                        # The subprocess fixture supplies the workload result.
                        # Reap it before injecting native retirement boundaries.
                        if boundary == "after_forced_signal":
                            native.runtime.update(pid=runtime.vmm.pid, start_ticks="12")
                        else:
                            fixture_retire()
                        if before_ack:
                            native.runtime.update(pid=runtime_pid, start_ticks=runtime_ticks)
                            native.supervisor.update(pid=supervisor.pid, start_ticks=supervisor_ticks)
                        if before_ack:
                            # Bubblewrap omits the final status frame after a signal.
                            report(None, None)
                        else:
                            report(0, -signal.SIGKILL if bad_wait else 0)
                        native.status_stream = status_path.open("rb", buffering=0)
                        native.status_stream.readline()
                        if bad_wait:
                            with patch.object(native, "read_status", side_effect=lambda _: stop("after_supervisor_report")):
                                return native.retire()
                        if not force_cut:
                            return native.retire()
                        native.process.poll.return_value = None
                        (native.scope / "cgroup.procs").write_text(
                            f"{native.supervisor['pid']} {native.runtime['pid']}\n")
                        identities = {member["pid"]: int(member["start_ticks"])
                                      for member in (native.supervisor, native.runtime)}
                        policy.harness.pid_identity.side_effect = identities.__getitem__
                        with (patch.object(native, "members", return_value={
                                  native.supervisor["pid"], native.runtime["pid"]}),
                              patch.object(native, "_freeze", side_effect=freeze),
                              patch.object(native, "_signal_member", side_effect=dispatch_signal, create=True),
                              patch.object(tier1.signal, "pidfd_send_signal",
                                           side_effect=lambda fd, _: dispatch_signal(native.runtime["pid"], fd))):
                            native.pidfds[native.runtime["pid"]] = -1
                            return native.retire()

                    fixture_retire = runtime.retire
                    runtime.retire = retire_native
                with (patch.object(fc_boot, "write_record", side_effect=write_then_cut),
                      patch.object(tier1, "write_record", side_effect=write_native_then_cut),
                      patch.object(tier1.NativeTier1, "members", return_value=set())):
                    run_attempt(client, contract, trust, job, root, lambda *_: (
                        runtime, observe))
            except Exception:
                print_exc()
            finally:
                os._exit(2)
        os.close(ready)
        try:
            with os.fdopen(read_ready, "rb") as pipe:
                reached = bool(select.select([pipe], [], [], 12)[0] and pipe.read(1) == b"x")
        finally:
            if (type(pid) is int and pid > 1 and pid != os.getpid()
                    and os.getpgid(pid) == pid and pid != os.getpgrp()):
                fd = os.pidfd_open(pid)
                try:
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                finally:
                    os.close(fd)
            _, status = os.waitpid(pid, 0)
        self.assertTrue(reached, f"owner did not reach {boundary}")
        self.assertEqual(os.waitstatus_to_exitcode(status), -signal.SIGKILL)

        original = terminal.read_bytes() if terminal.exists() else None
        if boundary in {"native_terminal", "tools_signed", "local_debit", "pending_cleared"}:
            self.assertIsNotNone(original)
        if boundary in {"before_settlement", "settlement_checkpoint", "native_terminal"}:
            self.assertFalse(signed.exists())
            self.assertEqual(client._load()["op"], "claim")
        if boundary in {"legacy_signed", "tools_signed", "local_debit"}:
            self.assertEqual(client._load(), read_record(signed)["request"])
        if boundary in {"legacy_signed", "before_settlement"}:
            self.assertIsNone(original)
            self.assertFalse((attempt / "settlement.json").exists())
        if boundary == "legacy_signed":
            self.assertEqual(read_record(attempt / "witness.json"), client._load()["body"])
            self.assertEqual(client._load()["body"]["proof"]["kind"], "reaped")
        if boundary in {"local_debit", "pending_cleared"}:
            self.assertEqual(read_record(release), read_record(signed)["receipt"])
        if boundary == "pending_cleared":
            self.assertFalse(client.pending.exists())
        if native_cut:
            self.assertEqual(client._load()["op"], "claim")
            self.assertEqual(read_record(attempt / "outcome.json")["terminal"]["result"], 385)
            self.assertFalse(signed.exists())
            self.assertFalse((attempt / "native-retirement.json").exists())
            self.assertFalse((attempt / "retirement.json").exists())
        if force_cut or bad_wait or boundary == "before_native_exits":
            self.assertFalse((attempt / "native-exits.json").exists())
        policy.harness.pid_identity.side_effect = FileNotFoundError
        if force_cut:
            native, _ = prepare()
            (native.scope / "cgroup.events").write_text("frozen 1\n" if before_ack else "frozen 0\n")
            if ordinary_137:
                status = subprocess.run([sys.executable, "-I", "-c", "raise SystemExit(137)"]).returncode
                self.assertEqual(status, 137)
                roster = read_record(attempt / "native-stop.json")["members"]
                (attempt / "native-sandbox-status.jsonl").write_bytes(
                    canonical({"child-pid": roster[0]["pid"], "mnt-namespace": 123})
                    + b"\n" + canonical({"exit-code": status}) + b"\n")
                (attempt / "native-supervisor-wait.json").write_bytes(
                    canonical({"pid": roster[1]["pid"], "returncode": status}) + b"\n")

        def assert_runner_refusal(pending):
            spec = spec_from_file_location("fcbootl_r7", Path(__file__).resolve().parents[2] / "tools/fcbootl-r7.py")
            r7 = module_from_spec(spec)
            spec.loader.exec_module(r7)
            state = root / "runner"
            config_path = root / "fixture-owner.json"
            write_record(config_path, config, replace=True)
            with redirect_stderr(StringIO()) as stderr:
                status = main(["fcbootl", "--inside-owner", "--config", str(config_path),
                               "--socket", config["socket_path"], "--replay-pending"],
                              report_failure=partial(r7.emit_refusal, state, run_id="fixture-run"))
            self.assertEqual(status, 4)
            refusal = decode(stderr.getvalue().encode())
            self.assertEqual((refusal["reason"], refusal["retry_after"]), ("OUTCOME_UNKNOWN", 0))
            self.assertEqual(refusal["transaction_id"], pending["transaction_id"])
            self.assertTrue(refusal["next_command"].endswith("--run-id fixture-run --replay-pending"))

        def rmdir(path):
            if force_cut and path == native.scope:
                self.assertEqual((path / "cgroup.freeze").read_text(), "0\n")
                for name in ("cgroup.events", "cgroup.freeze", "cgroup.procs"):
                    (path / name).unlink()
            original_rmdir(path)

        original_rmdir = Path.rmdir
        with (patch.object(Path, "rmdir", rmdir), patch("fc_boot_owner.load_signers",
                    return_value=(trust["tools_key"], trust["main_key"], tools.sign_witness)),
              patch("fc_boot_owner.SocketTools", return_value=client),
              patch.object(tier1, "Tier1Policy", return_value=policy),
              patch.object(tier1.NativeTier1, "members", return_value=set()) as members,
              patch("fc_boot_owner.load_adapter", return_value=lambda *_: (
                    None, lambda *_: {"id": "fixture-custody", "sha256": digest({"retired": True})}))):
            if boundary == "before_native_exits":
                pending = client._load()
                status_path = attempt / "native-sandbox-status.jsonl"
                complete_status = status_path.read_bytes()
                members.return_value = {123}
                with self.assertRaises(OutcomeUnknown) as populated:
                    run_config(config, replay_pending=True)
                self.assertEqual(populated.exception.reply["transaction_id"], pending["transaction_id"])
                assert_runner_refusal(pending)
                members.return_value = set()
                status_path.write_bytes(complete_status[:-1])
                with self.assertRaises(OutcomeUnknown) as torn:
                    run_config(config, replay_pending=True)
                self.assertEqual(torn.exception.reply["transaction_id"], pending["transaction_id"])
                assert_runner_refusal(pending)
                status_path.write_bytes(complete_status)
                self.assertEqual(client._load(), pending)
                self.assertFalse(release.exists())
                self.assertFalse(signed.exists())
            if bad_wait:
                pending = client._load()
                with self.assertRaises(OutcomeUnknown) as failure:
                    run_config(config, replay_pending=True)
                self.assertEqual(failure.exception.reply["transaction_id"], pending["transaction_id"])
                assert_runner_refusal(pending)
                self.assertEqual(client._load(), pending)
                self.assertFalse(signed.exists())
                self.assertFalse((attempt / "native-exits.json").exists())
                return
            if force_cut:
                native, _ = prepare()
                self.assertEqual((native.scope / "cgroup.freeze").read_text(), "1\n")
                if ordinary_137:
                    pending = client._load()
                    assert_runner_refusal(pending)
                    self.assertEqual(client._load(), pending)
                    exits = read_record(attempt / "native-exits.json")["members"]
                    self.assertEqual(exits[0]["exit"], {"kind": "unobserved"})
                    self.assertEqual(exits[1]["exit"], {"kind": "exit", "code": 137})
                    self.assertFalse(signed.exists())
                    self.assertFalse(release.exists())
                    self.assertFalse((attempt / "native-retirement.json").exists())
                    assert_runner_refusal(pending)
                    self.assertEqual(read_record(attempt / "native-exits.json")["members"], exits)
                    return
                if before_ack:
                    pending = client._load()
                    checkpoint = read_record(attempt / "native-stop.json")
                    self.assertTrue(checkpoint["forced"])
                    self.assertFalse(checkpoint["signal_delivered"])
                    members.return_value = {supervisor.pid}
                    policy.harness.pid_identity.side_effect = lambda pid: int(ticks(pid))

                    def thaw(frozen, _deadline):
                        if not frozen and members.return_value:
                            self.assertEqual(read_record(attempt / "native-stop.json").get("runtime_wait_status"),
                                             int(signal.SIGKILL), "Thaw would lose the kernel wait status")
                            supervisor.stdin.write("thaw\n")
                            supervisor.stdin.flush()
                            self.assertEqual(supervisor.wait(timeout=5), 137)
                            members.return_value = set()
                        (native.scope / "cgroup.freeze").write_text(f"{int(frozen)}\n")

                    with (patch.object(tier1.NativeTier1, "_freeze", side_effect=thaw),
                          patch.object(tier1.NativeTier1, "_signal_member") as redelivery):
                        if delayed_ack:
                            members.return_value = {runtime_pid, supervisor.pid}
                            runtime_stat = tier1.PROC / str(runtime_pid) / "stat"
                            read_text = Path.read_text
                            observations = 0

                            def delayed_stat(path, *args, **kwargs):
                                nonlocal observations
                                data = read_text(path, *args, **kwargs)
                                if path == runtime_stat:
                                    observations += 1
                                    if observations == 1:
                                        prefix, separator, fields = data.rpartition(") ")
                                        return prefix + separator + "S" + fields[1:]
                                return data

                            identities = {runtime_pid: int(runtime_ticks), supervisor.pid: int(supervisor_ticks)}
                            with (patch.object(Path, "read_text", delayed_stat),
                                  patch.object(policy.harness, "pid_identity", side_effect=identities.__getitem__),
                                  patch.object(tier1.os, "pidfd_open", side_effect=OSError(errno.ENOMEM, "fixture"))
                                  as open_pidfd):
                                assert_runner_refusal(pending)
                                open_pidfd.assert_called_once_with(runtime_pid)
                            self.assertGreaterEqual(observations, 2)
                            self.assertEqual((native.scope / "cgroup.freeze").read_text(), "0\n")
                            self.assertFalse(release.exists())
                        else:
                            with patch.object(tier1, "write_record", side_effect=OSError("fixture checkpoint failure")):
                                assert_runner_refusal(pending)
                            self.assertEqual((native.scope / "cgroup.freeze").read_text(), "1\n")
                        self.assertEqual(client._load(), pending)
                        receipt = run_config(config, replay_pending=True)
                        redelivery.assert_not_called()
                    self.assertEqual(observed_claim_replays, [pending["transaction_id"]] * 2)
                    checkpoint = read_record(attempt / "native-stop.json")
                    self.assertFalse(checkpoint["signal_delivered"])
                    self.assertEqual(checkpoint["runtime_wait_status"], int(signal.SIGKILL))
                    exits = read_record(attempt / "native-exits.json")["members"]
                    self.assertEqual(exits[0]["exit"], {"kind": "signal", "signal": signal.SIGKILL})
                    self.assertEqual(exits[1]["exit"], {"kind": "exit", "code": 137})
                elif boundary == "before_forced_signal":
                    # Model delivery during replay with the leaf still frozen.
                    roster = read_record(attempt / "native-stop.json")["members"]
                    members.return_value = {member["pid"] for member in roster}

                    def replay_signal(pid, _fd):
                        self.assertEqual(pid, roster[0]["pid"])
                        (attempt / "native-sandbox-status.jsonl").write_bytes(
                            canonical({"child-pid": pid, "mnt-namespace": 123}) + b'\n{"exit-code":137}\n')
                        with (attempt / "native-supervisor-wait.json").open("wb") as stream:
                            stream.write(canonical({"pid": roster[1]["pid"], "returncode": 137}) + b"\n")
                        members.return_value = set()
                        return True

                    policy.harness.pid_identity.side_effect = {member["pid"]: int(member["start_ticks"])
                                                               for member in roster}.__getitem__

                    def freeze(frozen, _deadline):
                        (native.scope / "cgroup.freeze").write_text(f"{int(frozen)}\n")
                        (native.scope / "cgroup.events").write_text(f"frozen {int(frozen)}\n")

                    pending = client._load()
                    stop_path = attempt / "native-stop.json"
                    stop_before = stop_path.read_bytes()
                    runtime_pid = roster[0]["pid"]
                    runtime_stat = tier1.PROC / str(runtime_pid) / "stat"
                    read_text = Path.read_text

                    def live_stat(path, *args, **kwargs):
                        if path == runtime_stat:
                            fields = ["0"] * 50
                            fields[0], fields[19] = "S", roster[0]["start_ticks"]
                            return f"{runtime_pid} (fixture) " + " ".join(fields)
                        return read_text(path, *args, **kwargs)

                    with (patch.object(tier1.os, "pidfd_open", side_effect=OSError(errno.ENOMEM, "fixture"))
                          as open_pidfd, patch.object(tier1.NativeTier1, "_freeze", side_effect=freeze),
                          patch.object(Path, "read_text", live_stat), patch.object(tier1, "STOP", 0.04),
                          patch.object(tier1.NativeTier1, "_signal_member") as delivery):
                        assert_runner_refusal(pending)
                        open_pidfd.assert_called_once_with(runtime_pid)
                        delivery.assert_not_called()
                    self.assertEqual((native.scope / "cgroup.freeze").read_text(), "0\n")
                    self.assertEqual(client._load(), pending)
                    self.assertEqual(stop_path.read_bytes(), stop_before)
                    self.assertFalse((attempt / "native-exits.json").exists())
                    self.assertFalse(release.exists())
                    with (patch.object(tier1.NativeTier1, "_signal_member", side_effect=replay_signal),
                          patch.object(tier1.os, "pidfd_open", side_effect=lambda _: os.open(os.devnull, os.O_RDONLY)),
                          patch.object(tier1.NativeTier1, "_freeze", side_effect=freeze),
                          patch.object(tier1.NativeTier1, "member_absence", return_value="pid_absent")):
                        receipt = run_config(config, replay_pending=True)
                else:
                    receipt = run_config(config, replay_pending=True)
            else:
                receipt = run_config(config, replay_pending=True)
            recovered_terminal = terminal.read_bytes()
            recovered_release = release.read_bytes()
            self.assertEqual(run_config(config, replay_pending=True), receipt)
            self.assertEqual(terminal.read_bytes(), recovered_terminal)
            self.assertEqual(release.read_bytes(), recovered_release)
        tools.verify(receipt, "tools")
        self.assertEqual(receipt["attempt_id"], attempt.name)
        self.assertEqual(receipt, read_record(release))
        self.assertFalse(client.pending.exists())
        if native_cut:
            native, _ = prepare()
            self.assertEqual(receipt["release_basis"], "reaped")
            self.assertFalse(native.scope.exists())
            self.assertFalse(native.workspace.exists())
        expected = [] if boundary in {"local_debit", "pending_cleared"} else [
            read_record(signed)["request"]["transaction_id"]]
        self.assertEqual(observed_release, expected)
        if boundary == "legacy_signed":
            self.assertEqual(read_record(terminal), {"authority": TOOLS_SOCKET, "code": "OUTCOME_UNKNOWN",
                                                    "reason": "ORIGINAL_NATIVE_RESULT_UNAVAILABLE"})
        else:
            self.assertEqual(read_record(terminal)["result"], 385)
        self.assertEqual(list(root.glob("*/terminal.json")), [terminal])
        if original is not None:
            self.assertEqual(terminal.read_bytes(), original)

    def test_waiter_records_signal_after_supervisor_writes_report(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        with (root / "report").open("w+b") as report, (root / "wait.json").open("w+b") as proof:
            os.fchmod(proof.fileno(), 0o600)
            read_notify, write_notify = os.pipe()
            self.addCleanup(os.close, read_notify)
            fds = (proof.fileno(), write_notify, report.fileno())
            supervisor = ("import os, sys, time; os.write(int(sys.argv[1]), "
                          + repr(b'{"exit-code":0}\n') + "); time.sleep(3)")
            with subprocess.Popen(
                    [sys.executable, "-I", "-B", "-c", tier1.WAIT_SUPERVISOR, ",".join(map(str, fds)),
                     sys.executable, "-I", "-c", supervisor, str(report.fileno())], pass_fds=fds) as waiter:
                os.close(write_notify)
                self.assertTrue(select.select([read_notify], [], [], 3)[0])
                pid = int(os.read(read_notify, 32))
                self.assertTrue(type(pid) is int and pid > 1 and pid not in {os.getpid(), os.getpgrp()})
                self.assertEqual(os.getpgid(pid), pid)
                report.seek(0)
                while not report.readline():
                    self.assertIsNone(waiter.poll())
                    time.sleep(0.01)
                    report.seek(0)
                fd = os.pidfd_open(pid)
                try:
                    tier1.NativeTier1._signal_member(pid, fd)
                finally:
                    os.close(fd)
                self.assertEqual(waiter.wait(timeout=3), 0)
            self.assertEqual(read_record(root / "wait.json"), {"pid": pid, "returncode": -signal.SIGKILL})
            self.assertFalse(Path(f"/proc/{pid}").exists())

    def test_timed_out_description_is_reaped(self):
        path = Path(__file__).resolve().parents[2] / "tools/fcbootl-paired.py"
        spec = spec_from_file_location("fcbootl_paired", path)
        paired = module_from_spec(spec)
        spec.loader.exec_module(paired)
        children = []
        spawn = subprocess.Popen

        def record_child(*args, **kwargs):
            child = spawn(*args, **kwargs)
            children.append(child)
            return child

        with patch.object(paired.subprocess, "Popen", side_effect=record_child):
            with self.assertRaises(subprocess.TimeoutExpired):
                paired.wait_runner([sys.executable, "-c", "import time; time.sleep(2)"], 0.05, offline=True)
        child, = children
        self.assertEqual(child.returncode, -signal.SIGKILL)

    def test_settlement_checkpoint(self):
        self.cut("settlement_checkpoint")

    def test_before_settlement_checkpoint(self):
        self.cut("before_settlement")

    def test_before_native_retirement_checkpoint(self):
        self.cut("before_native_retirement")

    def test_forced_signal_before_exit_checkpoint(self):
        self.cut("after_forced_signal")

    def test_owner_dies_after_delivery_before_checkpoint(self):
        self.cut("after_delivery_before_checkpoint")

    def test_delayed_kernel_status_survives_pidfd_failure_after_delivery(self):
        self.cut("after_delivery_before_checkpoint_with_delayed_exit")

    def test_forced_intent_before_signal(self):
        self.cut("before_forced_signal")

    def test_ordinary_exit_137_after_force_intent(self):
        self.cut("ordinary_exit_after_force_intent")

    def test_supervisor_signalled_after_final_report(self):
        self.cut("after_supervisor_report")

    def test_before_native_exits_checkpoint(self):
        self.cut("before_native_exits")

    def test_replay_pre_upgrade_signed_release(self):
        self.cut("legacy_signed")

    def test_native_terminal(self):
        self.cut("native_terminal")

    def test_tools_signed(self):
        self.cut("tools_signed")

    def test_local_debit(self):
        self.cut("local_debit")

    def test_pending_cleared(self):
        self.cut("pending_cleared")


if __name__ == "__main__":
    unittest.main()
