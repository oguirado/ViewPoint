#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night51").replace("packs_branch3","packs_night51"))
u="W4-OBSERVE"
writer(u+"-2",[L+"/"+u,L+"/REV-"+u,f"{P}/specs/{u}.brief.md"],FIXG(u)+" GLM-5.4 high FIX: check.sh negative passes on ANY rc 1 (an uncaught exception, import error or harness crash also returns 1). Make negative mode assert the exact expected rejection markers for each control (swapped epoch, crop pointer, cached frame, ADVISORY verdict) and exit 1 only when all were observed; any other failure exits 2. Same for positive (0 only on the explicit PASS marker). NIGHT LIGHT RULES: taskset -c 0-3, nice 19, no GPU, never DISPLAY=:0.",[],"high",[f"{W}/RETURN_REPORT.md"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night51.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
