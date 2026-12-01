#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

# The acceptance run takes no argument. `--witness-only` prints the limits measured in the
# executing scope, runs no test and exits 8; `--downstream-marker=TOKEN` prints one marker line and
# exits 7. Neither can return 0 without the suite and both exist for the scope witness controls.
witness_only=0
marker=
for argument in "$@"; do
    case $argument in
        --witness-only) witness_only=1 ;;
        --downstream-marker=?*) marker=${argument#--downstream-marker=} ;;
        *)
            echo 'U01 canonical encoding is fixture-only. Live execution is AUSENTE.' >&2
            exit 2
            ;;
    esac
done

IFS=: read -r hierarchy controllers scope </proc/self/cgroup
if [[ $hierarchy != 0 || -n $controllers || $scope != /*.scope ]]; then
    echo 'U01 canonical tests require the declared systemd user scope.' >&2
    exit 1
fi

cgroup="/sys/fs/cgroup$scope"
memory_high=$(<"$cgroup/memory.high")
memory_max=$(<"$cgroup/memory.max")
memory_swap_max=$(<"$cgroup/memory.swap.max")
if [[ $memory_high != 6442450944 || $memory_max != 8589934592 || $memory_swap_max != 0 ]]; then
    echo 'U01 canonical tests require MemoryHigh=6G, MemoryMax=8G and MemorySwapMax=0.' >&2
    exit 1
fi
printf 'U01 cgroup memory limits in bytes (high, max, swap max): %s %s %s\n' \
    "$memory_high" "$memory_max" "$memory_swap_max"

if ((witness_only)); then
    exit 8
fi

if [[ -n $marker ]]; then
    printf 'U01 controlled downstream marker %s\n' "$marker"
    exit 7
fi

test_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo_root=$(git -C "$test_dir" rev-parse --show-toplevel)
export U01_CHECKOUT="$repo_root"

python3 -I -B -c '
import runpy
import sys
from pathlib import Path

repo_root, test_path = sys.argv[1:]
sys.path.insert(0, str(Path(repo_root) / "components" / "vision-sdk"))
sys.argv[:] = [test_path]
runpy.run_path(test_path, run_name="__main__")
' "$repo_root" "$test_dir/test_encoding.py"

exec python3 -I -B "$test_dir/test_mutation_replay.py"
