#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night49").replace("packs_branch3","packs_night49"))
NIGHT=" NIGHT LIGHT RULES until 08:45: taskset -c 0-3, nice 19, no GPU, Blender -b <= 480x270; never DISPLAY=:0."
u="E2E-CLIPS-MAP-2"
writer("E2E-CLIPS-MAP-3",[L+"/"+u,L+"/REV-"+u,f"{P}/specs/{u}.brief.md",L+"/W4-POSE"],FIXG(u)+" GLM-5.4 high FIX, blocking: (1) the silhouette-area metric's rejection control is not shown to reject on its own (only the unpatched animation carries readings); add a dedicated planted silhouette defect that fails ONLY that metric. (2) penetration metrics read exactly 0 everywhere because they are computed on 24,298 sampled landmarks via convex envelopes by the same pipeline; add an INDEPENDENT full-mesh check evaluated in Blender (-b) on the actual skinned 344,822-vertex mesh per frame (BVH-tree self-intersection between arm and torso vertex groups, signed penetration depth), and show it detects a planted 2 cm arm-into-torso offset. Reuse the accepted motion; keep thresholds pre-registered before rerun; use the W4-POSE evaluator where it applies."+NIGHT,[],"xhigh",[f"{W}/RETURN_REPORT.md"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night49.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
