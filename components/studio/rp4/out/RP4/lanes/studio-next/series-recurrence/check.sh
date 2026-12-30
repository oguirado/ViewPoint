#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
lane=$(cd -- "$(dirname -- "$0")" && pwd -P)
rc=0
python3 -B "$lane/gate.py" "$@" || rc=$?
case "$rc" in
    0|2) exit "$rc" ;;
    10) exit 1 ;;
    *)
        printf '%s\n' '{"reason":"gate_harness_error","retry_when":"after restoring the gate runtime","next_command":"./check.sh positive"}'
        exit 2
        ;;
esac
