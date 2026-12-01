"""Admission telemetry replay, writer-lease fencing, and negative-control suite."""

from concurrent.futures import ProcessPoolExecutor
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from tools import admission_telemetry as adm
from tools import mv_ram_admission

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_SCENARIO = ROOT / "tests" / "fixtures" / "admission_telemetry" / "captured_gb10_telemetry.json"
PRE_CAPTURE_PIN = ROOT / "tests" / "fixtures" / "admission_telemetry" / "captures" / "gb10_pre_capture.json"
POST_CAPTURE_PIN = ROOT / "tests" / "fixtures" / "admission_telemetry" / "captures" / "gb10_post_capture.json"

GOOD_PSI = (
    "some avg10=0.09 avg60=3.12 avg300=2.65 total=92357317489\n"
    "full avg10=0.09 avg60=3.12 avg300=2.65 total=82492973235\n"
)
GOOD_PSI_POST = (
    "some avg10=0.09 avg60=3.12 avg300=2.65 total=92357318000\n"
    "full avg10=0.09 avg60=3.12 avg300=2.65 total=82492973500\n"
)
GOOD_SCOPE = {
    "memory_high_bytes": 6 * (1024 ** 3),
    "memory_max_bytes": 8 * (1024 ** 3),
    "memory_swap_max_bytes": 0,
}


def make_snapshot(*, mono_ns=10_000_000_000, total_kb=127_598_612,
                  avail_kb=78_326_700, psi_mem=GOOD_PSI, scope=GOOD_SCOPE):
    return {
        "schema": "admission_telemetry_snapshot/v0.2",
        "captured_mono_ns": mono_ns,
        "host_arch": "aarch64",
        "meminfo_raw": f"MemTotal:       {total_kb} kB\nMemAvailable:   {avail_kb} kB\n",
        "psi_memory_raw": psi_mem,
        "psi_cpu_raw": "some avg10=0.00 avg60=0.27 avg300=0.29 total=84080671117\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",
        "psi_io_raw": "some avg10=0.00 avg60=0.02 avg300=0.17 total=22201648322\nfull avg10=0.00 avg60=0.02 avg300=0.12 total=18259765748\n",
        "scope": scope,
    }


def make_post_snapshot(*, mono_ns=10_150_000_000, total_kb=127_598_612,
                       avail_kb=77_802_412, psi_mem=GOOD_PSI_POST, scope=GOOD_SCOPE):
    return make_snapshot(
        mono_ns=mono_ns,
        total_kb=total_kb,
        avail_kb=avail_kb,
        psi_mem=psi_mem,
        scope=scope,
    )


def observe_create(now_mono_ns):
    def dispatch(ctx):
        binding = {
            "attempt_id": ctx["attempt_id"],
            "reservation_name": ctx["reservation_name"],
            "surface_id": f"srf-{ctx['attempt_id']}",
        }
        return [
            {**binding, "event": "created", "observed_mono_ns": now_mono_ns + 1},
            {**binding, "event": "initial_capture", "observed_mono_ns": now_mono_ns + 2},
        ]
    return dispatch


def verified_destroy_hook(ctx):
    return {
        "attempt_id": ctx["attempt_id"],
        "reservation_name": ctx["reservation_name"],
        "surface_id": ctx["surface_id"],
        "state": "destroyed",
        "retirement_proven": True,
    }


def _contend_worker(args):
    ledger_dir, ws_path, profile_id, attempt_id, avail_kb, token_char = args
    ledger = adm.PrivateAdmissionLedger(ledger_dir)
    req = adm.ReservationRequest(
        attempt_id=attempt_id,
        profile_id=profile_id,
        generation=1,
        write_roots=(ws_path,),
        reserve_kb=adm.DEFAULT_RESERVE_KB,
        owner_pid=os.getpid(),
        owner_token=token_char * 32,
    )
    snap = make_snapshot(mono_ns=10_000_000_000, avail_kb=avail_kb)
    post = make_post_snapshot(mono_ns=10_100_000_000, avail_kb=avail_kb - adm.DEFAULT_RESERVE_KB)
    return ledger.admit(
        req,
        snap,
        now_mono_ns=10_050_000_000,
        create_dispatch=observe_create(10_050_000_000),
        post_telemetry=post,
        post_now_mono_ns=10_150_000_000,
    )


def _terminate_recorded_owned_pid(pid, expected_ticks):
    if type(pid) is not int or pid <= 1:
        raise ValueError("unsafe pid")
    if pid in (os.getpid(), os.getpgid(0)) or os.getpgid(pid) == os.getpgrp():
        raise ValueError("refuse caller group")
    current_ticks = adm.proc_start_ticks(pid)
    if current_ticks is None or current_ticks != expected_ticks:
        raise ValueError("pid start_ticks mismatch")
    import signal
    os.kill(pid, signal.SIGKILL)


def _unshare_child_holder(ledger_dir, ws_path):
    import time
    ledger = adm.PrivateAdmissionLedger(ledger_dir)
    snap = make_snapshot(mono_ns=10_000_000_000, avail_kb=20 * 1024 * 1024 + adm.DEFAULT_RESERVE_KB, scope=None)
    post = make_post_snapshot(mono_ns=10_050_000_000, avail_kb=20 * 1024 * 1024, scope=None)
    rec = ledger.admit(
        adm.ReservationRequest(
            attempt_id="child-attempt",
            profile_id="mv-vm-killed",
            generation=1,
            write_roots=(ws_path,),
            owner_pid=os.getpid(),
            owner_token="f" * 32,
        ),
        snap,
        now_mono_ns=10_010_000_000,
        create_dispatch=observe_create(10_010_000_000),
        post_telemetry=post,
        post_now_mono_ns=10_060_000_000,
    )
    if rec["decision"] != "admitted":
        raise RuntimeError(f"unexpected child decision: {rec}")
    print(rec["reservation_name"], flush=True)
    time.sleep(30)


