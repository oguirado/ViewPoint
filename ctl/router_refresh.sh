#!/usr/bin/env bash
# Rebuild and verify the tracked ViewPoint router and route indexes.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
command -v python3 >/dev/null 2>&1 || { printf '%s\n' '{"code":"ROUTER_REFRESH_NO_PYTHON","reason":"python3 is not on PATH.","retry_after":null,"next_command":null}' >&2 2>/dev/null || true; exit 127; }
command -v systemd-run >/dev/null 2>&1 || { printf '%s\n' '{"code":"ROUTER_REFRESH_NO_SYSTEMD_RUN","reason":"systemd-run is required for the memory cap.","retry_after":null,"next_command":null}' >&2 2>/dev/null || true; exit 127; }
export ROUTER_REFRESH_ROOT="$root"
set +e
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -- env ROUTER_REFRESH_ROOT="$root" bash -c 'python3 -B "$ROUTER_REFRESH_ROOT/tools/rebuild_monorepo_indexes.py"'
rc=$?
set -e
if [ "$rc" -ne 0 ]; then
  printf '%s\n' "{\"code\":\"ROUTER_REFRESH_FAILED\",\"reason\":\"index rebuild failed with rc=$rc; rerun after the failure cause is fixed.\",\"retry_after\":null,\"next_command\":null}" >&2 2>/dev/null || true
fi
exit "$rc"
