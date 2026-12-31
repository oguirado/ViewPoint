#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
exec env LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1 python3 verify.py "$@"
