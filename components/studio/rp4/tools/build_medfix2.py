#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_medfix2"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_medfix2/{uid}"; os.makedirs(pd,exist_ok=True)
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

O="/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/campaigns/vp-medicion-0/w11/out"; SUM=O+"/SUMMARY.md"; RD=O+"/reports/3D"
COMMON=(" Medicion's summary is "+SUM+" (find your cell id). Work on your own copy of "+S+"/SOL-PACK-R4-ro (read-only; never write into med_share or into Medicion's campaign). Offline fixtures only; host wrapper mandatory (systemd-run --user --scope MemoryHigh=6G MemoryMax=8G swap 0, taskset -c 0-15, nice 15); stop on host memory pressure. Deliver implementation.patch (against R4 candidate/asset-factory), the requested artefacts, RESULT.md with each Medicion unblock item RESOLVED/OPEN and how Medicion reruns the cell, receipt.json, check.sh: positive 0 when the repaired path runs to completion on your copy with its oracle, negative 1 on the unrepaired R4 path and on a planted control.")
U={
 "SOL-R4-COLLQUAL-2":("Cell 3D-12 offline-native-analytic-convex. Continue lane "+L+"/SOL-R4-COLLQUAL (pinned CoACD/NumPy/trimesh/SciPy offline dependency check)."+' SECOND ROUND: the first round (lane "+L+"/<UNIT without -2>) produced a working repair but its own gate aborted on host-wide memory PSI (host full avg10 1-6 %) while the host had ~76 GiB available and the unit\'s scope had zero pressure events: other fronts drive host PSI. Keep the repair; change only the gate admission: stop on the unit\'s own cgroup scope pressure and memory events, and on host MemAvailable below 20 GiB, not on host-wide PSI avg10. Record host PSI as context. Never weaken the functional oracle or the negative controls.',RD+"/3d-adapters.md"),
 "SOL-R4-RENDERSCOPE-2":("Cell 3D-13 offline-cpu-media-optics-botany. Continue lane "+L+"/SOL-R4-RENDERSCOPE (render launch in registered CPU scope, frame and PCM witnesses)."+' SECOND ROUND: the first round (lane "+L+"/<UNIT without -2>) produced a working repair but its own gate aborted on host-wide memory PSI (host full avg10 1-6 %) while the host had ~76 GiB available and the unit\'s scope had zero pressure events: other fronts drive host PSI. Keep the repair; change only the gate admission: stop on the unit\'s own cgroup scope pressure and memory events, and on host MemAvailable below 20 GiB, not on host-wide PSI avg10. Record host PSI as context. Never weaken the functional oracle or the negative controls.',RD+"/3d-adapters.md"),
 "SOL-R4-RELOCATE-2":("Cell 3D-9 relocated-local-offline-fixture. Continue lane "+L+"/SOL-R4-RELOCATE (self-contained relocated pack, owner texture rounds pass); also deliver check.sh, MANIFEST.json and RESULT.md, and prove two byte-identical relocated positive rounds plus the owner negative."+' SECOND ROUND: the first round (lane "+L+"/<UNIT without -2>) produced a working repair but its own gate aborted on host-wide memory PSI (host full avg10 1-6 %) while the host had ~76 GiB available and the unit\'s scope had zero pressure events: other fronts drive host PSI. Keep the repair; change only the gate admission: stop on the unit\'s own cgroup scope pressure and memory events, and on host MemAvailable below 20 GiB, not on host-wide PSI avg10. Record host PSI as context. Never weaken the functional oracle or the negative controls.',RD+"/3d-bench-pack.md"),
}
for uid,(g,rep) in U.items():
    writer(uid,[SUM,rep,S+"/SOL-PACK-R4-ro"],g+COMMON,[],"high",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_medfix2.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
