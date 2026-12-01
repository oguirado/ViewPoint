#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY PYTHONHOME PYTHONPATH PYTHONPYCACHEPREFIX
export TMPDIR="$PWD/workflow_graph"
exec 9</proc
exec unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- \
    env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 \
    python3 -B -m unittest discover -s workflow_graph/tests -v
