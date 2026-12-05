#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
usage() {
    echo 'Usage: check.sh positive | [negative] {prereg-after|cpu-denoise|verdict-unpinned}' >&2
    exit 2
}

if [[ ${1:-} == negative ]]; then
    [[ $# == 2 && $2 != positive ]] || usage
    shift
fi
[[ $# == 1 ]] || usage
case "$1" in
    positive) exec "$here/scoped.sh" verify positive ;;
    prereg-after) expected=HOLD_PREREG ;;
    cpu-denoise) expected=HOLD_DEVICE ;;
    verdict-unpinned) expected=HOLD_EVIDENCE ;;
    *) usage ;;
esac

rc=0
observed=$("$here/scoped.sh" verify "$1" 2>&1) || rc=$?
if (( rc == 1 )) && [[ $observed == "$expected" ]]; then
    printf '%s\n' "$observed"
    exit 1
fi
printf '%s\n' "$observed" "HOLD_CONTROL $1 did not produce its exact token" >&2
exit 3
