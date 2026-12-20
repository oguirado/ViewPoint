#!/bin/bash
# Black-box recorder for capsule deaths. Polls every second: ViewPoint main, mv-daemon-adapter,
# each capsule's Xvfb / xpra / firefox-bin. On any change it appends a line to $VPKIT_RUN/capsule_watch.log
# with a ps snapshot of the adapter tree and the last journal lines. Run detached:
#   setsid nohup watch/capsule_watch.sh >/dev/null 2>&1 &
source "$(dirname "$0")/../tools/_env.sh"
exec 9>"$VPKIT_RUN/capsule_watch.lock"; flock -n 9 || { echo '{"ok":false,"error":"ALREADY_RUNNING"}'; exit 2; }
echo $$ > "$VPKIT_RUN/capsule_watch.pid"
LOG=$VPKIT_RUN/capsule_watch.log; prev=""
APP=$VPKIT_APP_DIR/metaviewer
while true; do
  vp=$(for p in $(pgrep -f "$APP"); do grep -qa -- '--type=' /proc/$p/cmdline 2>/dev/null || echo $p; done | head -1)
  ad=$(pgrep -x mv-daemon-adapt | head -1)
  caps=$(for x in $(pgrep -x xpra); do d=$(tr '\0' ' ' < /proc/$x/cmdline 2>/dev/null | grep -o 'start-desktop :[0-9]*' | cut -d' ' -f2); c=$(tr '\0' '\n' < /proc/$x/cmdline 2>/dev/null | grep -o 'firefox-[a-z]*-[0-9]*' | head -1); ff=$(pgrep -P $x -x firefox-bin | head -1); echo "$c:$d:xpra=$x:ff=${ff:-none}"; done | sort | tr '\n' ' ')
  xv=; [ -n "$ad" ] && xv=$(pgrep -x Xvfb -P "$ad" | tr '\n' ',')
  cur="vp=$vp adapter=$ad xvfb=[$xv] $caps"
  if [ "$cur" != "$prev" ]; then
    {
      echo "$(date -u +%FT%T.%3NZ) $cur"
      if [ -n "$prev" ]; then
        echo "  prev: $prev"
        [ -n "$ad" ] && pstree -p "$ad" 2>/dev/null | grep -E "Xvfb|xpra|firefox-bin" | head -6 | sed 's/^/  ps: /'
        journalctl --user --since "-20 s" --no-pager 2>/dev/null | tail -5 | sed 's/^/  j: /'
        journalctl -k --since "-20 s" --no-pager 2>/dev/null | tail -3 | sed 's/^/  k: /'
      fi
    } >> "$LOG"
    prev=$cur
  fi
  sleep 1
done
