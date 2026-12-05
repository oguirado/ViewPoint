#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
usage() {
    echo 'Usage: ab/a5/check.sh positive | [negative] {prereg-after|cpu-denoise|transform-before-denoise|label-leak}' >&2
    exit 2
}

scoped() {
    local available
    available=$(awk '/^MemAvailable:/ && $3 == "kB" {print $2}' /proc/meminfo)
    if [[ ! $available =~ ^[0-9]+$ ]] || ((available < 20 * 1024 * 1024)); then
        echo HOLD_ADMISSION >&2
        return 3
    fi
    systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
        taskset -c 0-15 timeout --kill-after=5s 1440s python3 -B "$here/render_passes.py" "$@"
}

if [[ ${1:-} == positive ]]; then
    [[ $# == 1 ]] || usage
    scoped positive
    exit
fi
if [[ ${1:-} == negative ]]; then shift; fi
[[ $# == 1 ]] || usage
case "$1" in
    prereg-after) expected=HOLD_PREREG ;;
    cpu-denoise) expected=HOLD_DEVICE ;;
    transform-before-denoise) expected=HOLD_COLOR ;;
    label-leak) expected=HOLD_LABEL_EXPOSED ;;
    *) usage ;;
esac
rc=0
observed=$(scoped negative "$1" 2>&1) || rc=$?
if ((rc == 1)) && [[ $observed == "$expected" ]]; then
    printf '%s\n' "$observed" >&2
    exit 1
fi
printf '%s\n' "$observed" "HOLD_CONTROL $1 did not produce its exact token" >&2
exit 3
