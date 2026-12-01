#!/usr/bin/env python3
"""Local, fenced Python admission ledger port for the Go Docker capsule manager."""

import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import admission_telemetry as admission
from tools import mv_ram_admission


def telemetry(fixture):
    if fixture is None:
        return admission.capture_host_telemetry()
    snapshot = json.loads(fixture.read_text())
    snapshot["captured_mono_ns"] = time.monotonic_ns() % admission.MAX_SAFE_INTEGER
    return snapshot


def matching_lease(ledger, fd, request, now):
    name = request["ID"]
    if not mv_ram_admission.RECORD.fullmatch(name):
        raise admission.AdmissionRefused("STALE_LEASE_GENERATION", "invalid reservation name")
    state = ledger._reconcile_locked(fd, now_mono_ns=now)
    lease = state["leases"].get(name)
    keys = {"AttemptID": "attempt_id", "ProfileID": "profile_id", "CapsuleID": "capsule_id",
            "SurfaceID": "surface_id", "Generation": "generation",
            "MemoryBytes": "reserve_memory_bytes", "Pids": "reserve_pids"}
    if (lease is None or any(request[key] != lease.get(value) for key, value in keys.items())
            or ledger._load_fences()["profiles"].get(lease["profile_id"]) != lease["generation"]):
        raise admission.AdmissionRefused("STALE_LEASE_GENERATION", "Docker reservation fence does not match")
    if lease["retirement_state"] != "retired":
        ledger._verify_marker_custody_locked(fd, name, expected_dev=lease["marker_dev"],
                                            expected_ino=lease["marker_ino"])
    return lease


def execute(args, request):
    policy = admission.AdmissionPolicy(max_reserved_pids=args.pid_budget)
    now = lambda: time.monotonic_ns() % admission.MAX_SAFE_INTEGER
    if args.operation == "psi":
        snapshot = telemetry(args.offline_telemetry)
        admission.evaluate_telemetry(snapshot, now_mono_ns=now(), policy=policy)
        return {}
    ledger = admission.PrivateAdmissionLedger(args.root, policy=policy)
    r = request["reservation"]
    if args.operation == "reserve":
        snapshot = telemetry(args.offline_telemetry)
        receipt = ledger.admit(admission.ReservationRequest(
            attempt_id=r["AttemptID"], profile_id=r["ProfileID"], generation=r["Generation"],
            write_roots=(request["write_root"],), reserve_kb=(r["MemoryBytes"] + 1023) // 1024,
            owner_pid=request["owner_pid"], owner_token=r["AttemptID"],
            reserve_pids=r["Pids"], capsule_id=r["CapsuleID"], surface_id=r["SurfaceID"],
            reserve_memory_bytes=r["MemoryBytes"]), snapshot, now_mono_ns=now())
        if receipt["decision"] != "admitted":
            raise admission.AdmissionRefused(receipt["reason_code"], receipt["detail"])
        return {"id": receipt["reservation_name"]}
    fd = ledger._lock_ram_dir()
    try:
        if args.operation == "peers":
            state = ledger._reconcile_locked(fd, now_mono_ns=now())
            fences = ledger._load_fences()["profiles"]
            peers = []
            for name, lease in state["leases"].items():
                if ("capsule_id" not in lease or lease["retirement_state"] != "active"
                        or fences.get(lease["profile_id"]) != lease["generation"]):
                    continue
                ledger._verify_marker_custody_locked(fd, name, expected_dev=lease["marker_dev"],
                                                    expected_ino=lease["marker_ino"])
                peers.append({"ID": name, "AttemptID": lease["attempt_id"], "ProfileID": lease["profile_id"],
                              "CapsuleID": lease["capsule_id"], "SurfaceID": lease["surface_id"],
                              "Generation": lease["generation"], "MemoryBytes": lease["reserve_memory_bytes"],
                              "Pids": lease["reserve_pids"]})
            return {"peers": peers}
        lease = matching_lease(ledger, fd, r, now())
        op = args.operation
        held = lease["retirement_reason"] == "docker_recovery_held_unknown"
        boot = admission._boot_id()
        if boot is None:
            raise admission.AdmissionRefused("OWNER_UNPROVEN", "boot identity is unreadable")
        owner_dead = lease["owner_boot_id"] != boot or admission.owner_process_dead(
            lease["owner_pid"], lease["owner_start_ticks"], ledger.proc_root)
        pending_create = lease["retirement_reason"] == "docker_create_recovery_pending"
        if op == "handoff-create":
            if lease["retirement_state"] == "retired":
                return {"state": "retired"}
            if held or owner_dead or request["owner_pid"] != lease["owner_pid"] or (
                    admission.proc_start_ticks(request["owner_pid"]) != lease["owner_start_ticks"]):
                raise admission.AdmissionRefused("OWNER_UNPROVEN", "create handoff requires the fenced owner")
            path = ledger.leases_dir / (r["ID"] + ".json")
            saved = dict(lease, retirement_state="unknown", retirement_reason="docker_create_recovery_pending")
            admission.validate_lease_record(saved)
            admission.write_private_atomic(path, admission.canonical_json_bytes(saved), allow_replace=True)
            return {}
        if op == "release":
            proof = request.get("witness")
            if not isinstance(proof, dict) or proof.get("CleanupProven") is not True or proof.get("Reservation") != r:
                raise admission.AdmissionRefused("CLEANUP_UNPROVEN", "matching independent W0 verdict required")
            if held or (not owner_dead and not pending_create and request["owner_pid"] != lease["owner_pid"]):
                raise admission.AdmissionRefused("OWNER_UNPROVEN", "reservation is held or owner differs")
            if lease["retirement_state"] == "retired":
                return {}
            path = ledger.leases_dir / (r["ID"] + ".json")
            ledger._retire_verified_locked(fd, r["ID"], lease, path,
                                           retirement_reason="docker_w0_verified")
            return {}
        if lease["retirement_state"] == "retired" and op == "check":
            return {"state": "retired"}
        if (not owner_dead and not pending_create) or lease["retirement_state"] == "retired":
            raise admission.AdmissionRefused("OWNER_UNPROVEN", "live owner or released fence")
        if held:
            return {"state": "held_unknown"}
        if op == "hold":
            path = ledger.leases_dir / (r["ID"] + ".json")
            saved = dict(lease, retirement_state="unknown", retirement_reason="docker_recovery_held_unknown")
            admission.validate_lease_record(saved)
            admission.write_private_atomic(path, admission.canonical_json_bytes(saved), allow_replace=True)
        elif op == "preview":
            # The Go recovery state machine checks absent intent, RAM marker and
            # all Docker selectors before asking for this dry-run ledger proof.
            return {"action": "would_remove"}
        return {}
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["psi", "reserve", "check", "hold", "preview", "release", "peers", "handoff-create"])
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--pid-budget", required=True, type=int)
    parser.add_argument("--offline-telemetry", type=Path)
    args = parser.parse_args()
    if not 1 <= args.pid_budget <= admission.MAX_SAFE_INTEGER:
        parser.error("positive PID budget required")
    try:
        request = admission.loads_strict(sys.stdin.buffer.read(16384))
        result = execute(args, request)
    except admission.AdmissionRefused as exc:
        result = {"code": exc.reason_code, "detail": exc.detail}
    except (KeyError, TypeError, ValueError, OSError) as exc:
        result = {"code": "LEDGER_UNPROVEN", "detail": str(exc)}
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
