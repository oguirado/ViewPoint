#!/usr/bin/env bash
set -u -o pipefail

lane=$(cd -- "$(dirname -- "$0")" && pwd -P) || exit 2
studio=/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export CUDA_VISIBLE_DEVICES='' NVIDIA_VISIBLE_DEVICES=none LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe EGL_PLATFORM=surfaceless MESA_SHADER_CACHE_DISABLE=true
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 LP_NUM_THREADS=4
unset DISPLAY WAYLAND_DISPLAY MOTION_SCENE_SCOPED_NICE
mkdir -p "$lane/evidence" "$lane/tmp" || exit 2
export TMPDIR="$lane/tmp" XDG_CACHE_HOME="$lane/tmp"

error() {
    printf '%s\n' '{"reason":"gate_error","retry_when":"the failed gate receipt is resolved","next_command":["./check.sh","positive"]}' >&2
    exit 2
}

record() {
    local name=$1 rc
    shift
    "$@" > "$lane/evidence/$name.log" 2>&1
    rc=$?
    python3 -B -c 'import json, os, sys; print(json.dumps({"cwd":os.getcwd(), "argv":sys.argv[2:], "rc":int(sys.argv[1])}))' \
        "$rc" "$@" > "$lane/evidence/$name.command.json" || exit 2
    return "$rc"
}

admit() {
    record "$1-admission" python3 -B - "$2" <<'PY'
from datetime import datetime, time
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

gib = 1 << 30
cap = int(sys.argv[1]) * gib
now = datetime.now(ZoneInfo("Europe/Madrid")).time()
if time(0, 10) <= now < time(8, 45):
    raise SystemExit("quiet_hours")
scopes = {}
if cap == 8 * gib:
    for group in sorted(Path("/sys/fs/cgroup").rglob("*.scope")):
        try:
            if (group / "memory.max").read_text().strip() == str(cap):
                scopes[str(group)] = int((group / "memory.current").read_text())
        except FileNotFoundError:
            continue
available = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))) * 1024
reserved = sum(cap - used if cap // 32 <= used < cap else used if used < cap // 32 else 0
               for used in scopes.values())
headroom = available - reserved - cap
print(json.dumps({"available_bytes": available, "live_8g_scopes_bytes": scopes,
                  "reserve_bytes": reserved, "requested_bytes": cap, "headroom_bytes": headroom}))
if headroom < 20 * gib:
    raise SystemExit("insufficient_ram_headroom")
PY
}

observe_scope() {
    record "$1-scope" python3 -B - "$2" <<'PY'
import json
import os
from pathlib import Path
import sys

path, = (line[3:] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::"))
group = Path("/sys/fs/cgroup") / path.lstrip("/")
gib = 1 << 30
expected = {"memory.high": 6 * gib, "memory.max": int(sys.argv[1]) * gib, "memory.swap.max": 0}
limits = {key: int((group / key).read_text()) for key in expected}
cpus = sorted(os.sched_getaffinity(0))
print(json.dumps({"cgroup": path, "limits_bytes": limits, "cpus": cpus, "nice": os.nice(0)}))
if group.suffix != ".scope" or limits != expected or cpus != list(range(16)):
    raise SystemExit("unexpected_gate_scope")
PY
}

checkpoint() {
    python3 -B - <<'PY'
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

now = datetime.now(ZoneInfo("Europe/Madrid")).time()
available = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))) * 1024
if available < 20 * (1 << 30) or time(0, 10) <= now < time(8, 45):
    raise SystemExit("resource_checkpoint_hold")
PY
}

run_scoped() {
    local name=$1 cap=$2 priority
    shift 2
    admit "$name" "$cap" || return 2
    priority=$(python3 -B -c 'import os; print(max(0, 15 - os.nice(0)))') || return 2
    record "$name-launch" systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p MemoryHigh=6G -p "MemoryMax=${cap}G" -p MemorySwapMax=0 -- \
        nice -n "$priority" taskset -c 0-15 "$lane/check.sh" "$@"
}

