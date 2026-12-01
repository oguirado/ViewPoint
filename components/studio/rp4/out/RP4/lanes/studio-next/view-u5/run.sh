#!/usr/bin/env bash
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
mkdir -p .runtime evidence layers
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the U5 run ends","next_command":["./run.sh"]}'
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
        if ! python3 -B scope.py --retryable "$label"; then
            return "$rc"
        fi
        if (( attempt == 6 )); then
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
        run_scope "$stage" "$@"
    fi
}

bash -n run.sh && bash -n check.sh
python3 -B audit.py
rc=0
phase build ../view-u4/take.blend --python scene.py -- build &&
    phase positive take.blend --python replay.py -- positive &&
    phase negative take.blend --python replay.py -- negative &&
    phase pose-coverage take.blend --python audit_delivery.py &&
    phase face-clearance take.blend --python audit_face.py &&
    python3 -B audit.py &&
    phase render take.blend --python scene.py -- render &&
    phase package --exec python3 -B media.py package || rc=$?
positive=0
negative=0
./check.sh positive || positive=$?
./check.sh negative || negative=$?
python3 -B publish.py "$rc" "$positive" "$negative"
if (( rc != 0 )); then
    exit "$rc"
fi
if (( positive != 0 || negative != 1 )); then
    exit 2
fi
