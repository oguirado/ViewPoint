#!/usr/bin/env bash
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec /usr/bin/python3 -IB compare.py "$@"
