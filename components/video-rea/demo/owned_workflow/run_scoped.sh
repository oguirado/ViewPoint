#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != *.scope ]] ||
   [[ $(<"/sys/fs/cgroup$scope/memory.high") != 6442450944 ||
      $(<"/sys/fs/cgroup$scope/memory.max") != 8589934592 ||
      $(<"/sys/fs/cgroup$scope/memory.swap.max") != 0 ]]; then
    echo 'Owned workflow fixtures require the declared systemd user scope' >&2
    exit 1
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY PYTHONHOME PYTHONPATH PYTHONPYCACHEPREFIX
umask 077
scratch=$(mktemp -d "$PWD/demo/owned_workflow/.scoped-XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
export TMPDIR="$scratch"

# PID 1 carries the outer procfs for the accepted asset-factory runner.
exec 9</proc
unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- \
    env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 \
    bash -ec '
        test "$$" = 1
        test -d "$AF_PROC_PIDNS_PROC"
        test -x /usr/bin/ffmpeg
        test -x /usr/bin/ffprobe
        python3 -B -c "
from PIL import __version__
from demo.owned_workflow.capture import RENDERER_VERSION
from source.ingest import validate_vision
from workflow_graph import build_graph
import segment.provider
if __version__ != RENDERER_VERSION:
    raise SystemExit(f\"Pillow renderer must be {RENDERER_VERSION}, found {__version__}\")
"
        if (( $# )); then
            exec python3 -B -m demo.owned_workflow "$@"
        fi
        exec python3 -B -m unittest -v demo.owned_workflow.test_owned_workflow
    ' owned-workflow "$@"
