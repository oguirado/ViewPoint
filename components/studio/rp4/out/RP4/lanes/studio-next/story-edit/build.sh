#!/usr/bin/env bash
set -uo pipefail
here=$(cd -P -- "$(dirname -- "$0")" && pwd -P) || exit 2
exec bash "$here/scope.sh" build "$@"
