#!/usr/bin/env python3
import json, os, re, subprocess
R = "/home/OPERATOR/Documentos/construct-rescate"; W = f"{R}/build/rp4"; P = f"{W}/dagplan"; L = f"{W}/out/RP4/lanes"
DAG = f"{W}/dagstate_fast1"
SW = ["python3", "-I", "/home/OPERATOR/Documentos/swarm-skill/swarm"]
FAM = {"vibe-deepseek": "vibe", "oc-deepseek-pay": "deepseek", "muse-ember": "muse"}
COMMON = ("Answer-only lane: do not edit files; your final answer IS the deliverable. "
          "Every factual claim cites its source as an absolute path plus line, written exactly `/abs/path:LINE` "
          "(line numbers are shown at the left of each input line in UNIT_INPUT.md). Never invent a path, line, receipt, digest or live result; "
          "write AUSENTE for anything the inputs do not show. End with exactly one fenced ```json block holding the machine-readable result described below. "
          "Never read or mention credentials, tokens, keys, auth.json or .env.")
G = lambda *n: [f"{L}/{x}/RESULT.md" for x in n]
UNITS = {
 "FAST-OWNER": ("vibe-deepseek", "max", G("OWNER-LOCAL", "OWNER-JOINT", "FACTORY-PACK", "RP3-REVIEW", "FACTORY-ACCEPT"),
   "Index every claim in the owner, factory-pack, RP3-review and factory-accept results by claim, scope (offline fixture / local / live), disposition (PASS, FIX, WITHHELD, AUSENTE) and pinned digest if shown. Flag any fixture result that is described as live and any finding that a later result omits. JSON: {\"rows\":[{\"claim\",\"scope\",\"disposition\",\"digest\",\"cite\"}],\"flags\":[{\"kind\",\"detail\",\"cite\"}]}. Consumer: Sol repair owners and Carbon acceptance."),
 "FAST-RP3": ("vibe-deepseek", "max", G("RP3-REVIEW", "FACTORY-PACK"),
   "For each RP3-REVIEW finding (F-01..F-04 and any other), draft a neutral fixture spec Sol can implement: input, expected observable, oracle, known-invalid control the gate must reject, and a short debug signature. JSON: {\"findings\":[{\"id\",\"summary\",\"fixture\":{\"input\",\"expected\",\"oracle\",\"invalid_control\"},\"debug_signature\",\"cite\"}]}. Consumer: Sol RP3 repair."),
 "FAST-GEN-CASES": ("oc-deepseek-pay", "xhigh", G("GOLD-generate", "WIRE-af.generate", "GOLD-refine") + [f"{P}/specs/MINIS-generate.json"],
   "From the generation results and refusals, produce test vectors for af.generate: valid inputs (separate image vs prompt input, geometry vs appearance, each provider/resolution shown), named refusals with their exact return codes, and clusters of debug signatures. JSON: {\"vectors\":[{\"id\",\"mode\",\"input\",\"expect\":\"accept|refuse\",\"code\",\"cite\"}],\"clusters\":[{\"signature\",\"members\",\"cite\"}]}. Consumer: Sol generation repair."),
 "FAST-MEDIA-CASES": ("oc-deepseek-pay", "xhigh", G("GOLD-render", "GOLD-denoise", "NATIVE-denoise", "WIRE-af.select_frames"),
   "From the render, denoise and frame-selection traces, produce media test vectors (input media kind, expected observable, return code) and cluster the debug signatures (e.g. decoder_unavailable, vision lease timeout). JSON: {\"vectors\":[{\"id\",\"tool\",\"input\",\"expect\",\"code\",\"cite\"}],\"clusters\":[{\"signature\",\"members\",\"cite\"}]}. Consumer: Sol media and RP3 repair."),
 "FAST-PAPERSFAST": ("muse-ember", "xhigh", ["PF_SLICE"],
   "Distil the PapersFast Tier-S entries most applicable to our 3D asset factory (generation, texturing, rigging/motion, physics/contacts, rendering, fast inference) into source cards: claim, applicable conditions, the factory slot it helps, explicit gaps. Cite the catalogue lines in UNIT_INPUT.md; you may open cited paper files under /home/OPERATOR/Documentos/PapersFast and use its route/ tool, citing what you read. At most 15 cards. JSON: {\"cards\":[{\"paper\",\"claim\",\"conditions\",\"slot\",\"gaps\",\"cite\"}]}. Consumer: Sol slot owners."),
 "FAST-PAPERSHUB": ("muse-ember", "xhigh", ["/home/OPERATOR/Documentos/PapersHub/Catalogo_Maestro.md"],
   "Same as a PapersFast distillation but over the PapersHub master catalogue: pick the collections and entries most applicable to the 3D asset factory slots (generation, animation, physics, rendering, external control of 3D environments) and write source cards with conditions and gaps. You may use /home/OPERATOR/Documentos/PapersHub/route and open cited files. At most 15 cards. JSON: {\"cards\":[{\"paper\",\"claim\",\"conditions\",\"slot\",\"gaps\",\"cite\"}]}. Consumer: Sol slot owners."),
 "FAST-GEN": ("muse-ember", "xhigh", [f"{W}/out/E_SLOTMAP.json", f"{P}/specs/MINIS-generate.json"] + G("GOLD-generate", "GOLD-texture"),
   "Extract the slot x model x input-mode contracts for generation and texturing: schema, provider/backend, artifact, receipt, and for each of qualify, benchmark, inspect, repair, preview, compare the model-specific observable. Keep input modes separate; flag any backend substitution. JSON: {\"contracts\":[{\"slot\",\"model\",\"input_mode\",\"artifact\",\"receipt\",\"minitools\":{},\"cite\"}],\"flags\":[]}. Consumer: Sol generation."),
 "FAST-MOTION": ("muse-ember", "xhigh", [f"{W}/out/E_SLOTMAP.json", f"{P}/specs/MINIS-motion.json"] + G("GOLD-rig", "GOLD-motion"),
   "Same contract extraction for rigging and motion: preserve rig/BVH consistency, contact onset and sole position as observables. JSON: {\"contracts\":[{\"slot\",\"model\",\"input_mode\",\"artifact\",\"receipt\",\"minitools\":{},\"cite\"}],\"flags\":[]}. Consumer: Sol animation."),
 "FAST-PHYSICS": ("muse-ember", "xhigh", [f"{W}/out/E_SLOTMAP.json", f"{P}/specs/MINIS-physics.json"] + G("GOLD-physics", "GOLD-collision"),
   "Same contract extraction for physics and collision: distinguish analytic results from native MuJoCo MJCF runs and ordered contact traces. JSON: {\"contracts\":[{\"slot\",\"model\",\"input_mode\",\"artifact\",\"receipt\",\"minitools\":{},\"cite\"}],\"flags\":[]}. Consumer: Sol physics."),
 "FAST-EXTERNAL": ("muse-ember", "xhigh", [f"{W}/out/E_ENV3D.json"],
   "Map each external control path for 3D environments operated from outside capsules (external commands, CDP, AT-SPI, vision) to its receipt, lease and independent readback: same request, attempt and artifact. Flag expired grants and wrong exporting process. JSON: {\"paths\":[{\"channel\",\"request\",\"receipt\",\"lease\",\"readback\",\"cite\"}],\"flags\":[]}. Consumer: Sol external controls, Carbon."),
}
os.makedirs(DAG, exist_ok=True); open(f"{DAG}/PARADA.txt", "w").write("LIBRE\n")
def numbered(paths, uid):
    out = [f"# UNIT_INPUT for {uid}\n"]
    for p in paths:
        if p == "PF_SLICE":
            p = "/home/OPERATOR/Documentos/PapersFast/Catalogo_PapersFast_TierS.md"
            kw = re.compile(r"3d|mesh|texture|rig|motion|animation|physics|mujoco|contact|render|diffusion|gaussian|nerf|inference|speculative|quantiz", re.I)
            lines = open(p, errors="replace").read().splitlines()
            sel = [i for i, l in enumerate(lines) if kw.search(l)][:400]
            out.append(f"\n== {p} (keyword slice, {len(sel)} of {len(lines)} lines) ==\n")
            out += [f"{i+1:6d}| {lines[i][:300]}\n" for i in sel]
            continue
        if not os.path.exists(p):
            out.append(f"\n== {p} == AUSENTE (file missing)\n"); continue
        out.append(f"\n== {p} ==\n")
        out += [f"{i+1:6d}| {l}" + ("" if l.endswith("\n") else "\n") for i, l in enumerate(open(p, errors="replace"))]
    return "".join(out)
