#!/usr/bin/env bash
# Offline teardown checks only. The managed runtime launcher is a Stage 1 deliverable.
set -euo pipefail
if [[ $# != 3 || $1 != --self-test || $2 != --campaign-root || -z $3 ]]; then
  printf '%s\n' 'Usage: safe_run.sh --self-test --campaign-root PATH (offline)' >&2
  exit 5
fi
if [[ ${DISPLAY+x} || ${WAYLAND_DISPLAY+x} || ${XAUTHORITY+x} ]]; then
  printf '%s\n' 'Ambient display environment refused' >&2
  exit 5
fi
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec python3 -B verify_design_pack.py --test-teardown "$2" "$3"
