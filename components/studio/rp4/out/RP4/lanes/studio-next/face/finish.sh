#!/usr/bin/env bash
# Invoke once every frame in evidence/delivery-frames.jsonl has finished.
set -euo pipefail
cd "$(dirname "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
if [[ -f MANIFEST.json ]]; then
  printf '%s\n' '{"reason":"the lane is already sealed","retry_when":"a new authorized run is requested","next_command":"./check.sh positive"}'
  exit 2
fi
if [[ ! -f take.mp4 ]]; then
  python3 scope.py assemble-take --exec python3 assemble.py take
fi
if [[ ! -f evidence/still-frames.json ]]; then
  python3 scope.py assemble-sheets --exec python3 assemble.py sheets
fi
if [[ ! -f REVIEW_blind.mp4 ]]; then
  python3 scope.py assemble-review --exec python3 assemble.py review
fi
./check.sh positive
rc=0
./check.sh negative || rc=$?
if [[ $rc != 1 ]]; then
  exit 2
fi
rc=0
./check.sh invalid || rc=$?
if [[ $rc != 2 ]]; then
  exit 2
fi
python3 seal.py complete > .runtime/seal.out
