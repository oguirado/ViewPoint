#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
mode=${1:-}
if [[ $# == 2 && $mode == negative && $2 != positive ]]; then
    mode=$2
elif [[ $# != 1 ]]; then
    mode=
fi
case $mode in
    positive|envelope-n1|prereg-after|cpu-denoise|label-leak)
        exec "$here/scoped.sh" qualify "$mode";;
    *)
        echo 'Usage: check.sh positive | check.sh [negative] {envelope-n1|prereg-after|cpu-denoise|label-leak}' >&2
        exit 2;;
esac
