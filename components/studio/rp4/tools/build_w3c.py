#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_w3c"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_w3c/{uid}"; os.makedirs(pd,exist_ok=True)
    open(f"{pd}/UNIT_NOTE.md","w").write(f"# {uid}\nUNIT_ID: {uid}\nSee your task file; this note makes this pack unique for one-batch-per-unit.\n")
    s=",".join([f"{pd}/UNIT_NOTE.md",f"{W}/CONTEXT_RP4.md",f"{W}/RP4_LANE_RULES.md"]+srcs)
    r=subprocess.run(SW+["pack","--wave-dir",pd,"--family",fam,"--sources",s],capture_output=True,text=True,cwd=R)
    pk=[f for f in os.listdir(pd) if f.startswith("pkg_") and f.endswith(".md")]; assert pk,(uid,r.stdout[-300:])
    return f"{pd}/{pk[0]}"
RULES="\n## Rules\nFollow RP4_LANE_RULES.md. Write only in {ws}. Tests and builds in a systemd user scope (MemoryHigh 6G, MemoryMax 8G, swap 0), taskset -c 0-15, nice 15. No commits, pushes, downloads or installs. Never read credentials. AUSENTE for anything unverified.\n"
def writer(uid,inputs,goal,deps,effort,famsrcs):
    ws=f"{L}/{uid}"; os.makedirs(ws,exist_ok=True); spec=f"{P}/specs/{uid}.brief.md"
    open(spec,"w").write(f"# {uid} (RP4 W+3, Sol writer)\n\n## Goal\n{goal}\n\n## Inputs\n"+"".join(f"- {x}\n" for x in inputs)+f"- factory source (read-only): {AF}\n- packed candidate (read-only): {CAND}\n"+RULES.format(ws=ws))
    t=f"{P}/tasks/{uid}.md"; open(t,"w").write(f"Unit {uid} (RP4 W+3). Your binding brief is {spec}: read it first. Write surface: {ws}\n")
    rows.append({"id":uid,"deps":deps,"seat":"sol-read","effort":effort,"task":t,"pack":pack(uid,"sol",famsrcs),"write_surface":ws,"check":f"{P}/checks/generic.sh","tools":True})
    rid="REV-"+uid; rws=f"{L}/{rid}"; os.makedirs(rws,exist_ok=True); rt=f"{P}/tasks/{rid}.md"
    open(rt,"w").write(f"Unit {rid} (RP4 W+3). You are the cross-family reviewer (Gemini) of the Sol writer unit {uid}. Brief of the writer: {spec}. Review {ws} (patch, fixtures, check.sh, RESULT.md, receipt.json): rerun its check.sh positive/negative, look for faked live evidence, unconditional passes, authored substitutions and contract drift. Write only in {rws}: review.json with \"verdict\": \"ACCEPT\" or \"FIX\" and findings (file:line, command rc), RESULT.md, and check.sh where positive exits 0 only if verdict is ACCEPT and the writer's check.sh gives 0/1 when rerun, and negative exits 1 when the writer's patch is reverted (unpatched candidate).\n")
    rows.append({"id":rid,"deps":[uid],"seat":"carbon-high-read","task":rt,"pack":pack(rid,"gemini",[spec,f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"]),"write_surface":rws,"check":f"{P}/checks/generic.sh","tools":True})

RB=f"{L}/SOL-PACK-R3/review-rebase"; rws=f"{L}/REV-REBASE-R3"; os.makedirs(rws,exist_ok=True); rt=f"{P}/tasks/REV-REBASE-R3.md"
open(rt,"w").write(f"Unit REV-REBASE-R3 (RP4 W+3c). Cross-family review (Gemini) of a Sol rebase. SOL-PACK-R3 stopped on a real conflict: SOL-MEDIA-FIX and SOL-RP3-FIX2 conflict in both orders at components/asset-factory/tools/render/pipeline.py:83; read {L}/SOL-PACK-R3/RESULT.md (F-01). The proposed rebase is in {RB}. Confirm it keeps every SOL-RP3-FIX2 hunk and the SOL-MEDIA-FIX render flow, that both lanes' own check.sh positive/negative still give 0/1 on the rebased copy, and that nothing else changed. Write only in {rws}: review.json with verdict ACCEPT or FIX and findings (file:line, command rc), RESULT.md, a pinned rebased patch sha256, check.sh: positive 0 only if verdict ACCEPT and both lanes' checks rerun 0/1 on the rebased copy; negative exits 1 when the rebase drops an RP3 hunk (mutated fixture).\n")
rows.append({"id":"REV-REBASE-R3","deps":[],"seat":"carbon-high-read","task":rt,"pack":pack("REV-REBASE-R3","gemini",[f"{L}/SOL-PACK-R3/RESULT.md",f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"]),"write_surface":rws,"check":f"{P}/checks/generic.sh","tools":True})
goal=("Fourth round of the W+3 FACTORY-PACK rerun. Carbon reviewed the SOL-MEDIA-FIX x SOL-RP3-FIX2 rebase in REV-REBASE-R3 (read its review.json and the pinned rebased patch sha256). Use that pinned rebased patch in place of the two conflicting patches and every other accepted lane patch as delivered; any other conflict stops the pack. Start from the SOL-PACK-R3 lane (F-02, F-03, F-04 already resolved there; keep those fixes). Keep the SOL-PACK-R2 contract (dagplan/specs/SOL-PACK-R2.brief.md): new candidate, MANIFEST.json, factory-bundle.json, acceptance.json with live cells WITHHELD, RESULT.md with per-finding RESOLVED/OPEN for REV-SOL-PACK-R2 F-01..F-04 and old vs new digest, receipt.json, check.sh: positive 0 when gate, candidate contract checks and acceptance replay pass byte-identically twice; negative exits 1 on a planted hidden checkpoint, the pre-W+3 bundle digest, a hand-spliced conflict fixture and the unreviewed rebase sha.")
writer("SOL-PACK-R4",[f"{L}/SOL-PACK-R3",f"{L}/REV-REBASE-R3",f"{L}/REV-SOL-PACK-R2",f"{P}/specs/SOL-PACK-R2.brief.md"]+[f"{L}/{x}" for x in ACC+["SOL-MOTION-FIX","SOL-EXTERNAL-FIX"]],goal,["REV-REBASE-R3"],"xhigh",[f"{L}/SOL-PACK-R3/RESULT.md",f"{L}/REV-SOL-PACK-R2/RESULT.md"])
open(f"{P}/units_w3c.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
