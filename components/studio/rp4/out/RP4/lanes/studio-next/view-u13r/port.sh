#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
(( $# == 1 )) || exit 2
lane=$(python3 -B port.py "$1")
name=${lane##*/}
out="$PWD/.runtime/ports/$name"
mkdir -p "$out" evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the current run","next_command":["./port.sh","view-u12r"]}'
    exit 2
fi
export RP4_PORT_LANE=$name RP4_CHECK_EVIDENCE="$out"
python3 -B audit.py
serial=1
while [[ -e "$out/port-$serial-scope.json" || -e "$out/port-$serial.log" ]]; do
    serial=$((serial + 1))
done
if [[ $name == view-u11 ]]; then
    python3 -B scope.py "port-$serial" "$lane/take.blend" --python port.py -- "$out"
else
    python3 -B scope.py "port-$serial" "$lane/take.blend" --python geometry.py -- "$out" .072 .125 -.020
fi
python3 -B - "$out/preflight.json" <<'PY'
import json
from pathlib import Path
import sys
row = json.loads(Path(sys.argv[1]).read_text())
print(json.dumps(row["stats"]))
sys.exit(1 if row["stats"]["failed"] else 0)
PY
