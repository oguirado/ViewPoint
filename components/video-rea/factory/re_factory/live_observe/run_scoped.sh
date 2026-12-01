#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != *.scope ]] ||
   [[ $(<"/sys/fs/cgroup$scope/memory.high") != 6442450944 ||
      $(<"/sys/fs/cgroup$scope/memory.max") != 8589934592 ||
      $(<"/sys/fs/cgroup$scope/memory.swap.max") != 0 ]]; then
    echo 'Workflow join fixtures require the declared systemd user scope' >&2
    exit 1
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.."
umask 077
unset PYTHONHOME PYTHONPATH PYTHONPYCACHEPREFIX
export PYTHONPATH="$PWD/factory:$PWD"
export TMPDIR="$PWD/factory/re_factory/live_observe"
exec 9</proc
exec unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- \
    env -u DISPLAY -u WAYLAND_DISPLAY -u XAUTHORITY AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 \
    python3 -B -m unittest -v re_factory.live_observe.test_live_observe
