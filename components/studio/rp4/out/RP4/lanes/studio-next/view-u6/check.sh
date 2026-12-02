#!/usr/bin/env bash
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
case "${1:-}" in
    positive|negative)
        if (( $# == 1 )); then
            exec python3 -B gate.py "$1"
        fi
        ;;
esac
exec python3 -B gate.py invalid
