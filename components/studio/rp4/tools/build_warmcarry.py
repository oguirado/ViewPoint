#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_warmcarry"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
AF="/home/OPERATOR/Documentos/construct-rescate/build/phaseF/work/product/components/asset-factory"
CAND=f"{L}/FACTORY-PACK/candidate/asset-factory"
FIXG=lambda w:(f"Second round of {w}. Carbon reviewed {w} and returned FIX: read REV-{w}/review.json and RESULT.md first and resolve every finding with evidence. Start from the {w} lane (patch, fixtures, check.sh, staged copy); copy what you keep into your own write surface. Keep the original brief's contract (dagplan/specs/{w}.brief.md). Deliver implementation.patch (staged patched copy, source tree untouched), fixtures/, RESULT.md with per-finding RESOLVED/OPEN, receipt.json, check.sh: positive 0 only if all RESOLVED fixtures pass on the patched copy; negative exits 1 on the unpatched candidate and on each finding's failure fixture.")
WR={
 "SOL-MOTION-FIX":([],[f"{L}/SOL-MOTION",f"{L}/REV-SOL-MOTION",f"{P}/specs/SOL-MOTION.brief.md"],FIXG("SOL-MOTION")),
 "SOL-EXTERNAL-FIX":([],[f"{L}/SOL-EXTERNAL",f"{L}/REV-SOL-EXTERNAL",f"{P}/specs/SOL-EXTERNAL.brief.md"],FIXG("SOL-EXTERNAL")+" Vision paths stay pending under the host vision pool (cap 1): no live vision run."),
}
ACC=["SOL-RP3-FIX2","SOL-PHYSICS","SOL-GEN-FIX","SOL-MEDIA-FIX"]
os.makedirs(DAG,exist_ok=True); open(f"{DAG}/PARADA.txt","w").write("LIBRE\n")
rows=[]
def pack(uid,fam,srcs):
    pd=f"{P}/packs_warmcarry/{uid}"; os.makedirs(pd,exist_ok=True)
    open(f"{pd}/UNIT_NOTE.md","w").write(f"# {uid}\nUNIT_ID: {uid}\nSee your task file; this note makes this pack unique for one-batch-per-unit.\n")
    s=",".join([f"{pd}/UNIT_NOTE.md",f"{W}/CONTEXT_RP4.md",f"{W}/RP4_LANE_RULES.md"]+srcs)
    r=subprocess.run(SW+["pack","--wave-dir",pd,"--family",fam,"--sources",s],capture_output=True,text=True,cwd=R)
    pk=[f for f in os.listdir(pd) if f.startswith("pkg_") and f.endswith(".md")]; assert pk,(uid,r.stdout[-300:])
    return f"{pd}/{pk[0]}"