def _unshare_kill_coordinator(base_str):
    base = Path(base_str)
    ledger_dir = adm.ensure_private_dir(base / "kill-ledger", create=True)
    ws_one = adm.ensure_private_dir(base / "kill-ws-1", create=True)
    ws_two = adm.ensure_private_dir(base / "kill-ws-2", create=True)

    child = subprocess.Popen(
        [
            sys.executable,
            "-B",
            "-c",
            "import sys; from tests.test_admission_telemetry import _unshare_child_holder; "
            "_unshare_child_holder(sys.argv[1], sys.argv[2])",
            str(ledger_dir),
            str(ws_one),
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    res_name = child.stdout.readline().strip()
    if not res_name:
        err = child.stderr.read()
        child.wait(timeout=5)
        raise RuntimeError(f"child failed to admit: {err}")
    recorded_pid = child.pid
    recorded_ticks = adm.proc_start_ticks(recorded_pid)
    assert recorded_pid > 1 and recorded_ticks is not None
    _terminate_recorded_owned_pid(recorded_pid, recorded_ticks)
    child.wait(timeout=5)
    assert mv_ram_admission.pid_dead(recorded_pid) is True

    ledger = adm.PrivateAdmissionLedger(ledger_dir)
    tight_snap = make_snapshot(
        mono_ns=10_100_000_000, avail_kb=20 * 1024 * 1024 + adm.DEFAULT_RESERVE_KB, scope=None
    )
    tight_post = make_post_snapshot(
        mono_ns=10_150_000_000, avail_kb=20 * 1024 * 1024, scope=None
    )
    denied = ledger.admit(
        adm.ReservationRequest(
            attempt_id="after-kill-denied",
            profile_id="mv-vm-next",
            generation=1,
            write_roots=(str(ws_two),),
            owner_pid=os.getpid() if os.getpid() > 1 else 4500,
            owner_token="b" * 32,
            owner_start_ticks=1,
        ),
        tight_snap,
        now_mono_ns=10_110_000_000,
        create_dispatch=observe_create(10_110_000_000),
        post_telemetry=tight_post,
        post_now_mono_ns=10_160_000_000,
    )
    kept_unknown = ledger.reclaim_dead(apply=True, inventory=InventoryStub(None))
    kept_present = ledger.reclaim_dead(apply=True, inventory=InventoryStub(False))
    kept_unbound = ledger.reclaim_dead(apply=True, inventory=InventoryStub(True))
    reclaimed = ledger.reclaim_dead(
        apply=True, inventory=InventoryStub(True), cleanup_reader=verified_destroy_hook,
    )

    admitted_after_reclaim = ledger.admit(
        adm.ReservationRequest(
            attempt_id="after-reclaim-ok",
            profile_id="mv-vm-next",
            generation=1,
            write_roots=(str(ws_two),),
            owner_pid=4500,
            owner_token="b" * 32,
            owner_start_ticks=1,
        ),
        tight_snap,
        now_mono_ns=10_110_000_000,
        create_dispatch=observe_create(10_110_000_000),
        post_telemetry=tight_post,
        post_now_mono_ns=10_160_000_000,
    )
    print(
        json.dumps(
            {
                "reservation_name": res_name,
                "denied_decision": denied["decision"],
                "denied_reason": denied["reason_code"],
                "unknown_count": denied["capacity"]["unknown_retirement_count"],
                "kept_unknown": kept_unknown[0]["action"],
                "kept_present": kept_present[0]["action"],
                "kept_unbound": kept_unbound[0]["action"],
                "reclaimed": reclaimed[0]["action"],
                "after_reclaim": admitted_after_reclaim["decision"],
            }
        )
    )


class InventoryStub:
    def __init__(self, value):
        self.value = value

    def absent(self, profile=None):
        return self.value


class AdmissionTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mv-adm-tel-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.base.chmod(0o700)
        self.ledger_dir = adm.ensure_private_dir(self.base / "ledger", create=True)
        self.work_dir = adm.ensure_private_dir(self.base / "work", create=True)

    def make_ws(self, rel):
        return str(adm.ensure_private_dir(self.work_dir / rel, create=True))

    def test_schema_passes_repository_validator_audit(self):
        adm.SCHEMA_VALIDATOR.audit(adm.LEDGER_SCHEMA)

    def test_standalone_schema_accepts_persisted_v03_capsule_lease(self):
        ledger = adm.PrivateAdmissionLedger(self.ledger_dir, policy=adm.AdmissionPolicy(max_reserved_pids=64))
        now = time.monotonic_ns() % adm.MAX_SAFE_INTEGER
        boot = adm._boot_id()
        snapshot = make_snapshot(mono_ns=now, scope=None)
        receipt = ledger.admit(adm.ReservationRequest(
            attempt_id="a" * 32, profile_id="capsule-schema", generation=1,
            write_roots=(self.make_ws("capsule-schema"),), reserve_kb=2048,
            owner_pid=os.getpid(), owner_token="a" * 32, reserve_pids=64,
            capsule_id="capsule-schema", surface_id="surface-schema", reserve_memory_bytes=2097152,
        ), snapshot, now_mono_ns=now)
        self.assertEqual(receipt["decision"], "admitted", receipt)
        lease = adm.read_private_json(ledger.leases_dir / (receipt["reservation_name"] + ".json"))
        self.assertEqual(lease["schema"], "admission_lease_record/v0.3")
        self.assertEqual(lease["owner_boot_id"], boot)
        adm.SCHEMA_VALIDATOR.validate(lease, adm.LEDGER_SCHEMA)
        with self.assertRaises(ValueError):
            adm.SCHEMA_VALIDATOR.validate(dict(lease, reserve_pids=0), adm.LEDGER_SCHEMA)

    def test_replay_captured_gb10_telemetry_scenario_cli_and_order(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(ROOT / "tools" / "admission_telemetry.py"),
                "replay",
                "--scenario",
                str(FIXTURE_SCENARIO),
                "--ledger",
                str(self.ledger_dir),
                "--work-root",
                str(self.work_dir),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        summary = json.loads(result.stdout)
        self.assertTrue(summary["all_expectations_met"])
        self.assertEqual(summary["step_count"], 17)
        self.assertEqual(
            summary["verified_source_pins"],
            {
                "fresh_gb10_pre": hashlib.sha256(PRE_CAPTURE_PIN.read_bytes()).hexdigest(),
                "fresh_gb10_post": hashlib.sha256(POST_CAPTURE_PIN.read_bytes()).hexdigest(),
            },
        )
        first = summary["steps"][0]
        self.assertTrue(first["effects_verified"])
        self.assertEqual(
            first["observed_events"],
            [
                "pre_telemetry_read",
                "create_dispatched_with_marker_on_disk",
                "created_event_observed",
                "initial_capture_observed",
                "post_telemetry_read",
            ],
        )
        self.assertEqual(
            first["receipt"]["order_trace"],
            [
                "validate_request",
                "lock_ledger",
                "reconcile_ledger",
                "pre_check_telemetry",
                "check_competing_leases_and_writers",
                "persist_reservation",
                "recheck_realpath_and_inode",
                "dispatch_create_and_observe",
                "post_check_telemetry",
            ],
        )
        self.assertTrue(all(step["effects_verified"] and step["matched_expectation"] for step in summary["steps"]))

    def test_replay_refuses_stripped_expectations_and_tampered_source_pins(self):
        base_scenario = json.loads(FIXTURE_SCENARIO.read_text(encoding="utf-8"))

        # Stripped expect_decision or expect_reason must fail closed (eliminates vacuity risk 4).
        for missing_key in ("expect_decision", "expect_reason"):
            stripped = copy.deepcopy(base_scenario)
            del stripped["steps"][0][missing_key]
            with self.assertRaises(adm.AdmissionRefused) as ctx:
                adm.replay_scenario(stripped, self.base / f"l-{missing_key}", self.base / f"w-{missing_key}")
            self.assertEqual(ctx.exception.reason_code, "INVALID_REQUEST")

        # Missing source_pins or tampered pinned file / inline snapshot must fail closed.
        no_pins = copy.deepcopy(base_scenario)
        no_pins["source_pins"] = {}
        with self.assertRaises(adm.AdmissionRefused) as ctx_np:
            adm.replay_scenario(no_pins, self.base / "l-np", self.base / "w-np")
        self.assertEqual(ctx_np.exception.reason_code, "INVALID_REQUEST")

        diverged = copy.deepcopy(base_scenario)
        diverged["telemetry_snapshots"]["fresh_gb10_pre"]["captured_mono_ns"] += 1
        with self.assertRaises(adm.AdmissionRefused) as ctx_div:
            adm.replay_scenario(diverged, self.base / "l-div", self.base / "w-div")
        self.assertEqual(ctx_div.exception.reason_code, "TELEMETRY_MISSING_OR_INVALID")

    def test_nominal_replay_requires_both_archived_capture_pins(self):
        scenario = json.loads(FIXTURE_SCENARIO.read_bytes())
        for pin in ("fresh_gb10_pre", "fresh_gb10_post"):
            with self.subTest(missing_pin=pin):
                stripped = copy.deepcopy(scenario)
                del stripped["source_pins"][pin]
                ledger = self.base / f"ledger-{pin}"
                workspace = self.base / f"work-{pin}"
                with self.assertRaises(adm.AdmissionRefused) as exc:
                    adm.replay_scenario(stripped, ledger, workspace)
                self.assertEqual(exc.exception.reason_code, "INVALID_REQUEST")
                self.assertIn(pin, exc.exception.detail)
                self.assertFalse(ledger.exists())
                self.assertFalse(workspace.exists())

        repinned = copy.deepcopy(scenario)
        snapshot = repinned["telemetry_snapshots"]["fresh_gb10_post"]
        snapshot["captured_mono_ns"] += 1
        raw = adm.canonical_json_bytes(snapshot)
        (self.base / "substituted-post.json").write_bytes(raw)
        (self.base / "original-pre.json").write_bytes(PRE_CAPTURE_PIN.read_bytes())
        repinned["source_pins"]["fresh_gb10_pre"]["path"] = "original-pre.json"
        repinned["source_pins"]["fresh_gb10_post"] = {
            "path": "substituted-post.json", "sha256": hashlib.sha256(raw).hexdigest(),
        }
        with self.assertRaises(adm.AdmissionRefused) as exc:
            adm.replay_scenario(repinned, self.ledger_dir, self.work_dir, pin_base_dir=self.base)
        self.assertEqual(exc.exception.reason_code, "TELEMETRY_MISSING_OR_INVALID")
        self.assertIn("archived capture", exc.exception.detail)

    def test_daemon_event_order_catches_missing_dispatch_or_initial_capture(self):
        now = 10_020_000_000
        pre = make_snapshot()
        post = make_post_snapshot(mono_ns=10_100_000_000)
        no_dispatch = adm.PrivateAdmissionLedger(self.ledger_dir).admit(
            adm.ReservationRequest("no-dispatch", "mv-no-dispatch", 1, (self.make_ws("no-dispatch"),)),
            pre, now_mono_ns=now, post_telemetry=post, post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual((no_dispatch["decision"], no_dispatch["reason_code"]),
                         ("rejected", "CREATE_DISPATCH_UNVERIFIED"))

        mutations = {
            "missing-capture": lambda pair: pair[:1],
            "wrong-surface": lambda pair: [pair[0], {**pair[1], "surface_id": "srf-foreign"}],
            "wrong-reservation": lambda pair: [pair[0], {**pair[1], "reservation_name": "foreign"}],
            "wrong-attempt": lambda pair: [{**pair[0], "attempt_id": "foreign"}, pair[1]],
            "unbound-capture": lambda pair: [pair[0], {
                key: value for key, value in pair[1].items() if key != "reservation_name"
            }],
            "mixed-stream": lambda pair: [*pair, {**pair[0], "surface_id": "srf-foreign"}],
            "reversed": lambda pair: pair[::-1],
            "regressed-capture": lambda pair: [pair[0], {**pair[1], "observed_mono_ns": now}],
        }
        for name, mutate in mutations.items():
            with self.subTest(case=name):
                ledger = adm.PrivateAdmissionLedger(self.base / f"ledger-{name}")
                observed = []

                def dispatch(ctx):
                    self.assertTrue(mv_ram_admission.reservation((ledger.ram_dir / ctx["reservation_name"]).lstat()))
                    observed.append("dispatch")
                    return mutate(observe_create(now)(ctx))

                def post_reader():
                    observed.append("post")
                    return post, 10_150_000_000

                receipt = ledger.admit(
                    adm.ReservationRequest(name, f"mv-{name}", 1, (self.make_ws(name),)),
                    pre, now_mono_ns=now, create_dispatch=dispatch, post_telemetry_reader=post_reader,
                )
                self.assertEqual(observed, ["dispatch"])
                self.assertEqual((receipt["decision"], receipt["reason_code"]),
                                 ("rejected", "CREATE_DISPATCH_UNVERIFIED"))
                lease = adm.read_private_json(ledger.leases_dir / (receipt["reservation_name"] + ".json"))
                self.assertEqual(lease["retirement_state"], "unknown")
                self.assertTrue(mv_ram_admission.reservation((ledger.ram_dir / receipt["reservation_name"]).lstat()))

    def test_create_abort_requires_attempt_bound_absence(self):
        for bound in (False, True):
            with self.subTest(bound=bound):
                name = f"create-abort-{str(bound).lower()}"
                ledger = adm.PrivateAdmissionLedger(self.base / name)

                def dispatch(ctx):
                    return {"events": [], "absence_proof": {
                        "reservation_name": ctx["reservation_name"],
                        "attempt_id": ctx["attempt_id"] if bound else "other-attempt",
                        "surface_id": None,
                        "state": "absent",
                        "retirement_proven": True,
                    }}

                receipt = ledger.admit(
                    adm.ReservationRequest(name, name, 1, (self.make_ws(f"ws-{name}"),)),
                    make_snapshot(), now_mono_ns=10_020_000_000, create_dispatch=dispatch,
                )
                self.assertEqual(receipt["reason_code"],
                                 "CREATE_DISPATCH_FAILED" if bound else "CREATE_DISPATCH_UNVERIFIED")
                self.assertEqual(len(list(ledger.ram_dir.iterdir())), 0 if bound else 1)

    def test_post_telemetry_mandatory_and_rejects_missing_reused_stale_and_future(self):
        ws = self.make_ws("ws-post-checks")
        ledger = adm.PrivateAdmissionLedger(self.ledger_dir)
        pre_snap = make_snapshot(mono_ns=10_000_000_000)

        cases = [
            ("omitted-post", None, 10_200_000_000, "TELEMETRY_MISSING_OR_INVALID"),
            ("omitted-post-clock", make_post_snapshot(mono_ns=10_150_000_000), None, "TELEMETRY_MISSING_OR_INVALID"),
            ("reused-identical", copy.deepcopy(pre_snap), 10_200_000_000, "TELEMETRY_REUSED"),
            ("reused-predates-admission", make_post_snapshot(mono_ns=10_020_000_000), 10_200_000_000, "TELEMETRY_REUSED"),
            ("future-60s", make_post_snapshot(mono_ns=70_050_000_000), 10_050_000_000, "TELEMETRY_CLOCK_SKEW"),
            ("stale-post", make_post_snapshot(mono_ns=10_100_000_000), 16_000_000_000, "TELEMETRY_STALE"),
            ("regressed-post-clock", make_post_snapshot(mono_ns=10_050_000_000), 10_010_000_000, "TELEMETRY_CLOCK_SKEW"),
        ]
        for idx, (label, post_snap, post_clock, expected_cause) in enumerate(cases, start=1):
            with self.subTest(case=label):
                res = ledger.admit(
                    adm.ReservationRequest(
                        attempt_id=f"post-{idx}",
                        profile_id="mv-post-guard",
                        generation=idx,
                        write_roots=(ws,),
                        owner_pid=os.getpid(),
                        owner_token=f"{idx:032x}",
                    ),
                    pre_snap,
                    now_mono_ns=10_050_000_000,
                    create_dispatch=observe_create(10_050_000_000),
                    post_telemetry=post_snap,
                    post_now_mono_ns=post_clock,
                    rollback_hook=verified_destroy_hook,
                )
                self.assertEqual(res["decision"], "rejected")
                self.assertEqual(res["reason_code"], "POST_CAPTURE_TELEMETRY_REFUSED")
                self.assertIn(expected_cause, res["detail"])
                self.assertEqual(list((self.ledger_dir / "ram-admission").iterdir()), [])

    def test_admit_fresh_bounded_disjoint_and_mv_ram_admission_compatibility(self):
        ws_a = self.make_ws("ws-a")
        ws_b = self.make_ws("ws-b")
        ledger = adm.PrivateAdmissionLedger(
            self.ledger_dir, policy=adm.AdmissionPolicy(require_memory_scope=True)
        )
        req_a = adm.ReservationRequest(
            attempt_id="attempt-01",
            profile_id="mv-alpha",
            generation=1,
            write_roots=(ws_a,),
            reserve_kb=524_288,
            owner_pid=os.getpid(),
            owner_token="1" * 32,
            repo_root=str(ROOT),
            declared_surface=("tools/admission_telemetry.py",),
        )
        rec_a = ledger.admit(
            req_a,
            make_snapshot(mono_ns=10_000_000_000),
            now_mono_ns=10_100_000_000,
            create_dispatch=observe_create(10_100_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_150_000_000),
            post_now_mono_ns=10_200_000_000,
        )
        self.assertEqual(rec_a["decision"], "admitted")
        self.assertEqual(rec_a["reason_code"], "OK")
        marker = self.ledger_dir / "ram-admission" / rec_a["reservation_name"]
        self.assertTrue(marker.is_file())
        self.assertIsNotNone(mv_ram_admission.RECORD.fullmatch(marker.name))
        self.assertTrue(mv_ram_admission.reservation(marker.lstat()))

        req_b = adm.ReservationRequest(
            attempt_id="attempt-02",
            profile_id="mv-beta",
            generation=1,
            write_roots=(ws_b,),
            reserve_kb=524_288,
            owner_pid=os.getpid(),
            owner_token="2" * 32,
        )
        rec_b = ledger.admit(
            req_b,
            make_snapshot(mono_ns=10_200_000_000),
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_300_000_000),
            post_now_mono_ns=10_350_000_000,
        )
        self.assertEqual(rec_b["decision"], "admitted")
        self.assertEqual(rec_b["capacity"]["incumbent_count"], 1)
        self.assertEqual(rec_b["capacity"]["incumbent_reserved_kb"], 524_288)

    def test_reject_stale_clock_skew_missing_scope_and_missing_capacity(self):
        ws = self.make_ws("ws-cap")
        ledger = adm.PrivateAdmissionLedger(
            self.ledger_dir, policy=adm.AdmissionPolicy(require_memory_scope=True)
        )
        base_req = adm.ReservationRequest(
            attempt_id="attempt-cap",
            profile_id="mv-cap",
            generation=1,
            write_roots=(ws,),
            reserve_kb=524_288,
            owner_pid=4000,
            owner_token="a" * 32,
            owner_start_ticks=99,
        )
        valid_post = make_post_snapshot(mono_ns=10_150_000_000)

        stale = ledger.admit(
            base_req,
            make_snapshot(mono_ns=1_000_000_000),
            now_mono_ns=7_000_000_000,
            create_dispatch=observe_create(7_000_000_000),
            post_telemetry=valid_post,
            post_now_mono_ns=10_200_000_000,
        )
        self.assertEqual((stale["decision"], stale["reason_code"]), ("rejected", "TELEMETRY_STALE"))
        self.assertNotIn("persist_reservation", stale["order_trace"])

        skew = ledger.admit(
            base_req,
            make_snapshot(mono_ns=12_000_000_000),
            now_mono_ns=10_000_000_000,
            create_dispatch=observe_create(10_000_000_000),
            post_telemetry=make_post_snapshot(mono_ns=12_100_000_000),
            post_now_mono_ns=12_200_000_000,
        )
        self.assertEqual((skew["decision"], skew["reason_code"]), ("rejected", "TELEMETRY_CLOCK_SKEW"))

        no_scope = ledger.admit(
            base_req,
            make_snapshot(scope=None),
            now_mono_ns=10_000_000_000,
            create_dispatch=observe_create(10_000_000_000),
            post_telemetry=valid_post,
            post_now_mono_ns=10_200_000_000,
        )
        self.assertEqual((no_scope["decision"], no_scope["reason_code"]), ("rejected", "SCOPE_LIMITS_MISSING"))

        below = ledger.admit(
            base_req,
            make_snapshot(avail_kb=20 * 1024 * 1024 + 524_288 - 1),
            now_mono_ns=10_000_000_000,
            create_dispatch=observe_create(10_000_000_000),
            post_telemetry=valid_post,
            post_now_mono_ns=10_200_000_000,
        )
        self.assertEqual((below["decision"], below["reason_code"]), ("rejected", "CAPACITY_BELOW_FLOOR"))

        for bad_mem in ("", "MemTotal: 0 kB\nMemAvailable: 0 kB\n", "MemTotal: 100 kB\nMemAvailable: 200 kB\n"):
            snap = make_snapshot()
            snap["meminfo_raw"] = bad_mem
            res = ledger.admit(
                base_req, snap, now_mono_ns=10_000_000_000, create_dispatch=observe_create(10_000_000_000), post_telemetry=valid_post, post_now_mono_ns=10_200_000_000
            )
            self.assertEqual(res["reason_code"], "TELEMETRY_MISSING_OR_INVALID")

        for bad_psi in ("", "some avg10=1.00 avg60=1.00 avg300=1.00 total=10\n", "broken"):
            snap = make_snapshot(psi_mem=bad_psi if bad_psi else " ")
            res = ledger.admit(
                base_req, snap, now_mono_ns=10_000_000_000, create_dispatch=observe_create(10_000_000_000), post_telemetry=valid_post, post_now_mono_ns=10_200_000_000
            )
            self.assertEqual(res["reason_code"], "TELEMETRY_MISSING_OR_INVALID")

        exact = ledger.admit(
            base_req,
            make_snapshot(mono_ns=10_000_000_000, avail_kb=20 * 1024 * 1024 + 524_288),
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000, avail_kb=20 * 1024 * 1024),
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual((exact["decision"], exact["reason_code"]), ("admitted", "OK"))

    def test_reject_symlink_ancestor_nested_and_repo_overlap_writers(self):
        parent = adm.ensure_private_dir(self.work_dir / "parent", create=True)
        child = adm.ensure_private_dir(parent / "child", create=True)
        grandchild = adm.ensure_private_dir(child / "grandchild", create=True)
        ledger = adm.PrivateAdmissionLedger(self.ledger_dir)

        admitted = ledger.admit(
            adm.ReservationRequest(
                attempt_id="attempt-child",
                profile_id="mv-child",
                generation=1,
                write_roots=(str(child),),
                owner_pid=os.getpid(),
                owner_token="3" * 32,
            ),
            make_snapshot(mono_ns=10_000_000_000),
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000),
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(admitted["decision"], "admitted")

        for nested_target in (str(parent), str(grandchild)):
            nested = ledger.admit(
                adm.ReservationRequest(
                    attempt_id="attempt-nested",
                    profile_id="mv-other",
                    generation=1,
                    write_roots=(nested_target,),
                    owner_pid=os.getpid(),
                    owner_token="4" * 32,
                ),
                make_snapshot(mono_ns=10_200_000_000),
                now_mono_ns=10_250_000_000,
                create_dispatch=observe_create(10_250_000_000),
                post_telemetry=make_post_snapshot(mono_ns=10_300_000_000),
                post_now_mono_ns=10_350_000_000,
            )
            self.assertEqual((nested["decision"], nested["reason_code"]), ("rejected", "WRITE_ROOT_NESTED"))

        real_tree = adm.ensure_private_dir(self.work_dir / "real-tree", create=True)
        adm.ensure_private_dir(real_tree / "leaf", create=True)
        sym_parent = self.work_dir / "sym-tree"
        sym_parent.symlink_to(real_tree)
        sym_res = ledger.admit(
            adm.ReservationRequest(
                attempt_id="attempt-sym-parent",
                profile_id="mv-sym",
                generation=1,
                write_roots=(str(sym_parent / "leaf"),),
                owner_pid=os.getpid(),
                owner_token="5" * 32,
            ),
            make_snapshot(mono_ns=10_200_000_000),
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_300_000_000),
            post_now_mono_ns=10_350_000_000,
        )
        self.assertEqual((sym_res["decision"], sym_res["reason_code"]), ("rejected", "WRITE_ROOT_ALIAS"))

        undeclared = ledger.admit(
            adm.ReservationRequest(
                attempt_id="attempt-own",
                profile_id="mv-own",
                generation=1,
                write_roots=(str(real_tree / "leaf"),),
                owner_pid=os.getpid(),
                owner_token="6" * 32,
                repo_root=str(ROOT),
                declared_surface=("components/undeclared/file.py",),
            ),
            make_snapshot(mono_ns=10_200_000_000),
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_300_000_000),
            post_now_mono_ns=10_350_000_000,
        )
        self.assertEqual((undeclared["decision"], undeclared["reason_code"]), ("rejected", "OWNERSHIP_REFUSED"))

        fake_repo = adm.ensure_private_dir(self.work_dir / "fake-repo", create=True)
        (fake_repo / "OWNERSHIP.json").write_text(
            (ROOT / "OWNERSHIP.json").read_text(encoding="utf-8"), encoding="utf-8"
        )
        inside_repo = adm.ensure_private_dir(fake_repo / "sub", create=True)
        overlap_repo = ledger.admit(
            adm.ReservationRequest(
                attempt_id="attempt-in-repo",
                profile_id="mv-in-repo",
                generation=1,
                write_roots=(str(inside_repo),),
                owner_pid=os.getpid(),
                owner_token="7" * 32,
                repo_root=str(fake_repo),
                declared_surface=("owned.py",),
            ),
            make_snapshot(mono_ns=10_200_000_000),
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_300_000_000),
            post_now_mono_ns=10_350_000_000,
        )
        self.assertEqual((overlap_repo["decision"], overlap_repo["reason_code"]), ("rejected", "WRITE_ROOT_OVERLAPS_REPO"))

    def test_bind_mount_alias_and_ancestry_nesting_rejected_in_user_mount_ns(self):
        unshare_bin = shutil.which("unshare")
        self.assertIsNotNone(unshare_bin, "unshare required on Linux host")
        script = """
import json, os, subprocess, sys
from pathlib import Path
from tools import admission_telemetry as adm
from tests.test_admission_telemetry import observe_create

base = Path(sys.argv[1])
ledger_dir = adm.ensure_private_dir(base / "bm-ledger", create=True)
real_parent = adm.ensure_private_dir(base / "bm-real-parent", create=True)
real_sub = adm.ensure_private_dir(real_parent / "sub", create=True)
real_child = adm.ensure_private_dir(real_sub / "child", create=True)
alt_parent = adm.ensure_private_dir(base / "bm-alt-parent", create=True)
standalone_leaf = adm.ensure_private_dir(base / "bm-standalone-leaf", create=True)

ledger_b = adm.ensure_private_dir(base / "bm-ledger-reverse", create=True)

subprocess.run(["mount", "--bind", str(real_parent), str(alt_parent)], check=True)
subprocess.run(["mount", "--bind", str(real_child), str(standalone_leaf)], check=True)
try:
    snap_pre = {
        "schema": "admission_telemetry_snapshot/v0.2",
        "captured_mono_ns": 10000000000,
        "host_arch": os.uname().machine,
        "meminfo_raw": "MemTotal:       127598612 kB\\nMemAvailable:   78326700 kB\\n",
        "psi_memory_raw": "some avg10=0.05 avg60=0.10 avg300=0.10 total=100\\nfull avg10=0.01 avg60=0.05 avg300=0.05 total=50\\n",
        "psi_cpu_raw": "",
        "psi_io_raw": "",
        "scope": None,
    }
    snap_post = {
        **snap_pre,
        "captured_mono_ns": 10100000000,
        "psi_memory_raw": "some avg10=0.05 avg60=0.10 avg300=0.10 total=101\\nfull avg10=0.01 avg60=0.05 avg300=0.05 total=51\\n",
    }
    ledger = adm.PrivateAdmissionLedger(ledger_dir)
    admitted = ledger.admit(
        adm.ReservationRequest(
            attempt_id="bm-hold-parent", profile_id="mv-bm-parent", generation=1,
            write_roots=(str(real_parent),), owner_pid=4001, owner_token="a" * 32, owner_start_ticks=1,
        ),
        snap_pre, now_mono_ns=10050000000, create_dispatch=observe_create(10050000000), post_telemetry=snap_post, post_now_mono_ns=10150000000,
    )
    same_inode_alias = ledger.admit(
        adm.ReservationRequest(
            attempt_id="bm-same-inode", profile_id="mv-bm-alias", generation=1,
            write_roots=(str(alt_parent),), owner_pid=4002, owner_token="b" * 32, owner_start_ticks=1,
        ),
        snap_pre, now_mono_ns=10050000000, create_dispatch=observe_create(10050000000), post_telemetry=snap_post, post_now_mono_ns=10150000000,
    )
    descendant_via_alt_mount = ledger.admit(
        adm.ReservationRequest(
            attempt_id="bm-desc-alt", profile_id="mv-bm-desc", generation=1,
            write_roots=(str(alt_parent / "sub" / "child"),), owner_pid=4003, owner_token="c" * 32, owner_start_ticks=1,
        ),
        snap_pre, now_mono_ns=10050000000, create_dispatch=observe_create(10050000000), post_telemetry=snap_post, post_now_mono_ns=10150000000,
    )
    direct_deep_bind = ledger.admit(
        adm.ReservationRequest(
            attempt_id="bm-deep-leaf", profile_id="mv-bm-deep", generation=1,
            write_roots=(str(standalone_leaf),), owner_pid=4004, owner_token="d" * 32, owner_start_ticks=1,
        ),
        snap_pre, now_mono_ns=10050000000, create_dispatch=observe_create(10050000000), post_telemetry=snap_post, post_now_mono_ns=10150000000,
    )

    # Reverse direction: hold descendant real_child first, then try ancestor via alt_parent.
    rev_ledger = adm.PrivateAdmissionLedger(ledger_b)
    rev_hold = rev_ledger.admit(
        adm.ReservationRequest(
            attempt_id="bm-hold-child", profile_id="mv-rev-child", generation=1,
            write_roots=(str(real_child),), owner_pid=4005, owner_token="e" * 32, owner_start_ticks=1,
        ),
        snap_pre, now_mono_ns=10050000000, create_dispatch=observe_create(10050000000), post_telemetry=snap_post, post_now_mono_ns=10150000000,
    )
    ancestor_via_alt_mount = rev_ledger.admit(
        adm.ReservationRequest(
            attempt_id="bm-anc-alt", profile_id="mv-rev-anc", generation=1,
            write_roots=(str(alt_parent),), owner_pid=4006, owner_token="f" * 32, owner_start_ticks=1,
        ),
        snap_pre, now_mono_ns=10050000000, create_dispatch=observe_create(10050000000), post_telemetry=snap_post, post_now_mono_ns=10150000000,
    )

    # Non-vacuity mutant check: a naive terminal-inode + lexical-path-only check misses alt_parent/sub/child!
    bind_parent = adm.inspect_write_root(str(real_parent))
    bind_alt_desc = adm.inspect_write_root(str(alt_parent / "sub" / "child"))
    naive_missed = (
        (bind_parent["st_dev"], bind_parent["st_ino"]) != (bind_alt_desc["st_dev"], bind_alt_desc["st_ino"])
        and not adm.paths_nest(bind_parent["realpath"], bind_alt_desc["realpath"])
    )

    print(json.dumps({
        "admitted": admitted["decision"],
        "same_inode_alias": same_inode_alias["reason_code"],
        "descendant_via_alt_mount": descendant_via_alt_mount["reason_code"],
        "direct_deep_bind": direct_deep_bind["reason_code"],
        "rev_hold": rev_hold["decision"],
        "ancestor_via_alt_mount": ancestor_via_alt_mount["reason_code"],
        "naive_mutant_would_miss": naive_missed,
    }))
finally:
    subprocess.run(["umount", str(standalone_leaf)], check=False)
    subprocess.run(["umount", str(alt_parent)], check=False)
"""
        proc = subprocess.run(
            [unshare_bin, "-Urm", sys.executable, "-B", "-c", script, str(self.base)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        out = json.loads(proc.stdout.strip())
        self.assertEqual(
            out,
            {
                "admitted": "admitted",
                "same_inode_alias": "WRITE_ROOT_ALIAS",
                "descendant_via_alt_mount": "WRITE_ROOT_NESTED",
                "direct_deep_bind": "WRITE_ROOT_NESTED",
                "rev_hold": "admitted",
                "ancestor_via_alt_mount": "WRITE_ROOT_NESTED",
                "naive_mutant_would_miss": True,
            },
        )

    def test_foreign_and_legacy_incumbents_require_usable_root_custody_under_ample_ram(self):
        ws_candidate = self.make_ws("ws-cand")
        ws_legacy = Path(self.make_ws("ws-legacy"))
        ws_legacy_child = adm.ensure_private_dir(ws_legacy / "child", create=True)
        ledger = adm.PrivateAdmissionLedger(
            self.ledger_dir,
            dead_probe=lambda _pid, _ticks: False,
        )
        ample_pre = make_snapshot(mono_ns=10_000_000_000, avail_kb=78_326_700)
        ample_post = make_post_snapshot(mono_ns=10_100_000_000, avail_kb=77_802_412)

        # 1. Distinct-profile legacy marker without write-root evidence under AMPLE RAM:
        #    preserves capacity AND refuses admission because writer disjointness is unknown.
        legacy_prof = "mv-legacy-peer"
        legacy_marker_name = adm.reservation_filename(4999, "e" * 32, legacy_prof)
        legacy_marker = self.ledger_dir / "ram-admission" / legacy_marker_name
        legacy_marker.touch(mode=0o600)

        denied_unknown_root = ledger.admit(
            adm.ReservationRequest(
                attempt_id="ample-legacy-unknown",
                profile_id="mv-fresh-worker",
                generation=1,
                write_roots=(ws_candidate,),
                owner_pid=4100,
                owner_token="1" * 32,
                owner_start_ticks=10,
            ),
            ample_pre,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(
            (denied_unknown_root["decision"], denied_unknown_root["reason_code"]),
            ("rejected", "INCUMBENT_ROOT_UNKNOWN"),
        )
        self.assertEqual(denied_unknown_root["capacity"]["incumbent_count"], 1)
        self.assertEqual(denied_unknown_root["capacity"]["foreign_incumbent_count"], 1)
        self.assertEqual(denied_unknown_root["capacity"]["incumbent_reserved_kb"], adm.DEFAULT_RESERVE_KB)

        # 2. Hash-only legacy marker (no --profile suffix) under ample RAM also refuses with INCUMBENT_ROOT_UNKNOWN.
        legacy_marker.unlink()
        hash_only_name = f"4999-{'d' * 32}-{hashlib.sha256(b'unknown').hexdigest()}"
        hash_only_marker = self.ledger_dir / "ram-admission" / hash_only_name
        hash_only_marker.touch(mode=0o600)
        denied_hash_only = ledger.admit(
            adm.ReservationRequest(
                attempt_id="ample-hash-only",
                profile_id="mv-fresh-worker",
                generation=1,
                write_roots=(ws_candidate,),
                owner_pid=4100,
                owner_token="1" * 32,
                owner_start_ticks=10,
            ),
            ample_pre,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(
            (denied_hash_only["decision"], denied_hash_only["reason_code"]),
            ("rejected", "INCUMBENT_ROOT_UNKNOWN"),
        )
        hash_only_marker.unlink()

        # 3. Configured profile root for foreign marker requires usable 0700 custody and enforces nesting/disjointness.
        legacy_marker.touch(mode=0o600)
        ledger_with_roots = adm.PrivateAdmissionLedger(
            self.ledger_dir,
            known_profile_roots={legacy_prof: (str(ws_legacy),)},
            dead_probe=lambda _pid, _ticks: False,
        )
        ws_legacy.chmod(0o755)
        unusable_custody = ledger_with_roots.admit(
            adm.ReservationRequest(
                attempt_id="ample-bad-custody",
                profile_id="mv-fresh-worker",
                generation=1,
                write_roots=(ws_candidate,),
                owner_pid=4100,
                owner_token="1" * 32,
                owner_start_ticks=10,
            ),
            ample_pre,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(
            (unusable_custody["decision"], unusable_custody["reason_code"]),
            ("rejected", "INCUMBENT_ROOT_UNKNOWN"),
        )

        # Restore 0700 custody on ws_legacy: nested child fails with WRITE_ROOT_NESTED, disjoint ws_candidate admits.
        ws_legacy.chmod(0o700)
        nested_vs_foreign = ledger_with_roots.admit(
            adm.ReservationRequest(
                attempt_id="ample-nested-foreign",
                profile_id="mv-fresh-worker",
                generation=1,
                write_roots=(str(ws_legacy_child),),
                owner_pid=4100,
                owner_token="1" * 32,
                owner_start_ticks=10,
            ),
            ample_pre,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(
            (nested_vs_foreign["decision"], nested_vs_foreign["reason_code"]),
            ("rejected", "WRITE_ROOT_NESTED"),
        )

        disjoint_ok = ledger_with_roots.admit(
            adm.ReservationRequest(
                attempt_id="ample-disjoint-foreign",
                profile_id="mv-fresh-worker",
                generation=1,
                write_roots=(ws_candidate,),
                owner_pid=4100,
                owner_token="1" * 32,
                owner_start_ticks=10,
            ),
            ample_pre,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual((disjoint_ok["decision"], disjoint_ok["reason_code"]), ("admitted", "OK"))
        self.assertEqual(disjoint_ok["capacity"]["incumbent_count"], 1)
        self.assertEqual(disjoint_ok["capacity"]["incumbent_reserved_kb"], adm.DEFAULT_RESERVE_KB)

    def test_recheck_realpath_and_inode_after_acquisition_rolls_back_swap(self):
        ws_victim = Path(self.make_ws("ws-swap"))
        ws_incumbent = self.make_ws("ws-keep")
        ledger = adm.PrivateAdmissionLedger(self.ledger_dir)
        keep = ledger.admit(
            adm.ReservationRequest(
                attempt_id="keep-1",
                profile_id="mv-keep",
                generation=1,
                write_roots=(ws_incumbent,),
                owner_pid=os.getpid(),
                owner_token="8" * 32,
            ),
            make_snapshot(mono_ns=10_000_000_000),
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000),
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(keep["decision"], "admitted")

        def swap_inode():
            moved = ws_victim.with_name("ws-swap-moved")
            ws_victim.rename(moved)
            ws_victim.mkdir(mode=0o700)

        swapped = ledger.admit(
            adm.ReservationRequest(
                attempt_id="swap-1",
                profile_id="mv-swap",
                generation=1,
                write_roots=(str(ws_victim),),
                owner_pid=os.getpid(),
                owner_token="9" * 32,
            ),
            make_snapshot(mono_ns=10_000_000_000),
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000),
            post_now_mono_ns=10_150_000_000,
            after_acquire_hook=swap_inode,
        )
        self.assertEqual(swapped["decision"], "rejected")
        self.assertEqual(swapped["reason_code"], "POST_ACQUISITION_IDENTITY_CHANGED")
        self.assertIn("recheck_realpath_and_inode", swapped["order_trace"])
        self.assertEqual(
            sorted(p.name for p in (self.ledger_dir / "ram-admission").iterdir()),
            [keep["reservation_name"]],
        )

    def test_post_capture_refusal_retains_capacity_and_root_unless_cleanup_and_custody_proven(self):
        ws_clean = self.make_ws("ws-post-clean")
        ws_absent_cb = Path(self.make_ws("ws-post-absent-cb"))
        ws_absent_child = adm.ensure_private_dir(ws_absent_cb / "child", create=True)
        ws_next = self.make_ws("ws-post-next")
        ws_bad_custody = self.make_ws("ws-post-bad-custody")
        ledger = adm.PrivateAdmissionLedger(self.ledger_dir)
        floor = 20 * 1024 * 1024
        pre_snap = make_snapshot(mono_ns=10_000_000_000, avail_kb=floor + 524_288)
        post_low = make_post_snapshot(mono_ns=10_100_000_000, avail_kb=floor - 1)

        # 1. Verified rollback releases capacity and marker cleanly after verifying marker custody.
        clean_refusal = ledger.admit(
            adm.ReservationRequest(
                attempt_id="post-clean",
                profile_id="mv-post-clean",
                generation=1,
                write_roots=(ws_clean,),
                owner_pid=os.getpid(),
                owner_token="c" * 32,
            ),
            pre_snap,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=post_low,
            post_now_mono_ns=10_150_000_000,
            rollback_hook=verified_destroy_hook,
        )
        self.assertEqual(clean_refusal["decision"], "rejected")
        self.assertEqual(clean_refusal["reason_code"], "POST_CAPTURE_CAPACITY_REFUSED")
        self.assertIsNone(clean_refusal["reservation_name"])
        self.assertEqual(list((self.ledger_dir / "ram-admission").iterdir()), [])
        self.assertEqual(clean_refusal["capacity"]["incumbent_count"], 0)
        self.assertEqual(clean_refusal["capacity"]["unknown_retirement_count"], 0)

        # 2. Absent rollback hook (rollback_hook=None) MUST retain reservation in unknown state,
        #    keeping marker, lease, capacity accounting, AND write-root exclusion consistent!
        absent_hook_refusal = ledger.admit(
            adm.ReservationRequest(
                attempt_id="post-absent-hook",
                profile_id="mv-post-absent",
                generation=1,
                write_roots=(str(ws_absent_cb),),
                owner_pid=os.getpid(),
                owner_token="d" * 32,
            ),
            pre_snap,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=post_low,
            post_now_mono_ns=10_150_000_000,
            rollback_hook=None,
        )
        self.assertEqual(absent_hook_refusal["decision"], "rejected")
        self.assertEqual(absent_hook_refusal["reason_code"], "POST_CAPTURE_ROLLBACK_UNVERIFIED")
        retained_name = absent_hook_refusal["reservation_name"]
        self.assertIsNotNone(retained_name)
        self.assertEqual(
            [p.name for p in (self.ledger_dir / "ram-admission").iterdir()],
            [retained_name],
        )
        self.assertEqual(absent_hook_refusal["capacity"]["incumbent_count"], 1)
        self.assertEqual(absent_hook_refusal["capacity"]["unknown_retirement_count"], 1)
        self.assertEqual(absent_hook_refusal["capacity"]["incumbent_reserved_kb"], 524_288)
        stored_lease = adm.read_private_json(self.ledger_dir / "leases" / (retained_name + ".json"))
        self.assertEqual(stored_lease["retirement_state"], "unknown")

        # Capacity stays retained against a disjoint tight-RAM attempt:
        blocked_cap = ledger.admit(
            adm.ReservationRequest(
                attempt_id="post-next-tight",
                profile_id="mv-post-next",
                generation=1,
                write_roots=(ws_next,),
                owner_pid=os.getpid(),
                owner_token="e" * 32,
            ),
            pre_snap,
            now_mono_ns=10_060_000_000,
            create_dispatch=observe_create(10_060_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000, avail_kb=floor),
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual((blocked_cap["decision"], blocked_cap["reason_code"]), ("rejected", "CAPACITY_BELOW_FLOOR"))

        # Write-root exclusion stays retained even under AMPLE RAM (exact conflict + nested child + same profile):
        ample_pre = make_snapshot(mono_ns=10_200_000_000, avail_kb=78_326_700)
        ample_post = make_post_snapshot(mono_ns=10_300_000_000, avail_kb=77_802_412)
        blocked_ws_exact = ledger.admit(
            adm.ReservationRequest(
                attempt_id="post-steal-exact",
                profile_id="mv-post-steal-a",
                generation=1,
                write_roots=(str(ws_absent_cb),),
                owner_pid=os.getpid(),
                owner_token="1" * 32,
            ),
            ample_pre,
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_350_000_000,
        )
        self.assertEqual((blocked_ws_exact["decision"], blocked_ws_exact["reason_code"]), ("rejected", "WRITE_ROOT_CONFLICT"))

        blocked_ws_nested = ledger.admit(
            adm.ReservationRequest(
                attempt_id="post-steal-nested",
                profile_id="mv-post-steal-b",
                generation=1,
                write_roots=(str(ws_absent_child),),
                owner_pid=os.getpid(),
                owner_token="2" * 32,
            ),
            ample_pre,
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_350_000_000,
        )
        self.assertEqual((blocked_ws_nested["decision"], blocked_ws_nested["reason_code"]), ("rejected", "WRITE_ROOT_NESTED"))

        blocked_same_prof = ledger.admit(
            adm.ReservationRequest(
                attempt_id="post-same-prof",
                profile_id="mv-post-absent",
                generation=2,
                write_roots=(ws_next,),
                owner_pid=os.getpid(),
                owner_token="3" * 32,
            ),
            ample_pre,
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_350_000_000,
        )
        self.assertEqual((blocked_same_prof["decision"], blocked_same_prof["reason_code"]), ("rejected", "UNKNOWN_RETIREMENT_HELD"))

        # Clean up retained_name once retirement is proven:
        ret_ok = ledger.retire(
            retained_name, retirement_proven=True,
            cleanup_proof=verified_destroy_hook(stored_lease),
        )
        self.assertEqual((ret_ok["decision"], ret_ok["reason_code"]), ("retired", "RETIRED_CLEAN"))

        # 3. Marker custody failure during post-capture cleanup refuses removal and retains unknown consistently:
        def tamper_marker_and_prove_destroy(ctx):
            marker_file = self.ledger_dir / "ram-admission" / ctx["reservation_name"]
            marker_file.chmod(0o644)
            return verified_destroy_hook(ctx)

        custody_refusal = ledger.admit(
            adm.ReservationRequest(
                attempt_id="post-bad-custody",
                profile_id="mv-post-custody",
                generation=1,
                write_roots=(ws_bad_custody,),
                owner_pid=os.getpid(),
                owner_token="4" * 32,
            ),
            ample_pre,
            now_mono_ns=10_250_000_000,
            create_dispatch=observe_create(10_250_000_000),
            post_telemetry=post_low,
            post_now_mono_ns=10_260_000_000,
            rollback_hook=tamper_marker_and_prove_destroy,
        )
        self.assertEqual((custody_refusal["decision"], custody_refusal["reason_code"]), ("rejected", "MARKER_CUSTODY_REFUSED"))
        tampered_name = custody_refusal["reservation_name"]
        self.assertIsNotNone(tampered_name)
        self.assertTrue((self.ledger_dir / "ram-admission" / tampered_name).exists())
        self.assertEqual(custody_refusal["capacity"]["incumbent_count"], 1)
        self.assertEqual(custody_refusal["capacity"]["unknown_retirement_count"], 1)
        tampered_lease = adm.read_private_json(self.ledger_dir / "leases" / (tampered_name + ".json"))
        self.assertEqual(tampered_lease["retirement_state"], "unknown")

    def test_cleanup_requires_exact_attempt_reservation_and_surface(self):
        now = 10_050_000_000
        floor = 20 * 1024 * 1024
        mutations = {
            "surface-only": lambda proof: {
                "surface_id": proof["surface_id"], "state": "destroyed", "retirement_proven": True,
            },
            "wrong-attempt": lambda proof: {**proof, "attempt_id": "elsewhere"},
            "wrong-reservation": lambda proof: {**proof, "reservation_name": "elsewhere"},
            "wrong-surface": lambda proof: {**proof, "surface_id": "srf-elsewhere"},
        }
        for case, mutate in mutations.items():
            with self.subTest(case=case):
                ledger = adm.PrivateAdmissionLedger(self.base / f"proof-{case}")
                request = adm.ReservationRequest(case, f"mv-{case}", 1, (self.make_ws(case),))
                receipt = ledger.admit(
                    request, make_snapshot(), now_mono_ns=now, create_dispatch=observe_create(now),
                    post_telemetry=make_post_snapshot(mono_ns=10_100_000_000, avail_kb=floor - 1),
                    post_now_mono_ns=10_150_000_000,
                    rollback_hook=lambda ctx: mutate(verified_destroy_hook(ctx)),
                )
                self.assertEqual(receipt["reason_code"], "POST_CAPTURE_ROLLBACK_UNVERIFIED")
                self.assertEqual(receipt["capacity"]["incumbent_reserved_kb"], adm.DEFAULT_RESERVE_KB)
                name = receipt["reservation_name"]
                marker = ledger.ram_dir / name
                lease = adm.read_private_json(ledger.leases_dir / f"{name}.json")
                self.assertEqual(lease["surface_id"], f"srf-{case}")
                self.assertEqual(lease["retirement_state"], "unknown")
                self.assertEqual(ledger.retire(name, retirement_proven=True)["decision"], "retained_unknown")
                stale_proof = mutate(verified_destroy_hook(lease))
                self.assertEqual(
                    ledger.retire(name, retirement_proven=True, cleanup_proof=stale_proof)["decision"],
                    "retained_unknown",
                )
                self.assertTrue(mv_ram_admission.reservation(marker.lstat()))
                self.assertEqual(
                    ledger.retire(name, retirement_proven=True,
                                  cleanup_proof=verified_destroy_hook(lease))["decision"],
                    "retired",
                )
                self.assertFalse(marker.exists())

    def test_restart_reclaims_only_a_dead_pre_dispatch_owner_with_complete_absence(self):
        class Interrupted(BaseException):
            pass

        def interrupt(_):
            raise Interrupted()

        proc_root = adm.ensure_private_dir(self.base / "proc", create=True)
        owner_pid, owner_start = 42424, 100
        proc_owner = adm.ensure_private_dir(proc_root / str(owner_pid), create=True)
        stat_path = proc_owner / "stat"
        stat_path.write_text(f"{owner_pid} (worker) S " + "0 " * 18 + f"{owner_start}\n")
        ledger = adm.PrivateAdmissionLedger(self.ledger_dir, proc_root=proc_root)
        request = adm.ReservationRequest(
            "pre-dispatch", "pre-dispatch", 1, (self.make_ws("pre-dispatch"),),
            owner_pid=owner_pid, owner_token="a" * 32,
        )
        with self.assertRaises(Interrupted):
            ledger.admit(request, make_snapshot(), now_mono_ns=10_050_000_000,
                         create_dispatch=interrupt)
        name = adm.reservation_filename(owner_pid, request.owner_token, request.profile_id)
        marker = ledger.ram_dir / name
        lease_path = ledger.leases_dir / (name + ".json")
        observed = []

        def absent(context):
            observed.append(context)
            return {
                **context, "state": "absent", "retirement_proven": True,
                "outcome": "released_never_allocated",
                "absence": {resource: [] for resource in adm.PRE_DISPATCH_RESOURCES},
            }

        sealed = {
            "run_id": "a" * 24, "container_id": "b" * 64,
            "inventory_sha256": "c" * 64, "archive_sha256": "d" * 64,
        }

        def after_helper(context):
            return {**absent(context), "sealed_helper_cleanup": sealed}

        self.assertEqual(ledger.reclaim_dead(apply=True, dead=lambda _: True, cleanup_reader=absent), [{
            "reservation": name, "action": "keep", "reason": "owner_alive_or_unknown",
        }])
        self.assertEqual(observed, [])
        self.assertTrue(marker.exists())
        stat_path.unlink()
        for reader in (
            None,
            lambda ctx: {**absent(ctx), "absence": {}},
            lambda ctx: {**absent(ctx), "run_id": "foreign"},
            lambda ctx: {**absent(ctx), "boot_id": "foreign"},
            lambda ctx: {**absent(ctx), "owner_start_ticks": owner_start + 1},
            lambda ctx: {**absent(ctx), "allocations": ["unexpected"]},
            lambda ctx: {**after_helper(ctx), "boot_id": "foreign"},
            lambda ctx: {**after_helper(ctx), "owner_start_ticks": owner_start + 1},
            lambda ctx: {**after_helper(ctx), "reservation_name": "foreign"},
            lambda ctx: {**after_helper(ctx), "sealed_helper_cleanup": {}},
            lambda ctx: {**after_helper(ctx), "absence": {"units": ["still-running"]}},
            *(lambda ctx, key=key: {
                **absent(ctx), "absence": {**absent(ctx)["absence"], key: ["observed"]},
            } for key in ("helper_containers", "units")),
        ):
            with self.subTest(reader=reader):
                self.assertEqual(ledger.reclaim_dead(apply=True, cleanup_reader=reader), [{
                    "reservation": name, "action": "keep", "reason": "native_cleanup_unbound_or_unproven",
                }])
                self.assertEqual(adm.read_private_json(lease_path)["retirement_state"], "unknown")
                self.assertTrue(marker.exists())

        with patch.object(adm, "_boot_id", side_effect=[adm._boot_id(), None]):
            self.assertEqual(ledger.reclaim_dead(apply=True, cleanup_reader=absent)[0]["reason"],
                             "reservation_or_owner_changed")
        self.assertTrue(marker.exists())
        self.assertEqual(ledger.reclaim_dead(cleanup_reader=absent), [{
            "reservation": name, "action": "would_remove", "reason": "released_never_allocated",
        }])
        self.assertTrue(marker.exists())
        self.assertEqual(ledger.reclaim_dead(apply=True, cleanup_reader=after_helper), [{
            "reservation": name, "action": "removed", "reason": "released_never_allocated",
        }])
        self.assertEqual(observed[-1]["owner_start_ticks"], owner_start)
        self.assertEqual(observed[-1]["boot_id"], adm._boot_id())
        self.assertFalse(marker.exists())
        lease = adm.read_private_json(lease_path)
        self.assertEqual((lease["retirement_state"], lease["retirement_reason"]),
                         ("retired", "released_never_allocated"))

    def test_retirement_faults_recover_marker_and_keep_capacity_and_write_root(self):
        class Interrupted(BaseException):
            pass

        cases = (
            "unlink-before", "unlink-after", "ram-directory-fsync", "lease-write-before",
            "lease-write-after", "commit-directory-fsync", "recovery-write", "interrupted",
        )
        now = 10_050_000_000
        floor = 20 * 1024 * 1024
        captured_post = make_post_snapshot(mono_ns=10_100_000_000)
        for case in cases:
            with self.subTest(case=case):
                ledger = adm.PrivateAdmissionLedger(self.base / f"fault-{case}")
                held_root = self.make_ws(f"held-{case}")
                other_root = self.make_ws(f"other-{case}")
                request = adm.ReservationRequest(f"attempt-{case}", f"mv-{case}", 1, (held_root,))
                fault_fired = []
                real_unlink, real_fsync = os.unlink, os.fsync
                real_write, real_sync_dir = adm.write_private_atomic, adm.sync_dir
                original_marker = None

                def prove_cleanup(ctx):
                    nonlocal original_marker
                    original_marker = (ledger.ram_dir / ctx["reservation_name"]).stat()
                    return verified_destroy_hook(ctx)

                def unlink(path, *, dir_fd=None):
                    marker_unlink = dir_fd is not None and str(path).endswith(f"--mv-{case}")
                    if marker_unlink and case == "unlink-before":
                        fault_fired.append(case)
                        raise OSError("injected marker unlink failure before effect")
                    real_unlink(path, dir_fd=dir_fd)
                    if marker_unlink and case in ("unlink-after", "interrupted"):
                        fault_fired.append(case)
                        if case == "interrupted":
                            raise Interrupted
                        raise OSError("injected marker unlink failure after effect")

                def fsync(fd):
                    if (case == "ram-directory-fsync" and original_marker is not None
                            and os.fstat(fd).st_ino == ledger.ram_dir.stat().st_ino
                            and not list(ledger.ram_dir.iterdir())):
                        fault_fired.append(case)
                        raise OSError("injected fsync failure after marker unlink")
                    real_fsync(fd)

                def sync(directory):
                    if (case == "commit-directory-fsync" and directory == ledger.leases_dir
                            and list(ledger.leases_dir.glob(".retired-*.tmp")) and not fault_fired):
                        fault_fired.append(case)
                        raise OSError("injected fsync failure at retirement commit")
                    real_sync_dir(directory)

                def write(path, raw, *, allow_replace=False):
                    if (case in ("lease-write-before", "lease-write-after", "recovery-write")
                            and path.parent == ledger.leases_dir):
                        state = json.loads(raw)["retirement_state"]
                        if state == "retired":
                            if case == "lease-write-after":
                                real_write(path, raw, allow_replace=allow_replace)
                            fault_fired.append(case)
                            raise OSError("injected retirement lease write failure")
                        if state == "unknown" and case == "recovery-write" and fault_fired:
                            raise OSError("injected recovery lease write failure")
                    real_write(path, raw, allow_replace=allow_replace)

                def attempt():
                    return ledger.admit(
                        request, make_snapshot(), now_mono_ns=now, create_dispatch=observe_create(now),
                        post_telemetry=make_post_snapshot(mono_ns=10_100_000_000, avail_kb=floor - 1),
                        post_now_mono_ns=10_150_000_000, rollback_hook=prove_cleanup,
                    )

                with (patch.object(adm.os, "unlink", unlink), patch.object(adm.os, "fsync", fsync),
                      patch.object(adm, "write_private_atomic", write), patch.object(adm, "sync_dir", sync)):
                    if case == "interrupted":
                        with self.assertRaises(Interrupted):
                            attempt()
                    else:
                        refused = attempt()
                        self.assertEqual(refused["reason_code"], "MARKER_CUSTODY_REFUSED")
                        self.assertEqual(refused["capacity"]["incumbent_reserved_kb"], adm.DEFAULT_RESERVE_KB)
                self.assertEqual(fault_fired, [case])
                if case in ("interrupted", "recovery-write"):
                    self.assertEqual(len(list(ledger.leases_dir.glob(".retiring-*"))), 1)

                reopened = adm.PrivateAdmissionLedger(ledger.root)
                tight = reopened.admit(
                    adm.ReservationRequest(f"tight-{case}", f"mv-tight-{case}", 1, (other_root,)),
                    make_snapshot(avail_kb=floor + adm.DEFAULT_RESERVE_KB), now_mono_ns=now,
                )
                self.assertEqual(tight["reason_code"], "CAPACITY_BELOW_FLOOR")
                self.assertEqual(tight["capacity"]["unknown_retirement_count"], 1)
                overlap = reopened.admit(
                    adm.ReservationRequest(f"overlap-{case}", f"mv-overlap-{case}", 1, (held_root,)),
                    make_snapshot(), now_mono_ns=now,
                )
                self.assertEqual(overlap["reason_code"], "WRITE_ROOT_CONFLICT")
                name, = os.listdir(reopened.ram_dir)
                marker = (reopened.ram_dir / name).stat()
                self.assertTrue(mv_ram_admission.reservation(marker))
                self.assertEqual((marker.st_dev, marker.st_ino), (original_marker.st_dev, original_marker.st_ino))
                lease = adm.read_private_json(reopened.leases_dir / f"{name}.json")
                self.assertEqual(lease["retirement_state"], "unknown")
                self.assertFalse(list(reopened.leases_dir.glob(".retiring-*")))
                self.assertEqual(
                    reopened.retire(name, retirement_proven=True, cleanup_proof=verified_destroy_hook(lease))["decision"],
                    "retired",
                )
                self.assertEqual(list(reopened.ram_dir.iterdir()), [])
                admitted = reopened.admit(
                    adm.ReservationRequest(f"retry-{case}", f"mv-retry-{case}", 1, (held_root,)),
                    make_snapshot(), now_mono_ns=now, create_dispatch=observe_create(now),
                    post_telemetry=captured_post, post_now_mono_ns=10_150_000_000,
                )
                self.assertEqual(admitted["decision"], "admitted")

    def test_concurrent_competing_processes_admit_exactly_one(self):
        ws_a = self.make_ws("ws-race-a")
        ws_b = self.make_ws("ws-race-b")
        avail_one_slot = 20 * 1024 * 1024 + adm.DEFAULT_RESERVE_KB
        with ProcessPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(_contend_worker, (str(self.ledger_dir), ws_a, "mv-race-a", "race-1", avail_one_slot, "a")),
                pool.submit(_contend_worker, (str(self.ledger_dir), ws_b, "mv-race-b", "race-2", avail_one_slot, "b")),
            ]
            outcomes = [f.result(timeout=15) for f in futures]
        decisions = sorted(o["decision"] for o in outcomes)
        self.assertEqual(decisions, ["admitted", "rejected"])
        rejected = next(o for o in outcomes if o["decision"] == "rejected")
        self.assertEqual(rejected["reason_code"], "CAPACITY_BELOW_FLOOR")

    def test_killed_owned_process_in_unshare_retains_capacity_until_proven_reclaim(self):
        unshare_bin = shutil.which("unshare")
        self.assertIsNotNone(unshare_bin, "unshare required on Linux host")
        proc = subprocess.run(
            [
                unshare_bin,
                "-Urpf",
                "--mount-proc",
                sys.executable,
                "-B",
                "-c",
                "import sys; from tests.test_admission_telemetry import _unshare_kill_coordinator; "
                "_unshare_kill_coordinator(sys.argv[1])",
                str(self.base),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        summary = json.loads(proc.stdout.strip())
        self.assertTrue(summary.pop("reservation_name").endswith("--mv-vm-killed"))
        self.assertEqual(
            summary,
            {
                "denied_decision": "rejected",
                "denied_reason": "CAPACITY_BELOW_FLOOR",
                "unknown_count": 1,
                "kept_unknown": "keep",
                "kept_present": "keep",
                "kept_unbound": "keep",
                "reclaimed": "removed",
                "after_reclaim": "admitted",
            },
        )

    def test_expired_lease_and_psi_monotonicity_retain_or_reject(self):
        ws_one = self.make_ws("ws-exp-1")
        ws_two = self.make_ws("ws-exp-2")
        ledger = adm.PrivateAdmissionLedger(
            self.ledger_dir,
            dead_probe=lambda _pid, _ticks: False,
        )
        one_slot_avail = 20 * 1024 * 1024 + adm.DEFAULT_RESERVE_KB

        admitted = ledger.admit(
            adm.ReservationRequest(
                attempt_id="exp-admit",
                profile_id="mv-exp-a",
                generation=1,
                write_roots=(ws_one,),
                lease_ttl_ns=1_000_000_000,
                owner_pid=4100,
                owner_token="1" * 32,
                owner_start_ticks=10,
            ),
            make_snapshot(mono_ns=10_000_000_000, avail_kb=one_slot_avail),
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000, avail_kb=20 * 1024 * 1024),
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(admitted["decision"], "admitted")

        after_expiry_cap = ledger.admit(
            adm.ReservationRequest(
                attempt_id="exp-next",
                profile_id="mv-exp-b",
                generation=1,
                write_roots=(ws_two,),
                owner_pid=4101,
                owner_token="2" * 32,
                owner_start_ticks=10,
            ),
            make_snapshot(mono_ns=12_000_000_000, avail_kb=one_slot_avail),
            now_mono_ns=12_050_000_000,
            create_dispatch=observe_create(12_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=12_100_000_000, avail_kb=20 * 1024 * 1024),
            post_now_mono_ns=12_150_000_000,
        )
        self.assertEqual((after_expiry_cap["decision"], after_expiry_cap["reason_code"]), ("rejected", "CAPACITY_BELOW_FLOOR"))
        self.assertEqual(after_expiry_cap["capacity"]["unknown_retirement_count"], 1)

        # Even with ample RAM, reusing ws_one while mv-exp-a is in unknown retirement is refused.
        after_expiry_ws = ledger.admit(
            adm.ReservationRequest(
                attempt_id="exp-reuse-ws",
                profile_id="mv-exp-c",
                generation=1,
                write_roots=(ws_one,),
                owner_pid=4102,
                owner_token="3" * 32,
                owner_start_ticks=10,
            ),
            make_snapshot(mono_ns=12_000_000_000),
            now_mono_ns=12_050_000_000,
            create_dispatch=observe_create(12_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=12_100_000_000),
            post_now_mono_ns=12_150_000_000,
        )
        self.assertEqual((after_expiry_ws["decision"], after_expiry_ws["reason_code"]), ("rejected", "WRITE_ROOT_CONFLICT"))

        # Post-capture non-monotonic PSI total is rejected.
        regressed_psi = (
            "some avg10=0.09 avg60=3.12 avg300=2.65 total=10\n"
            "full avg10=0.09 avg60=3.12 avg300=2.65 total=10\n"
        )
        non_mono = ledger.admit(
            adm.ReservationRequest(
                attempt_id="psi-non-mono",
                profile_id="mv-exp-d",
                generation=1,
                write_roots=(ws_two,),
                owner_pid=4103,
                owner_token="4" * 32,
                owner_start_ticks=10,
            ),
            make_snapshot(mono_ns=12_000_000_000),
            now_mono_ns=12_050_000_000,
            create_dispatch=observe_create(12_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=12_100_000_000, psi_mem=regressed_psi),
            post_now_mono_ns=12_150_000_000,
            rollback_hook=verified_destroy_hook,
        )
        self.assertEqual((non_mono["decision"], non_mono["reason_code"]), ("rejected", "POST_CAPTURE_TELEMETRY_REFUSED"))
        self.assertIn("TELEMETRY_NON_MONOTONIC", non_mono["detail"])

    def test_live_host_telemetry_capture_cli_and_intra_request_self_conflict(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools" / "admission_telemetry.py"), "capture-telemetry", "--include-scope"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        snap = json.loads(proc.stdout)
        adm.SCHEMA_VALIDATOR.validate(snap, adm.LEDGER_SCHEMA)

        ws = self.make_ws("ws-self")
        child = adm.ensure_private_dir(Path(ws) / "sub", create=True)
        ledger = adm.PrivateAdmissionLedger(self.ledger_dir)
        dup = ledger.admit(
            adm.ReservationRequest(
                attempt_id="self-dup",
                profile_id="mv-self-a",
                generation=1,
                write_roots=(ws, ws),
                owner_pid=os.getpid(),
                owner_token="a" * 32,
            ),
            make_snapshot(mono_ns=10_000_000_000),
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000),
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual((dup["decision"], dup["reason_code"]), ("rejected", "WRITE_ROOT_ALIAS"))

        nested_self = ledger.admit(
            adm.ReservationRequest(
                attempt_id="self-nest",
                profile_id="mv-self-b",
                generation=1,
                write_roots=(ws, str(child)),
                owner_pid=os.getpid(),
                owner_token="b" * 32,
            ),
            make_snapshot(mono_ns=10_000_000_000),
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=make_post_snapshot(mono_ns=10_100_000_000),
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual((nested_self["decision"], nested_self["reason_code"]), ("rejected", "WRITE_ROOT_NESTED"))

    def test_marker_and_incumbent_custody_failures_keep_accounting_consistent(self):
        ws_stage7 = self.make_ws("ws-stage7-custody")
        ws_retire = Path(self.make_ws("ws-retire-custody"))
        ws_other = self.make_ws("ws-other-custody")
        ledger_a = adm.PrivateAdmissionLedger(adm.ensure_private_dir(self.base / "ledger-cust-a", create=True))
        ample_pre = make_snapshot(mono_ns=10_000_000_000, avail_kb=78_326_700)
        ample_post = make_post_snapshot(mono_ns=10_100_000_000, avail_kb=77_802_412)

        # 1. Stage 7 marker custody tamper refuses unlink, keeps marker, and updates unknown accounting.
        def tamper_stage7_marker():
            for p in (ledger_a.ram_dir).iterdir():
                p.write_bytes(b"x")

        stage7_bad = ledger_a.admit(
            adm.ReservationRequest(
                attempt_id="s7-tamper",
                profile_id="mv-s7-tamper",
                generation=1,
                write_roots=(ws_stage7,),
                owner_pid=os.getpid(),
                owner_token="a" * 32,
            ),
            ample_pre,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
            after_acquire_hook=tamper_stage7_marker,
        )
        self.assertEqual((stage7_bad["decision"], stage7_bad["reason_code"]), ("rejected", "MARKER_CUSTODY_REFUSED"))
        self.assertIsNotNone(stage7_bad["reservation_name"])
        self.assertTrue((ledger_a.ram_dir / stage7_bad["reservation_name"]).exists())
        self.assertEqual(stage7_bad["capacity"]["incumbent_count"], 1)
        self.assertEqual(stage7_bad["capacity"]["unknown_retirement_count"], 1)
        self.assertEqual(stage7_bad["capacity"]["incumbent_reserved_kb"], adm.DEFAULT_RESERVE_KB)

        # 2. Structured incumbent losing 0700 custody on its write root blocks subsequent admission under ample RAM,
        #    and retire(retirement_proven=True) refuses unlink when marker inode is replaced.
        ledger_b = adm.PrivateAdmissionLedger(adm.ensure_private_dir(self.base / "ledger-cust-b", create=True))
        admitted = ledger_b.admit(
            adm.ReservationRequest(
                attempt_id="ret-admit",
                profile_id="mv-ret-ok",
                generation=1,
                write_roots=(str(ws_retire),),
                owner_pid=os.getpid(),
                owner_token="b" * 32,
            ),
            ample_pre,
            now_mono_ns=10_050_000_000,
            create_dispatch=observe_create(10_050_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual(admitted["decision"], "admitted")

        ws_retire.chmod(0o755)
        lost_root = ledger_b.admit(
            adm.ReservationRequest(
                attempt_id="after-lost-root",
                profile_id="mv-ret-next",
                generation=1,
                write_roots=(ws_other,),
                owner_pid=os.getpid(),
                owner_token="c" * 32,
            ),
            ample_pre,
            now_mono_ns=10_060_000_000,
            create_dispatch=observe_create(10_060_000_000),
            post_telemetry=ample_post,
            post_now_mono_ns=10_150_000_000,
        )
        self.assertEqual((lost_root["decision"], lost_root["reason_code"]), ("rejected", "INCUMBENT_ROOT_UNKNOWN"))
        self.assertEqual(lost_root["capacity"]["incumbent_count"], 1)
        ws_retire.chmod(0o700)

        # Replace marker with a distinct inode before retire(retirement_proven=True): reconcile/retire must fail closed.
        marker_path = ledger_b.ram_dir / admitted["reservation_name"]
        old_ino = marker_path.lstat().st_ino
        held_old = self.base / "held-old-marker"
        marker_path.rename(held_old)
        marker_path.touch(mode=0o600)
        self.assertNotEqual(marker_path.lstat().st_ino, old_ino)
        with self.assertRaises(adm.AdmissionRefused) as ctx_reconcile:
            ledger_b.retire(admitted["reservation_name"], retirement_proven=True)
        self.assertEqual(ctx_reconcile.exception.reason_code, "LEDGER_CUSTODY_REFUSED")
        self.assertTrue(marker_path.exists())


if __name__ == "__main__":
    unittest.main()