case ${1:-} in
    positive)
        run_scoped positive 16 _motion || error
        ;;
    matrix)
        failed=0
        run_scoped inside 8 _suites inside 8 || failed=1
        run_scoped outside 16 _suites outside 16 || failed=1
        [[ $failed == 0 ]] || error
        ;;
    negative)
        run_scoped negative 16 _refusal
        rc=$?
        [[ $rc == 1 ]] || error
        cat "$lane/evidence/negative-production-cli.log" || error
        exit 1
        ;;
    _motion)
        observe_scope positive 16 || error
        checkpoint || error
        cd "$studio/motion_scene" || error
        record positive-motion_scene python3 -B -m unittest discover -s tests || error
        rg -q '^Ran [1-9][0-9]* tests? in ' "$lane/evidence/positive-motion_scene.log" || error
        rg -qx 'OK' "$lane/evidence/positive-motion_scene.log" || error
        ;;
    _suites)
        mode=$2 cap=$3
        observe_scope "$mode" "$cap" || error
        export VP_EPISODE_MEMORY_MAX="${cap}G"
        failed=0
        components=(look rig motion_scene production)
        if [[ $mode == outside ]]; then
            components=(rig look motion_scene production)
        fi
        for component in "${components[@]}"; do
            checkpoint || error
            if [[ $mode == outside && $component == rig ]]; then
                # The synth test opens its own 8 GiB scope when the suite runs outside one.
                for attempt in {1..12}; do
                    admit outside-rig-child 8 && break
                    (( attempt < 12 )) || break
                    sleep 10
                done
            fi
            (cd "$studio/$component" && record "$mode-$component" python3 -B -m unittest discover -s tests)
            rc=$?
            log="$lane/evidence/$mode-$component.log"
            rg -q '^Ran [1-9][0-9]* tests? in ' "$log" || failed=1
            if [[ $mode == outside && $component == rig ]]; then
                [[ $rc == 1 ]] && rg -qx 'FAILED \(errors=1\)' "$log" \
                    && rg -q '^ERROR: test_oracle_compares_explicit_native_scene_inputs ' "$log" \
                    && rg -q 'effective_scope_mismatch' "$log" || failed=1
            else
                [[ $rc == 0 ]] && rg -qx 'OK' "$log" || failed=1
            fi
        done
        if [[ $mode == inside ]]; then
            checkpoint || error
            export MOTION_SCENE_SCOPED_NICE
            MOTION_SCENE_SCOPED_NICE=$(python3 -B -c 'import os; print(os.nice(0))') || error
            smoke=$(mktemp -d "$TMPDIR/smoke.XXXXXXXX") || error
            record inside-production-cli python3 -B "$studio/motion_scene/motion_scene.py" \
                layout --output "$smoke/set" || failed=1
            [[ -s $smoke/set/SET.json && -s $smoke/set/set.blend ]] || failed=1
            rm -rf -- "$smoke" || error
        fi
        [[ $failed == 0 ]] || error
        ;;
    _refusal)
        observe_scope negative 16 || error
        export MOTION_SCENE_SCOPED_NICE
        MOTION_SCENE_SCOPED_NICE=$(python3 -B -c 'import os; print(os.nice(0))') || error
        dest=$(mktemp -d "$TMPDIR/refusal.XXXXXXXX") || error
        record negative-production-cli python3 -B "$studio/motion_scene/motion_scene.py" \
            layout --output "$dest/refused"
        rc=$?
        rmdir -- "$dest" || error
        [[ $rc == 1 ]] || error
        python3 -B - "$lane/evidence/negative-production-cli.log" "$dest/refused" <<'PY' || error
import json
from pathlib import Path
import sys

actual = json.loads(Path(sys.argv[1]).read_text())
expected = {"reason": "effective_scope_mismatch", "retry_when": "the inputs have been corrected",
            "next_command": ["motion_scene.py", "layout", "--output", sys.argv[2]]}
if actual != expected:
    raise SystemExit("unexpected_refusal")
PY
        exit 1
        ;;
    *) error ;;
esac
