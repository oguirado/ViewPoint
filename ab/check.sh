#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
deadline=$((SECONDS + 1440))
usage() {
    echo 'Usage: ab/check.sh positive | [negative] {cpu-fallback|pair-divergence|color-substitution|default-changed}' >&2
    exit 2
}

control_hold=
case "${1:-}" in
    positive) [[ $# == 1 ]] || usage ;;
    *)
        if [[ ${1:-} == negative ]]; then
            shift
        fi
        [[ $# == 1 ]] || usage
        case "$1" in
            cpu-fallback)       control_hold='^HOLD_DEVICE cpu-fallback: ' ;;
            pair-divergence)    control_hold='^HOLD_PAIR camera: .* frame-count: ' ;;
            color-substitution) control_hold='^HOLD_COLOR color-substitution: ' ;;
            default-changed)    control_hold='^HOLD_GATE_DET_DRIFT default-changed: ' ;;
            *) usage ;;
        esac ;;
esac

scoped() {
    local available remaining=$((deadline - SECONDS)) rc=0
    if ((remaining <= 0)); then
        echo 'HOLD_TIMEOUT check deadline reached' >&2
        return 3
    fi
    available=$(awk '/^MemAvailable:/ && $3 == "kB" {print $2}' /proc/meminfo)
    if [[ ! $available =~ ^[0-9]+$ ]] || ((available < 20 * 1024 * 1024)); then
        echo 'HOLD_ADMISSION MemAvailable below the 20 GiB floor or unreadable' >&2
        return 3
    fi
    systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
        taskset -c 0-15 timeout --foreground --kill-after=5s "${remaining}s" \
        python3 -B "$here/render.py" "$@" || rc=$?
    if ((rc > 1)); then
        echo "HOLD_TIMEOUT_OR_SCOPE_SETUP scoped check exited $rc" >&2
        return 3
    fi
    return "$rc"
}

if [[ -n $control_hold ]]; then
    rc=0
    diagnostics=$(scoped negative "$1" 2>&1 >/dev/null) || rc=$?
    if [[ -n $diagnostics ]]; then
        printf '%s\n' "$diagnostics" >&2
    fi
    holds=$(grep -E '^HOLD_' <<< "$diagnostics") || holds=
    # A baseline failure can share a HOLD code with the planted mutation.
    if ((rc == 1)) && [[ $holds != *$'\n'* && $holds =~ $control_hold ]]; then
        exit 1
    fi
    printf 'HOLD_CONTROL_INPUT %s did not produce its expected rejection (exit %s)\n' "$1" "$rc" >&2
    exit 3
fi
scoped defaults
scoped verify reaction
smoke=$(mktemp -d "$here/runs/smoke-XXXXXXXX")
trap 'rm -rf -- "$smoke"' EXIT
unset VP_RENDER_PROFILE
scoped run "${smoke##*/}" --smoke
for attempt in 1 2 3; do
    if scoped run "${smoke##*/}" --profile prod-gpu --smoke; then
        break
    fi
    if ((attempt == 3)) || ! jq -e '
        .status == "HOLD_DEVICE" and .driver_cause == "AUSENTE" and
        (.detail | contains("CUDA sandbox preflight") or contains("Failed to create CUDA context"))
    ' "$smoke/prod-gpu/cold/hold.json" >/dev/null; then
        exit 1
    fi
    mv -- "$smoke/prod-gpu" "$smoke/device-hold-$attempt"
done
scoped verify "${smoke##*/}" --smoke
echo 'PASS_AB_GPU reaction and paired smoke'
