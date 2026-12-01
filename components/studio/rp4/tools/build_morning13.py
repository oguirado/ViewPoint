#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_morning13").replace("packs_branch3","packs_morning13"))
u="L1-INSTALL-INTAKE"
writer(u+"-FIX",[L+"/"+u,L+"/REV-"+u,f"{P}/specs/{u}.brief.md"],FIXG(u)+" Known blocking findings: check.sh:20-27 and implementation.patch tools/model_intake/install.py:66-72 hard-abort (both modes rc 2) under the reviewer's host; the gate must accept an already-niced parent (nice >= 15 or lower priority) and typed host admission, not abort. Never open windows on DISPLAY=:0.",[],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
open(f"{P}/units_morning13.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print(len(rows))
