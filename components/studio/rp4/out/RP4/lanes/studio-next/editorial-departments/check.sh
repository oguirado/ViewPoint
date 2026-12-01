#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
cd -P -- "$(dirname -- "$0")"
if [ "$#" -ne 1 ] || { [ "$1" != positive ] && [ "$1" != negative ]; }; then
    printf '%s\n' '{"reason":"harness_error","retry_when":"supply positive or negative","next_command":"./check.sh positive"}' >&2
    exit 2
fi
exec python3 -B check.py "$1"
