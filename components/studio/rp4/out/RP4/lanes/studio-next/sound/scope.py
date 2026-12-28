#!/usr/bin/env python3
"""Admit the lane's CPU jobs and record the configured systemd scope."""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
GIB = 1024**3
FLOOR = 20 * GIB
CAP = 8 * GIB
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC",
           TMPDIR=str(ROOT), OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
           PYTHONDONTWRITEBYTECODE="1")


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def mem_available():
    with open("/proc/meminfo", encoding="ascii") as info:
        for line in info:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    raise RuntimeError("MemAvailable is AUSENTE")


def checkpoint():
    available = mem_available()
    if available < FLOOR:
        raise RuntimeError(f"RAM checkpoint has {available} bytes, below the 20 GiB floor")
    return available


def systemctl(*args):
    return subprocess.check_output(["systemctl", "--user", *args], env=ENV, text=True)


def admission():
    local = datetime.now(ZoneInfo("Europe/Madrid")).strftime("%H:%M")
    if "00:10" <= local < "08:45":
        raise RuntimeError("Toro lease window active")
    rows = systemctl("list-units", "--type=scope", "--state=running", "--no-legend", "--plain")
    scopes = [row.split()[0] for row in rows.splitlines() if row.strip()]
    running = []
    if scopes:
        props = systemctl("show", "-p", "Id", "-p", "MemoryMax", "-p", "MemoryCurrent", "--", *scopes)
        for block in props.strip().split("\n\n"):
            fields = dict(line.split("=", 1) for line in block.splitlines())
            if fields.get("MemoryMax") == str(CAP):
                used = int(fields["MemoryCurrent"])
                held = max(0, CAP - used) if used >= 256 * 1024**2 else 0
                running.append(dict(scope=fields["Id"], current_bytes=used, held_bytes=held))
    available = checkpoint()
    held = sum(scope["held_bytes"] for scope in running)
    headroom = available - held - CAP
    result = dict(local_time=local, mem_available_bytes=available, live_8g_scopes=running,
                  outstanding_reservations_bytes=held, new_scope_cap_bytes=CAP,
                  projected_headroom_bytes=headroom, projected_headroom_gib=round(headroom / GIB, 3))
    if headroom < FLOOR:
        raise RuntimeError(f"Projected RAM headroom {result['projected_headroom_gib']} GiB below floor")
    return result


def refusal(error, command):
    print(json.dumps(dict(reason=str(error), retry_when="after resolving the stated failure, "
                          "outside the Toro lease window and with sufficient RAM",
                          next_command=command)), file=sys.stderr)


def main():
    label, *command = sys.argv[1:]
    if label not in {"contacts", "build", "positive", "negative"} or not command:
        raise ValueError("Expected a scope label and a command")
    EVIDENCE.mkdir(exist_ok=True)
    receipt = admission()
    launch = ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryHigh=6G",
              "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0",
              "nice", "-n", "15", "taskset", "-c", "0-15", *command]
    gate = EVIDENCE / f"check-{label}.json"
    old_stamp = gate.stat().st_mtime_ns if gate.exists() else None
    completed = subprocess.run(launch, cwd=ROOT, env=ENV, check=False)
    rc = completed.returncode
    if label in {"positive", "negative"}:
        fresh = gate.exists() and gate.stat().st_mtime_ns != old_stamp
        if not fresh or json.loads(gate.read_text(encoding="utf-8"))["rc"] != rc:
            rc = 2
    elif rc != 0:
        rc = 2
    rc = rc if rc in (0, 1) else 2
    receipt.update(command=launch, rc=rc, systemd_rc=completed.returncode)
    save(EVIDENCE / f"scope-{label}.json", receipt)
    return rc


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        refusal(error, ["python3", "-B", "scope.py", *sys.argv[1:]])
        sys.exit(2)
