"""Offline B6 controls using the pinned Tools desk server fixture."""

from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import test_vp_qemu_desk as tools_desk
from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
from tools import vp_fc_transport as transport
from tools import vp_fc_wire as wire


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("scaler_b6_live", ROOT / "tools/scaler_b6_live.py")
driver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(driver)

INVOCATION = "a" * 32
PREVIOUS_INVOCATION = "c" * 32
# Include the newline in the per-record byte limit.
READY_RECORD_LIMIT = 64 * 1024
REAL_RUN = subprocess.run

# The Tools-owned launch fence and desk stand-in of one offline attempt. Tools
# binds desk custody only in process, so this adapter plays that role against
# the pinned fixture; the driver reaches Tools alone through its socket.
ADAPTER = '''import os
import sys
from pathlib import Path


def prepare(job, grant, root):
    return sys.modules["b6_live_integration"].desk_binding(job)
'''

# Stand-in for the managed program CLI: result and receipt shapes follow
# tools/mw_run_program.py run_result, observed through the pinned helper tests.
PROGRAM = r'''#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import sys

argv = sys.argv[1:]
document, desk, calls = (Path(os.environ[name]) for name in
                         ("B6_FIXTURE_DOCUMENT", "B6_FIXTURE_DESK", "B6_FIXTURE_CALLS"))
evidence = Path(os.environ["B6_FIXTURE_EVIDENCE"])
mode = os.environ.get("B6_FIXTURE_MODE", "ok")


def write(path, text):
    # Program evidence is private, as the managed program writes it.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(text)


with calls.open("a") as log:
    log.write(json.dumps(argv) + "\n")
result = dict(schema="metaviewer.mw_run/v1", rc=6, verdict_code="MW_PROGRAM_CUSTODY_LOST",
              receipt=None, report=None)
if desk.exists():
    evidence.mkdir(mode=0o700, exist_ok=True)
    report_path = evidence / "report.json"
    if "--observe" in argv:
        identity = argv[argv.index("--identity") + 1]
        frame = dict(schema="frame_ref/v0.2", surface_id=identity, generation=1, tick=0, ts_ns=1,
                     width=1024, height=768, format="rgb24", ramws_path="/dev/shm/b6-fixture-frame",
                     sha256=hashlib.sha256(b"B6 fixture frame").hexdigest(), capture_us=0)
        table = dict(schema="vqa.element-table/v1", frame_sha256="0" * 64 if mode == "disagree" else frame["sha256"],
                     width=1024, height=768, elements=[dict(bbox=dict(x=10, y=20, w=300, h=200), role="text",
                                                            name="document", score_ppm=900000)])
        observed = dict(level="vision", surface_id=identity, frame=frame, observation={"vision": {}}, table=table)
        receipt = evidence / "observation.json"
        write(receipt, json.dumps(observed) + "\n")
        result = dict(schema="metaviewer.mw_run/v1", rc=0, verdict_code="PROGRAM_OBSERVATION_VERIFIED",
                      receipt=str(receipt), report=str(report_path),
                      observation={key: value for key, value in observed.items() if key != "observation"})
    else:
        text = argv[argv.index("--text") + 1]
        if mode not in ("noeffect", "refused"):
            with document.open("ab") as stream:
                stream.write(text.encode("ascii") + b"\n")
        if mode == "lost":
            sys.exit(9)
        if mode == "refused":
            result = dict(schema="metaviewer.mw_run/v1", rc=6, verdict_code="MW_PROGRAM_POOL_DENIED",
                          receipt=None, report=str(report_path))
            write(report_path, json.dumps(dict(result, status="refused", moves=[], attempts=[])) + "\n")
        else:
            after = dict(schema="frame_ref/v0.2", surface_id="notepad-vm", generation=2, tick=8, ts_ns=2000000,
                         width=1024, height=768, format="rgb24", ramws_path="/dev/shm/b6-fixture-after.rgb",
                         sha256="b" * 64, capture_us=120)
            # tools/mw_run_backend.py wait_verify hands back the core action_receipt/v0.2 as it is.
            verified = dict(status="verified", focus_verified=True, input_mono_ns=123456789, frame_sha256=after["sha256"],
                            receipt_binding_negative_control="PASS",
                            receipt=dict(schema="action_receipt/v0.2", proposal_id="mw-" + "1" * 32,
                                         executed_at_ns=2000000, after_frame=after, verified=True,
                                         verification=dict(method="pixel", detail="fixture"), error=""))
            move = dict(status="verified_text", action=dict(type="type", text=text), target=None,
                        verification=verified, text_readback="exact")
            receipt = evidence / "moves.json"
            write(receipt, json.dumps([move]) + "\n")
            result = dict(schema="metaviewer.mw_run/v1", rc=0, verdict_code="PROGRAM_BOUNDED_ACTIONS_VERIFIED",
                          receipt=str(receipt), report=str(report_path))
            write(report_path, json.dumps(dict(result, status="bounded_actions", goal_completed=None,
                                                moves=[move], attempts=[], observations=[])) + "\n")
            if mode == "uncertain":
                result.update(rc=5, verdict_code="INPUT_UNCERTAIN")
print(json.dumps(result))
sys.exit(result["rc"])
'''


