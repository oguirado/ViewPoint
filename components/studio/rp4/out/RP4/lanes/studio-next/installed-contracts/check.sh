#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
source=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
exec python3 -I -B "$source/conformance.py" "$@"
