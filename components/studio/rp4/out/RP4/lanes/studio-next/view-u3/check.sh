#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
mode="${1:-positive}"
if [[ $# -gt 1 || ( "$mode" != positive && "$mode" != negative ) ]]; then
    printf '%s\n' '{"status":"HARNESS_ERROR","reason":"invalid mode","retry_when":"a valid mode is selected","next_command":["./check.sh","positive"],"rc":2}'
    exit 2
fi
mkdir -p .runtime/checks
work=$(mktemp -d "$PWD/.runtime/checks/$mode.XXXXXX")
export RP4_CHECK_EVIDENCE="$work"
fail() {
    printf '{"status":"HARNESS_ERROR","reason":"%s","retry_when":"the scope receipt can be rerun","next_command":["./check.sh","%s"],"rc":2}\n' "$1" "$mode"
    exit 2
}
if [[ "$mode" == positive ]]; then
    python3 scope.py geometry take.blend --python measure.py -- geometry "$work/geometry.json" || fail "positive geometry scope failed"
else
    python3 scope.py profile ../view-u1b/take.blend --python measure.py -- profile "$work/profile.json" || fail "profile contrast scope failed"
    python3 scope.py contrasts take.blend --python measure.py -- contrasts "$work/contrasts.json" || fail "geometric contrast scope failed"
fi
rc=0
./with-vision.sh python3 verify.py "$mode" "$work" || rc=$?
case "$mode:$rc" in
    positive:0|negative:1) exit "$rc" ;;
    *) exit 2 ;;
esac
