#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-only
set -u
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
lane=$(cd -- "$(dirname -- "$0")" && pwd -P) || exit 2
product=${LAND_L4_PRODUCT:-/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio/production}
mode=${1:-}
fail() {
    printf '%s\n' '{"reason":"scope_or_harness_error","retry_when":"the documented inputs, quiet hours and scope admission allow the requested gate","next_command":["./check.sh","positive"]}'
    exit 2
}
[[ $# == 1 && ( $mode == positive || $mode == negative ) ]] || fail
[[ -f "$product/tests/run_gate.py" ]] || fail
if [[ $(TZ=Europe/Madrid date +%H:%M) > 00:09 && $(TZ=Europe/Madrid date +%H:%M) < 08:45 ]]; then
    printf '%s\n' '{"reason":"quiet_hours","retry_when":"at or after 08:45 Europe/Madrid","next_command":["./check.sh","positive"]}'
    exit 2
fi
python3 -B "$product/review/rp_review.py" admission > "$lane/$mode.admission.json" || fail
scratch=$(mktemp -d "$lane/.test-$mode-XXXXXXXX") || fail
trap 'rmdir -- "$scratch" 2>/dev/null || true' EXIT
export TMPDIR=$scratch
priority=$(ps -o ni= -p "$$") || fail
increment=$((priority < 15 ? 15 - priority : 0))
systemd-run --user --scope --quiet --collect --expand-environment=no \
    -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
    nice -n "$increment" taskset -c 0-15 python3 -B "$product/tests/run_gate.py" "$mode" \
    > "$lane/$mode.json" 2> "$lane/$mode.log"
rc=$?
cat -- "$lane/$mode.json"
python3 -B - "$lane/$mode.json" "$mode" "$rc" <<'PY'
import json
from pathlib import Path
import sys
path, mode, rc = sys.argv[1:]
expected = (0, "PASS") if mode == "positive" else (1, "EXPECTED_REFUSALS")
try:
    receipt = json.loads(Path(path).read_bytes())
except (OSError, ValueError):
    sys.exit(2)
sys.exit(0 if int(rc) == expected[0] and receipt.get("status") == expected[1] else 2)
PY
[[ $? == 0 ]] || fail
exit "$rc"
