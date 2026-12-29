#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 TMPDIR="$PWD"
unset DISPLAY WAYLAND_DISPLAY
case "${1:-}" in
  build) script=assemble.py ;;
  positive|negative) script=verify.py ;;
  *)
    printf '%s\n' '{"reason":"invalid_mode","retry_when":"choose build, positive, or negative","next_command":["./check.sh","positive"]}'
    exit 2 ;;
esac
python3 shortlib.py "$1" || exit 2
scoped() {
  systemd-run --user --scope --quiet -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
    nice -n 15 taskset -c 0-15 python3 "$script" "$1"
}
rc=0
if [[ "$1" == negative ]]; then
  output=$(scoped "$1") || rc=$?
  printf '%s\n' "$output"
  if [[ "$rc" == 1 ]] && python3 -c \
    'import json, sys; sys.exit(json.load(sys.stdin).get("status") != "REJECTED_AS_INTENDED")' \
    <<< "$output" 2>/dev/null; then
    exit 1
  fi
else
  scoped "$1" || rc=$?
  if [[ "$rc" == 0 ]]; then exit 0; fi
fi
if [[ "$rc" != 2 ]]; then
  printf '%s\n' '{"reason":"scoped_execution_failed","retry_when":"the user scope and CPU affinity are available","next_command":["./check.sh","positive"]}'
fi
exit 2
