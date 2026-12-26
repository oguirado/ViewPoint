#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_w2"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
AF="/home/OPERATOR/Documentos/construct-rescate/build/phaseF/work/product/components/asset-factory"
CAND=f"{L}/FACTORY-PACK/candidate/asset-factory"
FO=lambda *n:[f"{L}/{x}/OUTPUT.md" for x in n]
WR={
 "SOL-RP3-FIX2":(["FAST-RP3"],[f"{L}/SOL-RP3-FIX",f"{L}/REV-SOL-RP3-FIX",f"{L}/RP3-REVIEW"],
  "Second round of the RP3 fixes. Carbon reviewed SOL-RP3-FIX and returned FIX with findings RF-01..RF-04: read REV-SOL-RP3-FIX/review.json and RESULT.md first, and resolve every finding with evidence. Start from the SOL-RP3-FIX lane (patch, fixtures, check.sh); copy what you keep into your own write surface. Deliver implementation.patch (staged patched copy, source tree untouched), fixtures/, RESULT.md with per-finding RESOLVED/OPEN for both RP3-REVIEW F-* and RF-*, receipt.json, check.sh: positive 0 only if all RESOLVED fixtures pass on the patched copy; negative exits 1 on the unpatched candidate or the invalid controls."),
 "SOL-MOTION":(["FAST-MOTION"],[f"{L}/GOLD-rig",f"{L}/GOLD-motion",f"{P}/specs/MINIS-motion.json",f"{W}/out/E_SLOTMAP.json"],
  "Integrate the motion/rig mini-tools (qualify, benchmark, inspect, repair, preview, compare) per the slot x model x input-mode contracts drafted in FAST-MOTION (verify each cited line). Observables must be model-specific: rig/BVH consistency, contact onset, sole position; repair yields a derived revision. Deliver implementation.patch (staged patched copy), fixtures/, RESULT.md, receipt.json, check.sh: positive 0 when each mini-tool runs on real slot output fixtures and the observables hold; negative exits 1 on metadata-only dispatch and on a motion with correct frames but shifted contact time."),
 "SOL-PHYSICS":(["FAST-PHYSICS"],[f"{L}/GOLD-physics",f"{L}/GOLD-collision",f"{P}/specs/MINIS-physics.json",f"{W}/out/E_SLOTMAP.json"],
  "Integrate the physics/collision mini-tools per the contracts drafted in FAST-PHYSICS (verify each cited line). Keep analytic results separate from native MuJoCo MJCF runs and ordered contact traces. Deliver implementation.patch (staged patched copy), fixtures/, RESULT.md, receipt.json, check.sh: positive 0 when the mini-tools run on real fixtures with correct contact order; negative exits 1 on an analytic result presented as a native run and on a reordered contact trace."),
 "SOL-EXTERNAL":(["FAST-EXTERNAL"],[f"{W}/out/E_ENV3D.json",f"{L}/HOST-FACES",f"{L}/HOST-KIT"],
  "Implement the external control adapters for operating 3D environments from outside capsules (external commands, CDP, AT-SPI, vision) mapped in FAST-EXTERNAL (verify each cited line): each call carries request, attempt, receipt, lease and an independent readback of the same artifact. Vision paths respect the host vision pool (cap 1): no live vision run here, leave them pending with the queue condition. Deliver implementation.patch (staged patched copy), fixtures/, RESULT.md, receipt.json, check.sh: positive 0 on offline fixtures where request/attempt/artifact match; negative exits 1 on an expired grant and on a readback from the wrong exporting process."),
}
os.makedirs(DAG,exist_ok=True); open(f"{DAG}/PARADA.txt","w").write("LIBRE\n")
rows=[]
def pack(uid,fam,srcs):
    pd=f"{P}/packs_w2/{uid}"; os.makedirs(pd,exist_ok=True)
    open(f"{pd}/UNIT_NOTE.md","w").write(f"# {uid}\nUNIT_ID: {uid}\nSee your task file; this note makes this pack unique for one-batch-per-unit.\n")
    s=",".join([f"{pd}/UNIT_NOTE.md",f"{W}/CONTEXT_RP4.md",f"{W}/RP4_LANE_RULES.md"]+srcs)
    r=subprocess.run(SW+["pack","--wave-dir",pd,"--family",fam,"--sources",s],capture_output=True,text=True,cwd=R)
    pk=[f for f in os.listdir(pd) if f.startswith("pkg_") and f.endswith(".md")]; assert pk,(uid,r.stdout[-300:])
    return f"{pd}/{pk[0]}"
