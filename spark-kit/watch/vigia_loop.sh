#!/bin/bash
# Run vigia.sh every N minutes (default 30) for the given profiles, detached:
#   setsid nohup watch/vigia_loop.sh 30 gemini-1 gemini-2 >/dev/null 2>&1 &
source "$(dirname "$0")/../tools/_env.sh"
cd "$KIT_ROOT/watch" || exit 2
exec 9>"$VPKIT_RUN/vigia.lock"; flock -n 9 || { echo '{"ok":false,"error":"ALREADY_RUNNING"}'; exit 2; }
echo $$ > "$VPKIT_RUN/vigia.pid"
MIN=${1:-30}; [[ "$MIN" =~ ^[1-9][0-9]*$ ]] || { echo '{"ok":false,"error":"BAD_MINUTES"}'; exit 2; }; shift
while true; do ./vigia.sh "$@"; sleep $(( MIN * 60 )); done
