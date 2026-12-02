#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
(( $# == 0 )) || exit 2
unset RP4_CHECK_EVIDENCE
mkdir -p .runtime/design evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the existing U12R run ends","next_command":["./run.sh"]}'
    exit 2
fi

run_scope() {
    local phase=$1 serial=1 attempts=0 rc label reason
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
            if (( attempts >= 6 )); then
                return "$rc"
            fi
            attempts=$((attempts + 1))
            sleep 300
        fi
    done
}

for script in run.sh check.sh port.sh; do bash -n "$script"; done
python3 -B audit.py
python3 -B factory.py pin
design=.runtime/design/take.blend
status=0
for phase in build pilot inherited render media; do
    if python3 -B factory.py ready "$phase"; then
        printf 'Verified existing %s phase\n' "$phase"
        continue
    fi
    case "$phase" in
        build) run_scope "$phase" ../view-u11/take.blend --python scene.py -- "$design" || status=$? ;;
        pilot) run_scope "$phase" "$design" --python render.py -- pilot || status=$?
               if (( status == 0 )); then python3 -B recognition.py || status=$?; fi ;;
        inherited) run_scope "$phase" "$design" --python replay.py || status=$? ;;
        render) run_scope "$phase" "$design" --python render.py -- render || status=$? ;;
        media) run_scope "$phase" --exec python3 -B media.py ../view-u11/take.mp4 || status=$? ;;
    esac
    if (( status != 0 )); then break; fi
    python3 -B factory.py ready "$phase" || { status=$?; break; }
done
if (( status == 0 )); then
    python3 -B factory.py install || status=$?
fi
positive=0
negative=0
invalid=0
./check.sh positive || positive=$?
./check.sh negative || negative=$?
./check.sh invalid || invalid=$?
exec python3 -B factory.py publish "$phase" "$status" "$positive" "$negative" "$invalid"
