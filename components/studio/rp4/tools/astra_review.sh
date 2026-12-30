#!/usr/bin/env bash
# Usage: glm_review.sh UNIT   -> Astra 6.2 high (astra) review of writer lane out/RP4/lanes/UNIT, writes REV-UNIT/review.json
# Operator ruling quotes/operator_1125_glm_ruling.txt (30dd7f4d): GLM effort always high; pack+task <= 32 KB; quote text, not line numbers.
# Larger/hardest reviews: use api_review.sh (carbon-api high).
set -u; U="$1"; B=/home/OPERATOR/Documentos/construct-rescate/build/rp4; L=$B/out/RP4/lanes; W=$L/$U; R=$L/REV-$U
WD=$B/w_astra_rev_$(echo "$U" | tr 'A-Z-' 'a-z_'); mkdir -p "$R" "$WD"; : > "$R/check_rc.txt"
cd "$W" || exit 7
for m in positive negative; do systemd-run --user --scope -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u DISPLAY taskset -c ${CORES:-0-15} nice -n ${NICE:-15} bash ./check.sh $m > "$R/check_$m.out" 2>&1; rc=$?; tries=0; while [ $rc = 2 ] && grep -q -i -E "admission|headroom" "$R/check_$m.out" && [ $tries -lt 30 ]; do sleep 120; tries=$((tries+1)); systemd-run --user --scope -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u DISPLAY taskset -c ${CORES:-0-15} nice -n ${NICE:-15} bash ./check.sh $m > "$R/check_$m.out" 2>&1; rc=$?; done; echo "$m rc=$rc (admission retries $tries)" >> "$R/check_rc.txt"; done
CTX="$WD/ctx.md"; BUDGET=${CTX_BUDGET:-90000}
{
  echo "# Review context for $U (assembled by the orchestrator; excerpts marked)"
  echo; echo "## check_rc.txt (orchestrator ran check.sh just now)"; cat "$R/check_rc.txt"
  echo; echo "## check positive (tail)"; tail -c 2500 "$R/check_positive.out"
  echo; echo "## check negative (tail)"; tail -c 2500 "$R/check_negative.out"
  echo; echo "## brief"; head -c 5000 "$B/dagplan/specs/$U.brief.md"
  for f in RESULT.md receipt.json check.sh ${EXTRA:-}; do [ -f "$W/$f" ] || continue; s=$(stat -c%s "$W/$f"); echo; echo "## $f ($s bytes, sha256 $(sha256sum "$W/$f" | cut -c1-64))"; if [ "$s" -gt 4000 ]; then head -c 2000 "$W/$f"; echo; echo "[... middle omitted ...]"; tail -c 2000 "$W/$f"; else cat "$W/$f"; fi; done
} > "$CTX.full"
head -c "$BUDGET" "$CTX.full" | sed -E 's/[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]+)?)?([+-][0-9]{2}:?[0-9]{2}|Z)?/[ts]/g; s/\b1[6-9][0-9]{8}(\.[0-9]+)?\b/[epoch]/g; s/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[uuid]/g' > "$CTX"
echo "# note: timestamps/epochs/uuids in this context were masked as [ts]/[epoch]/[uuid] by the orchestrator" >> "$CTX"
cat > "$WD/task.md" <<T
You are the cross-family reviewer (Astra 6.2, high effort, read-only) of the writer unit $U. The context file holds its brief, deliverable excerpts, and the outputs of its check.sh positive/negative that the orchestrator ran on this host just now. Review against the brief: faked or authored evidence, unconditional passes, contract drift, weakened gates, unbound outputs, safety rules. Quote the exact text you rely on (no line numbers). Answer with ONE strict JSON object only: {"verdict":"ACCEPT"|"FIX","findings":[{"severity":"blocking|non_blocking","quote":"...","detail":"..."}],"summary":"..."}
T
cd /home/OPERATOR/Documentos/construct-rescate
LC_ALL=C.UTF-8 TZ=UTC python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm oneshot --seat astra-read --effort high --sources "$CTX" --task "$WD/task.md" --allow-unqualified --wall-s ${WALL:-1500} --wave-dir "$WD/wave" > "$WD/oneshot.json" 2>"$WD/oneshot.err"
LC_ALL=C.UTF-8 TZ=UTC python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm wait --wave-dir "$WD/wave" --timeout-s $(( ${WALL:-1500} + 300 )) > "$WD/wait.json" 2>&1
python3 - "$WD" "$R" <<'PY'
import json,hashlib,re,sys
import glob
wd,r=sys.argv[1],sys.argv[2]; o={}
for fr in sorted(glob.glob(f"{wd}/wave/receipts/*.receipt.json")): o=json.load(open(fr))
s=o.get("result") or ""; s=s if isinstance(s,str) else json.dumps(s)
m=re.search(r'"verdict"\s*:\s*"(ACCEPT|FIX|PASS|REVISE|FAIL)"',s); v=m.group(1) if m else "FIX"
rv={"verdict":v,"reviewer_seat":"astra-read","effort":"high","outcome":o.get("outcome"),"receipt_path":o.get("receipt_path"),"raw_review_text":s,"raw_review_sha256":hashlib.sha256(s.encode()).hexdigest(),"check_rc":open(f"{r}/check_rc.txt").read(),"context_sha256":hashlib.sha256(open(f"{wd}/ctx.md","rb").read()).hexdigest(),"operator_ruling":"build/resume1123/quotes/operator_astra_reviewer_1126.txt"}
json.dump(rv,open(f"{r}/review.json","w"),indent=1); print("VERDICT",v,o.get("outcome"),rv["check_rc"].replace("\n"," "))
PY
