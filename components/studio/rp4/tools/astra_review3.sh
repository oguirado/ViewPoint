#!/usr/bin/env bash
# Usage: glm_review.sh UNIT   -> Astra 6.2 high (astra) review of writer lane out/RP4/lanes/UNIT, writes REV-UNIT/review.json
# Operator ruling quotes/operator_1125_glm_ruling.txt (30dd7f4d): GLM effort always high; pack+task <= 32 KB; quote text, not line numbers.
# Larger/hardest reviews: use api_review.sh (carbon-api high).
set -u; U="$1"; B=/home/OPERATOR/Documentos/construct-rescate/build/rp4; L=$B/out/RP4/lanes; W=$L/$U; R=$L/REV-$U
WD=$B/w_astra3_rev_$(echo "$U" | tr 'A-Z-' 'a-z_'); mkdir -p "$R" "$WD"; : > "$R/check_rc.txt"
cd "$W" || exit 7
for m in positive negative; do systemd-run --user --scope -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u DISPLAY taskset -c ${CORES:-0-15} nice -n ${NICE:-0} bash ./check.sh $m > "$R/check_$m.out" 2>&1; rc=$?; tries=0; while { [ $rc = 2 ] || [ $rc = 3 ]; } && grep -q -E "\"reason\": *\"(ram_admission[a-z_]*|admission[a-z_]*)\"" "$R/check_$m.out" && [ $tries -lt 30 ]; do sleep 120; tries=$((tries+1)); systemd-run --user --scope -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u DISPLAY taskset -c ${CORES:-0-15} nice -n ${NICE:-0} bash ./check.sh $m > "$R/check_$m.out" 2>&1; rc=$?; done; echo "$m rc=$rc (admission retries $tries)" >> "$R/check_rc.txt"; done
CTX="$WD/ctx.md"; BUDGET=${CTX_BUDGET:-90000}
{
  echo "# Review context for $U (assembled by the orchestrator; excerpts marked)"
  echo; echo "## check_rc.txt (orchestrator ran check.sh just now)"; cat "$R/check_rc.txt"
  echo; echo "## check positive (tail)"; tail -c 2500 "$R/check_positive.out"
  echo; echo "## check negative (tail)"; tail -c 2500 "$R/check_negative.out"
  echo; echo "## brief"; head -c 5000 "$B/dagplan/specs/$U.brief.md"
  for f in RESULT.md receipt.json check.sh ${EXTRA:-}; do [ -f "$W/$f" ] || continue; s=$(stat -c%s "$W/$f"); echo; echo "## $f ($s bytes, sha256 $(sha256sum "$W/$f" | cut -c1-64))"; if [ "$s" -gt 4000 ]; then head -c 2000 "$W/$f"; echo; echo "[... middle omitted ...]"; tail -c 2000 "$W/$f"; else cat "$W/$f"; fi; done
  [ -f "$W/RESULT.md" ] && { echo; echo "## RESULT.md (full)"; cat "$W/RESULT.md"; }
  for rf in ${REF_FILES:-$B/out/RP4/lanes/studio-next/ctx-1128q/STRATEGY_QUALITY_1128.md $B/RP4_LANE_RULES.md}; do [ -f "$rf" ] && { echo; echo "## reference: $(basename "$rf")"; cat "$rf"; }; done
} > "$CTX.full"
head -c "$BUDGET" "$CTX.full" | sed -E 's/[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]+)?)?([+-][0-9]{2}:?[0-9]{2}|Z)?/[ts]/g; s/\b1[6-9][0-9]{8}(\.[0-9]+)?\b/[epoch]/g; s@/tmp/[[:alnum:]_.-]+@[tmpdir]@g; s@/run/user/[0-9]+@[rundir]@g; s@\btmp\.[A-Za-z0-9]{8,}\b@[tmp]@g; s/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[uuid]/g' > "$CTX"
echo "# note: timestamps/epochs/uuids in this context were masked as [ts]/[epoch]/[uuid] by the orchestrator" >> "$CTX"
cat > "$WD/task.md" <<T
You are the independent verdict reviewer (${RNAME:-Astra 6.2}, high effort, read-only) of writer unit $U, under the BOUNDED rubric (operator rulings r34 and 27 Nov: no bureaucracy, maximum progress). The context holds the brief, deliverable excerpts and the outputs of check.sh positive/negative that the orchestrator just ran on this host. Verdict rules: ACCEPT when (a) the positive check exits 0 and the negative check exits 1 with the intended rejections, and (b) no evidence shows that a claimed result is false, faked, unbound, or that a safety rule was broken. Any other improvement (hardening, provenance depth, extra controls, style, scope extensions) is non_blocking and goes to the backlog. A harness exit 2/3 caused by the review environment (scope or niceness mismatch, admission) is non_blocking if the writer's own receipts show rc 0/1 under the declared scope. Use FIX only for a blocking defect, and quote the exact text it relies on. Answer with ONE strict JSON object only: {"verdict":"ACCEPT"|"FIX","findings":[{"severity":"blocking|non_blocking","quote":"...","detail":"..."}],"summary":"..."}
T
cd /home/OPERATOR/Documentos/construct-rescate
RSEAT=${RSEAT:-astra-read}; export RSEAT
if [ "$RSEAT" = muse-wonder ]; then
  rm -rf "$WD/wwave" "$WD/wave" "$WD/ws"; mkdir -p "$WD/wave/receipts" "$WD/ws"; LC_ALL=C.UTF-8 TZ=UTC python3 -I /home/OPERATOR/Documentos/swarm-skill/extras/muse-wonder --reason "cross-family verdict review of $U" --task "$WD/task.md" --pack "$CTX" --effort high --perm sintesis --ws "$WD/ws" --wall ${WALL:-1500} --parallel 1 --wave-dir "$WD/wwave" > "$WD/oneshot.json" 2>"$WD/oneshot.err"
  python3 - "$WD" <<'PYW'
