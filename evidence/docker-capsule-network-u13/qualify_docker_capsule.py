#!/usr/bin/env python3
"""Run the U13 Docker capsule stages with the disposable CLI or in the operator's capped scope."""

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE.parent / "docker-capsule-integrate"))

from tools.docker_managed_contract import install_disposable_cli
from qualify_docker_capsule import (CRASH_OUTCOMES, DRIVER_SCHEMA, LOCAL_DOCKER, MEMORY_MAX,
                                    RELEASED, RETRIES, Stop, append_receipt, command_json, command_output,
                                    executable, platform_preflight, require)

PSI_SAMPLE_INTERVAL_SECONDS = 60
PSI_WAIT_SECONDS = 30 * 60
REFUSED_BEFORE_RESERVATION = "refused_before_reservation"


def docker_lines(args, env, *argv):
    return command_output([args.docker, *LOCAL_DOCKER, *argv], env).splitlines()


def resource_inventory(args, env):
    return {
        "volumes": sorted(docker_lines(args, env, "volume", "ls", "--format", "{{.Name}} {{.Driver}}")),
        "networks": sorted(docker_lines(args, env, "network", "ls", "--no-trunc", "--format", "{{.ID}} {{.Name}}")),
    }


def audit_owned_network(args, env, custody, links, mounts):
    cid = custody["cap_proof"]["cid"]
    network = custody["network"]
    require(network["container_id"] == cid
            and network["observer_netns"] == os.readlink("/proc/self/ns/net")
            and network["observer_mountns"] == os.readlink("/proc/self/ns/mnt"),
            "network audit observer or container binding changed")
    sandbox = network["sandbox"].removeprefix("/var")
    require(not any(path == sandbox and namespace == network["namespace"] for namespace, path in mounts),
            f"owned Docker netns remains: {sandbox} {network['namespace']}")
    if "peer" in network:
        peer = network["peer"]
        require((peer["ifindex"], peer["address"]) not in links, f"owned veth remains: {peer}")
        format_expr = "{{json (index .Containers " + json.dumps(cid) + ")}}"
        rows = docker_lines(args, env, "network", "inspect", "--format", format_expr, network["network_id"])
        require(len(rows) == 1, f"bridge endpoint inventory unavailable for {cid}")
        endpoint = json.loads(rows[0])
        require(endpoint is None or (isinstance(endpoint, dict) and endpoint.get("Name") == ""
                                    and endpoint.get("EndpointID") == "" and all(v == "" for v in endpoint.values())),
                f"Docker bridge endpoint remains for {cid}: {endpoint}")


