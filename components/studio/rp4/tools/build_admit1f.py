#!/usr/bin/env python3
import json, os, subprocess
R="/home/OPERATOR/Documentos/construct-rescate"; W=f"{R}/build/rp4"; P=f"{W}/dagplan"; L=f"{W}/out/RP4/lanes"
DAG=f"{W}/dagstate_admit1f"; SW=["python3","-I","/home/OPERATOR/Documentos/swarm-skill/swarm"]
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
    pd=f"{P}/packs_admit1f/{uid}"; os.makedirs(pd,exist_ok=True)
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



TP=f"{W}/w_astra_lines3/THREE_LINES_PLAN.md"; HO=f"{W}/SHARED_LIVE_HANDOVER_1124.md"; Q="/home/OPERATOR/Documentos/construct-rescate/build/resume1123/quotes/operator_1124_three_lines.txt"
plan=open(TP).read().splitlines()
def row(k): return next(l for l in plan if "`"+k+"`" in l and l.startswith("| L-W1"))
DEC="/home/OPERATOR/Documentos/construct-rescate/build/rp4/decisions/DECISION_A1_B1_OPERATOR_1124.json"
COMMON=(" Operator decision (signed, binding, read it first): "+DEC+" (sha256 prefix a3fe030f). It authorizes ONLY what it lists: personal/research use, ES, 30-day expiry, operator revokes; no downloads, no installs, no credentials, no other rows, no appearance/PBR mode, no repeat GPU runs. Plan: "+TP+" section L1. Never read credentials or tokens; models load only from /home/OPERATOR/AIModelos_hf local files with verified hashes; network disabled for every model process (e.g. unshare -n or equivalent, and HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1). Tests in a systemd user scope, cores 0-15, nice 15. Record a signed-decision binding (decision sha256) in every receipt.")
g1=("L1-LIVE-IMPL. Root cause of the GPU witness HOLD: in "+L+"/L1-CAPSULE-QUAL/candidate/asset-factory/tools/pipeline/rp4_capsule_generate.py lines 77-86 the 'live' mode is a stub that ALWAYS returns PENDING_LIVE (unsigned_live_request / live_authority_unavailable) - the live path was never implemented. Implement it (in your own copy, as implementation.patch over L1-CAPSULE-QUAL's candidate): when decision A and B are present, verify the Carbon-accepted live bindings and single-use permit from "+L+"/L1-LIVE-BIND (REV ACCEPT), verify the accepted matte from "+L+"/L1-STEP1-FIX, then invoke the real TRELLIS.2 provider runtime (the Phase F providers/trellis2 admission runner/runtime pinned in live-bindings.json) for image_geometry_512 with the bound seed, network disabled, returning fresh raw.glb + model-native.npz and a provider receipt; consume the permit at provider start. Also fix the GPU-idle rule: treat as busy only other compute processes using >= 1 GiB or known ML runtimes; record small desktop processes (e.g. herdr-app ~105 MiB) without blocking. Do NOT run the real inference in this unit (dry-run with a stub provider only). Deliver implementation.patch, RESULT.md, receipt.json, check.sh: positive 0 when a stub provider receives exactly the bound request through the live path and the permit is consumed once; negative 1 on a second use of the permit, an unaccepted matte, and a candidate hash mismatch.")
writer("L1-LIVE-IMPL",[TP,DEC,L+"/L1-LIVE-BIND",L+"/REV-L1-LIVE-BIND",L+"/L1-GPU-WITNESS-2",L+"/L1-CAPSULE-QUAL",L+"/L1-STEP1-FIX"],g1+COMMON,[],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
g2=("L1-GPU-WITNESS (decision B step 2, plan row L-W3 L1-GPU-WITNESS). Precondition: "+L+"/REV-L1-LIVE-IMPL/review.json verdict ACCEPT (and REV-L1-LIVE-BIND, REV-L1-STEP1-FIX ACCEPT); apply the accepted L1-LIVE-IMPL implementation.patch and use exactly the accepted live-bindings.json and permit.json from "+L+"/L1-LIVE-BIND (check it; if not ACCEPT, stop and write HOLD). Before start: require host MemAvailable >= 40 GiB and write start/end UTC timestamps to /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/L1-GPU-WITNESS-3/RAM_WINDOW.json (other fronts subtract the 24G window); verify no other GPU compute process using >= 1 GiB or a known ML runtime (nvidia-smi --query-compute-apps; record small desktop processes without blocking); if busy, wait up to 30 min, else HOLD. "
    "Run exactly ONE TRELLIS.2-4B image_geometry_512 attempt with DINOv3 512 conditioning on the Carbon-accepted matte from L1-STEP1-FIX, through the normal provider entry (L1-CAPSULE-QUAL's tools.pipeline.rp4_capsule_generate / af.generate adapter), network disabled, in a systemd user scope MemoryHigh=22G MemoryMax=24G MemorySwapMax=0 (the decision's 24G exception), cores 0-15. Never retry the inference; a failure is recorded as the attempt's outcome. "
    "Deliver fresh raw.glb and model-native.npz for this request, independent readback (reimport, vertex/index/extent check vs native arrays), scope/device attribution, peak memory, wall time, cleanup receipt, RESULT.md, receipt.json, check.sh: positive 0 when the readback binds this request/attempt and passes the oracle; negative 1 when the checker is fed a prior valid mesh and receipt under the new request (must reject without launching inference).")
writer("L1-GPU-WITNESS-3",[TP,DEC,L+"/L1-CAPSULE-QUAL",L+"/L1-STEP1-FIX",L+"/L1-LIVE-BIND",L+"/L1-LIVE-IMPL",L+"/L1-GPU-WITNESS-2"],g2+COMMON,["REV-L1-LIVE-IMPL"],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_admit1f.jsonl","w").write("".join(json.dumps(u)+"\n" for u in rows))
print(len(rows))
