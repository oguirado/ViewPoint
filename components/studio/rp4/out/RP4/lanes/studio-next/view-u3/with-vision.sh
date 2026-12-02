#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
pool='/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/vision_pool.py'
owner=$$
front=SN-VIEW-U3
evidence="${RP4_CHECK_EVIDENCE:-$PWD/evidence}"
mkdir -p -- "$evidence"
while true; do
    if json=$(python3 -B "$pool" acquire --front "$front" --pid "$owner" --timeout 40 --ttl 900); then
        break
    else
        rc=$?
        python3 - "$rc" "$@" >&2 <<'PY'
import json
import sys
print(json.dumps({"reason": "vision pool capacity" if sys.argv[1] == "3" else "vision pool error",
                  "retry_when": "vision slot is granted", "next_command": sys.argv[2:]}))
PY
        if [[ "$rc" != 3 ]]; then exit 2; fi
    fi
done
lease=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["lease_id"])' <<< "$json")
python3 -c 'import json,sys; r=json.load(sys.stdin); print(json.dumps({"status":r["status"],"front":"SN-VIEW-U3","owner_pid":int(sys.argv[1]),"rc":0}))' "$owner" <<< "$json" > "$evidence/vision-acquire.json"
release() {
    local rc=$?
    local json
    if json=$(python3 -B "$pool" release --front "$front" --pid "$owner" --lease-id "$lease"); then
        python3 -c 'import json,sys; print(json.dumps({"status":json.load(sys.stdin)["status"],"rc":0}))' <<< "$json" > "$evidence/vision-release.json"
    else
        printf '%s\n' '{"status":"release_failed","rc":2}' > "$evidence/vision-release.json"
        exit 2
    fi
    exit "$rc"
}
trap release EXIT
"$@"
