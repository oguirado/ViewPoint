#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night48").replace("packs_branch3","packs_night48"))
SA=L+"/STUDIO-ARCH"; ARCH=SA+"/STUDIO_ARCH.md"
NIGHT=" NIGHT LIGHT RULES until 08:45: taskset -c 0-3, nice 19, no GPU, Blender -b previews <= 480x270; never DISPLAY=:0."
g=("W4-CONTACT: implement the row 'CONTACT' of the WAVE PLAN in "+ARCH+" exactly, consuming the night46 fixes by digest: "+L+"/E2E-CLIPS-MAP-2 (walk 07_01 + jab 143_23 on GemDroid, IK to the SET PLAY cap) and "+L+"/L2-MOCAP-LIBRARY-3 (per-clip signatures), plus "+L+"/E2E-SET (independent collider/scene coordinates registered BEFORE opening motion output). Sample every stance; measure root, hand, cap and emissive timeline on one clock. Deliver code, tests, CONTACT.json, RESULT.md, receipt.json, check.sh (positive 0 = row gate; negative 1 = row negative control incl. a hand-derived target and a shifted cap)."+NIGHT)
writer("W4-CONTACT",[ARCH,L+"/E2E-CLIPS-MAP-2",L+"/L2-MOCAP-LIBRARY-3",L+"/E2E-SET"],g,[],"xhigh",[ARCH])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night48.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
