#!/usr/bin/env python3
"""Run the M6 serial measurement slot with the qualified U13 driver."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import statistics
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
U13 = runpy.run_path(str(HERE / "qualify_docker_capsule.py"))
from qualify_docker_capsule import DRIVER_SCHEMA, Stop, command_json, executable, platform_preflight, require

WAVE = "docker-medicion-slot1"
IMAGE = "sha256:c7f8a27eeed31a94ad98f72c5ff387e94c57fa53517f392081225f04eef760b7"
TARGET = {"bridge": 10, "none": 3}
RETRIES = 2
CAPS = {"memory_max_bytes": 2 << 30, "memory_swap_max_bytes": 0, "pids_max": 64}
STAGES = ("create", "image_ready", "start", "cap_proof", "work_start", "work_end",
          "stop", "remove", "w0_settle", "ledger_release", "retire")
SPANS = {"image_inspect", "admission", "docker_create", "docker_start", "kernel_cap_proof",
         "command_and_capture", "docker_stop", "docker_remove", "w0_settle", "ledger_release",
         "seal_evidence"}
CHECKS = {"retirement", "w0", "ledger_release", "evidence"}


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, value):
    temp = path.with_suffix(".tmp")
    with temp.open("x", encoding="utf-8") as out:
        json.dump(value, out, indent=2, sort_keys=True, allow_nan=False)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())
    temp.replace(path)


def now():
    return datetime.now(timezone.utc).isoformat(), time.monotonic_ns()


def rows_for(directory, identity, started, ended):
    rows = [json.loads(line) for line in (directory / "stages.jsonl").read_text().splitlines()]
    stamps = {}
    previous = started
    for row in rows:
        require({k: v for k, v in row.items() if k not in ("stage", "t_mono_ns")} == identity,
                "stage identity mismatch")
        stage, stamp = row["stage"], row["t_mono_ns"]
        require(stage not in stamps and type(stamp) is int and previous <= stamp <= ended,
                "invalid monotonic stage or duplicate stage")
        previous = stamps[stage] = stamp
    return stamps


def durations(stamps, started):
    require(tuple(k for k in stamps if not k.startswith("span:")) == STAGES,
            "incomplete lifecycle stage sequence")
    expected = {f"span:{name}:{edge}" for name in SPANS for edge in ("start", "end")}
    require({k for k in stamps if k.startswith("span:")} == expected, "incomplete internal spans")
    samples = {}
    previous = started
    for name in STAGES:
        samples[name] = stamps[name] - previous
        previous = stamps[name]
    for name in SPANS:
        elapsed = stamps[f"span:{name}:end"] - stamps[f"span:{name}:start"]
        require(elapsed >= 0, f"negative {name} span")
        samples[f"span:{name}"] = elapsed
    return samples


def matching_leases(root, attempt):
    directory = root / "leases"
    if not directory.exists():
        return []
    leases = (read_json(path) for path in directory.glob("*.json"))
    return [lease for lease in leases if lease["attempt_id"] == attempt]


def verify_retired(directory, case_root, args, identity):
    units, pid = (read_json(directory / name) for name in ("units.json", "pids.json"))
    cid = units["docker_id"]
    unit_path = Path(units["path"])
    require(re.fullmatch(r"[0-9a-f]{64}", cid) and units["unit"] == f"docker-{cid}.scope"
            and unit_path.is_relative_to("/sys/fs/cgroup") and unit_path.name == units["unit"]
            and units["kernel_caps"] == CAPS, "invalid running kernel scope or caps")
    require(pid["boot_id"] == identity["boot_id"] and type(pid["pid"]) is int and pid["pid"] > 0
            and type(pid["starttime"]) is int and pid["starttime"] > 0, "invalid native PID identity")
    raw = (case_root / f'{identity["attempt_id"]}.json').read_bytes()
    sealed = json.loads(raw)
    require(sealed["ledger_released"] is True and sealed["teardown"]["retired"] is True
            and sealed["witness"]["verdict"] == "settled", "sealed receipt lacks retirement, W0 or release")
    leases = matching_leases(args.ledger_root, identity["attempt_id"])
    require(len(leases) == 1 and leases[0]["capsule_id"] == identity["capsule_id"]
            and leases[0]["retirement_state"] == "retired"
            and leases[0]["retirement_reason"] == "docker_w0_verified", "fenced ledger release is unproven")
    return {"sealed_sha256": hashlib.sha256(raw).hexdigest(),
            "retirement_state": leases[0]["retirement_state"],
            "retirement_reason": leases[0]["retirement_reason"],
            "witness": sealed["witness"]["verdict"]}


def run(args):
    output = args.output.absolute()
    output.mkdir(mode=0o700)
    root = args.runtime.resolve(strict=True)
    for name in ("profiles", "docker-config"):
        (root / name).mkdir(mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "DOCKER_CONFIG": str(root / "docker-config"),
           "DOCKER_HOST": "unix:///var/run/docker.sock"}
    env.update({f"MV_U13_{k}": str(v) for k, v in {
        "MODE": "live", "ROOT": root, "MEASUREMENT_ROOT": output, "DOCKER": args.docker,
        "IMAGE": IMAGE, "PID_BUDGET": 128, "LEDGER_ROOT": args.ledger_root,
        "LEDGER_SCRIPT": ROOT / "tools/docker_capsule_ledger.py",
        "WITNESS": ROOT / "tools/l3/w0-docker-witness/cleanup_witness.py",
    }.items()})

    run_id = secrets.token_hex(16)
    start, start_ns = now()
    slot = {"start": start, "start_mono_ns": start_ns, "end": None, "end_mono_ns": None}
    write_json(output / "SLOT.json", slot)
    index = {"wave": WAVE, "qualification_id": run_id, "qualified_revision": None,
             "image": IMAGE, "target": TARGET, "attempts": dict.fromkeys(TARGET, 0),
             "completed": dict.fromkeys(TARGET, 0), "refusals": 0, "receipts": [], "open_issues": [],
             "attempts_basis": "Docker create dispatches; pre-reservation PSI refusals are counted separately.",
             "stage_p50_basis": "Completed capsules only. Stage values are elapsed from the previous named stage, "
                               "or from driver dispatch for create. Span values are end minus start."}
    samples = defaultdict(list)
    platform = initial = None
    psi_deadline = None
    try:
        revision = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], env=env,
                                  text=True, capture_output=True, check=True, timeout=5).stdout.strip()
        require(re.fullmatch(r"[0-9a-f]{40}", revision), "qualification commit identity is unavailable")
        index["qualified_revision"] = revision
        platform = platform_preflight(args, env)
        slot["platform"] = platform
        initial = {"volumes": sorted(U13["docker_lines"](args, env, "volume", "ls", "--format",
                                                        "{{.Name}} {{.Driver}}"))}
        require(U13["docker_lines"](args, env, "image", "inspect", "--format", "{{.Id}}", IMAGE) == [IMAGE],
                "pinned workload image is absent")
        for network, target in TARGET.items():
            for ordinal in range(1, target + 1):
                psi_retries = infra_retries = 0
                while True:
                    retry = infra_retries
                    case = secrets.token_hex(16)
                    request = {"schema": DRIVER_SCHEMA, "qualification_id": run_id, "case_id": case,
                               "phase": "M6", "case": "lifecycle", "retry": retry, "profiles": 1,
                               **CAPS, "perception_level": 0, "boundary": "",
                               "network_policy": "" if network == "bridge" else "none"}
                    attempt_start = time.monotonic_ns()
                    report = command_json([args.driver], env, request)
                    attempt_end = time.monotonic_ns()
                    row = {"network": network, "ordinal": ordinal, "request": request, "report": report,
                           "start_mono_ns": attempt_start, "end_mono_ns": attempt_end}
                    index["receipts"].append(row)
                    write_json(output / "INDEX.json", index)
                    require(all(report.get(key) == request[key] for key in
                                ("schema", "qualification_id", "case_id", "phase", "retry")),
                            "driver receipt identity mismatch")
                    case_root = root / f"{case}-{retry}"
                    attempt = hashlib.sha256(f"{case_root}/0".encode()).hexdigest()[:32]
                    capsule = f"capsule-{attempt}"
                    measured = report.get("measurements", {})
                    require((measured.get("attempt_id"), measured.get("capsule_id")) == (attempt, capsule),
                            f"measurement recorder unavailable: {report.get('error', 'diagnostic absent')}")
                    directory = output / capsule
                    identity = {"attempt_id": attempt, "capsule_id": capsule,
                                "boot_id": platform["boot_id"], "network": network}
                    row["directory"] = capsule
                    stamps = rows_for(directory, identity, attempt_start, attempt_end)
                    if "span:docker_create:start" in stamps:
                        index["attempts"][network] += 1
                    status, cleanup = report["status"], report["cleanup_state"]
                    clear = (report["uncapped_observed"] is False and type(report["residual_count"]) is int
                             and report["residual_count"] == 0)
                    if status == "stopped" and cleanup == U13["REFUSED_BEFORE_RESERVATION"]:
                        require(clear and "PSI_PRESSURE_EXCEEDED" in report["error"]
                                and "span:admission:end" in stamps and "span:docker_create:start" not in stamps
                                and not matching_leases(args.ledger_root, attempt)
                                and not U13["docker_lines"](args, env, "ps", "--all", "--quiet", "--filter",
                                                           f"label=metaviewer.attempt_id={attempt}"),
                                "PSI refusal was not proven clear before reservation")
                        refused = output / "refused"
                        refused.mkdir(mode=0o700, exist_ok=True)
                        directory.rename(refused / capsule)
                        row["directory"] = f"refused/{capsule}"
                        index["refusals"] += 1
                        write_json(output / "INDEX.json", index)
                        current = time.monotonic()
                        if psi_deadline is None:
                            psi_deadline = current + U13["PSI_WAIT_SECONDS"]
                        delay = U13["PSI_SAMPLE_INTERVAL_SECONDS"]
                        require(psi_retries < RETRIES and current + delay <= psi_deadline,
                                f"host_pressure: {network} lifecycle {ordinal} exhausted its PSI retry window")
                        psi_retries += 1
                        time.sleep(delay)
                        continue
                    require(clear and cleanup == "retired", f"unproven custody for {capsule}: {report.get('error')}")
                    checks = CHECKS if status == "infra_retryable" else CHECKS | {
                        "configured_caps", "kernel_caps", "argv_receipt", "network_policy"}
                    require(all(report["checks"].get(check) is True for check in checks),
                            "driver lifecycle checks are incomplete")
                    elapsed = durations(stamps, attempt_start)
                    row["retirement"] = verify_retired(directory, case_root, args, identity)
                    write_json(directory / "receipt.json", row)
                    if status == "infra_retryable":
                        require(infra_retries < RETRIES, "infrastructure retry budget exhausted")
                        infra_retries += 1
                        continue
                    require(status == "pass", f"unexpected driver status {status}")
                    for name, ns in elapsed.items():
                        samples[name].append(ns)
                    index["completed"][network] += 1
                    write_json(output / "INDEX.json", index)
                    break
    except (Stop, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        index["open_issues"].append(str(exc))
    finally:
        if platform is not None and initial is not None:
            try:
                index["final_audit"] = U13["final_audit"](args, env, initial, platform, (), scoped_network=True)
            except (Stop, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                index["open_issues"].append(f"Final host audit: {exc}")
        index["all_clean"] = bool(index.get("final_audit") and not index["open_issues"]
                                  and index["completed"] == TARGET)
        index["stage_p50_ms"] = {name: round(statistics.median(values) / 1_000_000, 6)
                                 for name, values in samples.items()}
        slot["end"], slot["end_mono_ns"] = now()
        write_json(output / "INDEX.json", index)
        write_json(output / "SLOT.json", slot)
    return 0 if index["all_clean"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", required=True, type=executable)
    parser.add_argument("--docker", required=True, type=executable)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--ledger-root", required=True, type=Path)
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
