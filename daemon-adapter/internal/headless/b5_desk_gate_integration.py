"""Offline B5 gate lifecycle against the pinned Tools server and desk fixtures."""

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import test_vp_qemu_desk as tools_desk
from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
from tools import vp_fc_wire as wire

import b5_desk_gate as gate
import b5_desk_driver as driver
from b5_desk_driver_integration import ADAPTER as DESK
from fc_boot import write_record
from fc_boot_owner import read_record

DISPATCH = '''

def dispatch(inventory, root, incarnation, expires_mono_ns):
    """Deliver one no-op input only to the live, unexpired desk this inventory registered."""
    import time
    if incarnation != inventory["incarnation"]:
        return {"dispatches": 0, "code": "DESK_REPLACED"}
    if time.monotonic_ns() >= int(expires_mono_ns):
        return {"dispatches": 0, "code": "DESK_EXPIRED"}
    return {"dispatches": 1, "code": None}
'''
LEAKY = DISPATCH.replace('{"dispatches": 0, "code": "DESK_EXPIRED"}', '{"dispatches": 1, "code": None}')
USURPER = DISPATCH.replace('{"dispatches": 0, "code": "DESK_REPLACED"}', '{"dispatches": 1, "code": None}')
BLIND = DISPATCH.replace('{"dispatches": 1, "code": None}', '{"dispatches": 0, "code": None}')
TOUCH_OBSERVER = '''

def observe_touches(inventory, root, stage):
    """Sample live-through-retirement fixture touch telemetry for this desk incarnation."""
    import json, time
    from pathlib import Path
    root = Path(root)
    state_file = root / "fixture-touch-observer.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {
        "incarnation": inventory["incarnation"], "seq": 0, "touches": 0,
    }
    touch_log = root / "fixture-operator-touches.log"
    logged = len(touch_log.read_text(encoding="utf-8").splitlines()) if touch_log.exists() else 0
    state["seq"] += 1
    state["touches"] = max(state["touches"], logged)
    state_file.write_text(json.dumps(state), encoding="utf-8")
    retired_ready = stage == "retired" and (root / "closure.json").exists()
    return {
        "observer": "fixture-xpra-private-bridge",
        "incarnation": inventory["incarnation"],
        "stage": stage,
        "operator_touches": state["touches"],
        "sample_seq": state["seq"],
        "sampled_mono_ns": str(time.monotonic_ns()),
        "sampled_through_retirement": retired_ready,
    }
'''
TOUCHED = TOUCH_OBSERVER.replace('state["touches"] = max(state["touches"], logged)',
                                 'state["touches"] = max(1, state["touches"], logged)')
DISPLAY_LEAK = '''

_CLEAN_LAUNCH = launch
def launch(grant, claim, root):
    inventory = _CLEAN_LAUNCH(grant, claim, root)
    if inventory is not None:
        (Path(PROC) / "4210" / "environ").write_bytes(b"PATH=/usr/bin\\x00DISPLAY=:0\\x00")
    return inventory
'''
BLOCKED = [("LIVE_LINES_INVALID", "Cannot verify LIVE_LINES at record 275."),
           ("op_unbound", "The registered successor leaves vp_capsule_call.add, vp_capsule_call.stop unbound."),
           ("TOOLS_DESK_AUTHORITY_UNAVAILABLE",
            "The pinned Tools service entry point has no QEMU desk capacity or trusted lifecycle fence.")]
# LIVE_LINES rule v2: another front's row with an unescaped quote, as the live ledger carries it.
FOREIGN_ROW = (b'{"at":"2026-11-27T04:42:16+01:00","front":"LegacyVision","event":"END","what":"EliteRawCapture2",'
               b'"note":"unit8a.sh: line 52: `  { echo "# Diffstat $base..HEAD"; git diff --stat "$base" HEAD; } >')


