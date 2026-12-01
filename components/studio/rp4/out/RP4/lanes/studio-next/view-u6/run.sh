#!/usr/bin/env bash
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
unset RP4_CHECK_EVIDENCE
mkdir -p .runtime evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the existing U6 run ends","next_command":["./run.sh"]}'
    exit 2
fi

run_scope() {
    local phase=$1 serial=1 attempt=1 rc label
    shift
    while (( attempt <= 6 )); do
        while [[ -e evidence/"$phase-$serial"-scope.json ]]; do
            serial=$((serial + 1))
        done
        label=$phase-$serial
        if python3 -B scope.py "$label" "$@"; then
            return 0
        else
            rc=$?
        fi
        if ! python3 -B scope.py --retryable "$label" || (( attempt == 6 )); then
            return "$rc"
        fi
        attempt=$((attempt + 1))
        sleep 300
    done
}

phase() {
    local stage=$1
    shift
    if python3 -B gate.py ready "$stage"; then
        printf 'Verified existing %s phase\n' "$stage"
    else
        run_scope "$stage" "$@" || return "$?"
        python3 -B gate.py seal "$stage"
    fi
}

main() {
    bash -n run.sh
    bash -n check.sh
    python3 -B audit.py
    python3 -B gate.py pin
    python3 -B assets.py
    python3 -B bone_map.py
    local rc=0 positive=0 negative=0 invalid=0
    phase build ../view-u5/take.blend --python stride.py &&
        phase scene-check take.blend --python verify_scene.py &&
        python3 -B audit.py &&
        phase render take.blend --python render.py &&
        phase package --exec python3 -B media.py || rc=$?
    ./check.sh positive || positive=$?
    ./check.sh negative || negative=$?
    ./check.sh invalid || invalid=$?
    python3 -B publish.py "$rc" "$positive" "$negative" "$invalid"
    if (( rc != 0 )); then
        return "$rc"
    fi
    if (( positive != 0 || negative != 1 || invalid != 2 )); then
        return 2
    fi
}

main