import json,sys,glob,os
wd=sys.argv[1]; outs=sorted(glob.glob(f"{wd}/wwave/out/*.md")); s=open(outs[-1]).read() if outs else ""
json.dump({"result":s,"outcome":"done" if s else "failed","receipt_path":(sorted(glob.glob(f"{wd}/wwave/receipts/*.json")) or [None])[-1]},open(f"{wd}/wave/receipts/wonder.receipt.json","w"))
PYW
else
EFF="--effort high"; case "$RSEAT" in carbon*) EFF="";; esac
LC_ALL=C.UTF-8 TZ=UTC python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm oneshot --seat $RSEAT $EFF --sources "$CTX" --task "$WD/task.md" --allow-unqualified --wall-s ${WALL:-1500} --wave-dir "$WD/wave" > "$WD/oneshot.json" 2>"$WD/oneshot.err"
LC_ALL=C.UTF-8 TZ=UTC python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm wait --wave-dir "$WD/wave" --timeout-s $(( ${WALL:-1500} + 300 )) > "$WD/wait.json" 2>&1
fi
python3 - "$WD" "$R" <<'PY'
import json,hashlib,re,sys
import glob
wd,r=sys.argv[1],sys.argv[2]; o={}
for fr in sorted(glob.glob(f"{wd}/wave/receipts/*.receipt.json")): o=json.load(open(fr))
s=o.get("result") or ""; s=s if isinstance(s,str) else json.dumps(s)
m=re.search(r'"verdict"\s*:\s*"(ACCEPT|FIX|PASS|REVISE|FAIL)"',s); v=m.group(1) if m else "FIX"
rv={"verdict":v,"reviewer_seat":__import__("os").environ.get("RSEAT","astra-read"),"effort":"high","outcome":o.get("outcome"),"receipt_path":o.get("receipt_path"),"raw_review_text":s,"raw_review_sha256":hashlib.sha256(s.encode()).hexdigest(),"check_rc":open(f"{r}/check_rc.txt").read(),"context_sha256":hashlib.sha256(open(f"{wd}/ctx.md","rb").read()).hexdigest(),"operator_ruling":"build/resume1123/quotes/operator_astra_reviewer_1126.txt"}
json.dump(rv,open(f"{r}/review.json","w"),indent=1); print("VERDICT",v,o.get("outcome"),rv["check_rc"].replace("\n"," "))
PY
