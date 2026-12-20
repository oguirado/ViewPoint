#!/bin/bash
# Session guard: restart ViewPoint BEFORE its session archive hits the core limit (JOURNAL_FULL).
# Why (measured 2026-12-20): every changed capsule frame becomes a journal event; the core refuses new events
# once the session archive (events/ + state) passes 64 MiB, then stops every capsule ("JOURNAL_FULL").
# With two busy Gemini capsules the archive grows ~2.3 MB/min, so a session lasts ~29 min. Hiding tiles or
# a 3 fps wall does not stop it. A fresh session (restart) resets the archive and frees the frame artifacts.
# This guard checks every 60 s and runs tools/recover_all.sh (full restart, ~90 s) at 75 % of the limit.
# Run detached: setsid nohup watch/session_guard.sh >/dev/null 2>&1 < /dev/null &
source "$(dirname "$0")/../tools/_env.sh"
cd "$KIT_ROOT" || exit 2
RUN=$VPKIT_RUN
exec 9>"$RUN/session_guard.lock"; flock -n 9 || { echo '{"ok":false,"error":"ALREADY_RUNNING"}'; exit 2; }
echo $$ > "$RUN/session_guard.pid"
LOG=$RUN/session_guard.log
LIMIT=$((64 * 1024 * 1024)); THRESH=$((LIMIT * 75 / 100))
while true; do
  core=$(pgrep -f 'MetaViewer-linux-arm64/resources/bin/metaviewer-core' | head -1)
  S=""
  [ -n "$core" ] && S=$(ls -l /proc/$core/fd 2>/dev/null | grep -o '/tmp/mv-pkg-[^ ]*/sessions/pkg-[^/]*' | head -1)
  if [ -n "$S" ] && [ -d "$S/events" ]; then
    b=$(du -sb "$S/events" | cut -f1)
    if [ -f "$S/journal-ended.json" ] || [ "$b" -ge "$THRESH" ]; then
      echo "$(date -u +%FT%TZ) rotate: events=$b of $LIMIT ended=$([ -f "$S/journal-ended.json" ] && echo yes || echo no) session=$S" >> "$LOG"
      DISPLAY=$VPKIT_DISPLAY notify-send "ViewPoint session rotation" "Archive at $((b / 1048576)) MB: restarting ViewPoint and capsules (~90 s)" 2>/dev/null
      timeout 600 tools/recover_all.sh >> "$LOG" 2>&1
      echo "$(date -u +%FT%TZ) rotate done rc=$?" >> "$LOG"
      sleep 120
    fi
  fi
  sleep 60
done
