#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
export CUDA_VISIBLE_DEVICES='' NVIDIA_VISIBLE_DEVICES=none OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY

refuse() {
  printf '{"reason":"%s","retry_when":"%s","next_command":"%s"}\n' "$1" "$2" "$3" >&2
  exit 2
}

lane="$(cd -- "$(dirname -- "$0")" && pwd -P)"
product=${STUDIO_LOOK_DIR:-/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio/look}
mode=${1:-}
case "$mode" in
  positive|negative) ;;
  *) refuse invalid_mode 'Use positive or negative' './check.sh positive' ;;
esac

if [[ ${2:-} == scoped ]]; then
  cg=/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)
  if [[ $(<"$cg/memory.high") != 6442450944 || $(<"$cg/memory.max") != 8589934592 ||
        $(<"$cg/memory.swap.max") != 0 || $(awk '/^Cpus_allowed_list:/{print $2}' /proc/self/status) != 0-15 ||
        $(ps -o ni= -p "$$" | tr -d ' ') != 15 ]]; then
    refuse incorrect_scope 'Enter the requested scope with CPU affinity and niceness' "./check.sh $mode"
  fi
  printf '%s\n' '{"memory_high_bytes":6442450944,"memory_max_bytes":8589934592,"memory_swap_max_bytes":0,"cpu_affinity":"0-15","niceness":15}'
  export TMPDIR="$3"
  cd -- "$product" || refuse product_unavailable 'Set STUDIO_LOOK_DIR to the LOOK component' "./check.sh $mode"
  if [[ $mode == positive ]]; then
    if ! PYTHONPATH="$product" python3 -B -m unittest discover -s tests -v; then
      refuse positive_test_failed 'Correct the failed fixture or build' './check.sh positive'
    fi
  else
    if ! PYTHONPATH="$product:$product/tests" python3 -B -m unittest -v test_look.NegativeTests; then
      refuse negative_control_failed 'Restore the intended rejection' './check.sh negative'
    fi
    : > "$TMPDIR/negative.ok"
    printf '%s\n' '{"reason":"expected_gate_rejections_observed","retry_when":"Use a conforming input to obtain admission","next_command":"./check.sh positive"}'
    exit 1
  fi
  exit 0
fi

localtime=$(TZ=Europe/Madrid date +%H%M)
if (( 10#$localtime >= 10 && 10#$localtime < 845 )); then
  refuse night_heavy_job_window 'After 08:45 Europe/Madrid' "./check.sh $mode"
fi

if ! python3 -B - <<'PY'
import json
import os
from pathlib import Path
import sys

gib = 1024 ** 3
cap = 8 * gib
available = next(int(line.split()[1]) * 1024 for line in Path("/proc/meminfo").read_text().splitlines()
                 if line.startswith("MemAvailable:"))
reservations = []
for parent, dirs, _ in os.walk("/sys/fs/cgroup"):
    for name in dirs:
        if not name.endswith(".scope"):
            continue
        scope = Path(parent) / name
        try:
            if (scope / "memory.max").read_text().strip() != str(cap):
                continue
            use = int((scope / "memory.current").read_text())
        except FileNotFoundError:
            continue
        if use >= 256 * 1024 ** 2:
            reservations.append(max(0, cap - use))
headroom = available - sum(reservations) - cap
print(json.dumps({"mem_available_bytes": available, "active_8g_reservations_bytes": sum(reservations),
                  "reserved_for_run_bytes": cap, "headroom_bytes": headroom,
                  "threshold_bytes": 20 * gib}, sort_keys=True))
sys.exit(0 if headroom >= 20 * gib else 2)
PY
then
  refuse ram_admission 'Projected headroom reaches 20 GiB' "./check.sh $mode"
fi

test_work=$(mktemp -d -- "$lane/.test.XXXXXXXX")
trap 'rm -f -- "$test_work/negative.ok"; rmdir -- "$test_work" 2>/dev/null || true' EXIT
inherited_nice=$(ps -o ni= -p "$$" | tr -d ' ')
nice_delta=$((15 - inherited_nice))
if (( nice_delta < 0 )); then
  refuse niceness_inherited_above_target 'Use a caller niceness at most 15' "./check.sh $mode"
fi
set +e
systemd-run --user --scope --quiet -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  nice -n "$nice_delta" taskset -c 0-15 "$lane/check.sh" "$mode" scoped "$test_work"
rc=$?
set -e
if [[ $mode == positive && $rc == 0 ]]; then
  exit 0
fi
if [[ $mode == negative && $rc == 1 && -f $test_work/negative.ok ]]; then
  exit 1
fi
refuse scope_or_test_failed 'Inspect the preceding scope and fixture output' "./check.sh $mode"
