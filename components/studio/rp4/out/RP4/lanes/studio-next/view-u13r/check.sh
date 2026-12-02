#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
mkdir -p evidence
if (( $# != 1 )); then
    exec python3 -B factory.py check invalid
fi
exec python3 -B factory.py check "$1"
