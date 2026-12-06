#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

usage() {
    echo 'Usage: ab/s1b/check.sh positive | [negative] {unsealed-file|stale-pin|cpu-denoise}' >&2
    exit 2
}

if [[ ${1:-} == negative ]]; then
    [[ $# == 2 && $2 != positive ]] || usage
    shift
fi
[[ $# == 1 ]] || usage
case "$1" in
    positive|unsealed-file|stale-pin|cpu-denoise) mode=$1 ;;
    *) usage ;;
esac

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(cd -- "$here/../.." && pwd -P)
production="$repo/components/studio/production"
launcher="$production/bin/viewpoint-studio"
runtime="$production/lib/viewpoint-studio"
export PYTHONPATH="$runtime"
export PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY

scoped() {
    local high=$1 cap=$2 available
    shift 2
    available=$(awk '/^MemAvailable:/ && $3 == "kB" {print $2}' /proc/meminfo)
    if [[ ! $available =~ ^[0-9]+$ ]] || (( available < 20 * 1024 * 1024 )); then
        echo 'HOLD_ADMISSION' >&2
        return 3
    fi
    systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p "MemoryHigh=${high}G" -p "MemoryMax=${cap}G" -p MemorySwapMax=0 \
        -- nice -n 15 taskset -c 0-15 "$@"
}

mkdir -p "$here/runs"
run=$(mktemp -d "$here/runs/$mode.XXXXXXXX")
verifier="$production/tests/verify_retained_smoke.py"

if [[ $mode == cpu-denoise ]]; then
    scoped 6 8 /usr/bin/python3 -B "$verifier" cpu-denoise
    exit
fi

if [[ $mode != positive ]]; then
    cp -a -- "$production/bin" "$production/lib" "$run/"
    launcher="$run/bin/viewpoint-studio"
    runtime="$run/lib/viewpoint-studio"
    scoped 6 8 "$launcher" --list-capabilities >"$run/before.json"
    if [[ $mode == unsealed-file ]]; then
        touch "$runtime/s1b-unsealed"
        detail='installed payload file set does not match the release seal'
    else
        printf '\n' >>"$runtime/release-seal.json"
        detail='release seal does not match the caller'
    fi
    for flavor in default episode; do
        args=()
        if [[ $flavor == episode ]]; then args=(--episode); fi
        rc=0
        scoped 6 8 "$launcher" "${args[@]}" --list-capabilities >"$run/$flavor.json" || rc=$?
        if [[ $rc != 1 ]] || ! jq -e --arg detail "$detail" \
            '.reason == "registry_stale" and .detail == $detail' "$run/$flavor.json" >/dev/null; then
            echo "Seal control failed for $flavor. See $run/$flavor.json" >&2
            exit 3
        fi
    done
    echo HOLD_SEAL
    exit 1
fi

echo "Evidence written under $run" >&2
read -r registry_pin _ < <(sha256sum "$runtime/registry.json")
scoped 6 8 "$launcher" --list-capabilities --expect-registry "$registry_pin" >"$run/default.json"
jq -e --arg pin "$registry_pin" '.schema == "vp.studio.capabilities/v1" and .registry_sha256 == $pin' \
    "$run/default.json" >/dev/null
scoped 6 8 "$launcher" --episode --list-capabilities >"$run/episode.json"
jq -e 'map(.name) | sort == ["af.episode", "af.episode.status"]' "$run/episode.json" >/dev/null

args=(--episode --shot "$repo/ab/shot.json" --binding-root "$repo"
      --source-root $HOME/Documentos/vp3d-pilot --frames 241 244 --witness-frame 241)
(
    flock 9
    gpu_args=("${args[@]}" --profile prod-gpu --cache "$here/runs/gpu-cache")
    if scoped 14 16 "$launcher" "${gpu_args[@]}" --out "$run/prod-gpu" >"$run/prod-gpu.json"; then
        exit 0
    else
        rc=$?
    fi
    if [[ $rc != 1 ]] || ! jq -e '.reason == "HOLD_DEVICE"' "$run/prod-gpu.json" >/dev/null \
        || ! rg -Fq 'Refusal: OIDN commit CUDA device: out of memory' "$run/prod-gpu/blender-render.log"; then
        cat "$run/prod-gpu.json" >&2
        exit "$rc"
    fi
    mv -- "$run/prod-gpu.json" "$run/prod-gpu-first.json"
    scoped 14 16 "$launcher" "${gpu_args[@]}" --out "$run/prod-gpu-retry" >"$run/prod-gpu.json"
) 9>"$here/runs/gpu-cache.lock"
scoped 6 8 "$launcher" "${args[@]}" --profile gate-det --out "$run/gate-det" >"$run/gate-det.json"
scoped 6 8 /usr/bin/python3 -B "$verifier" "$run" >"$run/verified.json"
if ! scoped 6 8 /usr/bin/python3 -B -m unittest discover -v -s "$production/tests" >"$run/studio-tests.log" 2>&1; then
    tail -n 25 "$run/studio-tests.log" >&2
    exit 1
fi
echo PASS_S1B
