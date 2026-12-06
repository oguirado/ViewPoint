#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Reference generation is independent; invoke reference for each shot before this sequence.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if (( $# != 0 )); then
    printf '%s\n' 'Usage: playback.sh' >&2
    exit 2
fi
if [[ ! -f $here/prereg.json ]]; then
    "$here/run.sh" calibrate
fi
failure=0
capture_take() {
    local shot=$1 mode=$2 temperature=$3
    printf 'Studio %s %s %s\n' "$shot" "$mode" "$temperature"
    if ! "$here/run.sh" takes "$shot" "$mode" "$temperature"; then
        failure=1
    fi
}
screen_take() {
    local shot=$1 mode=$2 temperature=$3
    local take=$here/runs/candidates/$shot/$mode/$temperature
    if [[ -f $take/screen.json ]]; then
        return
    fi
    if [[ -f $take/receipt.json ]]; then
        if ! "$here/run.sh" screening "$shot" "$mode" "$temperature"; then
            failure=1
        fi
    fi
}
for shot in reaction fast; do
    for mode in final preview; do
        capture_take "$shot" "$mode" cold
        capture_take "$shot" "$mode" warm
    done
done
capture_take reaction matched warm
for shot in reaction fast; do
    for mode in final preview; do
        screen_take "$shot" "$mode" cold
        screen_take "$shot" "$mode" warm
    done
done
screen_take reaction matched warm
if [[ ! -f $here/runs/blind.json && -f $here/runs/candidates/fast/final/warm/receipt.json \
      && -f $here/runs/candidates/fast/preview/warm/receipt.json ]]; then
    if ! "$here/run.sh" blind; then
        failure=1
    fi
fi
if ! "$here/check.sh" positive; then
    failure=1
fi
exit "$failure"
