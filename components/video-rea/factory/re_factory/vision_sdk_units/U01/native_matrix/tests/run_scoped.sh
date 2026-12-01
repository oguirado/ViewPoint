#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

if (($#)); then
    echo 'U01 native matrix inventory is fixture-only. Live execution is AUSENTE.' >&2
    exit 2
fi

IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != /*.scope ]]; then
    echo 'U01 native matrix tests require the declared systemd user scope.' >&2
    exit 1
fi

cgroup="/sys/fs/cgroup$scope"
memory_high=$(<"$cgroup/memory.high")
memory_max=$(<"$cgroup/memory.max")
memory_swap_max=$(<"$cgroup/memory.swap.max")
if [[ $memory_high != 6442450944 || $memory_max != 8589934592 || $memory_swap_max != 0 ]]; then
    echo 'U01 native matrix tests require MemoryHigh=6G, MemoryMax=8G and MemorySwapMax=0.' >&2
    exit 1
fi
printf 'U01 native matrix cgroup memory limits in bytes (high, max, swap max): %s %s %s\n' \
    "$memory_high" "$memory_max" "$memory_swap_max"

test_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo_root=$(git -C "$test_dir" rev-parse --show-toplevel)
export U01_CHECKOUT="$repo_root"

inventory="$repo_root/components/vision-sdk/viewpoint_vision/schemas/native_matrix/native_operations.json"
if [[ ! -f $inventory ]]; then
    echo 'The static native operation inventory is AUSENTE.' >&2
    exit 1
fi

exec python3 -I -B -c '
import runpy
import sys
from pathlib import Path

repo_root, test_path = sys.argv[1:]
sys.path.insert(0, str(Path(repo_root) / "components" / "vision-sdk"))
sys.argv[:] = [test_path]
runpy.run_path(test_path, run_name="__main__")
' "$repo_root" "$test_dir/test_native_operations.py"
