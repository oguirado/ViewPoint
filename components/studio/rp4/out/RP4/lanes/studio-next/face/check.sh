#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
if [[ -f MANIFEST.json ]]; then
    mkdir -p .runtime
    export RP4_CHECK_EVIDENCE
    RP4_CHECK_EVIDENCE="$(mktemp -d "$PWD/.runtime/check.XXXXXXXX")"
else
    unset RP4_CHECK_EVIDENCE
fi
exec python3 check_face.py "$@"
