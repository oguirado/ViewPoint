#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -u
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
export CUDA_VISIBLE_DEVICES= NVIDIA_VISIBLE_DEVICES=none OPENBLAS_NUM_THREADS=1
unset DISPLAY WAYLAND_DISPLAY
lane=$(cd -- "$(dirname -- "$0")" && pwd -P)
rig=${RIG_ROOT:-/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio/rig}

refusal() {
    python3 -B - "$1" "$2" "$lane/check.sh" "${3:-positive}" <<'PY'
import json
import sys
print(json.dumps(dict(reason=sys.argv[1], retry_when=sys.argv[2], next_command=sys.argv[3:])))
PY
}

mode=${1:-}
if [[ ( "$mode" != positive && "$mode" != negative ) || $# -gt 2 || ( $# == 2 && "$2" != --scoped ) ]]; then
    refusal invalid_mode 'Use positive or negative.'
    exit 2
fi
if [[ ! -f "$rig/cli.py" || ! -d "$rig/tests" ]]; then
    refusal rig_root_missing 'Set RIG_ROOT to the product rig component.'
    exit 2
fi

if [[ ${2:-} != --scoped ]]; then
    python3 -B - "$lane/check.sh" "$mode" <<'PY'
from datetime import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

def main():
    now = datetime.now(ZoneInfo("Europe/Madrid"))
    if (0, 10) <= (now.hour, now.minute) < (8, 45):
        raise ValueError("night_lease_window")
    gib = 2**30
    cap = 8 * gib
    scopes = {}
    for scope in Path("/sys/fs/cgroup").rglob("*.scope"):
        try:
            if (scope / "memory.max").read_text().strip() == str(cap):
                scopes[str(scope)] = int((scope / "memory.current").read_text())
        except FileNotFoundError:
            continue
    available = int(next(line for line in Path("/proc/meminfo").read_text().splitlines()
                         if line.startswith("MemAvailable:")).split()[1]) * 1024
    reserved = sum(max(0, cap - use) if use >= gib // 4 else use for use in scopes.values())
    headroom = available - reserved - cap
    print(json.dumps({"admission": {"available_bytes": available, "live_scopes_bytes": scopes,
                 "reservation_bytes": reserved, "new_scope_bytes": cap, "headroom_bytes": headroom}}, sort_keys=True))
    if headroom < 20 * gib:
        raise ValueError("ram_admission_hold")

try:
    main()
except (OSError, ValueError, StopIteration) as error:
    print(json.dumps({"reason": str(error), "retry_when": "Outside the night lease with at least 20 GiB projected headroom.",
                      "next_command": sys.argv[1:]}, sort_keys=True))
    sys.exit(2)
PY
    [[ $? == 0 ]] || exit 2
    systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
        nice -n 15 taskset -c 0-15 bash "$lane/check.sh" "$mode" --scoped
    rc=$?
    if [[ $rc == 0 && "$mode" == positive ]]; then exit 0; fi
    if [[ $rc == 1 && "$mode" == negative ]]; then exit 1; fi
    refusal scope_or_gate_error 'Resolve the scoped command failure.' "$mode"
    exit 2
fi

python3 -B - <<'PY'
import json
import os
from pathlib import Path

gib = 2**30
group = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().removeprefix("0::/")
caps = {name: (group / name).read_text().strip() for name in ("memory.high", "memory.max", "memory.swap.max")}
assert group.name.endswith(".scope") and caps == {"memory.high": str(6*gib), "memory.max": str(8*gib),
                                                   "memory.swap.max": "0"}, caps
assert os.sched_getaffinity(0) == set(range(16)), os.sched_getaffinity(0)
available = int(next(line for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:")).split()[1]) * 1024
assert available >= 20*gib, available
print(json.dumps({"scope": {"unit": group.name, "limits": caps, "cpu_affinity": "0-15",
                            "nice": os.nice(0), "checkpoint_available_bytes": available}}, sort_keys=True))
PY
if [[ $? != 0 ]]; then
    refusal scope_unverified 'Use the verified test scope with sufficient memory.' "$mode"
    exit 2
fi
scratch=$(mktemp -d -- "$lane/.gate-XXXXXXXX") || exit 2
trap 'rm -rf -- "$scratch"' EXIT
export TMPDIR="$scratch" XDG_CONFIG_HOME="$scratch" XDG_CACHE_HOME="$scratch" BLENDER_USER_CONFIG="$scratch"
cd -- "$rig" || exit 2

if [[ "$mode" == positive ]]; then
    python3 -B -m unittest discover -v -s tests
    [[ $? == 0 ]] || exit 2
    exit 0
fi

python3 -B - "$scratch" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, "tests")
from test_rig import pose_sample

work = Path(sys.argv[1])
fixture = work / "deformed.npz"
report = work / "rigidity.json"
pose_sample(fixture, reject=True)
cmd = [sys.executable, "-B", "cli.py", "rigidity", "--poses", str(fixture), "--out", str(report)]
child = subprocess.run(cmd, env=os.environ, capture_output=True, text=True, check=False)
try:
    refusal = json.loads(child.stdout)
    observed = json.loads(report.read_text())
    assert child.returncode == 1 and refusal["reason"] == "rigidity_exceeded"
    assert set(refusal) == {"reason", "retry_when", "next_command"}
    assert observed["status"] == "HOLD" and len(observed["failures"]) == 1
    assert observed["failures"][0]["part"] == "0" and observed["failures"][0]["pose"] == "move"
except (OSError, ValueError, KeyError, AssertionError) as error:
    print(json.dumps({"error": str(error), "stdout": child.stdout, "stderr": child.stderr, "rc": child.returncode}))
    sys.exit(2)
print(json.dumps({"status": "REJECTED_AS_EXPECTED", "rc": child.returncode,
                  "refusal": refusal["reason"], "observed": observed}, sort_keys=True))
sys.exit(1)
PY
rc=$?
if [[ $rc == 1 ]]; then exit 1; fi
exit 2
