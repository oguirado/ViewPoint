#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
available=$(awk '/^MemAvailable:/ && $3 == "kB" {print $2}' /proc/meminfo)
if [[ ! $available =~ ^[0-9]+$ ]] || (( available < 20 * 1024 * 1024 )); then
    echo HOLD_ADMISSION >&2
    exit 3
fi
unset DISPLAY WAYLAND_DISPLAY
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
exec systemd-run --user --scope --quiet --collect --expand-environment=no \
    -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
    taskset -c 0-15 timeout --kill-after=5s 1430s python3 -B "$here/evaluate.py" "$@"
