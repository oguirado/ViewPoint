#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
(( $# == 1 )) || exit 2
lane=$1
case "$lane" in
    view-u6|view-u8b|view-u9|view-u10|view-u11) ;;
    *) exit 2 ;;
esac
out=".runtime/ports/$lane"
mkdir -p "$out" evidence
exec 8>.runtime/production.lock
if ! flock -n 8; then
    printf '%s\n' '{"reason":"production is already running","retry_when":"after the existing U12R run ends","next_command":["./run.sh"]}'
    exit 2
fi
python3 -B audit.py
serial=1
while [[ -e evidence/"port-$lane-$serial-gaze"-scope.json || -e evidence/"port-$lane-$serial-gaze".log ]]; do
    serial=$((serial + 1))
done
export RP4_PORT_LANE="$lane"
python3 -B scope.py "port-$lane-$serial-gaze" "../$lane/take.blend" --python port_gaze.py -- "$out/gaze.json"
python3 -B scope.py "port-$lane-$serial-design" "../$lane/take.blend" --python scene.py -- "$out/take.blend" "$out/gaze.json"
printf 'Port scene and projection written under %s\n' "$out"
