#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
if [[ $# != 1 || ( $1 != view-u10 && $1 != view-u9 && $1 != view-u8b && $1 != view-u6 ) ]]; then
    exit 2
fi
lane=$1
mkdir -p .runtime evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' "{\"reason\":\"production lock held\",\"retry_when\":\"after U11 production releases the lock\",\"next_command\":[\"./port.sh\",\"$lane\"]}"
    exit 2
fi
python3 -B audit.py
number=1
while [[ -e evidence/port-"$lane"-"$number"-scope.json || -e evidence/port-"$lane"-"$number".log ]]; do
    number=$((number+1))
done
python3 -B scope.py "port-$lane-$number" "../$lane/take.blend" --python build_scene.py -- port "$lane"
