#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_w1"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
AF="/home/OPERATOR/Documentos/construct-rescate/build/phaseF/work/product/components/asset-factory"
CAND=f"{L}/FACTORY-PACK/candidate/asset-factory"
FO=lambda *n:[f"{L}/{x}/OUTPUT.md" for x in n]
WR={
 "SOL-GEN-FIX":(["FAST-GEN","FAST-GEN-CASES","FAST-OWNER"],[f"{L}/WIRE-af.generate",f"{L}/GOLD-generate",f"{L}/NATIVE-generate",f"{P}/specs/MINIS-generate.json",f"{W}/w_astra_fast/ASTRA_REPLAN.md"],
  "Repair and complete af.generate (the remaining functional owner selector) using the fast-tier context: contracts in FAST-GEN, test vectors and refusal clusters in FAST-GEN-CASES, owner/factory claim index and flags in FAST-OWNER. Treat those fast outputs as leads, not proof: verify every cited line before relying on it. Keep image vs prompt input and geometry vs appearance separate; reject authored-mesh substitution. Deliver in your write surface: implementation.patch against the factory source (do not edit the source tree itself; stage a patched copy under candidate/ in your lane), fixtures/ with the accepted and refused vectors you could make executable, REPLAY.md, RESULT.md, receipt.json, and check.sh: positive runs the executable vectors on the patched copy (accepts accept, refuses refuse with the exact code) and exits 0; negative feeds a mislabeled return code and an authored-mesh substitution and must exit 1. Live-only rows stay pending, never faked."),
 "SOL-RP3-FIX":(["FAST-RP3","FAST-OWNER"],[f"{L}/RP3-REVIEW",f"{L}/FACTORY-PACK"],
  "Fix the RP3-REVIEW findings F-01..F-04 (and any other open ones) using the neutral fixture specs in FAST-RP3 as leads (verify each cited line). Deliver: implementation.patch (staged patched copy in your lane, source tree untouched), fixtures/ implementing each finding's fixture and its known-invalid control, RESULT.md with per-finding RESOLVED/OPEN and evidence, receipt.json, check.sh: positive exits 0 only if every RESOLVED finding's fixture passes on the patched copy; negative exits 1 by running the same fixtures on the unpatched candidate or the invalid controls."),
 "SOL-MEDIA-FIX":(["FAST-MEDIA-CASES"],[f"{L}/GOLD-render",f"{L}/GOLD-denoise",f"{L}/NATIVE-denoise",f"{L}/WIRE-af.select_frames"],
  "Turn the media test vectors and debug-signature clusters in FAST-MEDIA-CASES (verify each cited line) into executable regression fixtures for render, denoise and select_frames, and fix the defects they expose that do not need a live vision lease (decoder path, return codes, media-kind refusals). Vision-lease cases stay pending with the exact queue condition. Deliver: implementation.patch (staged patched copy in your lane), fixtures/, RESULT.md, receipt.json, check.sh: positive 0 when every offline vector behaves as specified on the patched copy; negative exits 1 on a mislabeled return code and a wrong media kind."),
}
os.makedirs(DAG,exist_ok=True); open(f"{DAG}/PARADA.txt","w").write("LIBRE\n")
rows=[]
def pack(uid,fam,srcs):
    pd=f"{P}/packs_w1/{uid}"; os.makedirs(pd,exist_ok=True)
    open(f"{pd}/UNIT_NOTE.md","w").write(f"# {uid}\nUNIT_ID: {uid}\nSee your task file; this note makes this pack unique for one-batch-per-unit.\n")
    s=",".join([f"{pd}/UNIT_NOTE.md",f"{W}/CONTEXT_RP4.md",f"{W}/RP4_LANE_RULES.md"]+srcs)
    r=subprocess.run(SW+["pack","--wave-dir",pd,"--family",fam,"--sources",s],capture_output=True,text=True,cwd=R)
    pk=[f for f in os.listdir(pd) if f.startswith("pkg_") and f.endswith(".md")]; assert pk,(uid,r.stdout[-300:])
    return f"{pd}/{pk[0]}"
for uid,(fast,inputs,goal) in WR.items():
    ws=f"{L}/{uid}"; os.makedirs(ws,exist_ok=True)
    spec=f"{P}/specs/{uid}.brief.md"
    open(spec,"w").write(f"# {uid} (RP4 W+1, Sol writer)\n\n## Goal\n{goal}\n\n## Fast-tier inputs (leads, verify before use)\n"+"".join(f"- {x}\n" for x in FO(*fast))+
        "\n## Other inputs\n"+"".join(f"- {x}\n" for x in inputs)+f"- factory source (read-only): {AF}\n- packed candidate (read-only): {CAND}\n\n## Rules\nFollow RP4_LANE_RULES.md. Write only in {ws}. Tests and builds in a systemd user scope (MemoryHigh 6G, MemoryMax 8G, swap 0), taskset -c 0-15, nice 15. No commits, pushes, downloads or installs. Never read credentials. AUSENTE for anything unverified.\n")
    t=f"{P}/tasks/{uid}.md"
    open(t,"w").write(f"Unit {uid} (RP4 W+1). Your binding brief is {spec}: read it first. Write surface: {ws}\n")
    rows.append({"id":uid,"deps":[],"seat":"sol-read","effort":"high","task":t,"pack":pack(uid,"sol",FO(*fast)),"write_surface":ws,"check":f"{P}/checks/generic.sh","tools":True})
    rid="REV-"+uid; rws=f"{L}/{rid}"; os.makedirs(rws,exist_ok=True)
    rt=f"{P}/tasks/{rid}.md"
    open(rt,"w").write(f"Unit {rid} (RP4 W+1). You are the cross-family reviewer (Gemini) of the Sol writer unit {uid}. Brief of the writer: {spec}. Review {ws} (patch, fixtures, check.sh, RESULT.md, receipt.json): rerun its check.sh positive/negative, look for faked live evidence, unconditional passes, authored substitutions and contract drift. Write only in {rws}: review.json with \"verdict\": \"ACCEPT\" or \"FIX\" and findings (file:line, command rc), RESULT.md, and check.sh where positive exits 0 only if verdict is ACCEPT and the writer's check.sh gives 0/1 when rerun, and negative exits 1 when the writer's patch is reverted (unpatched candidate).\n")
    rows.append({"id":rid,"deps":[uid],"seat":"carbon-high-read","task":rt,"pack":pack(rid,"gemini",[spec,f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"]),"write_surface":rws,"check":f"{P}/checks/generic.sh","tools":True})
open(f"{P}/units_w1.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
