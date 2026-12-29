#!/usr/bin/env bash
# Continue the current take in a user service. Every Blender command still opens its own limited scope.
set -euo pipefail
cd "$(dirname "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
attempt=0
while true; do
  rc=0
  python3 scope.py delivery-resume take.blend --python render_face.py -- delivery || rc=$?
  if [[ $rc == 0 ]]; then
    break
  fi
  if [[ $rc != 2 ]] && ! rg -q '"reason": "(RAM checkpoint|Toro window)"' evidence/delivery-resume.log; then
    exit "$rc"
  fi
  attempt=$((attempt+1))
  mv evidence/delivery-resume-scope.json "evidence/delivery-paused-${attempt}-scope.json"
  if [[ -f evidence/delivery-resume.log ]]; then
    mv evidence/delivery-resume.log "evidence/delivery-paused-${attempt}.log"
  fi
  sleep 45
done
./finish.sh
