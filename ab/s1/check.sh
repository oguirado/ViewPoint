#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$here/../.." && pwd)
case "${1:-}" in
    positive|gate-det-16g|cpu-denoise|exact-reopen-gpu|silent-config) [[ $# == 1 ]] || exit 2 ;;
    *) echo 'Usage: ab/s1/check.sh positive | gate-det-16g | cpu-denoise | exact-reopen-gpu | silent-config' >&2; exit 2 ;;
esac
available=$(awk '/^MemAvailable:/ && $3 == "kB" {print $2}' /proc/meminfo)
if [[ ! $available =~ ^[0-9]+$ ]] || (( available < 20 * 1024 * 1024 )); then
    echo 'HOLD_ADMISSION' >&2
    exit 3
fi
runtime="$repo/components/studio/production/lib/viewpoint-studio"
export PYTHONPATH="$runtime:$repo/components/blender-visual-qa:$repo/components/studio/motion_scene"
export PYTHONDONTWRITEBYTECODE=1
scope=(systemd-run --user --scope --quiet --collect --expand-environment=no -p MemoryHigh=6G -p MemoryMax=8G
       -p MemorySwapMax=0 -- taskset -c 0-15)
if [[ $1 == positive ]]; then
    "${scope[@]}" /usr/bin/python3 -B -m unittest discover -s "$repo/components/studio/production/tests" -p test_prodgpu.py
    (
        cd "$repo"
        "${scope[@]}" /usr/bin/python3 -B -m unittest \
            components.blender-visual-qa.tests.test_drive.LaunchTests.test_production_receipt_rejects_changed_device_metadata \
            components.studio.motion_scene.tests.test_motion_scene.MotionSceneTests.test_run_binds_gpu_invocation_separately_from_plan_bytes
    )
fi
"${scope[@]}" /usr/bin/python3 -B "$here/check.py" "$1"
