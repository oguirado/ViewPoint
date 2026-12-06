#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
case ${1:-} in
    reference|calibrate|takes|screening|blind|verify) worker=$1; shift ;;
    *) printf '%s\n' 'Usage: run.sh {reference|calibrate|takes|screening|blind|verify} [args...]' >&2; exit 2 ;;
esac
if ! awk '/^MemAvailable:/ && $3 == "kB" && $2 >= 20*1024*1024 {ok=1} END{exit !ok}' /proc/meminfo; then
    printf '%s\n' HOLD_ADMISSION
    exit 1
fi
mkdir -p -m 700 -- "$here/runs"
exec systemd-run --user --scope --quiet --collect --expand-environment=no \
    -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
    taskset -c 0-15 env -u DISPLAY -u WAYLAND_DISPLAY -u OMP_NUM_THREADS \
    TMPDIR="$here/runs" OPENBLAS_NUM_THREADS=1 /usr/bin/python3 -B "$here/$worker.py" "$@"