class GateLifecycle(unittest.TestCase):
    def setUp(self):
        self.tools = tools_desk.QemuDesk()
        self.addCleanup(self.tools.doCleanups)
        self.tools.setUp()
        self.fx = self.tools.fx
        self.fx.boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        self.tools.headroom = replace(self.tools.headroom, boot_id=self.fx.boot)
        self.state = self.tools.root / "livedrv-B5"
        self.state.mkdir(mode=0o700)
        self.ledger = self.tools.root / "LIVE_LINES.jsonl"
        self.ledger.touch()
        self.receipts = self.tools.root / "receipts"
        self.run_id = "b" * 32
        self.enterContext(patch.object(gate.preflight, "check_tools", return_value=None))
        self.enterContext(patch.object(gate.preflight, "DESK_PROFILE_SHA256", self.tools.pin))
        self.fenced = set()
        # Tools owns the launch fence: register each opened desk the way its own fixture does.
        send = gate.send

        def fenced(state, run_id, mode, live_lines):
            status, reply = send(state, run_id, mode, live_lines)
            if mode == "--open" and status == 0 and reply.get("launch") is not None and run_id not in self.fenced:
                claim = read_record(self.journal / f"desk-{run_id}" / "claim.json")
                self.assertTrue(self.fx.service.begin_desk_launch(claim, self.tools.peer))
                self.assertTrue(self.fx.service.register_desk_launch(claim, self.tools.peer, reply["launch"]))
                self.fenced.add(run_id)
            return status, reply

        for name, value, replacement in (("send", gate.send, fenced), ("blockers", gate.preflight.blockers, lambda *_, **__: [])):
            patcher = patch.object(gate if name == "send" else gate.preflight, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def install(self, source=DESK + DISPATCH + TOUCH_OBSERVER):
        self.journal = self.tools.root / "driver-journal"
        self.journal.mkdir(mode=0o700, exist_ok=True)
        path = self.tools.root / "fixture_desk_adapter.py"
        path.write_text(source % (str(self.fx.cgroups), str(self.fx.proc), str(self.fx.runtime)), encoding="utf-8")
        profile, guardian = self.tools.root / "desk-profile.json", self.tools.root / "guardian.json"
        write_record(profile, self.tools.profile, replace=True)
        write_record(guardian, self.tools.policy, replace=True)
        write_record(self.state / "owner.json", {
            "mode": "TOOLS_SOCKET", "host_id": self.fx.config["host_id"], "socket_path": self.fx.endpoint,
            "contract_root": str(wire.SCHEMA_ROOT), "journal_root": str(self.journal),
            "live_lines": str(self.ledger),
            "cgroup_root": str(self.fx.cgroups), "runtime_root": str(self.fx.runtime),
            "evidence_root": str(self.fx.evidence), "proc_root": str(self.fx.proc),
            "tools_signer": {"iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1],
                             "key_path": str(self.fx.private_keys["tools"][1])},
            "main_signer": {"iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1],
                            "key_path": str(self.fx.private_keys["main"][0])},
            "profile": {"path": str(profile), "sha256": self.tools.pin},
            "guardian": {"path": str(guardian), "sha256": wire.digest(self.tools.policy)},
            "adapter": {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}}, replace=True)

    @property
    def attempt(self):
        return self.state / "gate" / f"desk-{self.run_id}"

    def invoke(self, mode, *extra, rc=0):
        argv = ["--inside-scope"] * (mode == "--run") + [mode, "--state", str(self.state), "--live-lines",
                                                         str(self.ledger), "--socket", str(self.fx.endpoint), *extra]
        out, err = io.StringIO(), io.StringIO()
        with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                redirect_stdout(out), redirect_stderr(err):
            status = gate.main(argv)
        self.assertEqual(status, rc, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue())

    def rows(self):
        return [json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines()]

    def bracket(self):
        return [(row["event"], row["what"], row.get("rc")) for row in self.rows() if row["what"] == gate.WHAT]

    @staticmethod
    def resumes(reply):
        argv = reply["next_command"]["argv"]
        return argv[argv.index("--run-id") + 1]

    def attempts(self):
        with self.fx.service.store.transaction() as (db, _):
            return db.execute("SELECT count(*) FROM attempts").fetchone()[0]

    def passing_run(self):
        self.install()
        with self.tools.server():
            result = self.invoke("--run", "--run-id", self.run_id, "--receipts", str(self.receipts))
        self.assertEqual(result["g02"], "pass", result)
        return result

    def test_g02_passes_once_per_attempt_and_never_twice(self):
        result = self.passing_run()
        self.assertEqual((result["stage"], result["rc"], result["operator_touches"]), ("done", 0, 0))
        self.assertEqual({name: result["proofs"][name] for name in gate.PROOFS},
                         dict.fromkeys(gate.PROOFS, True))
        self.assertEqual(result["proofs"]["input_dispatches"], {"live": 1, "expired": 0, "replaced": 0})
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([(row["event"], row["what"], row.get("rc")) for row in self.rows()],
                         [("START", gate.WHAT, None), ("START", "SCALER-B5", None),
                          ("END", "SCALER-B5", 0), ("END", gate.WHAT, 0)])
        self.assertEqual({row["resource"] for row in self.rows() if row["what"] == gate.WHAT}, {gate.RESOURCE})
        self.assertEqual({row["front"] for row in self.rows()}, {"MAIN"})
        self.assertEqual(sorted(path.name for path in self.receipts.iterdir()),
                         ["open.json", "proofs.json", "stop.json", "terminal.json"])
        # The same attempt returns its one terminal; a new attempt opens and retires its own desk.
        with self.tools.server():
            again = self.invoke("--run", "--run-id", self.run_id)
            fresh = self.invoke("--run")
        self.assertEqual(again["run"], result["run"])
        self.assertEqual(fresh["g02"], "pass")
        self.assertEqual(len(self.rows()), 8)
        self.assertEqual(self.fx.total_charge(), 0)

    def test_stock_tools_authority_fails_the_gate_inside_one_bracket_without_a_charge(self):
        self.install()
        with self.tools.server(), patch.object(self.fx.service, "desk_capacity", None), \
                patch.object(self.fx.service.custody, "desk_fence", None):
            result = self.invoke("--run", "--run-id", self.run_id, "--receipts", str(self.receipts), rc=1)
        self.assertEqual((result["g02"], result["stage"], result["code"]), ("fail", "open", "OWNERSHIP_REFUSED"))
        self.assertEqual(result["failed_proofs"], list(gate.PROOFS))
        self.assertEqual(self.bracket(), [("START", gate.WHAT, None), ("END", gate.WHAT, 1)])
        self.assertEqual((self.fx.total_charge(), self.attempts()), (0, 0))
        self.assertEqual(json.loads((self.receipts / "terminal.json").read_text())["code"], "OWNERSHIP_REFUSED")

    def test_gate_retires_a_grant_when_tools_withdraws_before_launch(self):
        self.install()
        issue = self.fx.service._issue
        readiness = None

        def withdraw_before_issue(*args, **kwargs):
            nonlocal readiness
            readiness = ("TOOLS_DESK_AUTHORITY_UNAVAILABLE", "Tools has placed this desk service on HOLD.")
            return issue(*args, **kwargs)

        with (self.tools.server(),
              patch.object(self.fx.service, "_issue", side_effect=withdraw_before_issue),
              patch.object(gate.preflight, "check_tools", side_effect=lambda *_: readiness)):
            args = ("--run-id", self.run_id, "--receipts", str(self.receipts))
            pending = self.invoke("--run", *args, rc=1)
            self.assertEqual(pending["code"], "DESK_UNCLAIMED_RELEASE_PENDING")
            self.assertTrue(pending["reason"])
            self.assertGreater(pending["retry_after"], 0)
            self.assertEqual(pending["next_command"]["scope"], "current_lane")
            self.assertEqual(self.resumes(pending), self.run_id)
            self.assertIn(str(self.receipts), pending["next_command"]["argv"])
            desk_attempt = self.journal / f"desk-{self.run_id}"
            self.assertFalse((desk_attempt / "claim.json").exists())
            self.assertEqual(self.bracket(), [("START", gate.WHAT, None)])
            self.fx.now = int(read_record(desk_attempt / "grant.json")["expires_mono_ns"])
            result = self.invoke("--run", *args, rc=1)
            self.assertEqual(self.invoke("--run", *args, rc=1), result)

        self.assertEqual(result["code"], "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
        self.assertEqual((result["g02"], result["stage"], result["operator_touches"]), ("fail", "open", 0))
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual(self.fenced, set())
        self.assertEqual(self.bracket(), [("START", gate.WHAT, None), ("END", gate.WHAT, 1)])
        stopped = read_record(self.receipts / "stop.json")
        receipt = read_record(self.journal / f"desk-{self.run_id}" / "release.json")
        self.assertEqual(stopped["release_basis"], "unclaimed_fenced")
        self.assertEqual(stopped["receipt_sha256"], wire.digest(receipt))

    def test_blocked_deployment_is_bracketed_once_per_blocked_state(self):
        with patch.object(gate.preflight, "blockers", lambda *_, **__: list(BLOCKED)):
            first = self.invoke("--run", rc=1)
            again = self.invoke("--run", rc=1)
        self.assertEqual((first["g02"], first["stage"], first["code"]), ("fail", "check", "LIVE_LINES_INVALID"))
        self.assertIn("TOOLS_DESK_AUTHORITY_UNAVAILABLE", first["reason"])
        self.assertEqual(first["next_command"]["scope"], "after_required_evidence")
        self.assertEqual(self.bracket(), [("START", gate.WHAT, None), ("END", gate.WHAT, 1)])
        self.assertEqual((again["outcome"], again["code"]), ("refused", "G02_BLOCKED_UNCHANGED"))
        self.assertEqual(again["next_command"]["scope"], "after_required_evidence")
        self.assertEqual(len(self.rows()), 2)
        # Published evidence changes the blocked state, so one new attempt is admitted.
        with patch.object(gate.preflight, "blockers", lambda *_, **__: list(BLOCKED[1:])):
            self.assertEqual(self.invoke("--run", rc=1)["stage"], "check")
        self.assertEqual(len(self.rows()), 4)

    def test_unprovisioned_owner_blocks_the_gate_before_any_tools_request(self):
        checked = self.invoke("--check", "--receipts", str(self.receipts), rc=1)
        self.assertEqual((checked["outcome"], checked["code"]), ("refused", "DESK_OWNER_UNPROVISIONED"))
        owner = checked["blockers"][-1]
        self.assertEqual((owner["owner"], owner["kind"]), ("MAIN", "evidence"))
        self.assertEqual((checked["retry_after"], checked["next_command"]["scope"]),
                         (None, "after_required_evidence"))
        with self.tools.server():
            result = self.invoke("--run", rc=1)
        self.assertEqual((result["stage"], result["code"]), ("check", "DESK_OWNER_UNPROVISIONED"))
        self.assertEqual((self.fx.total_charge(), self.attempts()), (0, 0))
        self.install()
        self.assertEqual(self.invoke("--check")["outcome"], "ready")

    def test_holder_and_open_attempt_stop_a_new_run_before_the_ledger(self):
        self.install()
        held = {"at": datetime.now(timezone.utc).isoformat(), "front": "Tools", "event": "START", "what": "X",
                "resource": gate.RESOURCE, "run_id": "c" * 32}
        self.ledger.write_text(json.dumps(held) + "\n", encoding="utf-8")
        refused = self.invoke("--run", rc=1)
        self.assertEqual((refused["code"], refused["outcome"]), ("DESK_HELD", "refused"))
        self.assertTrue(0 < refused["retry_after"] <= gate.HOLD_SECONDS)
        self.assertEqual(len(self.rows()), 1)
        aged = {**held, "at": (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()}
        self.ledger.write_text(json.dumps(aged) + "\n", encoding="utf-8")
        (self.state / "gate").mkdir(mode=0o700)
        (self.state / "gate" / f"desk-{'d' * 32}").mkdir(mode=0o700)
        open_attempt = self.invoke("--run", rc=1)
        self.assertEqual(open_attempt["code"], "GATE_ATTEMPT_UNSETTLED")
        self.assertEqual(self.resumes(open_attempt), "d" * 32)
        self.assertEqual(len(self.rows()), 1)

    def test_foreign_rows_without_this_resource_never_hold_the_desk(self):
        # LIVE_LINES rule v2: a malformed row, or one that names another resource, holds nothing here.
        self.install()
        now = datetime.now(timezone.utc).isoformat()
        foreign = [{"at": now, "front": "B6", "event": "START", "what": "B6-G06", "resource": "vm-desk:notepad-vm"},
                   {"at": now, "front": "Tools", "event": "HOLD", "what": "fc"}]
        self.ledger.write_bytes(FOREIGN_ROW + b"\n" + b"\n".join(json.dumps(row).encode() for row in foreign) + b"\n")
        self.assertEqual(self.invoke("--check")["outcome"], "ready")
        held = {**foreign[0], "resource": gate.RESOURCE}
        self.ledger.write_bytes(self.ledger.read_bytes() + json.dumps(held).encode() + b"\n")
        refused = self.invoke("--check", rc=1)
        self.assertEqual((refused["outcome"], refused["code"]), ("refused", "DESK_HELD"))

    def test_a_charge_keeps_its_start_line_open_until_a_resume_retires_it(self):
        self.install()
        desk = self.journal / f"desk-{self.run_id}"
        desk.mkdir(mode=0o700)
        (desk / "fixture-keep-live").touch()
        with self.tools.server():
            held = self.invoke("--run", "--run-id", self.run_id, rc=1)
            self.assertEqual((held["code"], held["outcome"]), ("DESK_STILL_LIVE", "refused"))
            self.assertEqual(self.resumes(held), self.run_id)
            self.assertEqual(self.invoke("--run", rc=1)["code"], "GATE_ATTEMPT_UNSETTLED")
            self.assertGreater(self.fx.total_charge(), 0)
            self.assertFalse(os.path.lexists(self.attempt / "terminal.json"))
            self.assertEqual(self.bracket(), [("START", gate.WHAT, None)])
            (desk / "fixture-keep-live").unlink()
            resumed = self.invoke("--run", "--run-id", self.run_id)
        self.assertEqual(resumed["g02"], "pass")
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual(len(self.rows()), 4)

    def failing_proof(self, source, failed):
        self.install(source)
        with self.tools.server():
            result = self.invoke("--run", "--run-id", self.run_id, rc=1)
        self.assertEqual((result["g02"], result["stage"], result["code"]), ("fail", "done", "PROOF_FAILED"))
        self.assertEqual(result["failed_proofs"], failed)
        # A failed proof never leaves the desk or its charge behind.
        self.assertEqual((self.fx.total_charge(), self.bracket()[-1][2]), (0, 1))

    def test_a_desk_that_takes_input_after_expiry_fails_its_zero_input_proof(self):
        self.failing_proof(DESK + LEAKY + TOUCH_OBSERVER, ["expired_desk_zero_input"])

    def test_a_replaced_desk_that_takes_input_fails_its_zero_input_proof(self):
        self.failing_proof(DESK + USURPER + TOUCH_OBSERVER, ["replaced_desk_zero_input"])

    def test_an_input_probe_that_never_sees_input_fails_both_zero_input_proofs(self):
        self.failing_proof(DESK + BLIND + TOUCH_OBSERVER, ["expired_desk_zero_input", "replaced_desk_zero_input"])

    def test_an_inventory_the_kernel_does_not_confirm_fails_the_gate(self):
        # The opener's launch record stands; the kernel lists a different desk than it registered.
        self.install()
        with self.tools.server(), patch.object(gate, "census", lambda scope, proc_root: {(1, "1")}):
            result = self.invoke("--run", "--run-id", self.run_id, rc=1)
        self.assertEqual((result["g02"], result["failed_proofs"]), ("fail", ["inventory_independent"]))
        self.assertEqual((self.fx.total_charge(), self.bracket()[-1][2]), (0, 1))

    def test_unsigned_debit_and_lingering_members_fail_their_proofs(self):
        result = self.passing_run()
        config = driver.read_record(self.state / "owner.json")
        opened = driver.read_record(self.receipts / "open.json")
        stopped = driver.read_record(self.receipts / "stop.json")
        siblings = set(driver.read_record(self.attempt / "siblings.json"))
        self.assertEqual(gate.retired_proofs(config, self.run_id, opened, stopped, siblings)[0],
                         {"owned_stop": True, "tools_signed_debit": True, "lingering_members": [],
                          "release_receipt": stopped["release_receipt"]})
        forged = gate.retired_proofs(config, self.run_id, opened, {**stopped, "receipt_sha256": "0" * 64},
                                     siblings)[0]
        self.assertEqual((forged["owned_stop"], forged["tools_signed_debit"]), (True, False))
        foreign = gate.retired_proofs({**config, "tools_signer": {
            **config["tools_signer"], "key_path": str(self.fx.private_keys["main"][1])}},
            self.run_id, opened, stopped, siblings)[0]
        self.assertFalse(foreign["tools_signed_debit"])
        stat = Path(self.fx.proc) / "4210" / "stat"
        stat.parent.mkdir(exist_ok=True)
        stat.write_text("4210 (fake) S " + "0 " * 18 + "20\n", encoding="ascii")
        lingering = gate.retired_proofs(config, self.run_id, opened, stopped, siblings)[0]
        self.assertEqual((lingering["owned_stop"], lingering["lingering_members"]), (False, [[4210, "20"]]))
        stat.unlink()
        self.assertFalse(gate.retired_proofs(config, self.run_id, opened, stopped, siblings | {"other.scope"})[0]
                         ["owned_stop"])

    def test_check_and_an_attached_operator_send_nothing_and_write_no_ledger_row(self):
        self.install()
        with patch.object(gate.preflight, "blockers", lambda *_, **__: [("TOOLS_NEXT_NOT_READY", "starting")]):
            transient = self.invoke("--check", rc=1)
            self.assertEqual(self.invoke("--run", rc=1)["code"], "TOOLS_NEXT_NOT_READY")
        self.assertEqual((transient["retry_after"], transient["next_command"]["scope"]), (gate.RETRY_AFTER, "current_lane"))
        self.assertEqual(transient["next_command"]["argv"][:4], ["systemd-run", "--user", "--scope", "--slice=newton-ia.slice"])
        self.assertEqual(self.rows(), [])
        before = self.ledger.read_bytes()
        with patch.object(gate, "operator_channel", lambda: ["stdin_is_a_tty"]):
            attached = self.invoke("--run", rc=1)
        self.assertEqual(attached["code"], "OPERATOR_CHANNEL_OPEN")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertFalse((self.state / "gate").exists())

    def test_lost_release_reply_follows_the_replay_command_once(self):
        self.install()
        release = driver.transactions(self.run_id)["release"]
        with self.tools.server() as server, self.tools.drop_reply(server, "release", release,
                                                                    "vp.slot_release_receipt/v1"):
            result = self.invoke("--run", "--run-id", self.run_id)
        self.assertEqual(result["g02"], "pass")
        self.assertEqual((self.fx.total_charge(), len(self.rows())), (0, 4))

    def test_oversized_active_start_blocks_gate_check_and_run_with_r34_refusal(self):
        self.install()
        limit = 64 * 1024
        active_start = {
            "at": datetime.now(timezone.utc).isoformat(),
            "front": "Other",
            "what": "foreign-gate",
            "run": "e" * 32,
            "event": "START",
            "resource": gate.RESOURCE,
            "note": "x" * (limit + 128),
        }
        self.ledger.write_bytes(wire.canonical(active_start) + b"\n")
        with (self.tools.server(),
              patch.object(driver, "LEDGER_LIMIT", limit),
              patch.object(gate.preflight, "LEDGER_LIMIT", limit)):
            with self.assertRaisesRegex(ValueError, "exceeds the read bound"):
                list(gate.ledger_rows(self.ledger))
            checked = self.invoke("--check", rc=1)
            self.assertEqual((checked["outcome"], checked["code"]), ("refused", "LIVE_LINES_INVALID"))
            self.assertTrue(checked["reason"])
            self.assertIsNone(checked["retry_after"])
            self.assertEqual(checked["next_command"]["scope"], "after_required_evidence")
            self.assertEqual(checked["next_command"]["argv"][:4],
                             ["systemd-run", "--user", "--scope", "--slice=newton-ia.slice"])

            ran = self.invoke("--run", rc=1)
            self.assertEqual((ran["outcome"], ran["code"]), ("refused", "LIVE_LINES_INVALID"))
            self.assertTrue(ran["reason"])
            self.assertIsNone(ran["retry_after"])
            self.assertEqual(ran["next_command"]["scope"], "after_required_evidence")
            self.assertEqual((self.fx.total_charge(), self.attempts()), (0, 0))

    def test_gate_run_requires_touch_observer_and_links_start_end_to_signed_release(self):
        # 1. Adapter lacking observe_touches() must fail the live gate run (not merely judge(dict)),
        # while still stopping the desk and retiring its signed RAM charge.
        self.install(DESK + DISPATCH)
        with self.tools.server():
            missing_touch = self.invoke("--run", "--run-id", self.run_id, "--receipts", str(self.receipts), rc=1)
        self.assertEqual((missing_touch["g02"], missing_touch["stage"], missing_touch["code"]),
                         ("fail", "done", "PROOF_FAILED"))
        self.assertEqual(missing_touch["failed_proofs"], ["zero_operator_touches"])
        self.assertIsNone(missing_touch["operator_touches"])
        self.assertEqual(self.fx.total_charge(), 0)
        end_row = [r for r in self.rows() if r["what"] == gate.WHAT and r["event"] == "END"][-1]
        receipt = read_record(self.journal / f"desk-{self.run_id}" / "release.json")
        self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        self.assertEqual(end_row.get("release_receipt"), receipt["receipt_id"])
        self.assertEqual(end_row.get("receipt_sha256"), wire.digest(receipt))

        # 2. Non-zero operator touches and leaked member DISPLAY each fail zero_operator_touches end-to-end.
        for run_id, bad_source in (("c" * 32, DESK + DISPATCH + TOUCHED),
                                   ("d" * 32, DESK + DISPLAY_LEAK + DISPATCH + TOUCH_OBSERVER)):
            self.install(bad_source)
            with self.tools.server():
                failed = self.invoke("--run", "--run-id", run_id, rc=1)
            self.assertEqual((failed["g02"], failed["stage"], failed["code"]), ("fail", "done", "PROOF_FAILED"))
            self.assertEqual(failed["failed_proofs"], ["zero_operator_touches"])
            self.assertEqual(failed["operator_touches"], 1)
            self.assertEqual(self.fx.total_charge(), 0)

        # 3. Offline fixture subprocess transition from unbound fixture baseline (op_unbound, rc=1)
        # to bound fixture candidate (rc=0) with attributable START/END pair linked to the signed release
        # receipt. Installed T20 deployment acceptance remains separate from these fixture receipts.
        base_source = self.tools.root / "unbound-source"
        (base_source / "components/vp-direct/schemas").mkdir(parents=True)
        (base_source / "components/vp-direct/schemas/adapter_ops.json").write_text(json.dumps({
            "vp_capsule_call": {"ops": {
                "add": {"supported": False, "binding": {"kind": "none"}},
                "stop": {"supported": False, "binding": {"kind": "none"}},
            }}
        }), encoding="utf-8")
        cand_source = Path(__file__).resolve().parents[3]
        registry_file = self.tools.root / "setup.json"
        registry_file.write_text(json.dumps({"source_root": str(base_source), "source_commit": "0" * 40}),
                                 encoding="utf-8")

        site_dir = self.tools.root / "gate-subproc-site"
        site_dir.mkdir(mode=0o700)
        (site_dir / "sitecustomize.py").write_text(
            "import b5_desk_preflight as preflight\n"
            "import time\n"
            "from pathlib import Path\n"
            f"preflight.DESK_PROFILE_SHA256 = {self.tools.pin!r}\n"
            f"preflight.TOOLS_REVISION = {'d' * 40!r}\n"
            f"preflight.REL3_REVISION = {'d' * 40!r}\n"
            "preflight.LAUNCH_FENCE_REVISIONS = {preflight.TOOLS_REVISION}\n"
            f"preflight.MAIN_REGISTRY = Path({str(registry_file)!r})\n"
            f"preflight.MAIN_REVISION = {'0' * 40!r}\n"
            f"preflight.active_invocation = lambda: ({'a' * 32!r}, 1)\n"
            f"time.monotonic_ns = lambda: {self.fx.now}\n", encoding="utf-8")

        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        py_paths = [str(site_dir), str(Path(gate.__file__).resolve().parent),
                    str(Path(__file__).resolve().parent)]
        if env.get("PYTHONPATH"):
            py_paths.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(py_paths)

        self.ledger.write_text(json.dumps({
            "front": "Tools", "what": "fcbootl-next", "event": "READY",
            "socket": str(self.fx.endpoint), "unit": gate.preflight.UNIT.removesuffix(".service"),
            "revision": "d" * 40, "invocation_id": "a" * 32,
            "desk": True, "profiles": [self.tools.pin],
        }) + "\n", encoding="utf-8")
        fenced_adapter = DESK + DISPATCH + TOUCH_OBSERVER + '''

_RAW_STOP = stop
def stop(inventory, root):
    import time
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not (root / "fixture-fenced").exists():
        time.sleep(0.005)
    return _RAW_STOP(inventory, root)
'''
        self.install(fenced_adapter)

        stop_fence_thread = threading.Event()

        def fence_opened_desks():
            while not stop_fence_thread.is_set():
                for path in list(self.journal.glob("desk-*")):
                    claim_file = path / "claim.json"
                    marker = path / "fixture-fenced"
                    if not claim_file.exists() or marker.exists():
                        continue
                    claim = read_record(claim_file)
                    attempt_id = claim["attempt_id"]
                    launch_path = Path(self.fx.evidence) / f"desk-launch-{attempt_id}.json"
                    scope_path = Path(self.fx.cgroups) / f"{attempt_id}.scope"
                    if launch_path.exists() and scope_path.exists():
                        ref = {"id": f"desk-launch-{attempt_id}",
                               "sha256": hashlib.sha256(launch_path.read_bytes()).hexdigest()}
                        if (self.fx.service.begin_desk_launch(claim, self.tools.peer)
                                and self.fx.service.register_desk_launch(claim, self.tools.peer, ref)):
                            marker.touch()
                time.sleep(0.005)

        gate_script = str(Path(gate.__file__).resolve())
        base_run, cand_run = "1" * 32, "2" * 32
        base_receipts = self.tools.root / "fixture-base-receipts"
        cand_receipts = self.tools.root / "fixture-cand-receipts"
        fence_worker = threading.Thread(target=fence_opened_desks, daemon=True)
        fence_worker.start()
        try:
            with self.tools.server():
                baseline_proc = subprocess.run(
                    [sys.executable, "-B", gate_script, "--run", "--state", str(self.state),
                     "--run-id", base_run, "--live-lines", str(self.ledger),
                     "--socket", str(self.fx.endpoint), "--receipts", str(base_receipts)],
                    stdin=subprocess.DEVNULL, env=env, text=True, capture_output=True, check=False, timeout=30,
                )
                self.assertEqual(baseline_proc.returncode, 1, baseline_proc.stderr or baseline_proc.stdout)
                baseline_out = json.loads(baseline_proc.stdout)
                self.assertEqual((baseline_out["g02"], baseline_out["stage"], baseline_out["code"]),
                                 ("fail", "check", "op_unbound"))

                registry_file.write_text(json.dumps({"source_root": str(cand_source), "source_commit": "0" * 40}),
                                         encoding="utf-8")
                cand_proc = subprocess.run(
                    [sys.executable, "-B", gate_script, "--run", "--state", str(self.state),
                     "--run-id", cand_run, "--live-lines", str(self.ledger),
                     "--socket", str(self.fx.endpoint), "--receipts", str(cand_receipts)],
                    stdin=subprocess.DEVNULL, env=env, text=True, capture_output=True, check=False, timeout=30,
                )
                self.assertEqual(cand_proc.returncode, 0, f"{cand_proc.stdout}\n{cand_proc.stderr}")
                cand_out = json.loads(cand_proc.stdout)
        finally:
            stop_fence_thread.set()
            fence_worker.join(5)

        self.assertEqual((cand_out["g02"], cand_out["stage"], cand_out["rc"], cand_out["operator_touches"]),
                         ("pass", "done", 0, 0))
        self.assertEqual({name: cand_out["proofs"][name] for name in gate.PROOFS},
                         dict.fromkeys(gate.PROOFS, True))
        self.assertEqual(self.fx.total_charge(), 0)
        cand_rows = [r for r in self.rows() if r.get("run") == cand_run and r.get("what") == gate.WHAT]
        self.assertEqual([r["event"] for r in cand_rows], ["START", "END"])
        cand_release = read_record(self.journal / f"desk-{cand_run}" / "release.json")
        self.assertTrue(wire.verifies(cand_release, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        self.assertEqual(cand_rows[1]["release_receipt"], cand_release["receipt_id"])
        self.assertEqual(cand_rows[1]["receipt_sha256"], wire.digest(cand_release))
        self.assertEqual(cand_rows[1]["release_basis"], "reaped")
        self.assertEqual(cand_rows[1]["ram_released_bytes"], cand_release["ram_released_bytes"])

    def test_member_environment_isolation_binds_pid_and_start_ticks(self):
        # Defect 2 (T18): vanished member, reused PID, missing/unreadable/symlink environ each yield PROOF_FAILED.
        self.install()
        real_census = gate.census

        def vanish_member_after_census(scope, proc_root):
            observed = real_census(scope, proc_root)
            target = Path(proc_root) / "4212"
            for leaf in target.iterdir():
                leaf.unlink()
            target.rmdir()
            return observed

        def reuse_pid_after_census(scope, proc_root):
            observed = real_census(scope, proc_root)
            (Path(proc_root) / "4212" / "stat").write_text("4212 (reused) S " + "0 " * 18 + "99\n", encoding="ascii")
            (Path(proc_root) / "4212" / "environ").write_bytes(b"PATH=/usr/bin\x00")
            return observed

        def remove_environ_after_census(scope, proc_root):
            observed = real_census(scope, proc_root)
            (Path(proc_root) / "4212" / "environ").unlink()
            return observed

        def unreadable_environ_after_census(scope, proc_root):
            observed = real_census(scope, proc_root)
            (Path(proc_root) / "4212" / "environ").chmod(0o000)
            return observed

        def symlink_environ_after_census(scope, proc_root):
            observed = real_census(scope, proc_root)
            env_file = Path(proc_root) / "4212" / "environ"
            decoy = Path(proc_root) / "decoy-environ"
            decoy.write_bytes(b"PATH=/usr/bin\x00")
            env_file.unlink()
            env_file.symlink_to(decoy)
            return observed

        # Restore 4212 cleanly during stop so stop_desk still observes all registered members absent.
        restore_stop = DESK + '''

_BASE_STOP = stop
def stop(inventory, root):
    p4212 = Path(PROC) / "4212"
    if p4212.exists():
        for leaf in p4212.iterdir():
            if not leaf.is_symlink():
                leaf.chmod(0o600)
            leaf.unlink()
        p4212.rmdir()
    decoy = Path(PROC) / "decoy-environ"
    if decoy.exists():
        decoy.unlink()
    return _BASE_STOP(inventory, root)
''' + DISPATCH + TOUCH_OBSERVER
        self.install(restore_stop)

        cases = (
            ("1" * 32, vanish_member_after_census),
            ("2" * 32, reuse_pid_after_census),
            ("3" * 32, remove_environ_after_census),
            ("4" * 32, unreadable_environ_after_census),
            ("5" * 32, symlink_environ_after_census),
        )
        with self.tools.server():
            for run_id, hook in cases:
                with self.subTest(hook=hook.__name__), patch.object(gate, "census", side_effect=hook):
                    failed = self.invoke("--run", "--run-id", run_id, rc=1)
                self.assertEqual((failed["g02"], failed["stage"], failed["code"]),
                                 ("fail", "done", "PROOF_FAILED"))
                self.assertEqual(failed["failed_proofs"], ["zero_operator_touches"])
                self.assertTrue(failed["proofs"]["inventory_independent"])
                self.assertFalse(failed["proofs"]["touch_observer"]["member_channels_verified"])
                self.assertIsNone(failed["operator_touches"])
                self.assertEqual(self.fx.total_charge(), 0)

        # Direct unit check on member_operator_channels against real /proc/self and forged start_ticks.
        self_stat = Path("/proc/self/stat").read_text(encoding="ascii")
        self_pid = os.getpid()
        self_ticks = gate.start_ticks(self_stat)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DISPLAY", None)
            os.environ.pop("WAYLAND_DISPLAY", None)
        self.assertIsInstance(
            gate.member_operator_channels(
                {"members": [{"pid": self_pid, "start_ticks": self_ticks}]}, "/proc"
            ),
            list,
        )
        with self.assertRaisesRegex(ValueError, "Member environment verification failed"):
            gate.member_operator_channels(
                {"members": [{"pid": self_pid, "start_ticks": str(int(self_ticks) + 1)}]}, "/proc"
            )

    def test_retired_touch_observation_rejects_replayed_live_report_and_catches_late_touch(self):
        # Defect 3 (T18): live report replayed at retirement, unadvanced/pre-closure retired report,
        # and late operator touch occurring during retirement must all yield PROOF_FAILED.
        replayed_live = '''

_CACHED_LIVE = None
def observe_touches(inventory, root, stage):
    global _CACHED_LIVE
    import time
    if _CACHED_LIVE is None:
        _CACHED_LIVE = {
            "observer": "fixture-xpra-private-bridge",
            "incarnation": inventory["incarnation"],
            "stage": "live",
            "operator_touches": 0,
            "sample_seq": 1,
            "sampled_mono_ns": str(time.monotonic_ns()),
            "sampled_through_retirement": False,
        }
    return dict(_CACHED_LIVE)
'''
        stale_disguised = '''

def observe_touches(inventory, root, stage):
    import time
    return {
        "observer": "fixture-xpra-private-bridge",
        "incarnation": inventory["incarnation"],
        "stage": stage,
        "operator_touches": 0,
        "sample_seq": 1,
        "sampled_mono_ns": str(time.monotonic_ns()),
        "sampled_through_retirement": stage == "retired",
    }
'''
        not_sampled_through_retirement = '''

def observe_touches(inventory, root, stage):
    import time
    return {
        "observer": "fixture-xpra-private-bridge",
        "incarnation": inventory["incarnation"],
        "stage": stage,
        "operator_touches": 0,
        "sample_seq": 1 if stage == "live" else 2,
        "sampled_mono_ns": str(time.monotonic_ns()),
        "sampled_through_retirement": False,
    }
'''
        late_touch_on_stop = DESK + '''

_CLEAN_STOP = stop
def stop(inventory, root):
    (Path(root) / "fixture-operator-touches.log").write_text("late-touch-before-reap\\n", encoding="utf-8")
    return _CLEAN_STOP(inventory, root)
''' + DISPATCH + TOUCH_OBSERVER

        for run_id, bad_source, expected_touches in (
            ("6" * 32, DESK + DISPATCH + replayed_live, None),
            ("7" * 32, DESK + DISPATCH + stale_disguised, None),
            ("8" * 32, DESK + DISPATCH + not_sampled_through_retirement, None),
            ("9" * 32, late_touch_on_stop, 1),
        ):
            self.install(bad_source)
            with self.tools.server():
                failed = self.invoke("--run", "--run-id", run_id, rc=1)
            self.assertEqual((failed["g02"], failed["stage"], failed["code"]),
                             ("fail", "done", "PROOF_FAILED"))
            self.assertEqual(failed["failed_proofs"], ["zero_operator_touches"])
            self.assertEqual(failed["operator_touches"], expected_touches)
            self.assertEqual(self.fx.total_charge(), 0)

        passed = self.passing_run()
        self.assertEqual(passed["operator_touches"], 0)
        obs = passed["proofs"]["touch_observer"]
        self.assertEqual((obs["live"]["stage"], obs["live"]["sample_seq"], obs["live"]["sampled_through_retirement"]),
                         ("live", 1, False))
        self.assertEqual((obs["retired"]["stage"], obs["retired"]["sample_seq"],
                          obs["retired"]["sampled_through_retirement"]),
                         ("retired", 2, True))
        self.assertIn("no member_operator_display_exported", passed["operator_touch_basis"])
        self.assertIn("touch_observer:fixture-xpra-private-bridge:seq=2", passed["operator_touch_basis"])

    def test_retired_pass_derives_debit_and_end_from_same_verified_release_and_holds_unknown(self):
        # Defect 4 (T17): missing, corrupt, or mismatched release.json blocks g02=pass;
        # an unresolved OUTCOME_UNKNOWN on release keeps START open and retains Tools charge.
        self.install()
        real_drive = gate.drive

        def make_mutating_drive(mutator):
            def wrapped(state, run_id, mode, live_lines):
                status, reply = real_drive(state, run_id, mode, live_lines)
                if mode == "--stop" and status == 0:
                    mutator(self.journal / f"desk-{run_id}" / "release.json", reply)
                return status, reply
            return wrapped

        def delete_release(path, _reply):
            path.unlink()

        def corrupt_signature(path, _reply):
            rec = read_record(path)
            rec["signer"]["sig"] = "A" * len(rec["signer"]["sig"])
            write_record(path, rec, replace=True)

        def mismatch_stopped_digest(_path, reply):
            reply["receipt_sha256"] = "0" * 64

        def mismatch_basis(path, reply):
            rec = read_record(path)
            forged = wire.sign({k: v for k, v in rec.items() if k != "signer"} | {"release_basis": "never_started"},
                               self.fx.keys["tools"], TOOLS_SIGNER)
            write_record(path, forged, replace=True)
            reply["release_basis"] = "never_started"
            reply["receipt_sha256"] = wire.digest(forged)

        for idx, mutator in enumerate((delete_release, corrupt_signature, mismatch_stopped_digest, mismatch_basis), 1):
            run_id = f"{idx:032x}"
            with self.tools.server(), patch.object(gate, "drive", side_effect=make_mutating_drive(mutator)):
                failed = self.invoke("--run", "--run-id", run_id, rc=1)
            self.assertEqual((failed["g02"], failed["stage"], failed["code"]),
                             ("fail", "done", "PROOF_FAILED"))
            self.assertEqual(failed["failed_proofs"], ["tools_signed_debit"])
            end_row = [r for r in self.rows() if r.get("run") == run_id and r["what"] == gate.WHAT and r["event"] == "END"][-1]
            self.assertEqual((end_row["g02"], end_row["rc"]), ("fail", 1))
            for field in gate.RELEASE_LINK_FIELDS:
                self.assertNotIn(field, end_row)

        # Defense-in-depth: finish() directly refuses g02=pass if release_link is absent or incomplete.
        synth_run = "a" * 32
        synth_attempt = driver.prepare_attempt(self.state / "gate", synth_run)
        synth_ledger = driver.Ledger(str(self.ledger), synth_run, what=gate.WHAT)
        synth_ledger.emit("START", resource=gate.RESOURCE, gate=gate.WHAT)
        synth_args = gate.argparse.Namespace(state=self.state, receipts=None)
        forced_fail, forced_rc = gate.finish(
            synth_attempt, synth_ledger, dict.fromkeys(gate.PROOFS, True), "done",
            {"code": None, "reason": None}, synth_args, synth_run, [], None, touch_count=0, release_link=None,
        )
        self.assertEqual((forced_fail["g02"], forced_rc, forced_fail["code"]), ("fail", 1, "PROOF_FAILED"))
        self.assertEqual(forced_fail["failed_proofs"], ["tools_signed_debit"])

        # Unknown release outcome (both stop and automatic replay drop reply before Tools executes release):
        # gate returns rc=4 OUTCOME_UNKNOWN, keeps START open without END, and retains RAM charge until resumed.
        unknown_run = "e" * 32
        unknown_release_tx = driver.transactions(unknown_run)["release"]
        real_exchange = driver.DeskCustody._exchange

        def drop_before_release(custody_self, frame, request):
            if request["op"] == "release" and request["transaction_id"] == unknown_release_tx:
                raise driver.DeskCustody._refusal(custody_self, "OUTCOME_UNKNOWN", unknown_release_tx)
            return real_exchange(custody_self, frame, request)

        with self.tools.server():
            with patch.object(driver.DeskCustody, "_exchange", autospec=True, side_effect=drop_before_release):
                unknown = self.invoke("--run", "--run-id", unknown_run, rc=4)
            self.assertEqual((unknown["outcome"], unknown["code"]), ("refused", "OUTCOME_UNKNOWN"))
            self.assertGreater(self.fx.total_charge(), 0)
            self.assertFalse((self.state / "gate" / f"desk-{unknown_run}" / "terminal.json").exists())
            self.assertEqual([r["event"] for r in self.rows() if r.get("run") == unknown_run and r["what"] == gate.WHAT],
                             ["START"])

            resumed = self.invoke("--run", "--run-id", unknown_run, rc=0)
        self.assertEqual((resumed["g02"], resumed["stage"], resumed["rc"]), ("pass", "done", 0))
        self.assertEqual(self.fx.total_charge(), 0)
        settled_end = [r for r in self.rows() if r.get("run") == unknown_run and r["what"] == gate.WHAT and r["event"] == "END"][-1]
        settled_receipt = read_record(self.journal / f"desk-{unknown_run}" / "release.json")
        self.assertEqual(settled_end["release_receipt"], settled_receipt["receipt_id"])
        self.assertEqual(settled_end["receipt_sha256"], wire.digest(settled_receipt))
        self.assertEqual(settled_end["release_basis"], "reaped")
        self.assertEqual(settled_end["ram_released_bytes"], settled_receipt["ram_released_bytes"])

    def test_t17_passing_terminal_requires_durable_verified_end_across_interrupts(self):
        import errno
        self.install()
        real_write = driver.os.write
        real_write_record = driver.write_record

        # 1. Interrupt BEFORE END append (ENOSPC on gate END): no passing terminal may be published or returned
        # while END is absent; retrying after ENOSPC clears yields a single START/END pair joined to release.json
        # and a single terminal.json.
        run_before = "c" * 32
        fail_end_enospc = True

        def inject_enospc_on_gate_end(fd, data):
            if fail_end_enospc and b'"what":"B5-G02"' in data and b'"event":"END"' in data:
                raise OSError(errno.ENOSPC, "No space left on device")
            return real_write(fd, data)

        with self.tools.server():
            with patch.object(driver.os, "write", side_effect=inject_enospc_on_gate_end):
                argv = ["--inside-scope", "--run", "--state", str(self.state), "--live-lines",
                        str(self.ledger), "--socket", str(self.fx.endpoint), "--run-id", run_before]
                out_1, err_1 = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out_1), redirect_stderr(err_1):
                    rc_1 = gate.main(argv)
                self.assertEqual(rc_1, 3)
                self.assertFalse((self.state / "gate" / f"desk-{run_before}" / "terminal.json").exists(),
                                 "passing terminal.json published before durable END append")
                self.assertEqual(
                    [r["event"] for r in self.rows() if r.get("run") == run_before and r["what"] == gate.WHAT],
                    ["START"],
                )
                # Retrying while ENOSPC persists still refuses to publish or return a passing terminal.
                out_2, err_2 = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out_2), redirect_stderr(err_2):
                    rc_2 = gate.main(argv)
                self.assertEqual(rc_2, 3)
                self.assertFalse((self.state / "gate" / f"desk-{run_before}" / "terminal.json").exists())

            fail_end_enospc = False
            recovered_before = self.invoke("--run", "--run-id", run_before, rc=0)

        self.assertEqual((recovered_before["g02"], recovered_before["stage"], recovered_before["rc"]),
                         ("pass", "done", 0))
        self.assertEqual(self.fx.total_charge(), 0)
        before_rows = [r for r in self.rows() if r.get("run") == run_before and r["what"] == gate.WHAT]
        self.assertEqual([r["event"] for r in before_rows], ["START", "END"])
        before_receipt = read_record(self.journal / f"desk-{run_before}" / "release.json")
        self.assertEqual(before_rows[1]["release_receipt"], before_receipt["receipt_id"])
        self.assertEqual(before_rows[1]["receipt_sha256"], wire.digest(before_receipt))
        self.assertEqual(before_rows[1]["release_basis"], "reaped")
        self.assertEqual(before_rows[1]["ram_released_bytes"], before_receipt["ram_released_bytes"])
        self.assertTrue((self.state / "gate" / f"desk-{run_before}" / "terminal.json").is_file())

        # 2. If terminal.json already exists on disk with g02=pass while END was stripped from LIVE_LINES,
        # retry under ENOSPC must NOT return g02=pass; once writable, retry confirms release.json and appends
        # the missing durable END before returning g02=pass; if release.json is corrupt, retry fails closed.
        kept_lines = [
            line for line in self.ledger.read_text(encoding="utf-8").splitlines()
            if not (f'"run":"{run_before}"' in line and '"what":"B5-G02"' in line and '"event":"END"' in line)
        ]
        self.ledger.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")
        fail_end_enospc = True
        with self.tools.server():
            with patch.object(driver.os, "write", side_effect=inject_enospc_on_gate_end):
                out_3, err_3 = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out_3), redirect_stderr(err_3):
                    rc_3 = gate.main(["--inside-scope", "--run", "--state", str(self.state), "--live-lines",
                                      str(self.ledger), "--socket", str(self.fx.endpoint), "--run-id", run_before])
                self.assertEqual(rc_3, 3)
            fail_end_enospc = False
            reconfirmed = self.invoke("--run", "--run-id", run_before, rc=0)
        self.assertEqual((reconfirmed["g02"], reconfirmed["rc"]), ("pass", 0))
        reconfirmed_rows = [r for r in self.rows() if r.get("run") == run_before and r["what"] == gate.WHAT]
        self.assertEqual([r["event"] for r in reconfirmed_rows], ["START", "END"])
        self.assertEqual(reconfirmed_rows[1]["receipt_sha256"], wire.digest(before_receipt))

        # Corrupting release.json when END is missing blocks returning a passing terminal from terminal.json.
        self.ledger.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")
        saved_release = (self.journal / f"desk-{run_before}" / "release.json").read_bytes()
        tampered = read_record(self.journal / f"desk-{run_before}" / "release.json")
        tampered["signer"]["sig"] = "A" * len(tampered["signer"]["sig"])
        write_record(self.journal / f"desk-{run_before}" / "release.json", tampered, replace=True)
        try:
            with self.tools.server():
                refused_cached = self.invoke("--run", "--run-id", run_before, rc=1)
            self.assertEqual((refused_cached["outcome"], refused_cached["code"]), ("refused", "LIVE_LINES_INVALID"))
        finally:
            (self.journal / f"desk-{run_before}" / "release.json").write_bytes(saved_release)
        with self.tools.server():
            self.invoke("--run", "--run-id", run_before, rc=0)

        # 3. Interrupt AFTER durable END append, BEFORE terminal.json write: recovery writes the single
        # terminal.json and preserves a single matching START/END pair (never duplicating START or END).
        run_after = "d" * 32
        fail_terminal_write = True

        def interrupt_before_terminal_write(path, payload, *, replace=False):
            if fail_terminal_write and Path(path) == self.state / "gate" / f"desk-{run_after}" / "terminal.json":
                raise OSError(errno.EIO, "Interrupted after END append before terminal.json")
            return real_write_record(path, payload, replace=replace)

        with self.tools.server():
            with patch.object(driver, "write_record", side_effect=interrupt_before_terminal_write):
                out_4, err_4 = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out_4), redirect_stderr(err_4):
                    rc_4 = gate.main(["--inside-scope", "--run", "--state", str(self.state), "--live-lines",
                                      str(self.ledger), "--socket", str(self.fx.endpoint), "--run-id", run_after])
                self.assertEqual(rc_4, 3)
            self.assertFalse((self.state / "gate" / f"desk-{run_after}" / "terminal.json").exists())
            mid_rows = [r for r in self.rows() if r.get("run") == run_after and r["what"] == gate.WHAT]
            self.assertEqual([r["event"] for r in mid_rows], ["START", "END"])

            fail_terminal_write = False
            recovered_after = self.invoke("--run", "--run-id", run_after, rc=0)

        self.assertEqual((recovered_after["g02"], recovered_after["stage"], recovered_after["rc"]),
                         ("pass", "done", 0))
        after_rows = [r for r in self.rows() if r.get("run") == run_after and r["what"] == gate.WHAT]
        self.assertEqual([r["event"] for r in after_rows], ["START", "END"])
        after_receipt = read_record(self.journal / f"desk-{run_after}" / "release.json")
        self.assertEqual(after_rows[1]["release_receipt"], after_receipt["receipt_id"])
        self.assertEqual(after_rows[1]["receipt_sha256"], wire.digest(after_receipt))
        self.assertEqual(after_rows[1]["release_basis"], "reaped")
        self.assertEqual(after_rows[1]["ram_released_bytes"], after_receipt["ram_released_bytes"])
        self.assertEqual(read_record(self.state / "gate" / f"desk-{run_after}" / "terminal.json")["run"], run_after)

        # 4. Failure AFTER write and BEFORE fsync (EIO on LIVE_LINES fsync): END bytes are visible in
        # LIVE_LINES, yet neither initial execution nor retry while fsync is broken may publish or return
        # a passing terminal; once fsync recovers, retry yields one START/END pair and one terminal.json.
        run_unsynced = "1" * 32
        real_fsync = driver.os.fsync
        fail_end_fsync = True
        end_written = False
        ledger_stat = self.ledger.stat()
        ledger_dev_ino = (ledger_stat.st_dev, ledger_stat.st_ino)

        def write_tracking_gate_end(fd, data):
            nonlocal end_written
            written = real_write(fd, data)
            if (f'"run":"{run_unsynced}"'.encode("utf-8") in data
                    and b'"what":"B5-G02"' in data and b'"event":"END"' in data):
                end_written = True
            return written

        def fail_fsync_after_gate_end(fd):
            if fail_end_fsync and end_written:
                info = driver.os.fstat(fd)
                if (info.st_dev, info.st_ino) == ledger_dev_ino:
                    raise OSError(errno.EIO, "Input/output error syncing LIVE_LINES END")
            return real_fsync(fd)

        unsynced_argv = ["--inside-scope", "--run", "--state", str(self.state), "--live-lines",
                         str(self.ledger), "--socket", str(self.fx.endpoint), "--run-id", run_unsynced]
        with self.tools.server():
            with patch.object(driver.os, "write", side_effect=write_tracking_gate_end), \
                    patch.object(driver.os, "fsync", side_effect=fail_fsync_after_gate_end):
                out_5, err_5 = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out_5), redirect_stderr(err_5):
                    rc_5 = gate.main(unsynced_argv)
                self.assertTrue(end_written)
                self.assertEqual(rc_5, 3)
                self.assertFalse((self.state / "gate" / f"desk-{run_unsynced}" / "terminal.json").exists(),
                                 "passing terminal.json published before END fsync succeeded")
                self.assertEqual(
                    [r["event"] for r in self.rows() if r.get("run") == run_unsynced and r["what"] == gate.WHAT],
                    ["START", "END"],
                )

                # Retry while fsync fault is still active must NOT skip fsync or publish/return pass.
                out_6, err_6 = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out_6), redirect_stderr(err_6):
                    rc_6 = gate.main(unsynced_argv)
                self.assertEqual(rc_6, 3, "retry skipped fsync and returned pass while EIO persisted")
                self.assertFalse((self.state / "gate" / f"desk-{run_unsynced}" / "terminal.json").exists(),
                                 "retry published terminal.json while END fsync was still failing")
                self.assertEqual(
                    [r["event"] for r in self.rows() if r.get("run") == run_unsynced and r["what"] == gate.WHAT],
                    ["START", "END"],
                )

            # Restore fsync and recover to a single matching START/END pair and passing terminal.json.
            fail_end_fsync = False
            recovered_unsynced = self.invoke("--run", "--run-id", run_unsynced, rc=0)

            # Cached-pass path also requires a successful fsync on the confirmed END before returning pass.
            fail_end_fsync = True
            with patch.object(driver.os, "fsync", side_effect=fail_fsync_after_gate_end):
                out_7, err_7 = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out_7), redirect_stderr(err_7):
                    rc_7 = gate.main(unsynced_argv)
                self.assertEqual(rc_7, 3, "cached terminal.json returned pass while END fsync failed")
            fail_end_fsync = False
            cached_unsynced = self.invoke("--run", "--run-id", run_unsynced, rc=0)

        self.assertEqual((recovered_unsynced["g02"], recovered_unsynced["stage"], recovered_unsynced["rc"]),
                         ("pass", "done", 0))
        self.assertEqual(cached_unsynced, recovered_unsynced)
        self.assertEqual(self.fx.total_charge(), 0)
        unsynced_rows = [r for r in self.rows() if r.get("run") == run_unsynced and r["what"] == gate.WHAT]
        self.assertEqual([r["event"] for r in unsynced_rows], ["START", "END"])
        unsynced_receipt = read_record(self.journal / f"desk-{run_unsynced}" / "release.json")
        for doc in (unsynced_rows[1], recovered_unsynced,
                    read_record(self.state / "gate" / f"desk-{run_unsynced}" / "terminal.json")):
            self.assertEqual(doc["release_receipt"], unsynced_receipt["receipt_id"])
            self.assertEqual(doc["receipt_sha256"], wire.digest(unsynced_receipt))
            self.assertEqual(doc["release_basis"], "reaped")
            self.assertEqual(doc["ram_released_bytes"], unsynced_receipt["ram_released_bytes"])

        # 5. Charged OUTCOME_UNKNOWN case remains open without END or terminal.json and retains RAM charge.
        run_unknown = "f" * 32
        unknown_release_tx = driver.transactions(run_unknown)["release"]
        real_exchange = driver.DeskCustody._exchange

        def drop_release_reply(custody_self, frame, request):
            if request["op"] == "release" and request["transaction_id"] == unknown_release_tx:
                raise driver.DeskCustody._refusal(custody_self, "OUTCOME_UNKNOWN", unknown_release_tx)
            return real_exchange(custody_self, frame, request)

        with self.tools.server():
            with patch.object(driver.DeskCustody, "_exchange", autospec=True, side_effect=drop_release_reply):
                unknown_res = self.invoke("--run", "--run-id", run_unknown, rc=4)
            self.assertEqual((unknown_res["outcome"], unknown_res["code"]), ("refused", "OUTCOME_UNKNOWN"))
            self.assertGreater(self.fx.total_charge(), 0)
            self.assertFalse((self.state / "gate" / f"desk-{run_unknown}" / "terminal.json").exists())
            self.assertEqual(
                [r["event"] for r in self.rows() if r.get("run") == run_unknown and r["what"] == gate.WHAT],
                ["START"],
            )
            resumed_unknown = self.invoke("--run", "--run-id", run_unknown, rc=0)
        self.assertEqual((resumed_unknown["g02"], resumed_unknown["rc"]), ("pass", 0))
        self.assertEqual(self.fx.total_charge(), 0)

    def test_t18_retired_touch_observation_bounds_sample_between_closure_and_gate_clock(self):
        # Fixture closure at 200 ns and gate monotonic clock at 300 ns after observe_touches() returns:
        # 199 ns -> PROOF_FAILED; 301 ns (future-dated) -> PROOF_FAILED; 250 ns -> PASS (operator_touches=0).
        def make_timed_observer(retired_ns, *, advance_clock_to=None):
            return f'''

def observe_touches(inventory, root, stage):
    import time
    if stage == "live":
        return {{
            "observer": "fixture-xpra-private-bridge",
            "incarnation": inventory["incarnation"],
            "stage": "live",
            "operator_touches": 0,
            "sample_seq": 1,
            "sampled_mono_ns": "200",
            "sampled_through_retirement": False,
        }}
    if {advance_clock_to!r} is not None and hasattr(time, "_test_set_ns"):
        time._test_set_ns({advance_clock_to!r})
    return {{
        "observer": "fixture-xpra-private-bridge",
        "incarnation": inventory["incarnation"],
        "stage": "retired",
        "operator_touches": 0,
        "sample_seq": 2,
        "sampled_mono_ns": "{retired_ns}",
        "sampled_through_retirement": True,
    }}
'''

        real_eval = gate.evaluate_touch_proofs

        def invoke_with_bounds(run_id, retired_ns, *, expected_rc, pre_eval_ns=300, advance_to=None):
            self.install(DESK + DISPATCH + make_timed_observer(retired_ns, advance_clock_to=advance_to))
            clock = {"ns": self.fx.now}

            def eval_at_gate_clock(config, rid, live, startup_touches):
                closure_path = self.journal / f"desk-{rid}" / "closure.json"
                closure_rec = read_record(closure_path)
                closure_rec["observed_mono_ns"] = "200"
                write_record(closure_path, closure_rec, replace=True)
                clock["ns"] = pre_eval_ns
                return real_eval(config, rid, live, startup_touches)

            driver.time._test_set_ns = lambda val: clock.__setitem__("ns", val)
            try:
                argv = ["--inside-scope", "--run", "--state", str(self.state), "--live-lines",
                        str(self.ledger), "--socket", str(self.fx.endpoint), "--run-id", run_id]
                out, err = io.StringIO(), io.StringIO()
                with (self.tools.server(),
                      patch.object(driver.time, "monotonic_ns", side_effect=lambda: clock["ns"]),
                      patch.object(gate, "evaluate_touch_proofs", side_effect=eval_at_gate_clock),
                      redirect_stdout(out), redirect_stderr(err)):
                    status = gate.main(argv)
                self.assertEqual(status, expected_rc, err.getvalue() or out.getvalue())
                return json.loads(out.getvalue())
            finally:
                if hasattr(driver.time, "_test_set_ns"):
                    delattr(driver.time, "_test_set_ns")

        # Pre-closure 199 ns (< 200 ns closure) -> PROOF_FAILED.
        pre_closure = invoke_with_bounds("11" * 16, 199, expected_rc=1)
        self.assertEqual((pre_closure["g02"], pre_closure["stage"], pre_closure["code"]),
                         ("fail", "done", "PROOF_FAILED"))
        self.assertEqual(pre_closure["failed_proofs"], ["zero_operator_touches"])
        self.assertIsNone(pre_closure["operator_touches"])

        # Future-dated 301 ns (> 300 ns gate clock) -> PROOF_FAILED (never operator_touches=0).
        future_sample = invoke_with_bounds("22" * 16, 301, expected_rc=1)
        self.assertEqual((future_sample["g02"], future_sample["stage"], future_sample["code"]),
                         ("fail", "done", "PROOF_FAILED"))
        self.assertEqual(future_sample["failed_proofs"], ["zero_operator_touches"])
        self.assertIsNone(future_sample["operator_touches"])

        # Valid post-closure 250 ns (200 ns <= 250 ns <= 300 ns) -> PASS with operator_touches=0.
        valid_post = invoke_with_bounds("33" * 16, 250, expected_rc=0)
        self.assertEqual((valid_post["g02"], valid_post["stage"], valid_post["rc"]), ("pass", "done", 0))
        self.assertEqual(valid_post["operator_touches"], 0)

        # Clock read happens AFTER observe_touches() returns: pre-call clock 220 ns advances to 300 ns
        # while observer samples at 260 ns -> PASS because gate reads 300 ns after observer returns.
        ordered_post = invoke_with_bounds("44" * 16, 260, expected_rc=0, pre_eval_ns=220, advance_to=300)
        self.assertEqual((ordered_post["g02"], ordered_post["stage"], ordered_post["rc"]), ("pass", "done", 0))
        self.assertEqual(ordered_post["operator_touches"], 0)


if __name__ == "__main__":
    unittest.main()
