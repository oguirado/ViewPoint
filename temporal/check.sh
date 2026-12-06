#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

usage() {
    echo 'Usage: check.sh positive | check.sh [negative] {missed-flicker|cut-rejected|occluded-contact}' >&2
    exit 2
}
if [[ ${1-} == negative ]]; then
    [[ $# == 2 && $2 != positive ]] || usage
    shift
fi
[[ $# == 1 ]] || usage
case "$1" in
    positive|missed-flicker|cut-rejected|occluded-contact) ;;
    *) usage ;;
esac
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if ! awk '/^MemAvailable:/ {ok = ($2 >= 20 * 1024 * 1024)} END {exit !ok}' /proc/meminfo; then
    echo HOLD_RESOURCES >&2
    exit 1
fi
exec systemd-run --user --scope --quiet -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
    taskset -c 0-15 env -u DISPLAY -u WAYLAND_DISPLAY python3 -B "$root/adapter.py" "$1"
