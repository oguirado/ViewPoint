#!/usr/bin/env bash
# Usage: api_review.sh UNIT   (writer lane out/RP4/lanes/UNIT; writes out/RP4/lanes/REV-UNIT/review.json)
# carbon-api --effort high (operator ruling OPERATOR_1125_CARBON_API.txt 1c6cf874); checks run mechanically here.
set -u; U="$1"; B=/home/OPERATOR/Documentos/construct-rescate/build/rp4; L=$B/out/RP4/lanes; W=$L/$U; R=$L/REV-$U; WD=$B/w_api_rev_$(echo "$U" | tr 'A-Z-' 'a-z_'); mkdir -p "$R" "$WD"; echo LIBRE > "$WD/PARADA.txt"; : > "$R/check_rc.txt"
cd "$W" || exit 7
for m in positive negative; do systemd-run --user --scope -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u DISPLAY taskset -c ${CORES:-0-15} nice -n ${NICE:-15} bash ./check.sh $m > "$R/check_$m.out" 2>&1; rc=$?; tries=0; while [ $rc = 2 ] && grep -q -i -E "admission|headroom" "$R/check_$m.out" && [ $tries -lt 30 ]; do sleep 120; tries=$((tries+1)); systemd-run --user --scope -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u DISPLAY taskset -c ${CORES:-0-15} nice -n ${NICE:-15} bash ./check.sh $m > "$R/check_$m.out" 2>&1; rc=$?; done; echo "$m rc=$rc (admission retries $tries)" >> "$R/check_rc.txt"; done
tail -c 10000 "$R/check_positive.out" > "$R/check_positive.tail"; tail -c 10000 "$R/check_negative.out" > "$R/check_negative.tail"
mkdir -p "$R/excerpts"; SRC="$B/dagplan/specs/$U.brief.md"; for f in RESULT.md receipt.json check.sh ${EXTRA:-} implementation.patch branch.patch CHAIN.json REPEATS.json DIAGNOSIS.md preflight.json inference.json FROZEN.json REVIEW_REQUEST.json; do [ -f "$W/$f" ] || continue; if [ $(stat -c%s "$W/$f") -gt ${EXCERPT_MAX:-18000} ]; then { echo "# EXCERPT of $W/$f ($(stat -c%s "$W/$f") bytes, sha256 $(sha256sum "$W/$f" | cut -c1-64)): first 9000 and last 9000 bytes"; head -c 9000 "$W/$f"; echo; echo "[... middle omitted ...]"; tail -c 9000 "$W/$f"; } > "$R/excerpts/$f.excerpt"; SRC="$SRC,$R/excerpts/$f.excerpt"; else SRC="$SRC,$W/$f"; fi; done
SRC="$SRC,$R/check_positive.tail,$R/check_negative.tail,$R/check_rc.txt"
[ -n "${EXTRA_SRC:-}" ] && SRC="$SRC,$EXTRA_SRC"
cat > "$WD/task.md" <<T
You are the cross-family reviewer (Gemini Carbon API seat, high effort, no tools) of the Sol writer unit $U. The pack holds its brief, deliverables and the outputs of its check.sh positive/negative, run mechanically by the orchestrator on this host just now (rc values in check_rc.txt). Review against the brief: faked or authored evidence, unconditional passes, contract drift, weakened gates, unbound outputs, safety rules. Files in the pack (search for each by name): $(echo "$SRC" | tr "," "\n" | xargs -n1 basename | tr "\n" " "). Answer with ONE strict JSON object only (escape quotes): {"verdict":"ACCEPT"|"FIX","findings":[{"severity":"blocking|non_blocking","file_line":"...","detail":"..."}],"summary":"..."}
T
cd /home/OPERATOR/Documentos/construct-rescate
ALLOW=(--allow-regex '00000000-0000-0000-0000-000000000000'); ok=0
for i in $(seq 1 12); do python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm pack --wave-dir "$WD" --family gemini "${ALLOW[@]}" --sources "$SRC" >"$WD/pack.out" 2>"$WD/pack.err" && { ok=1; break; }; t=$(python3 -c 'import json,sys,re;d=json.load(open(sys.argv[1]));print(re.escape(d["text"]) if d.get("reason")=="pack_volatile_or_marker" else "")' "$WD/pack.out" 2>/dev/null); [ -z "$t" ] && break; ALLOW+=(--allow-regex "$t"); done
[ $ok = 1 ] || { echo PACK_FAIL; tail -c 400 "$WD/pack.out"; exit 5; }
LC_ALL=C.UTF-8 TZ=UTC python3 -I /home/OPERATOR/Documentos/swarm-skill/swarm run --wave-dir "$WD" --seat ${SEAT:-carbon-api} --effort ${EFFORT:-high} --pack "$WD/pkg_gemini.md" --tasks "$WD/task.md" --budget-tokens 3000000 --allow-unqualified --wall-s ${WALL:-1500} > "$WD/run.json" 2>&1
python3 - "$WD" "$R" <<'PY'
import json,hashlib,re,sys
import os
wd,r=sys.argv[1],sys.argv[2]
try:
    raw=json.load(open(f"{wd}/slots/slot_001.json")); x=raw[-1]["result"] if isinstance(raw,list) else raw.get("result",raw)
except Exception:
    x=json.load(open(f"{wd}/receipts/slot_001.receipt.json")).get("result")
s=x if isinstance(x,str) else json.dumps(x)
m=re.search(r'"verdict"\s*:\s*"(ACCEPT|FIX)"',s); v=m.group(1) if m else "FIX"
rv={"verdict":v,"reviewer_seat":__import__("os").environ.get("SEAT","carbon-api"),"effort":"high","raw_review_text":s,"raw_review_sha256":hashlib.sha256(s.encode()).hexdigest(),"check_rc":open(f"{r}/check_rc.txt").read(),"review_route":"synthesis-only API seat; writer check.sh run mechanically by orchestrator","pack_sha256":hashlib.sha256(open(f"{wd}/pkg_gemini.md","rb").read()).hexdigest(),"operator_ruling":"shared/viewpoint/OPERATOR_1125_CARBON_API.txt (1c6cf874)"}
json.dump(rv,open(f"{r}/review.json","w"),indent=1); print("VERDICT",v,rv["check_rc"].replace("\n"," "))
PY