RULES="\n## Rules\nFollow RP4_LANE_RULES.md. Write only in {ws}. Tests and builds in a systemd user scope (MemoryHigh 6G, MemoryMax 8G, swap 0), taskset -c 0-15, nice 15. No commits, pushes, downloads or installs. Never read credentials. AUSENTE for anything unverified.\n"
def writer(uid,inputs,goal,deps,effort,famsrcs):
    ws=f"{L}/{uid}"; os.makedirs(ws,exist_ok=True); spec=f"{P}/specs/{uid}.brief.md"
    open(spec,"w").write(f"# {uid} (RP4 W+4/W+5 Medicion, Sol writer)\n\n## Goal\n{goal}\n\n## Inputs\n"+"".join(f"- {x}\n" for x in inputs)+f"- factory source (read-only): {AF}\n- packed candidate (read-only): {CAND}\n"+RULES.format(ws=ws))
    t=f"{P}/tasks/{uid}.md"; open(t,"w").write(f"Unit {uid} (RP4 W+4/W+5 Medicion). Your binding brief is {spec}: read it first. Write surface: {ws}\n")
    rows.append({"id":uid,"deps":deps,"seat":"sol-read","effort":effort,"task":t,"pack":pack(uid,"sol",famsrcs),"write_surface":ws,"check":f"{P}/checks/generic.sh","tools":True})
    rid="REV-"+uid; rws=f"{L}/{rid}"; os.makedirs(rws,exist_ok=True); rt=f"{P}/tasks/{rid}.md"
    open(rt,"w").write(f"Unit {rid} (RP4 W+4/W+5 Medicion). You are the cross-family reviewer (Gemini) of the Sol writer unit {uid}. Brief of the writer: {spec}. Review {ws} (patch, fixtures, check.sh, RESULT.md, receipt.json): rerun its check.sh positive/negative, look for faked live evidence, unconditional passes, authored substitutions and contract drift. Write only in {rws}: review.json with \"verdict\": \"ACCEPT\" or \"FIX\" and findings (file:line, command rc), RESULT.md, and check.sh where positive exits 0 only if verdict is ACCEPT and the writer's check.sh gives 0/1 when rerun, and negative exits 1 when the writer's patch is reverted (unpatched candidate).\n")
    rows.append({"id":rid,"deps":[uid],"seat":"carbon-high-read","task":rt,"pack":pack(rid,"gemini",[spec,f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"]),"write_surface":rws,"check":f"{P}/checks/generic.sh","tools":True})

REP="/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/campaigns/vp-medicion-0/w11/out/reports/3D/3d-faces-priority.md"
S=f"{W}/med_share"; AM=f"{W}/w_astra_med/ASTRA_MED_REPLAN.md"; INT="/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/MEDICION_INTAKE_3D.md"



D6=f"{W}/w_astra_dec6/ADOPTION_DECISION_6.md"; TW="/home/OPERATOR/Documentos/Toro-wt/motor-3dwarm/evidencia/vp3d-warm5/REPORT.md"
g=("SOL-WARM-CARRY (product unit: warm-worker carry-over). Binding spec: "+D6+" section 'Open product unit — warm-worker carry-over' (worker table, 'Additional cell and regression gate', 'Diagnosis and fix'), evidence "+TW+" (inherited worker state slows later MCP calls by 5-9 % p50). "
   "Three workers, each on its own digest and your own copies: R4 native MCP ("+S+"/SOL-PACK-R4-ro, reference), SOL-MED-FACES stdio ("+S+"/SOL-MED-FACES-ro, ecadc442), SOL-MESH-COLL-WARM stdio ("+S+"/SOL-MESH-COLL-WARM-ro, 74154d7e). "
   "Diagnose: cross fresh/retained process with fresh/retained writable session where supported (else AUSENTE); track session-state growth, cache entries/eviction, registry size, durable attempt-row count and writable-session bytes by workload depth; identify which state changes target latency. Then fix the cause where it is in our code, preserving required durable history and exact replies; a worker that passes on its existing digest closes by re-check with no change. "
   "Regression gate per worker: identical held-out target after N=0,1,16 verified predecessor workloads, fresh arm per depth, same process/session within the arm, same verified warm-up, aged vs freshly-warmed pairing balanced within halves; use as many whole blocks as fit a normal lane (target 128 per depth contrast; report the achieved count and MDE honestly, mark shortfall). Pass: upper paired 95 % bound for p50 and p95 target latency <= +5 % of fresh at each nonzero depth; report calls/s, RSS, reply bytes, refusals, durable rows, drain. Harness negative control: a planted target-only delay above the margin must fail. Gate admission on own scope pressure and MemAvailable floor, not host PSI. CPUs 0-15 only (16-19 belongs to Toro's lease). "
   "Deliver per-worker diagnosis, implementation.patch per changed worker with new pinned candidate digests (or 'no change'), carry.json raw, RESULT.md, receipt.json, check.sh: positive 0 when each worker (patched or unchanged) passes the regression gate and replies stay byte-identical; negative 1 on the planted delay and on the unpatched worker if a fix was made.")
writer("SOL-WARM-CARRY",[D6,TW,S+"/SOL-PACK-R4-ro",S+"/SOL-MED-FACES-ro",S+"/SOL-MESH-COLL-WARM-ro"],g,[],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_warmcarry.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
