#!/usr/bin/env bash
set -euo pipefail
cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
if [[ ! -x ./stop-camera/check.sh ]]; then
    printf '%s\n' '{"reason":"stop_camera_gate_unavailable","retry_when":"the STOP camera gate is executable","next_command":["./check.sh","positive"]}'
    exit 2
fi
exec ./stop-camera/check.sh "$@"
