#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
usage() {
    echo 'Usage: ab/a4/check.sh positive | [negative] {prereg-after|cpu-labelled-gpu|settings-drift|label-leak}' >&2
    exit 2
}

control=
case "${1:-}" in
    positive) [[ $# == 1 ]] || usage ;;
    *)
        if [[ ${1:-} == negative ]]; then shift; fi
        [[ $# == 1 ]] || usage
        case "$1" in
            prereg-after) control=HOLD_PREREG ;;
            cpu-labelled-gpu) control=HOLD_DEVICE ;;
            settings-drift) control=HOLD_PAIR ;;
            label-leak) control=HOLD_LABEL_EXPOSED ;;
            *) usage ;;
        esac
        ;;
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
        taskset -c 0-15 timeout --kill-after=5s 1440s python3 -B "$here/run.py" "$@"
}

if [[ -z $control ]]; then
    scoped positive
else
    rc=0
    observed=$(scoped negative "$1" 2>&1) || rc=$?
    if ((rc == 1)) && [[ $observed == "$control" ]]; then
        printf '%s\n' "$observed" >&2
        exit 1
    fi
    printf '%s\n' "$observed" "HOLD_CONTROL $1 did not produce its exact token" >&2
    exit 3
fi
