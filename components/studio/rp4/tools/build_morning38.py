#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_morning38").replace("packs_branch3","packs_morning38"))
D3F=f"{W}/decisions/DECISION_A3F_OPERATOR_1125.json"
g=("L2-MOCAP-LIBRARY. OPERATOR-GRANTED EXCEPTION (signed "+D3F+", overrides the no-download rule for exactly this): download a curated motion-capture set under CC0 or permissive licences only (CMU Graphics Lab Motion Capture Database - free for any use - in a BVH conversion with an explicit licence statement; 100STYLE, CC BY 4.0; reject any NC, ND or account-gated source such as Mixamo), anonymous HTTP, total <= 3 GB, into /home/OPERATOR/AIModelos_hf/mocap/<source>/. Record for each file: URL, licence text and its sha256, attribution line, file sha256, bytes. Select and index at least: 3 walk cycles, 2 idle, 2 wave, 2 punch/strike, 1 jump, 1 run, with frame rate, frame count, skeleton joint names and root motion flag (CLIPS.json). Validate each selected clip loads in Blender 4.0.2 -b (BVH import) and record joint count and duration. Do NOT retarget yet. Deliver CLIPS.json, LICENCES.md, RESULT.md, receipt.json, check.sh (positive 0: every indexed clip exists with matching sha and loads in Blender -b; negative 1: a tampered clip sha and an NC-licensed entry). Never open windows on DISPLAY=:0; 8G scope, nice 15. No GPU.")
writer("L2-MOCAP-LIBRARY",[D3F,L+"/L2-MOCAP-ADMIT-KIT-2",L+"/L2-RIG-ADMIT-KIT"],g,[],"high",[f"{W}/RETURN_REPORT.md"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_morning38.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
