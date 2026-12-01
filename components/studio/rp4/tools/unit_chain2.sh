#!/usr/bin/env bash
# unit_chain.sh UNIT WRITE_DIR EXTRA_SURFACE GOAL_FILE POST_CMD_FILE
# v2 (LIVE_LINES_RULE_1127: only shared-resource lines, with resource field). Sol xhigh writer -> Astra review (recorded) -> optional post command (live/GPU) ; LIVE_LINES START/END per step
set -u; U=$1; D=$2; X=$3; GF=$4; PF=${5:-}
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4; L=$B/out/RP4/lanes; WW=$B/w_unit_$(echo $U | tr 'A-Z-' 'a-z_'); mkdir -p $WW $D
S=/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/LIVE_LINES.jsonl; SW="python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm"
cd /home/OPERATOR/Documentos/construct-rescate; export LC_ALL=C.UTF-8 TZ=UTC
{ echo "# Sources for $U"; cat $B/RP4_LANE_RULES.md; echo; cat $B/../resume1123/quotes/operator_1126_studio_route.txt $B/../resume1123/quotes/operator_1126_rig_both.txt; } > $WW/ctx.md
{ echo "You are the ${WRITER_NAME:-Sol 6.2} writer (${EFFORT:-xhigh}) for unit $U."; cat $GF; echo; echo "Write surface: ONLY $D (worker cwd)${X:+ and $X}. Everything else under $L is read-only. Leave check.sh (positive rc 0 / negative rc 1 after the intended rejection, rc 2 for harness errors), MANIFEST.json and RESULT.md ([MEASURED] numbers, AUSENTE for anything missing). Heavy work in systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 (16G only after MemAvailable-16G>=20GiB), taskset -c 0-15; inherit niceness. Blender only -b. No GPU yourself, no network, no downloads/installs, no git commits. Refusals print JSON {reason, retry_when, next_command}."; } > $WW/task.md
RR=${D#$L/}; mkdir -p $(dirname $B/dagplan/specs/$RR.brief.md); cp $WW/task.md $B/dagplan/specs/$RR.brief.md
rm -rf $WW/wave; if [ "${SEAT:-}" = muse-wonder ]; then python3 -I /home/OPERATOR/Documentos/swarm-skill/extras/muse-wonder --reason "writer unit $U" --task $WW/task.md --pack $WW/ctx.md --effort ${EFFORT:-high} --perm pleno --ws $D --wall 7200 --parallel 1 --wave-dir $WW/wave > $WW/oneshot.json 2> $WW/oneshot.err; else $SW oneshot --seat ${SEAT:-sol-read} --effort ${EFFORT:-xhigh} --tools --worker-cwd $D --sources $WW/ctx.md --task $WW/task.md --allow-unqualified --wall-s 7200 --wave-dir $WW/wave > $WW/oneshot.json 2> $WW/oneshot.err
$SW wait --wave-dir $WW/wave --timeout-s 7800 > $WW/wait.json 2>&1; fi
R=${D#$L/}; [ -d $L/REV-$R ] && mv $L/REV-$R $L/REV-$R.$(date +%H%M); rm -rf $B/w_astra_rev_$(echo "$R" | tr 'A-Z-' 'a-z_') $B/w_astra3_rev_$(echo "$R" | tr 'A-Z-' 'a-z_')
out=$(WALL=2400 bash $B/tools/${REVIEWER:-astra_review3.sh} $R 2>&1 | tail -1); echo "$U review: $out"
if [ -n "$PF" ] && [ -f "$PF" ]; then echo "{\"at\":\"$(date -Iminutes)\",\"front\":\"3D\",\"event\":\"START\",\"what\":\"$U-post\",\"resource\":\"gpu\"}" >> $S; bash "$PF" > $WW/post.out 2> $WW/post.err; rc=$?; echo "{\"at\":\"$(date -Iminutes)\",\"front\":\"3D\",\"event\":\"END\",\"what\":\"$U-post\",\"resource\":\"gpu\",\"rc\":$rc}" >> $S; echo "post rc=$rc"; tail -c 1500 $WW/post.out; fi
echo "chain end $(date -Iminutes)"
