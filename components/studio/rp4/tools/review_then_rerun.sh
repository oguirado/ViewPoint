#!/usr/bin/env bash
# review_then_rerun.sh WDIR LABEL RERUN_DIR RERUN_CMD...
# Runs a GLM-high oneshot review (WDIR/ctx.md + WDIR/task.md) synchronously in its own session,
# parses the verdict from the wave receipt, and on ACCEPT runs RERUN_CMD in RERUN_DIR, logging START/END to LIVE_LINES.
set -u; W=$1; LABEL=$2; RD=$3; shift 3
S=/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/LIVE_LINES.jsonl
SW="python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm"
cd /home/OPERATOR/Documentos/construct-rescate; rm -rf "$W/wave"
export LC_ALL=C.UTF-8 TZ=UTC
$SW oneshot --seat glm-read --effort high --sources "$W/ctx.md" --task "$W/task.md" --allow-unqualified --wall-s 1500 --wave-dir "$W/wave" > "$W/oneshot.json" 2> "$W/oneshot.err"
$SW wait --wave-dir "$W/wave" --timeout-s 1800 > "$W/wait.json" 2>&1
v=$(python3 - "$W/wave" <<'P'
import json,re,sys,glob
s=""
for f in glob.glob(sys.argv[1]+"/receipts/*.receipt.json"):
    r=json.load(open(f)).get("result"); s+= r if isinstance(r,str) else json.dumps(r)
m=re.search(r'"verdict"\s*:\s*"(ACCEPT|FIX)"',s); print(m.group(1) if m else "NONE")
P
)
echo "verdict $v"
[ "$v" = ACCEPT ] || { echo "{\"at\":\"$(date -Iminutes)\",\"front\":\"3D\",\"event\":\"HOLD\",\"what\":\"$LABEL\",\"note\":\"review verdict $v; orchestrator decides\"}" >> "$S"; exit 3; }
cd "$RD"; echo "{\"at\":\"$(date -Iminutes)\",\"front\":\"3D\",\"event\":\"START\",\"what\":\"$LABEL\"}" >> "$S"
"$@"; rc=$?
echo "{\"at\":\"$(date -Iminutes)\",\"front\":\"3D\",\"event\":\"END\",\"what\":\"$LABEL\",\"rc\":$rc}" >> "$S"; echo "rc=$rc"; exit $rc
