#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
usage() {
    echo 'Usage: ab/a3/check.sh positive | [negative] {prereg-after|cpu-arm|partial-metrics|label-leak}' >&2
    exit 2
}

control=
case "${1:-}" in
    positive) [[ $# == 1 ]] || usage ;;
    *)
        if [[ ${1:-} == negative ]]; then
            shift
        fi
        [[ $# == 1 ]] || usage
        case "$1" in
            prereg-after)    control=HOLD_PREREG ;;
            cpu-arm)         control=HOLD_DEVICE ;;
            partial-metrics) control=HOLD_COVERAGE ;;
            label-leak)      control=HOLD_LABEL_EXPOSED ;;
            *) usage ;;
        esac ;;
esac
scoped() {
    local available
    available=$(awk '/^MemAvailable:/ && $3 == "kB" {print $2}' /proc/meminfo)
    if [[ ! $available =~ ^[0-9]+$ ]] || ((available < 20 * 1024 * 1024)); then
        echo 'HOLD_ADMISSION MemAvailable below the 20 GiB floor or unreadable' >&2
        return 3
    fi
    systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
        taskset -c 0-15 timeout --foreground --kill-after=5s 1440s python3 -B "$here/sweep.py" "$@"
}
if [[ -z $control ]]; then
    scoped positive
else
    rc=0
    observed=$(scoped negative "$1" 2>&1) || rc=$?
    printf '%s\n' "$observed" >&2
    if ((rc == 1)) && [[ $observed == "$control" ]]; then
        exit 1
    fi
    echo "HOLD_CONTROL $1 did not produce its exact token" >&2
    exit 3
fi
