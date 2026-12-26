#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_mesh5"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_mesh5/{uid}"; os.makedirs(pd,exist_ok=True)
    open(f"{pd}/UNIT_NOTE.md","w").write(f"# {uid}\nUNIT_ID: {uid}\nSee your task file; this note makes this pack unique for one-batch-per-unit.\n")
    s=",".join([f"{pd}/UNIT_NOTE.md",f"{W}/CONTEXT_RP4.md",f"{W}/RP4_LANE_RULES.md"]+srcs)
    r=subprocess.run(SW+["pack","--wave-dir",pd,"--family",fam,"--sources",s],capture_output=True,text=True,cwd=R)
    pk=[f for f in os.listdir(pd) if f.startswith("pkg_") and f.endswith(".md")]; assert pk,(uid,r.stdout[-300:])
    return f"{pd}/{pk[0]}"
RULES="\n## Rules\nFollow RP4_LANE_RULES.md. Write only in {ws}. Tests and builds in a systemd user scope (MemoryHigh 6G, MemoryMax 8G, swap 0), taskset -c 0-15, nice 15. No commits, pushes, downloads or installs. Never read credentials. AUSENTE for anything unverified.\n"
def writer(uid,inputs,goal,deps,effort,famsrcs):
    ws=f"{L}/{uid}"; os.makedirs(ws,exist_ok=True); spec=f"{P}/specs/{uid}.brief.md"
    open(spec,"w").write(f"# {uid} (RP4 W+5 mesh, Sol writer)\n\n## Goal\n{goal}\n\n## Inputs\n"+"".join(f"- {x}\n" for x in inputs)+f"- factory source (read-only): {AF}\n- packed candidate (read-only): {CAND}\n"+RULES.format(ws=ws))
    t=f"{P}/tasks/{uid}.md"; open(t,"w").write(f"Unit {uid} (RP4 W+5 mesh). Your binding brief is {spec}: read it first. Write surface: {ws}\n")
    rows.append({"id":uid,"deps":deps,"seat":"sol-read","effort":effort,"task":t,"pack":pack(uid,"sol",famsrcs),"write_surface":ws,"check":f"{P}/checks/generic.sh","tools":True})
    rid="REV-"+uid; rws=f"{L}/{rid}"; os.makedirs(rws,exist_ok=True); rt=f"{P}/tasks/{rid}.md"
    open(rt,"w").write(f"Unit {rid} (RP4 W+5 mesh). You are the cross-family reviewer (Gemini) of the Sol writer unit {uid}. Brief of the writer: {spec}. Review {ws} (patch, fixtures, check.sh, RESULT.md, receipt.json): rerun its check.sh positive/negative, look for faked live evidence, unconditional passes, authored substitutions and contract drift. Write only in {rws}: review.json with \"verdict\": \"ACCEPT\" or \"FIX\" and findings (file:line, command rc), RESULT.md, and check.sh where positive exits 0 only if verdict is ACCEPT and the writer's check.sh gives 0/1 when rerun, and negative exits 1 when the writer's patch is reverted (unpatched candidate).\n")
    rows.append({"id":rid,"deps":[uid],"seat":"carbon-high-read","task":rt,"pack":pack(rid,"gemini",[spec,f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"]),"write_surface":rws,"check":f"{P}/checks/generic.sh","tools":True})

MP=f"{W}/w_astra_mesh/MESH3D_PLAN.md"; H="/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/campaigns/hypermath-1124/u/mesh-concept/MESH_CONCEPT.md"
RO="/home/OPERATOR/Documentos/construct-rescate/build/rp4/med_share/SOL-PACK-R4-ro"
plan=open(MP).read().splitlines()
def row(uid): return next(l for l in plan if f"`{uid}`" in l and l.startswith("| W+5"))
MAPROW={"SOL-MESH-LOD":"Spatial cascade","SOL-MESH-COLLISION":"Sub-grid closure","SOL-MESH-MOTION":"Temporal concentration","SOL-MESH-PREDICT":"Prediction"}
for uid,key in MAPROW.items():
    mrow=next(l for l in plan if key in l and l.startswith("| **"))
    goal=(f"Implement {uid} from the Astra mesh-concept plan {MP} (read sections 'Factory mapping' and 'W+5 and W+6 execution plan' and the concept {H}; the 2026 Navier-Stokes paper proves blowup, not smoothness: use only the concentration mechanism). "
          f"Mapping row: {mrow[:1200]} Execution row: {row(uid)[:1500]} "
          f"Work on your own copy of the R4 candidate ({RO}, read-only; copy into your surface). Offline fixtures only, no model/GPU generation, no live vision. Deliver implementation.patch (against R4 candidate/asset-factory), fixtures/ (positive and planted negative), RESULT.md (where the analogy breaks, observables, AUSENTE gaps), receipt.json, a Medicion request row (entrypoint, pinned fixture sha256, metric, smallest useful gain) in RESULT.md, check.sh: positive 0 on the positive fixture with the patch, negative 1 on the planted concentration/defect fixture and on the unpatched candidate.")
    writer(uid,[MP,H,RO],goal,[],"high",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_mesh5.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
