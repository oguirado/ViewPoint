#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
usage() {
    echo 'Usage: ab/a5b/check.sh positive | [negative] {envelope-n1|prereg-after|cpu-denoise|label-leak}' >&2
    exit 2
}

if [[ ${1:-} == negative ]]; then
    [[ $# == 2 && $2 != positive ]] || usage
    shift
fi
[[ $# == 1 ]] || usage
case "$1" in
    positive)      expected= ;;
    envelope-n1)   expected=HOLD_FLOOR ;;
    prereg-after)  expected=HOLD_PREREG ;;
    cpu-denoise)   expected=HOLD_DEVICE ;;
    label-leak)    expected=HOLD_LABEL_EXPOSED ;;
    *) usage ;;
esac
if [[ -z $expected ]]; then
    exec "$here/scoped.sh" positive
fi

rc=0
observed=$("$here/scoped.sh" negative "$1" 2>&1) || rc=$?
if ((rc == 1)) && [[ $observed == "$expected" ]]; then
    printf '%s\n' "$observed" >&2
    exit 1
fi
printf '%s\n' "$observed" "HOLD_CONTROL $1 did not produce its exact token" >&2
exit 3
