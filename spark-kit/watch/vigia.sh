#!/bin/bash
# Vigía: one health check of the Gemini Task automation. Writes $VPKIT_RUN/vigia/STATUS.md and vigia.log,
# and sends a desktop notification when something needs a human or the orchestrator.
# Usage: watch/vigia.sh [profiles...]   (default: gemini-1 gemini-2)
# Loop:  watch/vigia_loop.sh [minutes]  (default 30)
set -u
source "$(dirname "$0")/../tools/_env.sh"
cd "$KIT_ROOT" || exit 2
PROFILES=${*:-gemini-1 gemini-2}
NOW=$(date -u +%FT%TZ); SINCE=$(date -u -d '-60 min' +%FT%TZ)
V=$VPKIT_RUN/vigia; mkdir -p -m 700 "$V"; OUT=$V/STATUS.md; LOG=$V/vigia.log; ALERTS=()
APP=$VPKIT_APP_DIR/metaviewer
vp=no; for p in $(pgrep -f "$APP"); do grep -qa -- '--type=' /proc/$p/cmdline 2>/dev/null || vp=$p; done
[ "$vp" = no ] && ALERTS+=("ViewPoint is not running: tools/start_viewpoint.sh, then re-add the capsules")
{
echo "# Vigía $NOW"; echo; echo "ViewPoint main: $vp"; echo
echo "| profile | capsule | agent | last step (UTC) | idle min | last command |"; echo "|---|---|---|---|---|---|"
for P in $PROFILES; do
  D=$VPKIT_RUN/$P
  cap=$(python3 -I tools/gemini_task.py --profile "$P" view 2>/dev/null | python3 -I -c 'import sys,json;d=json.load(sys.stdin);print(d.get("url") or d.get("error"))' 2>/dev/null)
  ag=down; [ -f "$D/run.pid" ] && kill -0 "$(cat "$D/run.pid")" 2>/dev/null && ag=$(cat "$D/run.pid")
  last=$(tail -n 50 "$D/agent.jsonl" 2>/dev/null | grep -v '"eval"' | tail -1)
  cmd=$(echo "$last" | python3 -I -c 'import sys,json
try: d=json.loads(sys.stdin.read()); print(d.get("command"), d.get("refused") or "", (d.get("args") or {}).get("order") or (d.get("round") or {}).get("order") or "")
except Exception: print("-")')
  # idle = minutes since the last real (non-eval) step; unknown before the first step
  lts=$(grep -v '"eval"' "$D/agent.jsonl" 2>/dev/null | tail -1 | python3 -I -c 'import sys,json
try: print(json.loads(sys.stdin.read()).get("ts",""))
except Exception: print("")')
  if [ -n "$lts" ]; then mt=$(date -d "$lts" +%s); idle=$(( ($(date +%s) - mt) / 60 )); else mt=; idle=-1; fi
  echo "| $P | $cap | $ag | ${lts:-unknown} | $( [ $idle -ge 0 ] && echo $idle || echo '-') | $cmd |"
  case "$cap" in http*) ;; *) ALERTS+=("$P: capsule missing ($cap): tools/recover_all.sh --keep-viewpoint $P");; esac
  [ "$ag" = down ] && ALERTS+=("$P: worker down: $(tail -1 "$D/run.out" 2>/dev/null | cut -c1-160)")
  [ "$ag" != down ] && [ "$idle" -ge 20 ] && ALERTS+=("$P: no worker step for $idle min")
  wts=$(grep waiting_on_endpoint "$D/run.out" 2>/dev/null | tail -1 | python3 -I -c 'import sys,json
try: print(json.loads(sys.stdin.read()).get("ts",""))
except Exception: print("")')
  [ -n "$wts" ] && [[ "$wts" > "${lts:-}" ]] && [ "$ag" != down ] && [ "$idle" -ge 5 ] && ALERTS+=("$P: model endpoint not answering ($(grep waiting_on_endpoint "$D/run.out" | tail -1 | cut -c1-120))")
done
echo; echo "## Deliveries: $VPKIT_DELIVERY_REPO@$VPKIT_DELIVERY_BRANCH (last 60 min)"; echo '```'
gh api "repos/$VPKIT_DELIVERY_REPO/commits?sha=$VPKIT_DELIVERY_BRANCH&path=$VPKIT_DELIVERY_PATH&since=$SINCE&per_page=100" --jq '.[] | .commit.author.date[11:19]+" "+(.commit.message|split("\n")[0])[0:90]' 2>&1 | head -15
echo '```'; echo; echo "## Alerts"; [ ${#ALERTS[@]} -eq 0 ] && echo "none"; for a in "${ALERTS[@]}"; do echo "- $a"; done
} > "$OUT"
echo "$NOW alerts=${#ALERTS[@]} $(printf '%s | ' "${ALERTS[@]}")" >> "$LOG"
if [ ${#ALERTS[@]} -gt 0 ]; then
  DISPLAY=$VPKIT_DISPLAY DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus notify-send -u critical "ViewPoint kit watch" "$(printf '%s\n' "${ALERTS[@]}" | head -4)" 2>/dev/null
  exit 1
fi
exit 0
