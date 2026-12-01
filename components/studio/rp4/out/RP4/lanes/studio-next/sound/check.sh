#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
case "${1-}" in
    positive|negative)
        exec python3 -B scope.py "$1" python3 -B check.py "$1"
        ;;
    *)
        printf '%s\n' '{"reason":"Expected positive or negative mode","retry_when":"when a valid mode is selected","next_command":["./check.sh","positive"]}' >&2
        exit 2
        ;;
esac