def final_audit(args, env, initial, platform, plant_ids, *, scoped_network=False):
    root = Path(env["MV_U13_ROOT"])
    attempts = set()
    for profile in (root / "profiles").iterdir():
        require(re.fullmatch(r"qual-[0-9a-f]{32}", profile.name), "unexpected qualification profile")
        attempt = profile.name.removeprefix("qual-")
        attempts.add(attempt)
        for selector in (f"label=metaviewer.attempt_id={attempt}",
                         f"label=org.metaviewer.qualification-plant={attempt}"):
            require(not docker_lines(args, env, "ps", "--all", "--quiet", "--no-trunc", "--filter", selector),
                    "qualification container remains")
    if scoped_network:
        volumes = sorted(docker_lines(args, env, "volume", "ls", "--format", "{{.Name}} {{.Driver}}"))
        require(volumes == initial["volumes"], "volume inventory drifted")
        links = {(row["ifindex"], row["address"]) for row in json.loads(
            command_output(["/usr/sbin/ip", "-j", "link", "show", "type", "veth"], env))}
        mounts = [row.split()[3:5] for row in Path("/proc/self/mountinfo").read_text().splitlines()]
    else:
        require(resource_inventory(args, env) == initial, "volume or network inventory drifted")
    require(not list(root.glob("*/state/native-state/*")) and not list(root.glob("*/ram/*")),
            "qualification state, intent, or RAM path remains")
    leases = args.ledger_root / "leases"
    require(leases.is_dir(), "admission lease inventory is unavailable")
    for path in leases.glob("*.json"):
        lease = json.loads(path.read_text())
        if lease["attempt_id"] in attempts:
            require(lease["retirement_state"] == "retired", "qualification ledger hold remains")
    cids = set(plant_ids)
    boot = platform.get("boot_id")
    if not args.offline:
        require(Path("/proc/sys/kernel/random/boot_id").read_text().strip() == boot,
                "host boot changed before final audit")
    for path in root.glob("*/state/docker-capsule-evidence/*.binding.json"):
        custody = json.loads(path.read_text())
        cids.add(custody["cap_proof"]["cid"])
        if scoped_network:
            audit_owned_network(args, env, custody, links, mounts)
        for record in custody["recorded_owned"]:
            if record[0] != "pid" or args.offline:
                continue
            require(len(record) == 4 and record[1] == boot and type(record[2]) is int
                    and type(record[3]) is int, "invalid recorded process identity")
            try:
                current = Path(f"/proc/{record[2]}/stat").read_text().rsplit(") ", 1)[1].split()
            except FileNotFoundError:
                continue
            require(int(current[19]) != record[3], "qualification process remains")
    for path in root.glob("*/checkpoint.json"):
        cid = json.loads(path.read_text())["IssuedCID"]
        if cid:
            cids.add(cid)
    for cid in cids:
        require(re.fullmatch(r"[0-9a-f]{64}", cid), "invalid recorded container ID")
        require(not docker_lines(args, env, "ps", "--all", "--quiet", "--no-trunc", "--filter", f"id={cid}"),
                "recorded qualification container remains")
        if not args.offline:
            require(not next(Path("/sys/fs/cgroup").rglob(f"docker-{cid}.scope"), None),
                    "recorded qualification cgroup scope remains")
    return {"containers": True, "volumes": True, "networks": True,
            "state_and_intent": True, "ledger": True, "scopes_and_pids": not args.offline}



