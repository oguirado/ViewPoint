"""Exercise the pinned B5 preflight using private fixture inputs."""

import ast
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import socket
from subprocess import CompletedProcess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import b5_desk_preflight as preflight


CURRENT_INVOCATION = "a" * 32
PREVIOUS_INVOCATION = "b" * 32
# A synthetic revision with a qualified launch fence.
QUALIFIED_PIN = "c" * 40
STOCK_PIN = preflight.LEGACY_REL3_REVISION
DEFAULT_LAUNCH_FENCE_REVISIONS = preflight.LAUNCH_FENCE_REVISIONS
DESK_PROFILE = preflight.DESK_PROFILE_SHA256
# LIVE_LINES rule v2: another front's row with an unescaped quote, as the live ledger carries it.
FOREIGN_ROW = (b'{"at":"2026-11-27T04:42:16+01:00","front":"LegacyVision","event":"END","what":"EliteRawCapture2",'
               b'"note":"unit8a.sh: line 52: `  { echo "# Diffstat $base..HEAD"; git diff --stat "$base" HEAD; } >')


class B5DeskPreflightTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.endpoint = self.root / "tools.sock"
        self.ledger = self.root / "LIVE_LINES.jsonl"
        self.registry = self.root / "setup.json"
        self.enterContext(patch.object(preflight, "TOOLS_REVISION", QUALIFIED_PIN))
        self.enterContext(patch.object(preflight, "LAUNCH_FENCE_REVISIONS", {QUALIFIED_PIN}))

    def test_absent_unsafe_and_inactive_socket_refuse(self):
        self.assertEqual(preflight.check_socket(self.endpoint)[1][0], "TOOLS_NEXT_NOT_READY")
        self.endpoint.touch()
        self.assertEqual(preflight.check_socket(self.endpoint)[1][0], "TOOLS_NEXT_SOCKET_UNSAFE")
        self.endpoint.unlink()
        with socket.socket(socket.AF_UNIX) as listener, patch.object(preflight.subprocess, "run") as systemctl:
            listener.bind(str(self.endpoint))
            self.endpoint.chmod(0o600)
            systemctl.return_value = CompletedProcess(
                [], 0, stdout="ActiveState=inactive\nInvocationID=\nActiveEnterTimestampMonotonic=0\n")
            problems = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
            self.assertIn("TOOLS_NEXT_NOT_READY", problems)
            systemctl.return_value = self.systemd("0" * 32)
            self.assertIsNone(preflight.active_invocation())
            systemctl.return_value = self.systemd(CURRENT_INVOCATION)
            invocation, entered = preflight.active_invocation()
            self.assertEqual(invocation, CURRENT_INVOCATION)
            self.assertLess(entered, time.clock_gettime_ns(time.CLOCK_REALTIME))

    def systemd(self, invocation, age=10):
        entered = time.clock_gettime_ns(time.CLOCK_MONOTONIC) // 1000 - age * 1_000_000
        return CompletedProcess([], 0, stdout=f"ActiveState=active\nInvocationID={invocation}\n"
                                             f"ActiveEnterTimestampMonotonic={entered}\n")

    def serving(self, invocation=CURRENT_INVOCATION, side_effect=None):
        listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(listener.close)
        if os.path.lexists(self.endpoint):
            self.endpoint.unlink()
        listener.bind(str(self.endpoint))
        self.endpoint.chmod(0o600)
        options = {"side_effect": side_effect} if side_effect else {"return_value": self.systemd(invocation)}
        return patch.object(preflight.subprocess, "run", **options)

    def ready_row(self, pin, invocation=None, age=0):
        # Tools publishes READY with unit, socket and pin; the invocation token is optional.
        note = f"socket={self.endpoint} unit=vp-fcbootl-next pin={pin}"
        if invocation is not None:
            note += f" invocation={invocation}"
        return {"at": (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(timespec="seconds"),
                "front": "Tools", "event": "READY", "what": "fcbootl-next", "rc": 0, "note": note}

    def write_ready(self, invocation=None):
        self.write_row(self.published_ready(invocation_id=invocation or CURRENT_INVOCATION))

    def published_ready(self, revision=None, age=0, **fields):
        # The second instance publishes unit, socket and revision as fields and sends no rc.
        return {"at": (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(timespec="seconds"),
                "front": "Tools", "event": "READY", "what": "fcbootl-next", "desk": True,
                "profiles": [DESK_PROFILE], "invocation_id": CURRENT_INVOCATION,
                "revision": preflight.TOOLS_REVISION if revision is None else revision,
                "socket": str(self.endpoint), "unit": "vp-fcbootl-next", "resource": "fc", **fields}

    def problems(self):
        return dict(preflight.blockers(self.ledger, self.registry, self.endpoint))

    def write_row(self, row):
        self.ledger.write_text(json.dumps(row) + "\n", encoding="utf-8")

    def test_desk_ready_requires_the_profile_and_active_invocation(self):
        ready = self.published_ready(what="fcbootl-next", desk=True,
                                     invocation_id=CURRENT_INVOCATION,
                                     profiles=[DESK_PROFILE])
        with self.serving():
            self.write_row(ready)
            self.assertNotIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            for override in ({"desk": False}, {"profiles": []},
                             {"invocation_id": PREVIOUS_INVOCATION}, {"invocation_id": None}):
                with self.subTest(override=override):
                    self.write_row({**ready, **override})
                    self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())

    def test_later_hold_withdraws_ready_until_republished(self):
        ready = self.published_ready(what="fcbootl-next", desk=True,
                                     invocation_id=CURRENT_INVOCATION,
                                     profiles=[DESK_PROFILE])
        hold = {"event": "HOLD", "front": "Tools", "what": "fcbootl-next",
                "socket": str(self.endpoint), "desk": False}
        with self.serving():
            self.write_row(ready)
            with self.ledger.open("a", encoding="utf-8") as target:
                print(json.dumps(hold), file=target)
            self.assertIn("TOOLS_DESK_AUTHORITY_UNAVAILABLE", self.problems())
            with self.ledger.open("a", encoding="utf-8") as target:
                print(json.dumps(ready), file=target)
            self.assertNotIn("TOOLS_DESK_AUTHORITY_UNAVAILABLE", self.problems())
            self.assertNotIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())

    def test_carriage_return_hold_survives_unrelated_append(self):
        ready = self.published_ready()
        hold = {**ready, "event": "HOLD", "desk": False}
        self.write_row(ready)
        with self.serving():
            with self.ledger.open("ab") as target:
                target.write(json.dumps(hold).encode() + b"\r")
            self.assertIn("TOOLS_DESK_AUTHORITY_UNAVAILABLE", self.problems())
            with self.ledger.open("ab") as target:
                target.write(b'{"front":"Other","event":"START"}\n')
            self.assertIn("TOOLS_DESK_AUTHORITY_UNAVAILABLE", self.problems())
            with self.ledger.open("ab") as target:
                target.write(json.dumps(ready).encode() + b"\r\n")
            self.assertNotIn("TOOLS_DESK_AUTHORITY_UNAVAILABLE", self.problems())

    def bind_registry(self, supported):
        self.registry.write_text(json.dumps({"source_commit": preflight.MAIN_REVISION,
                                             "source_root": str(self.root)}), encoding="utf-8")
        adapter_map = self.root / preflight.ADAPTER_MAP
        adapter_map.parent.mkdir(parents=True)
        bound = {"supported": supported, "binding": {"kind": "core_route" if supported else "none"}}
        operations = dict.fromkeys(preflight.OPERATIONS, bound)
        adapter_map.write_text(json.dumps({"vp_capsule_call": {"ops": operations}}), encoding="utf-8")

    def test_old_ready_with_same_pin_is_rejected_after_restart(self):
        self.write_row(self.published_ready(age=3600, invocation_id=PREVIOUS_INVOCATION))
        with self.serving():
            old = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
            self.write_ready()
            current = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
        self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", old)
        self.assertNotIn("TOOLS_NEXT_READY_RECORD_ABSENT", current)
        self.assertNotIn("TOOLS_NEXT_INVOCATION_CHANGED", current)

    def test_restart_during_check_invalidates_matched_readiness(self):
        self.write_ready()
        with self.serving(side_effect=[self.systemd(CURRENT_INVOCATION), self.systemd(PREVIOUS_INVOCATION)]):
            problems = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
        self.assertIn("TOOLS_NEXT_INVOCATION_CHANGED", problems)

    def run_preflight(self, *args):
        with patch.object(sys, "argv", [preflight.__file__, *args]), redirect_stdout(io.StringIO()) as out:
            rc = preflight.main()
        return rc, json.loads(out.getvalue())

    def test_qualified_deployment_passes_check(self):
        runtime = self.root / "runtime"
        (runtime / "viewpoint-tools").mkdir(parents=True)
        self.endpoint = runtime / "viewpoint-tools" / "fcbootl-next.sock"
        self.write_row(self.published_ready(revision=QUALIFIED_PIN))
        self.bind_registry(supported=True)
        with (self.serving(), patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(runtime)}),
              patch.object(preflight, "TOOLS_REVISION", QUALIFIED_PIN),
              patch.object(preflight, "MAIN_REGISTRY", self.registry)):
            rc, ready = self.run_preflight("--check", "--live-lines", str(self.ledger))
        self.assertEqual((rc, ready["outcome"], ready["blockers"]), (0, "ready", []))
        self.assertEqual(ready["tools_socket"], str(self.endpoint))

    def test_durable_refusal_hands_off_once_with_a_nonzero_status(self):
        problems = [("TOOLS_NEXT_NOT_READY", "Missing socket."),
                    ("op_unbound", "Both operations are unbound."),
                    ("TOOLS_DESK_AUTHORITY_UNAVAILABLE", "Missing desk capacity and lifecycle fence.")]
        with patch.object(preflight, "blockers", return_value=problems):
            rc, refusal = self.run_preflight("--check", "--live-lines", str(self.ledger))
            command = refusal["next_command"]
            diagnostic_rc, handoff = self.run_preflight(*command["argv"][-3:])
            self.assertTrue(refusal["reason"])
            self.assertIsNone(refusal["retry_after"])
            self.assertEqual(command["scope"], "current_lane")
            self.assertEqual(command["argv"][:2], ["systemd-run", "--user"])
            self.assertIn("MemoryMax=8G", command["argv"])
            self.assertEqual(command["argv"][-3:], ["--handoff", "--live-lines", str(self.ledger)])

        # A blocked handoff is a refusal: nonzero, with every r34 field, and never a loop.
        self.assertEqual((diagnostic_rc, handoff["outcome"], handoff["status"]), (1, "refused", "blocked"))
        self.assertEqual(handoff["code"], "op_unbound")
        self.assertTrue(handoff["reason"])
        self.assertIsNone(handoff["retry_after"])
        resume = handoff["next_command"]
        self.assertEqual(resume["argv"][-3], "--check")
        self.assertNotEqual(resume["scope"], "current_lane")
        requirements = {item["code"]: item for item in handoff["required_changes"]}
        self.assertEqual(requirements["op_unbound"]["owner"], "MAIN")
        authority = requirements["TOOLS_DESK_AUTHORITY_UNAVAILABLE"]
        self.assertEqual(authority["owner"], "Tools")
        self.assertIn("lifecycle fence", authority["required_evidence"])

    def test_transient_refusal_keeps_a_retry_window_in_the_current_lane(self):
        with patch.object(preflight, "blockers", return_value=[("TOOLS_NEXT_NOT_READY", "Starting.")]):
            rc, refusal = self.run_preflight("--check", "--live-lines", str(self.ledger))
            self.assertEqual((rc, refusal["outcome"], refusal["code"]), (1, "refused", "TOOLS_NEXT_NOT_READY"))
            self.assertEqual(refusal["retry_after"], 5)
            command = refusal["next_command"]
            self.assertEqual(command["scope"], "current_lane")
            self.assertEqual(command["argv"][-3:], ["--check", "--live-lines", str(self.ledger)])
            with patch.object(preflight, "blockers", return_value=[]):
                rc, ready = self.run_preflight(*command["argv"][-3:])
            self.assertEqual((rc, ready["outcome"]), (0, "ready"))

    def test_handoff_without_a_durable_blocker_resumes_the_lane(self):
        with patch.object(preflight, "blockers", return_value=[("TOOLS_NEXT_NOT_READY", "Starting.")]):
            rc, handoff = self.run_preflight("--handoff", "--live-lines", str(self.ledger))
        self.assertEqual((rc, handoff["status"], handoff["retry_after"]), (1, "blocked", 5))
        self.assertEqual(handoff["next_command"]["scope"], "current_lane")
        with patch.object(preflight, "blockers", return_value=[]):
            rc, clear = self.run_preflight("--handoff", "--live-lines", str(self.ledger))
        self.assertEqual((rc, clear["outcome"], clear["status"]), (0, "ready", "unblocked"))

    def test_ledger_binds_readiness_to_the_active_invocation(self):
        with self.serving():
            self.write_row(self.published_ready(revision="stale"))
            self.assertIn("TOOLS_NEXT_PIN_MISMATCH", self.problems())
            self.write_row(self.ready_row(preflight.TOOLS_REVISION, invocation=PREVIOUS_INVOCATION))
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            self.write_row(self.ready_row(preflight.TOOLS_REVISION, age=3600))
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            # An old FC-only READY carries no desk profile or invocation.
            self.write_row(self.ready_row(preflight.TOOLS_REVISION))
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            self.write_ready(invocation=CURRENT_INVOCATION)
            self.assertNotIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())

    def test_second_instance_ready_row_binds_readiness_without_a_note_or_rc(self):
        # The service reports no revision on the wire: its READY row names it in a field.
        with self.serving():
            self.write_row(self.published_ready())
            self.assertNotIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            self.assertNotIn("TOOLS_NEXT_PIN_MISMATCH", self.problems())
            self.write_row(self.published_ready(revision="stale"))
            self.assertIn("TOOLS_NEXT_PIN_MISMATCH", self.problems())
            # A row from before this invocation entered, or for another socket, binds nothing.
            self.write_row(self.published_ready(age=3600, invocation_id=PREVIOUS_INVOCATION))
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            self.write_row(self.published_ready(socket=str(self.root / "fcbootl.sock")))
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            self.write_row(self.published_ready(invocation_id=PREVIOUS_INVOCATION))
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            self.write_row(self.published_ready(invocation_id=CURRENT_INVOCATION))
            self.assertNotIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            # A READY that published a failing rc counts in neither format.
            for rc in ("1", 1, False, None):
                self.write_row(self.published_ready(rc=rc))
                self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())

    def test_malformed_foreign_rows_never_invalidate_the_ledger(self):
        with self.serving():
            self.write_ready()
            # Not JSON, not an object, and not decodable: before and after the READY of this unit.
            rows = [FOREIGN_ROW, b"[1, 2]", b"\xff\xfe", b'{"front":"Tools","event":"READY"']
            self.ledger.write_bytes(b"\n".join(rows[:2]) + b"\n" + self.ledger.read_bytes()
                                    + b"\n".join(rows[2:]) + b"\n")
            before = self.ledger.read_bytes()
            self.assertNotIn("LIVE_LINES_INVALID", self.problems())
            self.assertNotIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())
            self.assertEqual(self.ledger.read_bytes(), before)

    def test_a_row_without_its_line_end_is_not_read(self):
        # Another front may still be writing it, whatever its bytes already say.
        with self.serving():
            self.ledger.write_bytes(json.dumps(self.published_ready()).encode())
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", self.problems())

    def test_a_ledger_that_cannot_be_read_is_invalid_and_names_no_record(self):
        with self.serving():
            self.assertEqual(self.problems()["LIVE_LINES_INVALID"], "Cannot verify LIVE_LINES.")
            os.mkfifo(self.ledger)
            self.assertIn("LIVE_LINES_INVALID", self.problems())
            self.ledger.unlink()
            os.symlink(self.root / "elsewhere.jsonl", self.ledger)
            self.assertIn("LIVE_LINES_INVALID", self.problems())

    def test_socket_defaults_to_the_active_user_runtime_directory(self):
        self.write_ready()
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": "/run/user/4242"}):
            with self.serving():
                rc, refusal = self.run_preflight("--check", "--live-lines", str(self.ledger))
        self.assertEqual(rc, 1)
        self.assertEqual(refusal["tools_socket"], "/run/user/4242/viewpoint-tools/fcbootl-next.sock")
        with self.serving():
            rc, refusal = self.run_preflight("--check", "--live-lines", str(self.ledger),
                                             "--socket", str(self.endpoint))
        self.assertEqual(rc, 1)
        self.assertEqual(refusal["tools_socket"], str(self.endpoint))
        self.assertIn("--socket", refusal["next_command"]["argv"])

    def test_stock_tools_without_the_socket_fence_cannot_authorize_launch(self):
        with patch.object(preflight, "TOOLS_REVISION", STOCK_PIN), self.serving():
            self.write_ready()
            self.assertEqual(preflight.check_tools(self.ledger, self.endpoint)[0],
                             "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
        # Qualified 6b84c9f3f revision exports begin_desk_launch + register_desk_launch; legacy raw profile is rejected.
        real_qualified = "6b84c9f3f4f11b7234b4c911d5ffa8d6efb349b0"
        self.assertIn(real_qualified, DEFAULT_LAUNCH_FENCE_REVISIONS)
        with (patch.object(preflight, "TOOLS_REVISION", real_qualified),
              patch.object(preflight, "LAUNCH_FENCE_REVISIONS", DEFAULT_LAUNCH_FENCE_REVISIONS),
              self.serving()):
            self.write_row(self.published_ready(revision=real_qualified, profiles=[preflight.LEGACY_RAW_DESK_PROFILE_SHA256]))
            self.assertEqual(preflight.check_tools(self.ledger, self.endpoint)[0],
                             "TOOLS_NEXT_READY_RECORD_ABSENT")
            self.write_row(self.published_ready(revision=real_qualified, profiles=[DESK_PROFILE]))
            self.assertIsNone(preflight.check_tools(self.ledger, self.endpoint))

    def test_branch_registers_both_production_desk_operations(self):
        root = Path(preflight.__file__).resolve().parents[2]
        revision = preflight.subprocess.check_output(
            ["/usr/bin/git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
        self.registry.write_text(json.dumps({"source_root": str(root), "source_commit": revision}))
        with patch.object(preflight, "MAIN_REVISION", revision):
            self.assertIsNone(preflight.check_binding(self.registry))
        ops = json.loads((root / preflight.ADAPTER_MAP).read_bytes())["vp_capsule_call"]["ops"]
        for op, handler in (("add", "open_desk"), ("stop", "stop_desk")):
            with self.subTest(op=op):
                binding = ops[op]["binding"]
                self.assertEqual((binding["kind"], binding["name"]), ("core_route", "qemu-desk"))
                source = binding["source"]
                raw = (root / source["path"]).read_bytes()
                self.assertEqual(source["sha256"], sha256(raw).hexdigest())
                entry = next(node for node in ast.parse(raw).body
                             if isinstance(node, ast.FunctionDef) and node.name == handler)
                self.assertEqual((source["line_start"], source["line_end"]), (entry.lineno, entry.end_lineno))

    def test_ready_service_does_not_bypass_the_installed_bindings(self):
        self.write_ready()
        self.bind_registry(supported=False)
        with self.serving():
            problems = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
        self.assertEqual(set(problems), {"op_unbound"})
        self.assertIn("vp_capsule_call.add", problems["op_unbound"])
        self.assertIn("vp_capsule_call.stop", problems["op_unbound"])

        old_pin = "795f65f806a44441dcdd8b9c954eab4ddbb13c8a"
        with self.serving(), patch.object(preflight, "TOOLS_REVISION", old_pin):
            self.write_ready()
            problems = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
        self.assertEqual(set(problems), {"op_unbound", "TOOLS_DESK_AUTHORITY_UNAVAILABLE"})

    def test_fc_only_ready_cannot_authorize_a_desk(self):
        # Tools published its FC-BOOT-L READY with an offset zone and no invocation token.
        row = self.ready_row(preflight.TOOLS_REVISION, age=3)
        row.update(rc="0", what="FC-BOOT-L-tools", note=row["note"] + " doc=docs/TIER1_PROVISION.md",
                   at=datetime.fromisoformat(row["at"]).astimezone().isoformat(timespec="seconds"))
        with self.serving():
            self.write_row(row)
            problems = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
            self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", problems)
            self.assertNotIn("TOOLS_NEXT_INVOCATION_CHANGED", problems)
            # A READY that did not succeed counts in neither spelling.
            for rc in ("1", 1, False, None):
                self.write_row({**row, "rc": rc})
                self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT",
                              dict(preflight.blockers(self.ledger, self.registry, self.endpoint)))

    def test_ready_without_a_zone_never_binds_the_active_invocation(self):
        # West of Greenwich a naive stamp reads later than it was written, so this stale row would pass.
        row = self.ready_row(preflight.TOOLS_REVISION, age=3600)
        row["at"] = row["at"].replace("+00:00", "")
        self.write_row(row)
        # A fixed POSIX zone needs no tzdata: local time is always five hours behind UTC.
        with patch.dict(os.environ, {"TZ": "EST5"}):
            time.tzset()
            self.addCleanup(time.tzset)
            with self.serving():
                problems = dict(preflight.blockers(self.ledger, self.registry, self.endpoint))
        self.assertIn("TOOLS_NEXT_READY_RECORD_ABSENT", problems)


if __name__ == "__main__":
    unittest.main()