for uid,(fast,inputs,goal) in WR.items():
    ws=f"{L}/{uid}"; os.makedirs(ws,exist_ok=True)
    spec=f"{P}/specs/{uid}.brief.md"
    open(spec,"w").write(f"# {uid} (RP4 W+2, Sol writer)\n\n## Goal\n{goal}\n\n## Fast-tier inputs (leads, verify before use)\n"+"".join(f"- {x}\n" for x in FO(*fast))+
        "\n## Other inputs\n"+"".join(f"- {x}\n" for x in inputs)+f"- factory source (read-only): {AF}\n- packed candidate (read-only): {CAND}\n\n## Rules\nFollow RP4_LANE_RULES.md. Write only in {ws}. Tests and builds in a systemd user scope (MemoryHigh 6G, MemoryMax 8G, swap 0), taskset -c 0-15, nice 15. No commits, pushes, downloads or installs. Never read credentials. AUSENTE for anything unverified.\n")
    t=f"{P}/tasks/{uid}.md"
    open(t,"w").write(f"Unit {uid} (RP4 W+2). Your binding brief is {spec}: read it first. Write surface: {ws}\n")
    rows.append({"id":uid,"deps":[],"seat":"sol-read","effort":"high","task":t,"pack":pack(uid,"sol",FO(*fast)),"write_surface":ws,"check":f"{P}/checks/generic.sh","tools":True})
    rid="REV-"+uid; rws=f"{L}/{rid}"; os.makedirs(rws,exist_ok=True)
    rt=f"{P}/tasks/{rid}.md"
    open(rt,"w").write(f"Unit {rid} (RP4 W+2). You are the cross-family reviewer (Gemini) of the Sol writer unit {uid}. Brief of the writer: {spec}. Review {ws} (patch, fixtures, check.sh, RESULT.md, receipt.json): rerun its check.sh positive/negative, look for faked live evidence, unconditional passes, authored substitutions and contract drift. Write only in {rws}: review.json with \"verdict\": \"ACCEPT\" or \"FIX\" and findings (file:line, command rc), RESULT.md, and check.sh where positive exits 0 only if verdict is ACCEPT and the writer's check.sh gives 0/1 when rerun, and negative exits 1 when the writer's patch is reverted (unpatched candidate).\n")
    rows.append({"id":rid,"deps":[uid],"seat":"carbon-high-read","task":rt,"pack":pack(rid,"gemini",[spec,f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"]),"write_surface":rws,"check":f"{P}/checks/generic.sh","tools":True})
FA=f"{L}/FACTORY-ACCEPT"; rws=f"{L}/REV-FA-R3"; os.makedirs(rws,exist_ok=True); rt=f"{P}/tasks/REV-FA-R3.md"
open(rt,"w").write(f"Unit REV-FA-R3 (RP4 W+2). Cross-family review of an orchestrator (Claude) fix to the FACTORY-ACCEPT auditor. Read {FA}/ORCHESTRATOR_FIX_R3.md, then diff {FA}/audit_factory_accept.py against {FA}/audit_factory_accept.py.bak-r2 and acceptance.json against acceptance.json.bak-r2. Confirm the change only pins the scratch path, that the verdict, counts and negative controls are unchanged, and that {FA}/check.sh gives positive 0 twice and negative 1 (run in a systemd user scope MemoryMax 8G, nice 15). Write only in {rws}: review.json with verdict ACCEPT or FIX and findings, RESULT.md, check.sh: positive 0 only if verdict ACCEPT and the rerun gives 0/0/1; negative exits 1 when run against acceptance.json.bak-r2 (pre-fix).\n")
rows.append({"id":"REV-FA-R3","deps":[],"seat":"carbon-high-read","task":rt,"pack":pack("REV-FA-R3","gemini",[f"{FA}/ORCHESTRATOR_FIX_R3.md",f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"]),"write_surface":rws,"check":f"{P}/checks/generic.sh","tools":True})
for u in rows:
    if u["id"]=="SOL-RP3-FIX2": u["effort"]="xhigh"
open(f"{P}/units_w2.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
