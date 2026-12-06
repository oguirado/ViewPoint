#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
case $#:${1:-}:${2:-} in
    1:positive:|1:cpu-substitution:|1:broken-reopen:|1:wrong-transform:|1:size-leak:)
        exec "$here/run.sh" verify "$1" ;;
    2:negative:cpu-substitution|2:negative:broken-reopen|2:negative:wrong-transform|2:negative:size-leak)
        exec "$here/run.sh" verify "$2" ;;
    *) printf '%s\n' 'Usage: check.sh positive | check.sh [negative] {cpu-substitution|broken-reopen|wrong-transform|size-leak}' >&2
       exit 2 ;;
esac
