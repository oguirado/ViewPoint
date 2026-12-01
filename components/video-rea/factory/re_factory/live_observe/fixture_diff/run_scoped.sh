#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != *.scope ]] ||
   [[ $(<"/sys/fs/cgroup$scope/memory.high") != 6442450944 ||
      $(<"/sys/fs/cgroup$scope/memory.max") != 8589934592 ||
      $(<"/sys/fs/cgroup$scope/memory.swap.max") != 0 ]]; then
    echo 'Fixture differential tests require the declared systemd user scope' >&2
    exit 1
fi

surface=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd -- "$surface/../../../.."
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY PYTHONHOME PYTHONPATH PYTHONPYCACHEPREFIX REA_DIFF_RETAIN_DIR
umask 077
scratch=$(mktemp -d "$surface/.scoped-XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
export TMPDIR="$scratch" PYTHONPATH="$PWD/factory:$PWD"

# The accepted fixture uses this outer procfs handle to account for its children.
exec 9</proc
unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- \
    env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 \
    /usr/bin/python3 -B -m unittest -v re_factory.live_observe.fixture_diff.test_fixture_diff
