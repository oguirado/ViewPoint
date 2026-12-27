#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_admit2b"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_admit2b/{uid}"; os.makedirs(pd,exist_ok=True)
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



DEC2=f"{W}/decisions/DECISION_A2_OPERATOR_1125.json"; F2=f"{W}/w_fable_sprint/VP3D_FABLE_ANIMATION_DEEPDIVE.md"; MK=L+"/L1-MARKET-SCAN"
COM=(" Signed operator decision (binding, read first): "+DEC2+" (sha256 prefix a4703dcf): personal/research use, ES, 30 days, operator revokes. Only what it lists is approved. Never read credentials or tokens (no HF token: use only public, ungated sources; if a source needs auth, HOLD and report). Network is allowed ONLY for the exact approved downloads/package installs of this unit, from sources recorded in "+MK+"/MARKET.md or the model's own pinned requirements; everything else offline. Installs only into a new isolated venv under /home/OPERATOR/venvs/<name>; never touch system Python, other venvs, or shared skills. Verify sha256 of every downloaded artifact and record size and source URL. Tests and runs in systemd user scopes MemoryHigh 6G MemoryMax 8G swap 0 (unless the decision states another ceiling), cores 0-15, nice 15; PID-namespace kill tests. Harness envelope checks accept an already-niced parent. Deliver RESULT.md, receipt.json (with decision sha256), check.sh positive 0 / planted negative 1.")
g1=("L2-UNIRIG-ADMIT (decision A3). Use the accepted kit "+L+"/L2-RIG-ADMIT-KIT, gates "+L+"/L2-RIG-REFFREE-GATE and "+L+"/L2-SELECT-LOOP, intake "+L+"/MODEL-UNIRIG and "+L+"/L1-MODEL-INTAKE (row UniRig:articulation_xl_offline_arm, refusal approved_build_missing). Build UniRig's approved runtime in /home/OPERATOR/venvs/unirig-rp4 from its pinned requirements (record every package+version+hash; GPU build only if required, else CPU), using the local checkpoints in /home/OPERATOR/AIModelos_hf/UniRig (verify hashes). Write the signed row decision-A3.signed.json. Then run UniRig through the normal af.rig/v1 entry on the authored humanoid fixture from "+L+"/L2-ANIM-FIXTURES (bounded: at most 4 runs, fixed seeds, GPU allowed if free, inside the permanent 8G scope MemoryHigh 6G MemoryMax 8G swap 0; if UniRig cannot fit 8G, stop and record the measured need as HOLD for an operator decision in the morning - never raise the scope yourself) and gate the outputs with the reference-free gates and the selection loop; record peak memory and wall time. Positive: a generated rig passes the hard gates and the selection loop ranks it; negative: a planted bad-weight rig is rejected and an unsigned request still refuses.")
writer("L2-UNIRIG-ADMIT",[DEC2,F2,L+"/L2-RIG-ADMIT-KIT",L+"/L2-RIG-REFFREE-GATE",L+"/L2-SELECT-LOOP",L+"/MODEL-UNIRIG"],g1+COM,[],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
g2=("L1-DOWNLOADS-1 (decision A2 downloads). First measure free disk on /home/OPERATOR (must stay >= 150 GiB free after downloads, else HOLD). Download ONLY: (a) TripoSR model.ckpt (~1,677,246,742 B) and its config; (b) Material Anything estimator and refiner (~4.58 GB each) - from the exact public URLs in "+MK+"/MARKET.md / market.json; no gated or token-requiring sources. Save under /home/OPERATOR/AIModelos_hf/<ModelName>/ with a MANIFEST.json (url, size, sha256, licence file copy, retrieval date). Do not import or run model code. Positive: every file's size and sha256 recorded and re-verified from disk, licence text present; negative: a planted truncated file and a planted wrong-hash file are rejected.")
writer("L1-DOWNLOADS-1",[DEC2,MK],g2+COM,[],"high",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
g3=("L2-MOCAP-ADMIT (decision A4). After UniRig: precondition "+L+"/REV-L2-UNIRIG-ADMIT/review.json ACCEPT, else HOLD. Use the accepted kit "+L+"/L2-MOCAP-ADMIT-KIT if present (else "+L+"/MODEL-MOCAP), bind facebook/dinov2-large as dependency row from the local nested copy (download only if it cannot be bound and only that public repo), build an isolated venv /home/OPERATOR/venvs/mocap-rp4, write decision-A4.signed.json, run MoCapAnythingV2 video-to-action once or twice on the held-out video fixture with its PTS clock, retarget onto the authored rig, and gate with contact/foot-plant oracles. Replace stock BRIA RMBG-1.4 with BiRefNet (non-commercial RMBG excluded). Positive: the inferred motion passes reference-free and contact gates; negative: a supplied BVH presented as inferred, and a valid BVH with the wrong video clock, are rejected.")
writer("L2-MOCAP-ADMIT",[DEC2,F2,L+"/MODEL-MOCAP",L+"/L2-ANIM-FIXTURES"],g3+COM,["REV-L2-UNIRIG-ADMIT"],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_admit2b.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
