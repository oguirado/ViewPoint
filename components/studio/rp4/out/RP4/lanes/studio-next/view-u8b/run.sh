#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
unset RP4_CHECK_EVIDENCE
mkdir -p .runtime evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the existing U8B run ends","next_command":["./run.sh"]}'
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

bash -n run.sh
python3 -B audit.py
if [[ ${1:-} == probe ]]; then
    run_scope probe ../view-u6/take.blend --python probe.py
    exit
fi
if [[ $# != 0 ]]; then
    exit 2
fi

bash -n check.sh
python3 -B verify.py pin
phase=probe
status=0
positive=0
negative=0
invalid=0
{
    if ! python3 -B verify.py ready probe; then
        run_scope probe ../view-u6/take.blend --python probe.py && python3 -B verify.py seal probe
    fi
} || status=$?
for next_phase in build controls calibration render media; do
    (( status == 0 )) || break
    phase=$next_phase
    if python3 -B verify.py ready "$phase"; then
        printf 'Verified existing %s phase\n' "$phase"
        continue
    fi
    if python3 -B verify.py seal "$phase"; then
        printf 'Sealed completed %s phase\n' "$phase"
        continue
    fi
    case $phase in
        build) run_scope "$phase" ../view-u6/take.blend --python scene.py || status=$? ;;
        controls) python3 -B audit.py && run_scope "$phase" take.blend --python render.py -- controls || status=$? ;;
        calibration) python3 -B measurements.py calibrate || status=$? ;;
        render) python3 -B audit.py && run_scope "$phase" take.blend --python render.py -- delivery || status=$? ;;
        media) run_scope "$phase" --exec python3 -B media.py || status=$? ;;
    esac
    if (( status == 0 )); then
        python3 -B verify.py seal "$phase" || status=$?
    fi
done
./check.sh positive || positive=$?
./check.sh negative || negative=$?
./check.sh invalid || invalid=$?
exec python3 -B verify.py publish "$phase" "$status" "$positive" "$negative" "$invalid"
