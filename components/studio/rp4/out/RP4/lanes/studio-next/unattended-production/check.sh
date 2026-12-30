#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -uo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 2
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
case "${1-}" in
    positive|negative) exec /usr/bin/python3 -EB gate.py "$@" ;;
    *)
        printf '%s\n' '{"reason":"invalid_gate_mode","retry_when":"when positive or negative is selected","next_command":["./check.sh","positive"]}'
        exit 2
        ;;
esac
