#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
(( $# == 0 )) || exit 2
unset RP4_CHECK_EVIDENCE
mkdir -p .runtime evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the existing U9 run ends","next_command":["./run.sh"]}'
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
bash -n check.sh
python3 -B audit.py
python3 -B factory.py pin
status=0
for phase in controls calibration build pose render media; do
    if python3 -B factory.py ready "$phase"; then
        printf 'Verified existing %s phase\n' "$phase"
        continue
    fi
    case $phase in
        controls) python3 -B audit.py && run_scope "$phase" ../view-u8b/take.blend --python scene.py -- controls || status=$? ;;
        calibration) python3 -B measurements.py calibrate || status=$? ;;
        build) python3 -B audit.py && run_scope "$phase" ../view-u8b/take.blend --python scene.py -- build || status=$? ;;
        pose) python3 -B measurements.py check || status=$? ;;
        render) python3 -B audit.py && run_scope "$phase" take.blend --python render.py || status=$? ;;
        media) run_scope "$phase" --exec python3 -B media.py || status=$? ;;
    esac
    (( status == 0 )) || break
    python3 -B factory.py seal "$phase" || status=$?
    (( status == 0 )) || break
done
positive=0
negative=0
invalid=0
./check.sh positive || positive=$?
./check.sh negative || negative=$?
./check.sh invalid || invalid=$?
exec python3 -B factory.py publish "$phase" "$status" "$positive" "$negative" "$invalid"
