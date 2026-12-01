#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

# The declared memory scope is verified before anything else, so the limits
# guard every path this wrapper can take, including the argument refusal.
IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != /*.scope ]]; then
    echo 'U01 outcome readback requires the declared systemd user scope.' >&2
    exit 1
fi

cgroup="/sys/fs/cgroup$scope"
memory_high=$(<"$cgroup/memory.high")
memory_max=$(<"$cgroup/memory.max")
memory_swap_max=$(<"$cgroup/memory.swap.max")
if [[ $memory_high != 6442450944 || $memory_max != 8589934592 || $memory_swap_max != 0 ]]; then
    echo 'U01 outcome readback requires MemoryHigh=6G, MemoryMax=8G and MemorySwapMax=0.' >&2
    exit 1
fi
printf 'U01 outcome readback cgroup memory limits in bytes (high, max, swap max): %s %s %s\n' \
    "$memory_high" "$memory_max" "$memory_swap_max" >&2

refusal='U01 outcome readback is fixture-only: arguments are [], --readback or --worktree PATH --readback. Live execution is AUSENTE.'
if (($# == 0)); then
    args=()
elif (($# == 1)) && [[ $1 == --readback ]]; then
    args=(--readback)
elif (($# == 3)) && [[ $1 == --worktree && $3 == --readback && -d $2 ]]; then
    args=(--worktree "$2" --readback)
else
    echo "$refusal" >&2
    exit 2
fi

test_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo_root=$(git -C "$test_dir" rev-parse --show-toplevel)
export U01_CHECKOUT="$repo_root"

scratch=$(mktemp -d "${TMPDIR:-/tmp}/u01-readback-XXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
if [[ -n $(ls -A "$scratch") ]]; then
    echo 'U01 outcome readback requires a fresh private scratch directory.' >&2
    exit 1
fi
export U01_SCRATCH="$scratch"

python3 -I -B "$test_dir/test_field_readback.py" ${args[@]+"${args[@]}"}
