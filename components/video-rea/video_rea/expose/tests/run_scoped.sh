#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Requires Linux user/PID/mount/network namespaces, util-linux unshare,
# Python 3 with jsonschema and referencing, and libseccomp.so.2 for previews.
set -euo pipefail

IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != *.scope ]] ||
   [[ $(<"/sys/fs/cgroup$scope/memory.high") != 6442450944 ||
      $(<"/sys/fs/cgroup$scope/memory.max") != 8589934592 ||
      $(<"/sys/fs/cgroup$scope/memory.swap.max") != 0 ]]; then
    echo 'Exposure tests require the declared systemd user scope' >&2
    exit 1
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.."
unset PYTHONHOME PYTHONPATH PYTHONPYCACHEPREFIX
export TMPDIR="$PWD/video_rea/expose"

case "$#:${1-}" in
    0:) module=video_rea.expose.tests.run_scoped ;;
    1:--r34-receipt) module=video_rea.expose.tests.roundtrip ;;
    *) echo 'Expected no arguments or --r34-receipt' >&2; exit 2 ;;
esac

# Resolve the host user site before UID mapping. Retention discovery clears
# HOME, so Python would otherwise look for the namespace root's packages.
python_user_base=$(python3 -IBS -c 'import site; print(site.getuserbase())')

# PID 1 keeps a descriptor for the real outer procfs after /proc is remounted.
exec 9</proc
exec unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- \
    env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 PYTHONUSERBASE="$python_user_base" \
    python3 -B -m "$module"
