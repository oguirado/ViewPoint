#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
(( $# == 0 )) || exit 2
unset RP4_CHECK_EVIDENCE RP4_PORT_LANE
mkdir -p .runtime evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the current run","next_command":["./run.sh"]}'
    exit 2
fi

run_scope() {
    local phase=$1 serial=1 retries=0 rc label reason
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
        if ! python3 -B scope.py --retryable "$label"; then
            return "$rc"
        fi
        reason=$(python3 -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["refusal"]["reason"])' "evidence/$label-scope.json")
        if [[ "$reason" == "Toro window" ]]; then
            until python3 -B -c 'import scope; raise SystemExit(int(scope.closed_window()))'; do sleep 60; done
        else
            if (( retries >= 6 )); then
                return "$rc"
            fi
            retries=$((retries + 1))
            for ((seconds=0; seconds<300; seconds+=60)); do sleep 60; done
        fi
    done
}

for script in run.sh check.sh port.sh; do bash -n "$script"; done
python3 -B audit.py
python3 -B factory.py pin
status=0
for phase in design render inherited media; do
    if python3 -B factory.py ready "$phase" 2>.runtime/"$phase"-ready.log; then
        printf 'Verified existing %s phase\n' "$phase"
        continue
    fi
    case "$phase" in
        design) run_scope "$phase" ../view-u12r/take.blend --python geometry.py -- .runtime .072 .125 -.020 || status=$? ;;
        render) run_scope "$phase" .runtime/take.blend --python render.py || status=$? ;;
        inherited) run_scope "$phase" .runtime/take.blend --python replay.py || status=$? ;;
        media) run_scope "$phase" --exec python3 -B media.py || status=$? ;;
    esac
    if (( status != 0 )); then break; fi
    python3 -B factory.py ready "$phase" || { status=$?; break; }
done
positive=0
negative=0
invalid=0
./check.sh positive || positive=$?
./check.sh negative || negative=$?
./check.sh invalid || invalid=$?
exec python3 -B factory.py publish "$phase" "$status" "$positive" "$negative" "$invalid"
