#!/usr/bin/env bash
set -uo pipefail
here=$(cd -P -- "$(dirname -- "$0")" && pwd -P) || exit 2
if [[ ${1-} == positive || ${1-} == negative ]]; then
  mode=$1
  shift
  exec bash "$here/scope.sh" "check-$mode" "$@"
fi
exec bash "$here/scope.sh" invalid-check
