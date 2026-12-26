#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_pack7c"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_pack7c/{uid}"; os.makedirs(pd,exist_ok=True)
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










D4=f"{W}/w_astra_dec4/ADOPTION_DECISION_4.md"; PB=L+"/SOL-MED-PACK-3b"
g=("SOL-MED-PACK-3c (W+6 join, narrow round 3). Start from "+PB+" (read RESULT.md and the dag note in "+P+"/../dagstate_pack7b/STATUS.md). Positive/original already passed coll-qual, coll-warm, readback, supervisor, factory, native, suite, mesh, render, relocation, paired-readback; remaining defects: "
   "(1) paired-warm positive rc=2: diagnose and fix (harness or fixture), never weaken the COLL-WARM baseline-CLI vs candidate-CLI vs reused-stdio comparison or FALSE_PROXY_CONTACT; "
   "(2) negative harness FileExistsError in .check.*/relocated/relocation: give every relocation setup a fresh, unique scratch destination; "
   "(3) coll-qual and readback negatives returned rc=2 instead of 1 in both layouts: verify their intended rejection reasons and make them reject with rc=1 for the right reason. "
   "Do not change product bytes or the ordered patch list (same base 47c59ce3 -> RELOCATE-2 -> COLLQUAL-3 -> SUP-FWD 4f4e6f28 -> READBACK fwd 1a2388de -> COLL-WARM 3c67fc45). Deliver fresh RESULT.md/receipt.json/MANIFEST.json; check.sh positive 0 twice on original and relocated roots, negative 1 on every control.")
writer("SOL-MED-PACK-3c",[PB,D4,L+"/SOL-MED-PACK-2d"],g,[],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_pack7c.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
