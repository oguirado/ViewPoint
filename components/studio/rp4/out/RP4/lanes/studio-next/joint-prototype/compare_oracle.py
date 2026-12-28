#!/usr/bin/env python3
"""Replay the registered independent comparator in a lane-local scratch copy."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
ORACLE = ROOT.parent / "pose-oracle"
ORACLE_MANIFEST = ORACLE / "MANIFEST.json"
BASELINE = ROOT.parent / "hero-take/evidence/round3/current-rig"
INCUMBENT = ROOT.parent / "incumbent/frozen/takes/run-mck55gvf/rig/template-rig.glb"
ENV = {**os.environ, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC",
       "PYTHONDONTWRITEBYTECODE": "1", "CUDA_VISIBLE_DEVICES": "",
       "NVIDIA_VISIBLE_DEVICES": "none"}


def read(path):
    return json.loads(path.read_text())


def pin(path):
    with path.open("rb") as stream:
        return {"path": str(path), "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
                "bytes": path.stat().st_size}


def save(path, value):
    target = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    target.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    target.replace(path)


def compare(candidate, out, subset):
    out.mkdir(parents=True, exist_ok=True)
    pins = [pin(ORACLE_MANIFEST), pin(INCUMBENT), pin(candidate)]
    manifest = read(ORACLE_MANIFEST)
    old = read(BASELINE / "command.json")
    historical = {row["path"]: row["sha256"] for row in old["inputs"]}
    if manifest["unit"] != "SN-C-ORACLE" or any(historical.get(p["path"]) != p["sha256"] for p in pins[:2]):
        raise ValueError("oracle_or_incumbent_pin_changed")
    files = {row["path"]: row for row in manifest["files"]}

    def source(name):
        path = (ORACLE / name).resolve(strict=True)
        actual = pin(path)
        if (not path.is_relative_to(ORACLE) or actual["sha256"] != files[name]["sha256"]
                or historical.get(str(path)) != actual["sha256"]):
            raise ValueError(f"registered_oracle_input_changed:{name}")
        pins.append(actual)
        return path

    reference = source("fixtures/registration.incumbent.json")
    contract = source("fixtures/contract.json")
    cameras = source("fixtures/cameras.sampled.json")
    incumbent_map = source("fixtures/joints.incumbent.json")
    candidate_map = read(source("fixtures/joints.candidate.json"))
    candidate_map["asset"]["file_sha256"] = pins[2]["sha256"]
    map_file = out / "candidate-map.json"
    save(map_file, candidate_map)
    roster = read(source("fixtures/selection.json"))["poses"]
    poses = []
    for row in roster:
        path = source(row["path"])
        if row["sha256"] != pins[-1]["sha256"] or row["pose_id"] != read(path)["pose_id"]:
            raise ValueError("registered_pose_changed")
        if not subset or row["pose_id"] in subset:
            poses.append(path)
    registered = [read(path)["pose_id"] for path in poses]
    if len(registered) != (len(subset) if subset else 20) or len(set(registered)) != len(registered):
        raise ValueError("registered_pose_roster_invalid")
    modules = [name for name in files if name.endswith(".py")
               and Path(name).parent.as_posix() in ("blender", "pose_oracle")]
    env = {key: value for key, value in ENV.items()
           if key not in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "POSE_ORACLE_ADMISSION")}
    with tempfile.TemporaryDirectory(prefix=".oracle-", dir=out) as tmp:
        work = Path(tmp)
        for name in ["oracle", *sorted(modules)]:
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source(name), path)
            if pin(path)["sha256"] != files[name]["sha256"]:
                raise ValueError(f"oracle_copy_changed:{name}")
        oracle = runpy.run_path(str(work / "pose_oracle/common.py"))
        command = [sys.executable, "-IB", str(work / "oracle"), "compare",
                   "--candidate", str(candidate), "--candidate-map", str(map_file),
                   "--incumbent", str(INCUMBENT), "--incumbent-map", str(incumbent_map),
                   "--contract", str(contract), "--cameras", str(cameras),
                   "--poses", ",".join(map(str, poses)), "--reference", str(reference),
                   "--jobs", "4", "--out", str(out / "compare.json")]
        deadline = time.monotonic() + 7200
        with (out / "admission.jsonl").open("a") as journal:
            while True:
                sample = oracle["ram_admission"]()
                reason = "toro_lease_window" if oracle["toro_window"]() else (
                    "ram_admission_hold" if sample["projected_headroom_bytes"] < oracle["MIN_HEADROOM"] else None)
                print(json.dumps({**sample, "event": reason or "admitted"}), file=journal, flush=True)
                if not reason:
                    result = subprocess.run(command, env=env, cwd=work, capture_output=True, text=True)
                    refusal = json.loads(result.stdout) if result.returncode == 2 and result.stdout else {}
                    reason = refusal.get("reason")
                    if reason not in ("toro_lease_window", "ram_admission_hold", "ram_checkpoint_hold"):
                        break
                remain = deadline - time.monotonic()
                if remain <= 0:
                    raise RuntimeError(f"admission_wait_expired:{reason}")
                time.sleep(min(30, remain))
    if any(pin(Path(entry["path"])) != entry for entry in pins):
        raise ValueError("input_changed_during_comparison")
    save(out / "command.json", {"measurement_tag": "[MEASURED]", "argv": command,
                               "replay_argv": [sys.executable, "-IB", __file__, *sys.argv[1:]],
                               "rc": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
                               "inputs": pins, "admission_sample_before_launch": sample})
    if result.returncode in (0, 1):
        report = read(out / "compare.json")
        if (report["matched"] is not True or report["matched_motion"] is not True
                or report["candidate"]["file_sha256"] != pins[2]["sha256"]
                or report["incumbent"]["file_sha256"] != pins[1]["sha256"]
                or [row["pose_id"] for row in report["poses"]] != registered
                or report["candidate"]["verdict"] != {0: "PASS", 1: "REJECT"}[result.returncode]):
            raise ValueError("comparison_binding_unverified")
        for role, sha in report["measurement_sha256"].items():
            if pin(out / f"compare.{role}.json")["sha256"] != sha:
                raise ValueError(f"measurement_pin_changed:{role}")
    print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    return result.returncode if result.returncode in (0, 1) else 2


def main():
    try:
        candidate = Path(sys.argv[1]).resolve(strict=True)
        out = Path(sys.argv[2]).resolve()
        if not out.is_relative_to(ROOT / "evidence"):
            raise ValueError("output_outside_evidence")
        return compare(candidate, out, sys.argv[3:])
    except (OSError, RuntimeError, ValueError, KeyError, IndexError) as error:
        print(json.dumps({"reason": str(error), "retry_when": "after the reported precondition passes",
                          "next_command": [sys.executable, "-IB", __file__, *sys.argv[1:]]}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
