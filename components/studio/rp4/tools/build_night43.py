#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night43").replace("packs_branch3","packs_night43"))
u="L2-MOCAP-LIBRARY"
writer(u+"-2",[L+"/"+u,L+"/REV-"+u,f"{P}/specs/{u}.brief.md"],FIXG(u)+" GLM-5.4 high review FIX: category membership (wave, punch/strike, jump, run) is asserted without evidence. For every indexed clip, cite the source's own trial description (CMU subject/trial index text or the BVH conversion's description list, already downloaded with the licence documents; quote the exact line and its file sha) and add a measured motion signature that supports the category (e.g. wrist peak speed and extension for punch, periodic hand lateral oscillation for wave, root vertical impulse and flight frames for jump, foot contact cadence for walk/run). Reclassify or drop clips that do not match. No new downloads unless a description file was not fetched (then fetch only that text file under the same signed decision). NIGHT RULES: taskset -c 0-3, nice 19, light only, Blender -b, never DISPLAY=:0.",[],"high",[f"{W}/RETURN_REPORT.md"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night43.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
