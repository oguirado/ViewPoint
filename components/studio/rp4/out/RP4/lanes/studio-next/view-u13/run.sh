#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
(( $# == 0 )) || exit 2
unset RP4_CHECK_EVIDENCE
mkdir -p .runtime evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the existing U13 run ends","next_command":["./run.sh"]}'
    exit 2
fi

run_scope() {
    local phase=$1 serial=1 retry=0 label rc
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
if python3 -B -c 'from gate import observation; observation()' 2>.runtime/probe-resume.log; then
    printf '%s\n' 'Verified existing PLAY projection phase'
else
    run_scope probe ../view-u11/take.blend --python probe.py || exit 2
fi

positive=0
negative=0
invalid=0
./check.sh positive || positive=$?
./check.sh negative || negative=$?
./check.sh invalid || invalid=$?
if (( positive != 0 || negative != 1 || invalid != 2 )); then
    exit 2
fi

if python3 -B replay_incumbent.py --ready; then
    printf '%s\n' 'Verified existing U11 predicate replay'
else
    python3 -B replay_incumbent.py
fi
if python3 -B diagnostic.py --ready; then
    printf '%s\n' 'Verified existing incumbent contact sheet'
else
    run_scope diagnostic --exec python3 -B diagnostic.py || exit 2
fi
exec python3 -B publish.py
