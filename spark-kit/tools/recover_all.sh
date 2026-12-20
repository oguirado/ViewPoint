#!/bin/bash
# Fast full recovery: ViewPoint + Firefox capsules (Agent) + Gemini ready + vision workers + watch.
# Capsule creation is size-independent: vp_window.sh add-capsule finds the dialog search box in the frame.
# Usage: tools/recover_all.sh [--keep-viewpoint] [profiles...]     (default profiles: gemini-1 gemini-2)
#   --keep-viewpoint  do not restart ViewPoint; only (re)create missing capsules and workers.
# Stops existing workers of the given profiles first. Prints one JSON line per stage and a final summary.
set -u
source "$(dirname "$0")/_env.sh"
cd "$KIT_ROOT" || exit 2
KEEP=0; [ "${1:-}" = "--keep-viewpoint" ] && { KEEP=1; shift; }
PROFILES=${*:-gemini-1 gemini-2}
T0=$(date +%s); el() { echo $(( $(date +%s) - T0 )); }
log() { echo "{\"t\":$(el),\"stage\":\"$1\",\"detail\":\"$2\"}"; }
VW=tools/vp_window.sh; GT="python3 -I tools/gemini_task.py"

# 0. stop current workers of these profiles (by recorded PID; never by pattern)
for P in $PROFILES; do
  f=$VPKIT_RUN/$P/run.pid; [ -f $f ] && kill -0 "$(cat $f)" 2>/dev/null && kill -TERM "$(cat $f)" && log stop_worker "$P $(cat $f)" && for i in 1 2 3 4 5; do kill -0 "$(cat $f)" 2>/dev/null || break; sleep 1; done
done

# 1. ViewPoint
if [ $KEEP = 0 ]; then
  out=$(tools/start_viewpoint.sh --restart); log viewpoint "$(echo "$out" | tr -d '"' | cut -c1-120)"
  echo "$out" | grep -q '"ok":true' || exit 3
fi
for i in $(seq 1 30); do DISPLAY=$VPKIT_DISPLAY xdotool search --onlyvisible --name '^MetaViewer$' >/dev/null 2>&1 && break; sleep 0.5; done
sleep 2

# 2. capsules (only the missing ones)
for P in $PROFILES; do
  N=${P#gemini-}
  if $GT --profile $P view 2>/dev/null | grep -q '"ok": true'; then log capsule "$P already present"; continue; fi
  $VW add-capsule $P >/dev/null
  $GT --profile $P view 2>/dev/null | grep -q '"ok": true' || { sleep 5; $VW add-capsule $P >/dev/null; }   # a just-started UI can miss the first try
  $GT --profile $P view | grep -q '"ok": true' && log capsule "$P created" || { log capsule "$P FAILED"; $VW snap fail_$P; log abort "capsule $P missing: workers NOT started"; exit 4; }
done

# 3. Firefox -> Gemini ready (restore page, URL, translation popup), in parallel
prep() {
python3 -I - "$1" <<'EOF'
import sys, time, os
sys.path.insert(0, 'tools'); import gemini_task as g
c = g.Capsule(sys.argv[1])
for _ in range(40):                                   # wait for the Firefox window
    if any(w['size'] == [1280, 900] for w in c.windows()): break
    time.sleep(0.5)
t = ' '.join(w['title'] for w in c.windows())
if 'Restaurar' in t or 'Restore' in t:
    c.click((719, 634)); time.sleep(1.5)              # "Start new session" on Firefox's restore page (layout measured on 1280x900)
if 'gemini.google.com' not in t and 'Gemini' not in t:
    c.key('ctrl+l'); time.sleep(0.3); c.type('gemini.google.com/app'); c.key('Return')
mode = None
for _ in range(40):                                   # page ready = Chat/Task pills visible
    f = c.snap('prep'); mode = c.mode(f)
    if mode: break
    time.sleep(0.5)
if any(w['size'] and w['size'][0] < 900 for w in c.windows()):
    c.click((820, 373)); time.sleep(0.5)              # translation offer: Cancelar
f = c.snap('prep'); on = c.vpn_on(f)[0]
print('{"profile":"%s","vpn":%s,"mode":"%s","frame":"%s"}' % (sys.argv[1], str(on).lower(), mode, f))
EOF
}
PREP_OUT=$(for P in $PROFILES; do prep $P & done; wait)
echo "$PREP_OUT"
if echo "$PREP_OUT" | grep -q '"mode":"None"' || [ $(echo "$PREP_OUT" | grep -c '"profile"') -ne $(echo $PROFILES | wc -w) ]; then
  log abort "a capsule is not on a ready page (see frames above): workers NOT started"; exit 5
fi
log prep "done"

# 4. workers + 5. vigía (one throwaway warm-up call per worker first: a freshly started model backend can take 30-40 s on its first frame)
WARM=$VPKIT_RUN/eval/one.json   # optional: one labelled real frame (docs/04_WORKERS_AND_WATCH.md); skipped if absent
[ -f "$WARM" ] && { for P in $PROFILES; do timeout 200 python3 -I tools/gemini_task_agent.py --profile $P --eval "$WARM" >/dev/null 2>&1 & done; wait; }
log warmup "done"
for P in $PROFILES; do tools/start_gemini_agent.sh $P | cut -c1-120; done
vp=$VPKIT_RUN/vigia.pid
[ -f $vp ] && kill -0 "$(cat $vp)" 2>/dev/null || { setsid nohup watch/vigia_loop.sh 30 $PROFILES >/dev/null 2>&1 < /dev/null & }
sleep 1; log done "total ${PROFILES// /,} in $(el)s; viewers: $(for P in $PROFILES; do $GT --profile $P view | python3 -I -c 'import sys,json; print(json.load(sys.stdin).get("url",""))'; done | tr '\n' ' ')"
