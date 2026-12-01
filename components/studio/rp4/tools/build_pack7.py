#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_pack7"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_pack7/{uid}"; os.makedirs(pd,exist_ok=True)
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








D4=f"{W}/w_astra_dec4/ADOPTION_DECISION_4.md"; P2=L+"/SOL-MED-PACK-2d"
g1=("SOL-SUP-FWD: exact forward-port of the accepted SOL-R4-SUPERVISOR product patch (a36c899b, harness from SOL-R4-SUPERVISOR-4) onto the accepted W+6 partial-join tree 47c59ce3 ("+P2+", Carbon ACCEPT in "+L+"/REV-SOL-MED-PACK-2d), after RELOCATE-2 and COLLQUAL-3 applied in that order as in "+D4+" section 'SOL-MED-PACK-3 join'. "
    "It conflicts in viewpoint/external_control/{__init__,supervisor}.py because WHOLEGATE already pins _DESCRIPTOR_BACKEND and uses terminate_owned_child, and READBACK edits adapter pins. Preserve every SUPERVISOR assertion (pinned child termination, process ownership, detached-helper cleanup, pidfd safety test) and every WHOLEGATE assertion; change nothing else. Deliver implementation.patch (forward-port) with its sha256, the ordered preimage, RESULT.md with both original hunks and the resolution, receipt.json, check.sh: positive 0 when both lanes' own checks rerun 0/1 on the forward-ported tree; negative 1 when a SUPERVISOR assertion is dropped. Never signal pid 1 or a process group; PID-namespace tests only.")
writer("SOL-SUP-FWD",[P2,L+"/REV-SOL-MED-PACK-2d",L+"/SOL-R4-SUPERVISOR-4",L+"/SOL-R4-SUPERVISOR-2",L+"/SOL-R4-RELOCATE-2",L+"/SOL-R4-COLLQUAL-3",D4],g1,[],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
INC=["SOL-R4-RELOCATE-2","SOL-R4-COLLQUAL-3","SOL-SUP-FWD (Carbon-accepted forward-port sha only)","SOL-MESH-PREDICT-READBACK","SOL-MESH-COLL-WARM"]
g2=("SOL-MED-PACK-3 (W+6 join, round 1). Binding spec: "+D4+" section 'SOL-MED-PACK-3 join'. Base: the Carbon-accepted partial join 47c59ce3 ("+P2+"); keep its pack harness (adapter-pin fix c0020ca2, canonical blend/render digests with raw sha256, bitexact mkv, real relocation, accepted WHOLEGATE-2/SUITE-2 harness). Append in this order, each patch as delivered: "+", ".join(INC)+". Also adopt the accepted gate-harness lanes SOL-R4-SUPERVISOR-4 (harness only). Any other conflict stops the pack with both hunks. Run every joined-tree control listed in the decision-4 table (relocation/owner_texture, slot discovery and ordered contacts, child termination and detached-helper cleanup, READBACK full/reactive/predict/held-out with distinct PIDs, COLL-WARM baseline CLI vs candidate CLI vs reused stdio incl. planted-bridge and FALSE_PROXY_CONTACT), plus all PACK-2d controls. Exclude SOL-MED-FACES (HOLD). "
    "Deliver candidate/ with MANIFEST.json and joined tree sha256, ordered patch list with producer/review receipts, RESULT.md, receipt.json, check.sh: positive 0 twice on original and relocated roots; negative 1 on every control. Gate admission on own scope pressure and MemAvailable floor, not host PSI.")
writer("SOL-MED-PACK-3",[P2,L+"/SOL-SUP-FWD",D4]+[L+"/"+x for x in ["SOL-R4-RELOCATE-2","SOL-R4-COLLQUAL-3","SOL-MESH-PREDICT-READBACK","SOL-MESH-COLL-WARM","SOL-R4-SUPERVISOR-4"]],g2,["REV-SOL-SUP-FWD"],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_pack7.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
