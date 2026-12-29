#!/usr/bin/env python3
import json, os, re, subprocess
R = "/home/OPERATOR/Documentos/construct-rescate"; W = f"{R}/build/rp4"; P = f"{W}/dagplan"; L = f"{W}/out/RP4/lanes"
DAG = f"{W}/dagstate_med4"
SW = ["python3", "-I", "/home/OPERATOR/Documentos/swarm-skill/swarm"]
FAM = {"vibe-deepseek": "vibe", "oc-deepseek-pay": "deepseek", "muse-ember": "muse"}
COMMON = ("Answer-only lane: do not edit files; your final answer IS the deliverable. "
          "Every factual claim cites its source as an absolute path plus line, written exactly `/abs/path:LINE` "
          "(line numbers are shown at the left of each input line in UNIT_INPUT.md). Never invent a path, line, receipt, digest or live result; "
          "write AUSENTE for anything the inputs do not show. End with exactly one fenced ```json block holding the machine-readable result described below. "
          "Never read or mention credentials, tokens, keys, auth.json or .env.")
G = lambda *n: [f"{L}/{x}/RESULT.md" for x in n]
UNITS = {
 "MED-CASES": ("oc-deepseek-pay", "xhigh", ["/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/MEDICION_INTAKE_3D.md", "/home/OPERATOR/Documentos/construct-rescate/build/rp4/w_astra_med/ASTRA_MED_REPLAN.md", "/home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/SOL-PACK-R4/candidate/asset-factory/viewpoint/host_faces/__main__.py"] + G("SOL-PACK-R4"),
   "Draft the W+4 Medicion workload cases for intake rows 1-5 (host faces discover/json/router/mcp/slot call): for each, the exact argv from the parser shown, an equivalent effective request across JSON, router and slot faces, a changed-input case, a malformed case with the expected refusal, and a mismatched-effective-request control that must be rejected. Mark anything not shown in the inputs AUSENTE. JSON: {\"cases\":[{\"id\",\"row\",\"face\",\"argv\",\"args\",\"expect\",\"control\",\"cite\"}],\"gaps\":[]}."),
 "MED-INDEX": ("vibe-deepseek", "max", ["/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/MEDICION_INTAKE_3D.md", "/home/OPERATOR/Documentos/construct-rescate/build/rp4/w_astra_med/ASTRA_MED_REPLAN.md"] + G("SOL-PACK-R4", "REV-SOL-PACK-R4"),
   "You have NO tools: answer from the inputs only. Map each of the 13 intake rows to: candidate bytes it exercises (path), scope (offline fixture / live), launch command, metric, the Astra acceptance condition, and any synthetic response that could be mislabelled live. JSON: {\"rows\":[{\"row\",\"paths\",\"scope\",\"command\",\"metric\",\"accept\",\"live_risk\",\"cite\"}]}."),
 "MED-PAPERS": ("muse-ember", "xhigh", ["/home/OPERATOR/Documentos/construct-rescate/build/rp4/w_astra_med/ASTRA_MED_REPLAN.md", "PF_SLICE"],
   "From the PapersFast slice (and the Astra replan's paper rows) extract testable profiling hypotheses for the intake rows: Python CLI/MCP latency and concurrency, test-suite setup cost, deterministic packing, render/physics throughput. Each card: hypothesis, the intake row it targets, the measurement that would confirm it, source locator. Reject title-only claims. JSON: {\"cards\":[{\"hypothesis\",\"row\",\"measure\",\"cite\"}]}."),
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
        out += [f"{i+1:6d}| {l.replace('/proc/', '/proc_/')}" + ("" if l.endswith("\n") else "\n") for i, l in enumerate(open(p, errors="replace"))]
    return "".join(out)
rows = []
for uid, (seat, eff, inputs, goal) in UNITS.items():
    pd = f"{P}/packs_med4/{uid}"; os.makedirs(pd, exist_ok=True)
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
open(f"{P}/units_med4.jsonl", "w").write("".join(json.dumps(u) + "\n" for u in rows))
