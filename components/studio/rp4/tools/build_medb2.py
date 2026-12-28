#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_medb2"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_medb2/{uid}"; os.makedirs(pd,exist_ok=True)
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
g1=("MED-BASE-FIX: second round of MED-BASE. The first round (lane "+L+"/MED-BASE, read its RESULT.md, baseline.json and check.sh) produced usable fixture evidence but its gate failed positive rc=2 because it enforced a p95 FLOOR (MCP p95 20.45 ms was below a 20.54 ms lower bound): a faster run must never fail a baseline gate. Keep only upper ceilings and noise-band checks that are symmetric with Medicion A/A noise; the initial-vs-repeat disagreement must be reported, not hidden. Copy what you keep into your own surface. Original brief follows. MED-BASE (Astra replan W+4). Medicion returned the first baseline cell for ViewPoint_3D: read "+REP+" (fresh JSON process p50 122.9 ms / p95 155.1 ms / 7.2 calls/s; warm MCP stdio p50 14.2 / p95 19.8 ms / 66.4 calls/s; lead: process reuse, a hypothesis). "
    "Using the qualified cases "+S+"/MED_CASES_3D_QUALIFIED.json and your own copy of "+S+"/SOL-PACK-R4-ro, reproduce Medicion's two numbers on this host within its noise bounds, then extend the baseline Astra asks for rows 2/4: a serial-to-concurrent load ramp per face (JSON, router, MCP, slot) with last error-free concurrency, peak RSS, failures and refusals unchanged, and rows 6/7 (gates suite and unit suite wall time, peak RSS, slowest 20). Host wrapper mandatory; stop at the host floor. "
    "Deliver baseline.json (raw samples, noise bounds, per-face ramp), RESULT.md (agreement or disagreement with Medicion, first limiting condition per face), receipt.json, check.sh: positive 0 when a rerun of a 5-sample subset falls inside the recorded noise bounds and the copy manifest verifies; negative exits 1 on a sample set with a duplicated MCP reply, on an empty discovery and on a p95 above the ceiling; a faster-than-baseline sample set must still pass.")
writer("MED-BASE-FIX",[REP,S+"/MED_CASES_3D_QUALIFIED.json",S+"/MED_PILOT_3D_SERIAL.json",S+"/SOL-PACK-R4-ro",AM,INT],g1,[],"high",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
g2=("SOL-MED-FACES (Astra replan W+5). Medicion's lead: a fresh JSON process costs about 8.6x a warm MCP call ("+REP+"); MED-BASE-FIX (lane "+L+"/MED-BASE-FIX, Carbon-reviewed in "+L+"/REV-MED-BASE-FIX) holds the per-face baseline. Change the reproducible face bottleneck, starting from process reuse (persistent host or warm worker for the JSON/router/slot faces, or a startup-cost cut: lazy imports, catalog load cache with digest invalidation). "
    "Do not change replies, refusal semantics, effective-request digests or discovery bytes; reject cross-request state bleed and stale discovery. Work on your own copy of the R4 candidate. Deliver implementation.patch (against R4 candidate/asset-factory), a pinned candidate copy with its own MANIFEST.json and sha256 for Medicion's paired cell, paired.json (same cases and load as MED-BASE, baseline vs candidate), RESULT.md with the gain against the smallest useful gain (>=20% p95 or throughput at matched load), receipt.json, check.sh: positive 0 when all 22 qualified cases give byte-identical replies on the candidate and the gain clears the threshold on a rerun; negative exits 1 on a planted cross-request bleed fixture and on a stale-discovery fixture.")
writer("SOL-MED-FACES",[REP,L+"/MED-BASE-FIX",L+"/REV-MED-BASE-FIX",S+"/MED_CASES_3D_QUALIFIED.json",S+"/SOL-PACK-R4-ro",AM],g2,["REV-MED-BASE-FIX"],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_medb2.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
