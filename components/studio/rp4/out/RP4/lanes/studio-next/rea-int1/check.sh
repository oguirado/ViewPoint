#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
exec python3 -B rea_adapter.py "$@"
