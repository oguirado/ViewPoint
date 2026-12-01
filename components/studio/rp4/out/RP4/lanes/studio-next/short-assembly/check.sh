#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
case "${1:-}" in
  positive|negative)
    if [[ "$#" == 1 ]]; then exec ./run.sh "$1"; fi ;;
esac
printf '%s\n' '{"reason":"invalid_mode","retry_when":"choose positive or negative","next_command":["./check.sh","positive"]}'
exit 2