def now_iso(seconds=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def desk_binding(job):
    """Tools-owned launch fence and desk stand-in for one offline attempt."""
    desk = ScalerB6Live.current
    fx, peer = desk.fx, desk.peer
    endpoint = Path(os.environ["B6_FIXTURE_DESK"])
    state = desk.state

    def launch(claim, record):
        desk.launch_calls += 1
        if desk.fail_launch:
            # The dispatch reply is lost before any fence opens.
            raise RuntimeError("fixture: dispatch reply lost")
        if desk.unlaunchable:
            # Nothing was dispatched: the image is absent before any fence opens.
            raise LookupError("desk image is absent")
        if not state:
            if fx.service.begin_desk_launch(claim, peer) is not True:
                raise RuntimeError("Tools did not fence this desk dispatch")
            entered = desk.fake_launch(claim)
            try:
                inventory = entered.__enter__()
                pin = desk.artifact("desk-launch", inventory)
                if fx.service.register_desk_launch(claim, peer, pin) is not True:
                    raise RuntimeError("Tools did not register the desk launch")
            except BaseException:
                entered.__exit__(None, None, None)
                raise
            state.update(entered=entered, inventory=inventory)
            endpoint.touch()
        record({"launch": state["inventory"]})
        return {"launch": state["inventory"]}

    def close(launched):
        entered = state.pop("entered", None)
        if entered is not None:
            endpoint.unlink()
            entered.__exit__(None, None, None)
            if desk.leak_member:
                member = launched["launch"]["members"][2]
                proc = fx.proc / str(member["pid"])
                proc.mkdir()
                (proc / "stat").write_text(f'{member["pid"]} (fake) S ' + "0 " * 18 + member["start_ticks"] + "\n")
                desk.leaked = proc
        members = launched["launch"]["members"]
        if desk.vanish_at_close:
            # The Tools service goes away after the edit and before the release.
            server = desk.tools_server
            server.shutdown()
            server.server_close()
        return {"exits": [{"pid": member["pid"], "exit": {"kind": "exit", "code": 0}} for member in members],
                "memory_peak_bytes": None}

    return launch, close


class ScalerB6Live(unittest.TestCase):
    def setUp(self):
        self.desk = tools_desk.QemuDesk()
        self.addCleanup(self.desk.doCleanups)
        self.desk.setUp()
        ScalerB6Live.current = self.desk
        self.addCleanup(setattr, ScalerB6Live, "current", None)
        self.desk.leaked, self.desk.state = None, {}
        self.desk.unlaunchable = self.desk.leak_member = self.desk.vanish_at_close = False
        self.desk.fail_launch, self.desk.launch_calls, self.desk.tools_server = False, 0, None
        self.endpoint = Path(self.desk.fx.endpoint)
        self.ledger = self.desk.root / "LIVE_LINES.jsonl"
        self.enterContext(patch.object(driver, "next_socket", return_value=self.endpoint))
        self.enterContext(patch.object(driver, "boot_id", return_value=self.desk.fx.boot, create=True))
        self.enterContext(patch.object(driver, "monotonic_ns", side_effect=lambda: self.desk.fx.now, create=True))
        self.service = self.enterContext(patch.object(driver.subprocess, "run", side_effect=self.shell))

    def shell(self, argv, **options):
        if argv[0] == "/usr/bin/systemctl":
            return self.active_service(INVOCATION)
        return REAL_RUN(argv, **options)

    def active_service(self, invocation, *, active=True, age=0):
        started = int((time.monotonic() - age) * 1e6)
        return SimpleNamespace(stdout=(
            f"LoadState=loaded\nActiveState={'active' if active else 'inactive'}\n"
            f"MainPID={os.getpid() if active else 0}\nInvocationID={invocation}\n"
            f"ActiveEnterTimestampMonotonic={started}\n"
        ))

    def ready(self, *, invocation=INVOCATION, at=None, **changes):
        note = f"socket={self.endpoint} unit={driver.UNIT} pin={driver.TOOLS_REVISION}"
        if invocation is not None:
            note += f" invocation_id={invocation}"
        record = {
            "at": at or now_iso(), "front": "Tools", "event": "READY", "rc": 0,
            "note": note,
            **changes,
        }
        self.ledger.write_text(json.dumps(record) + "\n", encoding="utf-8")

    def refused(self, code):
        report = io.StringIO()
        with redirect_stdout(report):
            self.assertEqual(driver.main(["--check", "--live-lines", str(self.ledger)]), 1)
        row = json.loads(report.getvalue())
        self.assertEqual(row["outcome"], "refused")
        self.assertEqual(row["code"], code)
        self.assertTrue(row["reason"])
        self.assertIn("retry_after", row)
        self.assertEqual(row["next_command"]["scope"], "current_lane")
        self.assertEqual(row["next_command"]["argv"][-3:], ["--check", "--live-lines", str(self.ledger)])
        return row

    def checked(self):
        report = io.StringIO()
        with redirect_stdout(report):
            self.assertEqual(driver.main(["--check", "--live-lines", str(self.ledger)]), 0)
        return json.loads(report.getvalue())

    def test_absent_endpoint_refuses_without_contacting_tools_or_ledger(self):
        row = self.refused("FCBOOTL_NEXT_NOT_READY")
        self.assertEqual(row["retry_after"], 1)
        self.assertFalse(self.ledger.exists())
        self.service.assert_not_called()

    def test_symlink_to_running_server_is_refused(self):
        with self.desk.server():
            alias = self.endpoint.with_name("alias.sock")
            alias.symlink_to(self.endpoint)
            with patch.object(driver, "next_socket", return_value=alias):
                self.refused("FCBOOTL_NEXT_SOCKET_UNSAFE")
        self.service.assert_not_called()

    def test_inactive_unit_with_existing_socket_is_refused(self):
        with self.desk.server():
            self.service.side_effect = lambda argv, **options: self.active_service(INVOCATION, active=False)
            self.refused("FCBOOTL_NEXT_NOT_READY")

    def test_readiness_requires_the_pinned_tools_record(self):
        with self.desk.server():
            self.ready(note=f"socket={self.endpoint} unit={driver.UNIT} pin=wrong")
            self.assertIsNone(self.refused("FCBOOTL_NEXT_PIN_MISMATCH")["retry_after"])
            self.ready(front="MAIN")
            self.assertEqual(self.refused("FCBOOTL_NEXT_READY_UNWITNESSED")["retry_after"], 1)
            self.ready(rc=False)
            self.assertIsNone(self.refused("FCBOOTL_NEXT_READY_FAILED")["retry_after"])

    def test_previous_invocation_ready_is_refused_even_with_same_pid(self):
        with self.desk.server():
            self.ready(invocation=PREVIOUS_INVOCATION)
            self.assertEqual(self.refused("FCBOOTL_NEXT_READY_STALE")["retry_after"], 1)

    def test_service_restart_while_reading_ready_is_refused(self):
        with self.desk.server():
            self.ready()
            self.service.side_effect = [self.active_service(INVOCATION),
                                        self.active_service(PREVIOUS_INVOCATION)]
            self.assertEqual(self.refused("FCBOOTL_NEXT_CHANGED")["retry_after"], 1)

    def test_ambiguous_ready_invocation_is_refused(self):
        with self.desk.server():
            self.ready()
            row = json.loads(self.ledger.read_bytes())
            row["note"] += f" invocation_id={PREVIOUS_INVOCATION}"
            self.ledger.write_text(json.dumps(row) + "\n", encoding="utf-8")
            self.refused("FCBOOTL_NEXT_READY_UNWITNESSED")

    def test_publisher_ready_without_an_invocation_id_is_accepted(self):
        # The deployed Tools publisher writes socket, unit, pin and doc only.
        with self.desk.server() as server:
            self.ready(invocation=None, note=(
                f"socket={self.endpoint} unit={driver.UNIT} pin={driver.TOOLS_REVISION} doc=docs/TIER1_PROVISION.md"))
            before = self.ledger.read_bytes()
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                self.assertEqual(self.checked()["live_slot"], "free")
                ingress.assert_not_called()
            self.assertEqual(self.ledger.read_bytes(), before)
            self.assertEqual(self.desk.fx.total_charge(), 0)

    def test_publisher_ready_older_than_the_active_invocation_is_refused(self):
        with self.desk.server():
            self.ready(invocation=None, at=now_iso(-90))
            self.assertEqual(self.refused("FCBOOTL_NEXT_READY_STALE")["retry_after"], 1)

    def published_ready(self, *, revision=driver.TOOLS_REVISION, **changes):
        """The second Tools instance publishes READY as fields, with no result code or note tokens."""
        row = {"at": now_iso(), "front": "Tools", "event": "READY", "what": "fcbootl-next",
               "socket": str(self.endpoint), "unit": driver.UNIT, "resource": "fc",
               "note": "second instance; R7-era vp-fcbootl untouched", **changes}
        if revision is not None:
            row["revision"] = revision
        self.ledger.write_bytes(wire.canonical(row) + b"\n")

    def test_published_ready_fields_are_readiness_without_a_result_code(self):
        with self.desk.server() as server:
            self.published_ready()
            before = self.ledger.read_bytes()
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                row = self.checked()
                ingress.assert_not_called()
            self.assertEqual((row["outcome"], row["live_slot"], row["held_resources"]), ("ready", "free", []))
            self.assertEqual(self.ledger.read_bytes(), before)
            self.assertEqual(self.desk.fx.total_charge(), 0)

    def test_published_ready_of_another_or_absent_revision_never_clears_by_waiting(self):
        with self.desk.server():
            for revision in ("0" * 40, None):
                with self.subTest(revision=revision):
                    self.published_ready(revision=revision)
                    self.assertIsNone(self.refused("FCBOOTL_NEXT_PIN_MISMATCH")["retry_after"])

    def test_published_ready_of_another_service_does_not_witness_this_one(self):
        with self.desk.server():
            self.published_ready(socket=str(self.endpoint.with_name("fcbootl.sock")))
            self.assertEqual(self.refused("FCBOOTL_NEXT_READY_UNWITNESSED")["retry_after"], 1)
            self.published_ready(unit="vp-fcbootl")
            self.assertEqual(self.refused("FCBOOTL_NEXT_READY_UNWITNESSED")["retry_after"], 1)

    def test_published_ready_older_than_the_active_invocation_is_refused(self):
        with self.desk.server():
            self.published_ready(at=now_iso(-90))
            self.assertEqual(self.refused("FCBOOTL_NEXT_READY_STALE")["retry_after"], 1)

    def test_published_ready_with_a_failing_result_is_refused(self):
        with self.desk.server():
            self.published_ready(rc=1)
            self.assertIsNone(self.refused("FCBOOTL_NEXT_READY_FAILED")["retry_after"])

    def test_unwitnessed_ready_stops_retrying_after_the_startup_grace(self):
        with self.desk.server():
            self.service.side_effect = lambda argv, **options: self.active_service(
                INVOCATION, age=121)
            self.ready(invocation=PREVIOUS_INVOCATION)
            self.assertIsNone(self.refused("FCBOOTL_NEXT_READY_STALE")["retry_after"])

    def test_malformed_record_after_ready_is_refused(self):
        with self.desk.server():
            self.ready()
            with self.ledger.open("ab") as log:
                log.write(b'{"front":"Tools","front":"MAIN"}\n')
            row = self.refused("LIVE_LINES_INVALID")
            self.assertIn("record 2", row["reason"])

    def test_malformed_record_older_than_the_slot_window_is_tolerated(self):
        # The shared ledger already carries malformed lines from another front.
        with self.desk.server():
            self.ready()
            with self.ledger.open("ab") as log:
                log.write(b'{"front":"LegacyVision","event":"END","note":"unescaped "quote"}\n')
                log.write(wire.canonical({"at": now_iso(-3 * 60 * 60), "front": "x",
                                          "event": "END", "what": "y"}) + b"\n")
            row = self.checked()
            self.assertEqual((row["outcome"], row["malformed_records"]), ("ready", 1))

    def test_deep_json_returns_a_structured_refusal(self):
        depth = 10_000
        with self.desk.server():
            self.ready()
            with self.ledger.open("ab") as log:
                log.write(b'{"data":' + b"[" * depth + b"null" + b"]" * depth + b"}\n")
            row = self.refused("LIVE_LINES_INVALID")
            self.assertIn("record 2", row["reason"])

    def test_oversize_json_returns_a_structured_refusal(self):
        with self.desk.server():
            self.ready()
            prefix, suffix = b'{"data":"', b'"}\n'
            padding = READY_RECORD_LIMIT - len(prefix) - len(suffix) + 1
            with self.ledger.open("ab") as log:
                log.write(prefix + b"x" * padding + suffix)
            row = self.refused("LIVE_LINES_INVALID")
            self.assertIn("record 2", row["reason"])

    def test_ready_is_read_only_even_against_a_running_tools_server(self):
        with self.desk.server() as server:
            self.ready()
            before = self.ledger.read_bytes()
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                self.assertEqual(self.checked()["outcome"], "ready")
                self.assertEqual(self.checked()["outcome"], "ready")
                ingress.assert_not_called()
            self.assertEqual(self.ledger.read_bytes(), before)
            self.assertEqual(server.reply_drops, 0)
            self.assertEqual(self.desk.fx.total_charge(), 0)

    def test_wire_canonicalization_matches_the_pinned_tools_encoder(self):
        values = [None, True, False, 0, 2 ** 53 - 1, "", "quote\"back\\slash\n\t\x00\x1f\x7f", "üñíçø∂é",
                  "\U0001f600", "\u2028", [], [1, "a", None], {"b": 1, "a": [True, None], "": {"z": "ü"}},
                  {"\uffff": 1, "\ue000": 2, "\U0001f600": 3, "zz": 4}]
        for value in values:
            with self.subTest(value=value):
                self.assertEqual(driver.canonical(value), wire.canonical(value))
        with self.assertRaises(ValueError):
            driver.canonical(1.5)

    def test_stock_service_entrypoint_supplies_no_desk_authority(self):
        @contextmanager
        def configured_server(config, *, desk_capacity=None, desk_fence=None):
            self.assertEqual(config, "fixture-config")
            self.assertIsNone(desk_capacity)
            self.assertIsNone(desk_fence)
            yield SimpleNamespace(handle_request=interrupt, abandoned=False)

        def interrupt():
            raise KeyboardInterrupt

        with patch.object(transport, "configured_server", side_effect=configured_server) as factory:
            self.assertEqual(transport.run_cli(SimpleNamespace(command="fcbootl-serve", config="fixture-config")), 0)
        factory.assert_called_once_with("fixture-config")

    def test_tools_denies_desk_grant_without_stock_service_authority(self):
        service = self.desk.fx.service
        request = self.desk.request("b6-missing-authority")
        with (self.desk.server(),
              patch.object(service, "desk_capacity", None),
              patch.object(service.custody, "desk_fence", None)):
            first = self.desk.fx.call("grant", request, transaction_id="b" * 32)
            replay = self.desk.fx.call("grant", request, transaction_id="b" * 32)
            self.assertEqual(first["code"], "OWNERSHIP_REFUSED")
            self.assertEqual(first, replay)
            self.assertEqual(self.desk.fx.total_charge(), 0)

    # Live transaction controls. The driver alone talks to the pinned Tools
    # server; the adapter plays the Tools-owned launch fence in process.

    def live(self, **changes):
        """Write the owner configuration of one live attempt and return its path."""
        fx = self.desk.fx
        fx.config.update(grant_ttl_ns=10 ** 12, accepted_grant_ttl_ns=[10 ** 12])
        base = self.desk.root / "b6"
        shared, journal = base / "shared", base / "journal"
        shared.mkdir(parents=True, mode=0o700)
        journal.mkdir(mode=0o700)
        profile, adapter, program = base / "desk.json", base / "desk_adapter.py", base / "mw_run"
        # Provisioned inputs carry explicit modes: nothing writable by group or others.
        profile.write_bytes(wire.canonical(self.desk.profile))
        profile.chmod(0o644)
        adapter.write_text(ADAPTER)
        adapter.chmod(0o644)
        program.write_text(PROGRAM)
        program.chmod(0o700)
        config = {
            "socket_path": str(self.endpoint), "journal_root": str(journal),
            "host_id": fx.config["host_id"],
            "tools_signer": {"key_path": str(fx.private_keys["tools"][1]),
                             "iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1]},
            "main_signer": {"key_path": str(fx.private_keys["main"][0]),
                            "iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1]},
            "profile": {"path": str(profile), "sha256": self.desk.pin},
            "adapter": {"path": str(adapter), "sha256": hashlib.sha256(ADAPTER.encode()).hexdigest()},
            "program": {"path": str(program), "sha256": hashlib.sha256(PROGRAM.encode()).hexdigest(),
                        "identity": "notepad-vm"},
            "document": str(shared / "document.txt"),
            "evidence_root": str(fx.evidence), "cgroup_root": str(fx.cgroups),
            "runtime_root": str(fx.runtime), "proc_root": str(fx.proc),
        }
        config.update(changes)
        path = base / "owner.json"
        path.write_text(json.dumps(config) + "\n")
        path.chmod(0o600)
        self.enterContext(patch.dict(os.environ, {
            "B6_FIXTURE_DOCUMENT": config["document"], "B6_FIXTURE_DESK": str(shared / "desk.sock"),
            "B6_FIXTURE_CALLS": str(shared / "calls.log"), "B6_FIXTURE_EVIDENCE": str(shared / "evidence"),
            "B6_FIXTURE_MODE": os.environ.get("B6_FIXTURE_MODE", "ok"),
        }))
        return path

    def live_run(self, config, run=None):
        argv = ["--config", str(config), "--live-lines", str(self.ledger), *(["--run", run] if run else [])]
        report = io.StringIO()
        with redirect_stdout(report):
            rc = driver.main(argv)
        text = report.getvalue()
        self.assertNotIn("PRIVATE KEY", text)
        return rc, json.loads(text)

    def lines(self, event):
        """The driver's own rows of one event: other fronts share the ledger."""
        rows = [json.loads(line) for line in self.ledger.read_text().splitlines()]
        return [row for row in rows if (row.get("event"), row.get("front"), row.get("what"))
                == (event, driver.FRONT, driver.WHAT)]

    def calls(self, config):
        log = Path(os.environ["B6_FIXTURE_CALLS"])
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def journal(self, config):
        return Path(json.loads(Path(config).read_text())["journal_root"])

    def witnesses(self):
        fx = self.desk.fx
        with fx.service.store.transaction() as (db, _):
            return db.execute("SELECT count(*) FROM witnesses").fetchone()[0]

    def test_live_edit_completes_with_independent_readback_and_signed_debit(self):
        # Negative control of the Critical finding: it fails while the driver
        # only checks, and passes once the desk transaction completes.
        config = self.live()
        fx = self.desk.fx
        with self.desk.server() as server:
            self.ready()
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                rc, result = self.live_run(config)
                self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
                exchanges = ingress.call_count
                run = result["run"]
                replay = self.live_run(config, run)
                self.assertEqual(replay, (0, result))
                self.assertEqual(ingress.call_count, exchanges)
            self.assertEqual((result["edit"]["delivery"], result["edit"]["effect"]), ("verified", "verified"))
            self.assertEqual(result["resource"], f"vm-desk:notepad-vm")
            # One witnessed episode: the gate result, the three tracked outcomes,
            # both budgets and the operator count are fields of the terminal record.
            self.assertEqual((result.get("g06"), result.get("desk_binding"), result.get("operator_touches")),
                             ("pass", "bound", 0), result)
            self.assertEqual((result.get("delivery"), result.get("effect"), result.get("goal")),
                             ("verified", "verified", "verified"), result)
            self.assertEqual(sorted(result.get("timings", {})),
                             ["request_to_verified_goal_ms", "stop_to_debit_ms"], result)
            for budget in result.get("timings", {}).values():
                self.assertIs(type(budget), int, result)
                self.assertGreaterEqual(budget, 0)
            grant = json.loads((self.journal(config) / run / "grant.json").read_bytes())
            claim = json.loads((self.journal(config) / run / "claim-request.json").read_bytes())["body"]
            receipt = json.loads((self.journal(config) / run / "release.json").read_bytes())
            witness = json.loads((self.journal(config) / run / "witness.json").read_bytes())
            self.assertTrue(wire.verifies(receipt, fx.keys["tools"].public_key(), TOOLS_SIGNER))
            self.assertTrue(wire.verifies(witness, fx.keys["main"].public_key(), MAIN_SIGNER))
            wire.VALIDATORS["release_receipt"].validate(receipt)
            wire.VALIDATORS["reap_witness"].validate(witness)
            self.assertEqual(receipt["release_basis"], "reaped")
            self.assertEqual(receipt["proof_ref"], {"id": witness["witness_id"], "sha256": wire.digest(witness)})
            self.assertEqual(receipt["prior_admission_receipt_ref"], grant["receipt_ref"])
            self.assertEqual(receipt["ram_released_bytes"], grant["ram_reservation_bytes"])
            self.assertEqual(claim["boot_owner"], "local-user")
            self.assertEqual(fx.total_charge(), 0)
            self.assertEqual(self.witnesses(), 1)
            marker = f"B6-{run}".encode()
            self.assertEqual(Path(os.environ["B6_FIXTURE_DOCUMENT"]).read_bytes(), marker + b"\n")
            self.assertEqual(result["edit"]["marker_sha256"], hashlib.sha256(marker + b"\n").hexdigest())
            self.assertEqual(result["edit"]["frame_sha256"], result["edit"]["table_frame_sha256"])
            calls = self.calls(config)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0], ["--identity", "notepad-vm", "--observe", "vision",
                                        "--timeout-ms", "10000"])
            self.assertEqual(calls[1], ["--identity", "notepad-vm", "--goal", "focused", "--text",
                                        marker.decode(), "--steps", "1", "--timeout-ms", "10000"])
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")],
                             ["START", "END"])
            start, end = self.lines("START")[0], self.lines("END")[0]
            self.assertEqual((start["front"], start["what"], start["resource"], start["run"]),
                             ("MAIN", "B6-G06", "vm-desk:notepad-vm", run))
            self.assertEqual((end["rc"], end["run"], end["resource"], end["what"]),
                             (0, run, "vm-desk:notepad-vm", "B6-G06"))
            self.assertFalse(self.journal(config).joinpath("current.json").exists())
            for path in sorted((self.journal(config) / run).glob("*.json")):
                self.assertEqual(path.read_bytes(), wire.canonical(json.loads(path.read_bytes())) + b"\n", path.name)

    def test_live_member_blocks_the_witness_and_release_until_the_desk_is_gone(self):
        config = self.live()
        fx = self.desk.fx
        self.desk.leak_member = True
        with self.desk.server():
            self.ready()
            rc, held = self.live_run(config)
            self.assertEqual((rc, held["code"]), (1, "DESK_CLOSURE_UNPROVED"), held)
            run = held["run"]
            grant = json.loads((self.journal(config) / run / "grant.json").read_bytes())
            self.assertEqual(fx.total_charge() * 1024, grant["ram_reservation_bytes"])
            self.assertEqual(self.witnesses(), 0)
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")], ["START"])
            self.assertTrue(self.journal(config).joinpath("current.json").exists())
            for name in ("witness.json", "release.json"):
                self.assertFalse((self.journal(config) / run / name).exists())
            for leaf in self.desk.leaked.iterdir():
                leaf.unlink()
            self.desk.leaked.rmdir()
            self.desk.leak_member = False
            rc, result = self.live_run(config, run)
            self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
            self.assertEqual(fx.total_charge(), 0)
            self.assertEqual(self.witnesses(), 1)
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")],
                             ["START", "END"])
            self.assertEqual(len(self.calls(config)), 2)

    def test_tools_vanishing_during_retirement_keeps_the_attempt_open(self):
        # Tools may restart between the edit and the release. Its charge outlives
        # the socket: the attempt stays open until a release receipt is journaled.
        config = self.live()
        fx = self.desk.fx
        self.desk.vanish_at_close = True
        with self.desk.server() as server:
            self.desk.tools_server = server
            self.ready()
            rc, held = self.live_run(config)
            run = held["run"]
            self.assertEqual((rc, held["code"], held["stage"]),
                             (1, "FCBOOTL_NEXT_NOT_READY", "desk_release"), held)
            grant = json.loads((self.journal(config) / run / "grant.json").read_bytes())
            self.assertEqual(fx.total_charge() * 1024, grant["ram_reservation_bytes"])
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")], ["START"])
            self.assertTrue(self.journal(config).joinpath("current.json").exists())
            self.assertFalse((self.journal(config) / f"{run}.terminal.json").exists())
        with self.desk.server():
            rc, result = self.live_run(config, run)
            self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
        self.assertEqual(fx.total_charge(), 0)
        self.assertEqual([row["rc"] for row in self.lines("END")], [0])
        self.assertEqual(len(self.calls(config)), 2)

    def test_unreadable_journal_input_keeps_a_charged_attempt_open(self):
        # A local input fault says nothing about the Tools charge. Until the
        # journal reads again the attempt stays open, and a repaired journal settles it.
        config = self.live()
        fx = self.desk.fx
        self.desk.leak_member = True
        with self.desk.server():
            self.ready()
            rc, held = self.live_run(config)
            run = held["run"]
            self.assertEqual(held["code"], "DESK_CLOSURE_UNPROVED", held)
            grant = self.journal(config) / run / "grant.json"
            grant.chmod(0o620)
            rc, fault = self.live_run(config, run)
            self.assertEqual((rc, fault["code"]), (1, "B6_INPUT_UNSAFE"), fault)
            self.assertGreater(fx.total_charge(), 0)
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")], ["START"])
            self.assertTrue(self.journal(config).joinpath("current.json").exists())
            grant.chmod(0o600)
            for leaf in self.desk.leaked.iterdir():
                leaf.unlink()
            self.desk.leaked.rmdir()
            self.desk.leak_member = False
            rc, result = self.live_run(config, run)
            self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
        self.assertEqual(fx.total_charge(), 0)
        self.assertEqual([row["rc"] for row in self.lines("END")], [0])
        self.assertEqual(len(self.calls(config)), 2)

    def edited_despite(self, mode):
        """Run the transaction while the managed program replies with `mode` after delivering."""
        self.enterContext(patch.dict(os.environ, {"B6_FIXTURE_MODE": mode}))
        config = self.live()
        with self.desk.server():
            self.ready()
            rc, result = self.live_run(config)
        return config, rc, result

    def test_lost_send_reply_reads_back_before_any_further_action(self):
        config, rc, result = self.edited_despite("lost")
        self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
        self.assertEqual((result["edit"]["delivery"], result["edit"]["effect"]), ("uncertain", "verified"))
        # A lost reply leaves delivery uncertain; the saved bytes alone verify the goal.
        self.assertEqual((result.get("delivery"), result.get("goal")), ("uncertain", "verified"), result)
        self.assertEqual(len(self.calls(config)), 2)
        self.assertEqual([row["rc"] for row in self.lines("END")], [0])
        self.assertEqual(self.desk.fx.total_charge(), 0)

    def test_uncertain_send_reply_is_settled_by_the_saved_bytes(self):
        config, rc, result = self.edited_despite("uncertain")
        self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
        self.assertEqual(result["edit"]["delivery"], "uncertain")
        self.assertEqual(len(self.calls(config)), 2)
        self.assertEqual(self.desk.fx.total_charge(), 0)

    def text_move(self, receipt, *, verification=None, text=None):
        """One verified text move shaped as tools/mw_run_backend.py wait_verify returns it."""
        verified = dict(status="verified", receipt=receipt, focus_verified=True, input_mono_ns=123456789,
                        frame_sha256=receipt["after_frame"]["sha256"], receipt_binding_negative_control="PASS")
        verified.update(verification or {})
        return dict(status="verified_text", action=dict(type="type", text=text or f"B6-{'d' * 32}"), target=None,
                    verification=verified, text_readback="exact")

    def delivery_of(self, moves, verdict="PROGRAM_BOUNDED_ACTIONS_VERIFIED"):
        report = self.desk.root / "delivery-report.json"
        report.write_text(json.dumps(dict(status="bounded_actions", moves=moves)) + "\n")
        report.chmod(0o600)
        return driver.delivery_status(dict(schema="metaviewer.mw_run/v1", rc=0, verdict_code=verdict,
                                           receipt=None, report=str(report)), f"B6-{'d' * 32}")

    def test_delivery_binds_the_core_receipt_contract(self):
        # The managed program returns the core action_receipt/v0.2 unchanged. The
        # frame a send was based on binds the proposal: no receipt carries it.
        contract = ROOT / "contracts/examples/v0.2"
        verified = json.loads((contract / "action_receipt.valid.json").read_bytes())
        self.assertNotIn("based_on_frame", verified)
        self.assertEqual(self.delivery_of([self.text_move(verified)]), "verified")
        unverified = json.loads((contract / "action_receipt.valid.native-text.json").read_bytes())
        move = self.text_move(verified)
        cases = [("unverified receipt", [self.text_move(unverified)], "PROGRAM_BOUNDED_ACTIONS_VERIFIED"),
                 ("second move", [move, move], "PROGRAM_BOUNDED_ACTIONS_VERIFIED"),
                 ("other text", [self.text_move(verified, text="B6-" + "e" * 32)],
                  "PROGRAM_BOUNDED_ACTIONS_VERIFIED"),
                 ("uncertain verdict", [move], "INPUT_UNCERTAIN")]
        for change in ({"status": "pending"}, {"focus_verified": False}, {"input_mono_ns": 0},
                       {"frame_sha256": "0" * 64}):
            cases.append((str(change), [self.text_move(verified, verification=change)],
                          "PROGRAM_BOUNDED_ACTIONS_VERIFIED"))
        for label, moves, verdict in cases:
            with self.subTest(case=label):
                self.assertEqual(self.delivery_of(moves, verdict), "uncertain")

    def refused_edit(self, mode, code, sends):
        self.enterContext(patch.dict(os.environ, {"B6_FIXTURE_MODE": mode}))
        config = self.live()
        with self.desk.server():
            self.ready()
            rc, result = self.live_run(config)
        self.assertEqual((rc, result["code"]), (1, code), result)
        self.assertEqual(result["stage"], "desk_edit")
        receipt = json.loads((self.journal(config) / result["run"] / "release.json").read_bytes())
        self.assertEqual(receipt["release_basis"], "reaped")
        self.assertEqual(self.desk.fx.total_charge(), 0)
        self.assertEqual([row["rc"] for row in self.lines("END")], [1])
        self.assertEqual(len(self.calls(config)), sends)
        return config, result

    def test_claimed_effect_without_saved_bytes_is_refused(self):
        config, result = self.refused_edit("noeffect", "MARKER_ABSENT", 2)
        self.assertEqual(result["edit"]["program_verdict"], "PROGRAM_BOUNDED_ACTIONS_VERIFIED")

    def test_program_refusal_before_dispatch_is_reported_unsent(self):
        _, result = self.refused_edit("refused", "EDIT_NOT_DELIVERED", 2)
        self.assertEqual(result["edit"]["program_verdict"], "MW_PROGRAM_POOL_DENIED")

    def test_frame_and_table_disagreement_refuses_before_the_send(self):
        self.refused_edit("disagree", "EDIT_FRAME_TABLE_MISMATCH", 1)

    def test_unlaunchable_desk_retires_with_a_zero_spawn_debit(self):
        config = self.live()
        self.desk.unlaunchable = True
        with self.desk.server():
            self.ready()
            rc, result = self.live_run(config)
            self.assertEqual((rc, result["code"]), (1, "DESK_UNLAUNCHABLE"), result)
            receipt = json.loads((self.journal(config) / result["run"] / "release.json").read_bytes())
            self.assertEqual(receipt["release_basis"], "never_started")
            self.assertEqual(self.calls(config), [])
            self.assertEqual(self.desk.fx.total_charge(), 0)
            self.assertEqual([row["rc"] for row in self.lines("END")], [1])

    def test_expired_lease_settles_a_journaled_launch_without_asking_again(self):
        # Tools fences and registers a launch only inside the lease. An intent
        # left by an earlier invocation cannot settle by asking the binding again.
        config = self.live()
        fx = self.desk.fx
        self.desk.fail_launch = True
        owner = self.desk.peer.owner
        trusted = fx.service.witnesses[owner]
        with self.desk.server():
            self.ready()
            fx.service.witnesses[owner] = (Ed25519PrivateKey.generate().public_key(), MAIN_SIGNER)
            rc, held = self.live_run(config)
            run = held["run"]
            self.assertEqual((rc, held["code"]), (1, "DESK_RESERVATION_HELD"), held)
            self.assertEqual((held["tools_code"], held["cause"]), ("WITNESS_INVALID", "DESK_LAUNCH_UNKNOWN"))
            asked = self.desk.launch_calls
            self.assertTrue((self.journal(config) / run / "launch-intent.json").exists())
            self.assertFalse((self.journal(config) / run / "launch.json").exists())
            fx.service.witnesses[owner] = trusted
            fx.now += 10 ** 12 + 1
            rc, result = self.live_run(config, run)
            self.assertEqual((rc, result["code"], result["retry_after"]), (1, "DESK_LAUNCH_EXPIRED", None), result)
            self.assertEqual(self.desk.launch_calls, asked)
            self.assertEqual(result["release"]["release_basis"], "never_started")
        self.assertEqual(fx.total_charge(), 0)
        self.assertEqual([row["rc"] for row in self.lines("END")], [1])

    def test_marker_without_a_journaled_send_is_not_an_edit(self):
        # A run ID names one attempt. Its marker already in the saved document
        # while no send of that attempt is journaled is not an effect of it.
        config = self.live()
        run = "e" * 32
        Path(os.environ["B6_FIXTURE_DOCUMENT"]).write_text(f"B6-{run}\n")
        with self.desk.server():
            self.ready()
            rc, result = self.live_run(config, run)
        self.assertEqual((rc, result.get("outcome")), (1, "refused"), result)
        self.assertEqual((result["code"], result["stage"]), ("DOCUMENT_UNCLEAN", "desk_edit"))
        receipt = json.loads((self.journal(config) / run / "release.json").read_bytes())
        self.assertEqual(receipt["release_basis"], "reaped")
        self.assertEqual(self.calls(config),
                         [["--identity", "notepad-vm", "--observe", "vision", "--timeout-ms", "10000"]])
        self.assertEqual([row["rc"] for row in self.lines("END")], [1])

    def test_unbound_tools_service_refuses_the_desk_grant_with_a_typed_reason(self):
        config = self.live()
        service = self.desk.fx.service
        with self.desk.server() as server, patch.object(service, "desk_capacity", None), \
                patch.object(service.custody, "desk_fence", None), \
                patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
            self.ready()
            rc, result = self.live_run(config)
            self.assertEqual((rc, result["outcome"]), (1, "refused"), result)
            self.assertEqual((result["code"], result["stage"]), ("OWNERSHIP_REFUSED", "desk_grant"))
            self.assertEqual((result.get("g06"), result.get("desk_binding"), result.get("operator_touches")),
                             ("fail", "bound", 0), result)
            self.assertIsNone(result["retry_after"])
            self.assertEqual(result["next_command"]["argv"][-3:], ["--check", "--live-lines", str(self.ledger)])
            self.assertEqual(ingress.call_count, 1)
            self.assertEqual(self.calls(config), [])
            self.assertEqual(self.desk.fx.total_charge(), 0)
            self.assertFalse((self.journal(config) / result["run"] / "claim-request.json").exists())
            self.assertEqual([row["rc"] for row in self.lines("END")], [1])
            replay = self.live_run(config, result["run"])
            self.assertEqual(replay, (1, result))

    def test_unbound_driver_records_the_tools_grant_refusal_under_the_bracket(self):
        # The binding launches the desk; it is not needed to ask Tools for it.
        # With no binding the driver never claims: the answer of Tools is on record.
        config = self.live(adapter=None)
        service = self.desk.fx.service
        with self.desk.server() as server, patch.object(service, "desk_capacity", None), \
                patch.object(service.custody, "desk_fence", None), \
                patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
            self.ready()
            rc, result = self.live_run(config)
            self.assertEqual((rc, result["outcome"], result.get("g06")), (1, "refused", "fail"), result)
            self.assertEqual((result["code"], result["stage"], result.get("desk_binding")),
                             ("OWNERSHIP_REFUSED", "desk_grant", "unbound"), result)
            self.assertIsNone(result["retry_after"])
            self.assertEqual(result["operator_touches"], 0)
            self.assertEqual((result["delivery"], result["effect"], result["goal"]), (None, None, None), result)
            self.assertEqual(result.get("timings"), {"request_to_verified_goal_ms": None, "stop_to_debit_ms": None})
            self.assertEqual(ingress.call_count, 1)
            self.assertEqual(self.calls(config), [])
            self.assertEqual(self.desk.fx.total_charge(), 0)
            self.assertFalse((self.journal(config) / result["run"] / "claim-request.json").exists())
            self.assertEqual([(row["event"], row.get("rc"), row["what"]) for row in
                              self.lines("START") + self.lines("END")],
                             [("START", None, "B6-G06"), ("END", 1, "B6-G06")])
            self.assertEqual(self.lines("END")[0]["code"], "OWNERSHIP_REFUSED")
            replay = self.live_run(config, result["run"])
            self.assertEqual(replay, (1, result))

    def test_unbound_driver_never_claims_and_fences_the_grant_after_its_lease(self):
        config = self.live(adapter=None)
        fx = self.desk.fx
        with self.desk.server():
            self.ready()
            rc, held = self.live_run(config)
            run = held["run"]
            self.assertEqual((rc, held["code"], held["stage"], held.get("tools_code")),
                             (1, "DESK_RESERVATION_HELD", "desk_retire", "NOT_FENCEABLE"), held)
            self.assertEqual((held["retry_after"], held.get("cause"), held.get("desk_binding")),
                             (30, "QEMU_DESK_LIFECYCLE_UNBOUND", "unbound"), held)
            grant = json.loads((self.journal(config) / run / "grant.json").read_bytes())
            # Nothing was claimed or launched, and Tools keeps charging the grant.
            self.assertFalse((self.journal(config) / run / "claim-request.json").exists())
            self.assertFalse((self.journal(config) / run / "launch-intent.json").exists())
            self.assertEqual(fx.total_charge() * 1024, grant["ram_reservation_bytes"])
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")], ["START"])
            self.assertTrue(self.journal(config).joinpath("current.json").exists())
            self.assertEqual(held["next_command"]["argv"][-4:-2], ["--run", run])
            fx.now += 10 ** 12 + 1
            rc, result = self.live_run(config, run)
            self.assertEqual((rc, result["code"], result.get("g06")), (1, "QEMU_DESK_LIFECYCLE_UNBOUND", "fail"),
                             result)
            self.assertEqual(result["release"]["release_basis"], "unclaimed_fenced")
            self.assertIs(type(result.get("timings", {}).get("stop_to_debit_ms")), int, result)
            self.assertEqual([row["rc"] for row in self.lines("END")], [1])
            self.assertEqual(self.calls(config), [])
        self.assertEqual(fx.total_charge(), 0)

    def test_open_operator_channel_refuses_the_live_transaction(self):
        # operator_touches is 0 only where no terminal and no display can reach
        # the run. An exported operator display refuses it and counts nothing.
        config = self.live()
        with self.desk.server() as server, patch.dict(os.environ, {"DISPLAY": ":0"}):
            self.ready()
            before = self.ledger.read_bytes() if self.ledger.exists() else b""
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                rc, result = self.live_run(config)
                self.assertEqual((rc, result.get("code"), result.get("retry_after")), (1, "OPERATOR_CHANNEL_OPEN", 1),
                                 result)
                self.assertNotIn("operator_touches", result)
                command = result["next_command"]["argv"]
                self.assertEqual(command[command.index("env") + 1:command.index("taskset")],
                                 ["-u", "DISPLAY", "-u", "WAYLAND_DISPLAY"])
                self.assertEqual(command[command.index("--config") + 1], str(config))
                ingress.assert_not_called()
            self.assertEqual(self.lines("START"), [])
            self.assertFalse(self.journal(config).joinpath("current.json").exists())
            self.assertEqual(self.ledger.read_bytes() if self.ledger.exists() else b"", before)

    def test_pinned_binding_mismatch_refuses_before_the_live_slot_opens(self):
        config = self.live()
        pinned = json.loads(config.read_text())
        with self.desk.server() as server:
            self.ready()
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                for field, code in (("adapter", "DESK_BINDING_PIN_MISMATCH"),
                                    ("program", "PROGRAM_PIN_MISMATCH"),
                                    ("profile", "DESK_PROFILE_PIN_MISMATCH")):
                    with self.subTest(field=field):
                        variant = config.with_name(f"owner-{field}.json")
                        variant.write_text(json.dumps({**pinned, field: {**pinned[field], "sha256": "0" * 64}}) + "\n")
                        variant.chmod(0o600)
                        rc, result = self.live_run(variant)
                        self.assertEqual((rc, result["code"]), (1, code), result)
                ingress.assert_not_called()
            self.assertEqual(self.lines("START"), [])

    def live_row(self, event, resource=None, at=None, front="Tools", what="FC-BOOT-L-registry", **fields):
        row = {"at": at or now_iso(), "front": front, "event": event, "what": what, **fields}
        if resource is not None:
            row["resource"] = resource
        with self.ledger.open("ab") as log:
            log.write(wire.canonical(row) + b"\n")

    def test_foreign_run_on_another_resource_does_not_hold_the_desk(self):
        # LIVE_LINES rule v2: a front waits only on lines with its own resource
        # value, never on the whole file, and a line without one never gates.
        config = self.live()
        with self.desk.server():
            self.ready()
            self.live_row("START", "fc")
            self.live_row("START", "gpu", front="3D", what="trellis")
            self.live_row("START", front="Medicion", what="LV-08")
            self.live_row("START", "vm-desk:notepad-vm", at=now_iso(-3 * 60 * 60), front="MAIN", what="B5-desk",
                          run_id="stale")
            rc, result = self.live_run(config)
            self.assertEqual((rc, result.get("outcome")), (0, "edited"), result)
            self.assertEqual(self.checked()["held_resources"], ["fc", "gpu"])
        self.assertEqual([row["rc"] for row in self.lines("END")], [0])

    def test_foreign_run_on_the_same_desk_holds_the_slot(self):
        # One holder per desk: the desk, not the attempt, is the resource.
        config = self.live()
        desk = "vm-desk:notepad-vm"
        held = dict(front="MAIN", what="B5-desk", run_id="b5-fixture")
        with self.desk.server() as server:
            self.ready()
            self.live_row("START", desk, **held)
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                rc, result = self.live_run(config)
                self.assertEqual((rc, result["code"]), (1, "LIVE_SLOT_BUSY"), result)
                self.assertEqual((result.get("busy_front"), result.get("busy_what"), result.get("busy_resource")),
                                 ("MAIN", "B5-desk", desk))
                self.assertEqual(result["next_command"]["argv"][-3:], ["--check", "--live-lines", str(self.ledger)])
                self.assertNotIn("run", result)
                ingress.assert_not_called()
            self.assertEqual(self.lines("START"), [])
            self.assertEqual(self.checked()["live_slot"], "busy")
            self.live_row("END", desk, rc=0, **held)
            rc, result = self.live_run(config)
            self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
        start, end = self.lines("START")[0], self.lines("END")[0]
        self.assertEqual((result["resource"], start["resource"], end["resource"]), (desk,) * 3)
        self.assertEqual((start["run"], end["run"]), (result["run"],) * 2)

    def test_stale_start_of_an_unidentified_run_does_not_hide_a_fresh_one(self):
        # Other fronts append START rows without a run ID. An unclosed one that
        # left the window must not hide the row the same front has in force now.
        config = self.live()
        front = dict(front="Medicion", what="quiet-window timing backlog")
        with self.desk.server() as server:
            self.ready()
            self.live_row("START", "host-quiet", at=now_iso(-3 * 60 * 60), **front)
            self.live_row("START", "host-quiet", at=now_iso(-60), **front)
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                rc, result = self.live_run(config)
                self.assertEqual((rc, result.get("code"), result.get("busy_resource")),
                                 (1, "LIVE_SLOT_BUSY", "host-quiet"), result)
                ingress.assert_not_called()
            self.assertEqual(self.lines("START"), [])
            self.live_row("END", "host-quiet", rc=0, **front)
            # The same front on two resources: a stale line on one holds nothing on the other.
            tools = dict(front="Tools", what="FC-BOOT-L-registry")
            self.live_row("START", "fc", at=now_iso(-3 * 60 * 60), **tools)
            self.live_row("START", "gpu", at=now_iso(-60), **tools)
            self.assertEqual(self.checked()["held_resources"], ["gpu"])
            self.assertEqual(self.desk.fx.total_charge(), 0)

    def test_resume_settles_a_started_attempt_under_a_later_exclusive_window(self):
        # An attempt whose START is on record already holds its slot. A window
        # another front opens later keeps it neither from retiring its desk
        # nor from the resume command that names it.
        config = self.live()
        self.desk.leak_member = True
        with self.desk.server():
            self.ready()
            rc, held = self.live_run(config)
            run = held["run"]
            self.assertEqual((rc, held["code"]), (1, "DESK_CLOSURE_UNPROVED"), held)
            self.live_row("START", "host-quiet", front="Medicion", what="quiet-window timing backlog")
            rc, held = self.live_run(config, run)
            self.assertEqual((rc, held["code"], held.get("run")), (1, "DESK_CLOSURE_UNPROVED", run), held)
            self.assertEqual(held["next_command"]["argv"][-4:-2], ["--run", run])
            self.assertGreater(self.desk.fx.total_charge(), 0)
            for leaf in self.desk.leaked.iterdir():
                leaf.unlink()
            self.desk.leaked.rmdir()
            self.desk.leak_member = False
            rc, result = self.live_run(config, run)
            self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")],
                             ["START", "END"])
            self.assertEqual(len(self.calls(config)), 2)
        self.assertEqual(self.desk.fx.total_charge(), 0)

    def test_open_exclusive_window_holds_the_desk(self):
        # Rule v2 declares host-quiet exclusive: no heavy load anywhere.
        config = self.live()
        with self.desk.server() as server:
            self.ready()
            self.live_row("START", "host-quiet", front="Medicion", what="quiet-window timing backlog")
            with patch.object(server, "authenticate", wraps=server.authenticate) as ingress:
                rc, result = self.live_run(config)
                self.assertEqual((rc, result.get("code"), result.get("busy_resource")),
                                 (1, "LIVE_SLOT_BUSY", "host-quiet"), result)
                ingress.assert_not_called()
            self.assertEqual(self.lines("START"), [])

    def test_unverified_grant_keeps_the_charge_until_a_verified_retirement(self):
        config = self.live()
        data = json.loads(config.read_text())
        data["tools_signer"]["kid"] = "0" * 64
        config.write_text(json.dumps(data) + "\n")
        fx = self.desk.fx
        with self.desk.server():
            self.ready()
            rc, held = self.live_run(config)
            self.assertEqual((rc, held["code"]), (1, "TOOLS_GRANT_UNVERIFIED"), held)
            run = held["run"]
            # An unverified grant is never journaled as granted, yet Tools charges it.
            self.assertFalse((self.journal(config) / run / "grant.json").exists())
            self.assertGreater(fx.total_charge(), 0)
            self.assertEqual(self.lines("END"), [])
            data["tools_signer"]["kid"] = TOOLS_SIGNER[1]
            config.write_text(json.dumps(data) + "\n")
            rc, result = self.live_run(config, run)
            self.assertEqual((rc, result["outcome"]), (0, "edited"), result)
            self.assertEqual(fx.total_charge(), 0)
            self.assertEqual([row["event"] for row in self.lines("START") + self.lines("END")],
                             ["START", "END"])
            self.assertEqual(len(self.calls(config)), 2)


if __name__ == "__main__":
    unittest.main()
