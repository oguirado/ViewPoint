#!/usr/bin/env bash
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
mkdir -p evidence
python3 -B audit_baseline.py

run_scope() {
    local phase=$1 serial=1
    shift
    while [[ -e evidence/"$phase-$serial"-scope.json ]]; do
        serial=$((serial + 1))
    done
    python3 -B scope.py "$phase-$serial" "$@"
}

production_rc=0
if [[ ! -s take.blend || ! -s CUTS.json ]]; then
    run_scope production ../view-u3/take.blend --python scene.py -- production || production_rc=$?
else
    if [[ ! -s evidence/reverse-angle.json ]]; then
        run_scope reverse take.blend --python scene.py -- reverse || production_rc=$?
    fi
    if [[ $production_rc -eq 0 ]]; then
        run_scope delivery take.blend --python scene.py -- render || production_rc=$?
    fi
fi
if [[ $production_rc -eq 0 ]]; then
    run_scope package --exec python3 -B media.py package || production_rc=$?
fi

positive_rc=0
negative_rc=0
./check.sh positive || positive_rc=$?
./check.sh negative || negative_rc=$?
python3 -B publish.py
if [[ $production_rc -ne 0 ]]; then
    exit "$production_rc"
fi
if [[ $positive_rc -ne 0 || $negative_rc -ne 1 ]]; then
    exit 2
fi