def qualify(args, env, log, run_id):
    plant_ids = []

    def stage(phase, case, checks, *, memory=None, profiles=1, boundary=None,
              network="none", cleanup="released_never_allocated"):
        case_id = secrets.token_hex(16)
        for retry in range(RETRIES + 1):
            request = {
                "schema": DRIVER_SCHEMA, "qualification_id": run_id, "case_id": case_id,
                "phase": phase, "case": case, "retry": retry, "profiles": profiles,
                "memory_max_bytes": memory, "memory_swap_max_bytes": 0, "pids_max": args.pids,
                "perception_level": 0, "network_policy": network, "boundary": boundary or "",
            }
            started = time.monotonic_ns()
            report = command_json([args.driver], env, request)
            append_receipt(log, {"request": request, "report": report,
                                 "elapsed_ns": time.monotonic_ns() - started})
            require(isinstance(report, dict) and all(report.get(key) == request[key] for key in
                    ("schema", "qualification_id", "case_id", "phase", "retry")),
                    f"{phase}/{case} receipt does not match the request")
            status, observed_cleanup = report.get("status"), report.get("cleanup_state")
            custody_clear = (report.get("uncapped_observed") is False and type(report.get("residual_count")) is int
                             and report["residual_count"] == 0)
            if status == "stopped" and observed_cleanup == REFUSED_BEFORE_RESERVATION and custody_clear:
                if (phase, case, retry) == ("L0", "baseline", 0):
                    return False
                raise Stop(f"{phase}/{case} {observed_cleanup}: {report.get('error')}")
            require(custody_clear and observed_cleanup in RELEASED,
                    f"{phase}/{case} stopped on unproven custody, caps or residuals: "
                    f"{report.get('error') or 'no diagnostic'}")
            if status == "infra_retryable":
                require(observed_cleanup == "retired" and retry < RETRIES,
                        f"{phase}/{case} retry requires verified retirement and budget")
                continue
            if phase == "L5" and status in {"ledger_refused", "psi_refused", "c01_regressed"}:
                return False
            observed = report.get("checks")
            require(status == "pass" and observed_cleanup == cleanup and isinstance(observed, dict)
                    and all(observed.get(check) is True for check in checks),
                    f"{phase}/{case} qualification gates failed")
            plant_cid = report.get("measurements", {}).get("foreign_plant_cid")
            if plant_cid:
                plant_ids.append(plant_cid)
            return True
        raise Stop("infrastructure retry budget exhausted")

    if args.offline:
        info = command_json([args.docker, *LOCAL_DOCKER, "info", "--format", "{{json .}}"], env)
        require(info.get("ServerVersion") == "29.6.2" and info.get("CgroupDriver") == "systemd"
                and info.get("CgroupVersion") == "2", "fake Docker platform was not proven")
        platform = {"fixture_platform": info}
    else:
        platform = platform_preflight(args, env)
    append_receipt(log, {"phase": "L0", "platform": platform, "mode": "offline" if args.offline else "live"})
    initial = resource_inventory(args, env) if args.serial_batch else None
    baseline_checks = {"w0_baseline", "medicion_c01_baseline", "medicion_c03_baseline"}
    next_sample = time.monotonic()
    deadline = next_sample + PSI_WAIT_SECONDS
    while not stage("L0", "baseline", baseline_checks):
        now = time.monotonic()
        if args.offline or next_sample == deadline or now >= deadline:
            raise Stop("host_pressure")
        next_sample = min(next_sample + PSI_SAMPLE_INTERVAL_SECONDS, deadline)
        time.sleep(max(0, next_sample - now))
    retired = {"retirement", "w0", "ledger_release", "evidence"}
    proof = {"configured_caps", "kernel_caps"}
    stage("L0", "owned-probe", retired | proof | {"network_lo_only", "rootful_readability"},
          memory=args.memory_bytes, cleanup="retired")
    lifecycle = retired | proof | {"argv_receipt"}
    for repeat in range(1 if args.serial_batch else 3):
        stage("L1", f"serial-{repeat + 1}", lifecycle | {"network_lo_only"},
              memory=args.memory_bytes, cleanup="retired")
    for case, checks in (
        ("missing_caps", {"refused_before_create"}),
        ("labelled_foreign", {"foreign_refused", "foreign_preserved", "plant_removed", "w0"}),
        ("unlabelled_foreign", {"foreign_refused", "foreign_preserved", "plant_removed", "w0"}),
        ("image_volume", {"refused_before_create"}),
        ("w0_planted_residual", {"plant_detected", "plant_removed", "w0"}),
    ):
        stage("L2", case, checks, memory=None if case == "missing_caps" else args.memory_bytes)
    if args.serial_batch:
        stage("L2", "none-no-egress", lifecycle | {"network_lo_only", "none_no_egress"},
              memory=args.memory_bytes, cleanup="retired")
        stage("L2", "default-bridge", lifecycle | {"default_bridge", "egress"},
              memory=args.memory_bytes, network="", cleanup="retired")
    for boundary, outcome in CRASH_OUTCOMES.items():
        stage("L3", boundary, {"crash_boundary_witnessed", "recovery_fenced", "w0", "ledger_release"},
              memory=args.memory_bytes, boundary=boundary, cleanup=outcome)
    if args.serial_batch:
        for repeat in range(args.serial_batch):
            stage("L4", f"timed-{repeat + 1}", lifecycle | {"network_lo_only"},
                  memory=args.memory_bytes, cleanup="retired")
        append_receipt(log, {"phase": "L5", "final_audit": final_audit(args, env, initial, platform, plant_ids)})
        return None
    stage("L4", "default-bridge", lifecycle | {"default_bridge", "egress"}, memory=args.memory_bytes,
          network="", cleanup="retired")
    sustainable = None
    for profiles in range(2, args.concurrency_ceiling + 1):
        for repeat in range(1, 4):
            if not stage("L5", f"profiles-{profiles}-round-{repeat}", lifecycle | {
                "network_lo_only", "medicion_c01", "medicion_c03", "no_oom", "distinct_profiles"
            }, profiles=profiles, memory=args.memory_bytes, cleanup="retired"):
                return sustainable
        sustainable = profiles
    return sustainable


