#!/usr/bin/env bash
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
unset RP4_CHECK_EVIDENCE
mkdir -p .runtime evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the existing U7 run ends","next_command":["./run.sh"]}'
    exit 2
fi

run_scope() {
    local phase=$1 serial=1 retry=0 rc label
    shift
    while true; do
        while [[ -e evidence/"$phase-$serial"-scope.json || -e evidence/"$phase-$serial".log ]]; do
            serial=$((serial + 1))
        done
        label=$phase-$serial
        if python3 -B scope.py "$label" "$@"; then
            return 0
        else
            rc=$?
        fi
        if ! python3 -B scope.py --retryable "$label" || (( retry == 6 )); then
            return "$rc"
        fi
        retry=$((retry + 1))
        sleep 300
    done
}

phase() {
    stage=$1
    shift
    python3 -B gate.py pin || return "$?"
    if [[ -f evidence/"$stage"-seal.json ]] && python3 -B gate.py ready "$stage"; then
        printf 'Verified existing %s phase\n' "$stage"
    elif python3 -B gate.py seal "$stage" 2>/dev/null; then
        printf 'Sealed completed %s scope\n' "$stage"
    else
        if [[ $stage == render ]]; then
            python3 -B audit.py || return "$?"
            cp evidence/static.json evidence/static-before-render.json || return "$?"
        fi
        run_scope "$stage" "$@" || return "$?"
        python3 -B gate.py seal "$stage"
    fi
}

bash -n run.sh
bash -n check.sh
python3 -B audit.py
python3 -B gate.py pin
stage=start
rc=0
positive=0
negative=0
invalid=0
phase build ../view-u6/take.blend --python motion.py &&
    phase measure take.blend --python measure.py &&
    phase render take.blend --python render.py &&
    phase package --exec python3 -B media.py || rc=$?
./check.sh positive || positive=$?
./check.sh negative || negative=$?
./check.sh invalid || invalid=$?
exec python3 -B publish.py "$stage" "$rc" "$positive" "$negative" "$invalid"