rows = []
for uid, (seat, eff, inputs, goal) in UNITS.items():
    pd = f"{P}/packs_fast1/{uid}"; os.makedirs(pd, exist_ok=True)
    open(f"{pd}/UNIT_INPUT.md", "w").write(numbered(inputs, uid))
    open(f"{pd}/UNIT_NOTE.md", "w").write(f"# {uid}\nUNIT_ID: {uid}\n\n## Goal\n{goal}\n\n## Rules\n{COMMON}\n")
    srcs = f"{pd}/UNIT_NOTE.md,{pd}/UNIT_INPUT.md,{W}/w_astra_fast/FAST_TIER_FACTS.md"
    r = subprocess.run(SW + ["pack", "--wave-dir", pd, "--family", FAM[seat], "--sources", srcs], capture_output=True, text=True, cwd=R)
    pk = [f for f in os.listdir(pd) if f.startswith("pkg_") and f.endswith(".md")]
    assert pk, (uid, r.stdout[-300:], r.stderr[-300:])
    t = f"{P}/tasks/{uid}.md"
    open(t, "w").write(f"UNIT_ID: {uid}\nFollow UNIT_NOTE.md in your pack (goal, rules, JSON shape). Inputs are in UNIT_INPUT.md with line numbers. Cite /abs/path:LINE, end with one ```json block. Edit nothing.\n")
    ws = f"{L}/{uid}"; os.makedirs(ws, exist_ok=True)
    open(f"{ws}/check.sh", "w").write(f"#!/bin/bash\nexec python3 -I {W}/tools/fast_gate.py {uid} {DAG} \"$1\" 5\n")
    u = {"id": uid, "deps": [], "seat": seat, "effort": eff, "task": t, "pack": f"{pd}/{pk[0]}", "write_surface": ws, "check": f"{P}/checks/generic.sh"}
    if seat != "muse-ember":
        u["tools"] = False
    rows.append(u)
    print(uid, seat, os.path.getsize(f"{pd}/{pk[0]}"), len(open(t).read()))
open(f"{P}/units_fast1.jsonl", "w").write("".join(json.dumps(u) + "\n" for u in rows))