def fixture_telemetry(path):
    pressure = "avg10=0.00 avg60=0.00 avg300=0.00 total=0"
    path.write_text(json.dumps({
        "schema": "admission_telemetry_snapshot/v0.2", "captured_mono_ns": 0, "host_arch": "aarch64",
        "meminfo_raw": "MemTotal: 104857600 kB\nMemAvailable: 83886080 kB\n",
        "psi_memory_raw": f"some {pressure}\nfull {pressure}\n",
        "psi_cpu_raw": "", "psi_io_raw": "", "scope": None,
    }))
    path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--driver", required=True, type=executable)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--docker", type=executable)
    parser.add_argument("--image")
    parser.add_argument("--volume-image")
    parser.add_argument("--egress-url")
    parser.add_argument("--ledger-root", type=Path)
    parser.add_argument("--memory-bytes", type=int, default=2 << 30)
    parser.add_argument("--pids", type=int, default=64)
    parser.add_argument("--pid-budget", required=True, type=int)
    schedule = parser.add_mutually_exclusive_group(required=True)
    schedule.add_argument("--concurrency-ceiling", type=int)
    schedule.add_argument("--serial-batch", type=int)
    args = parser.parse_args()
    if not (1 <= args.memory_bytes <= MEMORY_MAX and 1 <= args.pids <= args.pid_budget < 1 << 53
            and (args.serial_batch is not None and args.serial_batch >= 1
                 or args.concurrency_ceiling is not None and args.concurrency_ceiling >= 2)):
        parser.error("invalid resource or schedule bounds")
    if args.live and not (
        args.docker and args.ledger_root and
        all(re.fullmatch(r"sha256:[0-9a-f]{64}", image or "") for image in (args.image, args.volume_image)) and args.egress_url
    ):
        parser.error("live mode requires a local Docker CLI, image IDs, shared ledger root and egress endpoint")
    if args.offline and any((args.docker, args.image, args.volume_image, args.egress_url, args.ledger_root)):
        parser.error("offline mode installs its own disposable CLI and fixtures")
    args.output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    output = args.output_dir.absolute()
    require(output.resolve(strict=True) == output and output.stat().st_uid == os.getuid()
            and output.stat().st_mode & 0o777 == 0o700, "output directory must be canonical and private")
    run_id = secrets.token_hex(16)
    out = output / f"qualification-{run_id}.jsonl"
    run_root = output / f"run-{run_id}"
    run_root.mkdir(mode=0o700)
    for name in ("profiles", "docker-config"):
        (run_root / name).mkdir(mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "DOCKER_CONFIG": str(run_root / "docker-config"), "DOCKER_HOST": LOCAL_DOCKER[1]}
    if args.offline:
        args.docker = str(install_disposable_cli(run_root))
        args.ledger_root = run_root / "ledger"
        args.ledger_root.mkdir(mode=0o700)
        args.image, args.volume_image = ("sha256:" + byte * 64 for byte in ("2", "3"))
        args.egress_url = "http://198.51.100.1/"
        fake = run_root / "fake"
        fake.mkdir(mode=0o700)
        telemetry = run_root / "telemetry.json"
        fixture_telemetry(telemetry)
        env.update(MV_DOCKER_FAKE_STATE=str(fake), MV_U13_FAKE_STATE=str(fake), MV_U13_OFFLINE_TELEMETRY=str(telemetry))
    env.update({f"MV_U13_{key}": value for key, value in {
        "MODE": "offline" if args.offline else "live", "ROOT": str(run_root), "DOCKER": args.docker,
        "IMAGE": args.image, "VOLUME_IMAGE": args.volume_image, "EGRESS_URL": args.egress_url,
        "PID_BUDGET": str(args.pid_budget), "LEDGER_ROOT": str(args.ledger_root), "LEDGER_SCRIPT": str(ROOT / "tools/docker_capsule_ledger.py"),
        "WITNESS": str(ROOT / "tools/l3/w0-docker-witness/cleanup_witness.py"),
    }.items()})
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as log:
        try:
            sustainable = qualify(args, env, log, run_id)
        except (Stop, OSError, ValueError, subprocess.SubprocessError, KeyError, IndexError) as exc:
            append_receipt(log, {"qualification_id": run_id, "status": "stopped", "reason": str(exc)})
            print(out)
            return 1
        append_receipt(log, {"qualification_id": run_id, "status": "complete", "sustainable_concurrency": sustainable})
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
