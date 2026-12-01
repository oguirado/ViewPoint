#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != *.scope ]] ||
   [[ $(<"/sys/fs/cgroup$scope/memory.high") != 6442450944 ||
      $(<"/sys/fs/cgroup$scope/memory.max") != 8589934592 ||
      $(<"/sys/fs/cgroup$scope/memory.swap.max") != 0 ]]; then
    echo 'Source fixtures require the declared systemd user scope' >&2
    exit 1
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
unset PYTHONHOME PYTHONPATH PYTHONPYCACHEPREFIX
export TMPDIR="$PWD/source"

# PID 1 retains the actual outer procfs across the /proc remount.
unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- \
    env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 \
    python3 -B -m source.tests.run_scoped 9</proc

# Exercise the OBS launcher's namespaces from the outer scope.
exec python3 -B -m unittest -v source.tests.obs_fixture_cases
