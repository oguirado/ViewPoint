#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_morning36").replace("packs_branch3","packs_morning36"))
u="L1-TRELLIS-APPEARANCE-ROUTE"
writer(u+"-2",[L+"/"+u,L+"/REV-"+u,f"{P}/specs/{u}.brief.md",L+"/L1-TRELLIS-REPEATS-10"],FIXG(u)+" Carbon (carbon-api high) FIX, blocking: launch.py stage() validates runtime paths in $lane/work before private_mount.sh mounts work-stage onto work, and runs inside a CPU-only newton-ia scope instead of the frozen guard prefix rp4-l1-trellis-repeats-4-live-, so a real launch would fail. Fix the staging/validation order to match the accepted REPEATS-10 private-mount sequence (mount first, validate inside the mount namespace, then dispatch in the guard-named 24G GPU scope), keep every other check. Prove it with a full dry run of launch_after_review.sh using a synthetic exact response and a stub provider THROUGH the real mount and scope path (no model). Re-freeze and update REVIEW_REQUEST.json. HARD DEADLINE: deliver by 22:15 local (the single GPU run must finish before 23:30). No GPU model run. Never open windows on DISPLAY=:0.",[],"xhigh",[f"{W}/RETURN_REPORT.md",f"{W}/RP3_PLAN.md"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_morning36.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
