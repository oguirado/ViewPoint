#!/usr/bin/env bash
set -euo pipefail

evidence=$(realpath -e -- "${1:?pass the evidence directory}")
test -d "$evidence"
cd -- "$(dirname -- "$0")/.."
exec systemd-run --user --scope -p AllowedCPUs=0-4,10-14 -p MemoryHigh=6G \
  -p MemoryMax=8G -p MemorySwapMax=0 unshare -Urpf --mount-proc \
  env -u DISPLAY -u WAYLAND_DISPLAY WENDER_G05_EVIDENCE="$evidence" PYTHONDONTWRITEBYTECODE=1 \
  python3 -m unittest tests.test_scaler_g05
