#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
if [[ ${1:-} == positive || ( $# -eq 1 && ${1:-} == negative ) ]]; then
    exec /usr/bin/python3 -IB ./settle/verify.py "$@"
fi
if [[ ${1:-} == settle ]]; then
    shift
    exec /usr/bin/python3 -IB ./settle/verify.py "$@"
fi
if [[ ${1:-} == look ]]; then
    shift
    exec ./look/check.sh "$@"
fi
if [[ ${1:-} == playback ]]; then
    shift
    exec /usr/bin/python3 -IB ./playback_check.py "$@"
fi
if [[ ${1:-} == negative ]]; then
    exec /usr/bin/python3 -IB ./playback_check.py "$@"
fi
exec ./q1/check.sh "$@"
