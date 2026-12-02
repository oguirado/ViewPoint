#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night46").replace("packs_branch3","packs_night46"))
NIGHT=" NIGHT LIGHT RULES until 08:45: taskset -c 0-3, nice 19, no GPU, Blender -b previews <= 480x270 and <= 96 frames; never DISPLAY=:0."
u="E2E-CLIPS-MAP"
writer(u+"-2",[L+"/"+u,L+"/REV-"+u,f"{P}/specs/{u}.brief.md",L+"/E2E-BINDFIX",L+"/REV-E2E-BINDFIX",L+"/E2E-SET"],FIXG(u)+" Two problems. (1) GLM FIX: the jab reach target was authored from the retargeted hand path (0.156 um from the hand = circular). Take the target ONLY from the E2E-SET scene (PLAY cap world position in SET.json) and solve the jab to it with IK; report reach error against that independent point. (2) ORCHESTRATOR VISUAL CHECK of your preview.mp4: the skinned GemDroid deforms badly - arms fold into the torso and the body crumples during walk and jab, although slide/flip metrics pass. Diagnose (skin weights, rest mapping, bind matrices; apply the accepted E2E-BINDFIX recomputed binds), fix, and add VISUAL-STRUCTURE metrics that would have caught it: per-frame limb self-intersection volume, arm-torso penetration depth, per-bone length preservation of skinned limb segments, silhouette area stability vs rest; thresholds pre-registered before rerun. Deliver an updated 480x270 preview plus a 6-frame contact sheet for the orchestrator to look at."+NIGHT,[],"xhigh",[f"{W}/RETURN_REPORT.md"])
u2="L2-MOCAP-LIBRARY-2"
writer("L2-MOCAP-LIBRARY-3",[L+"/"+u2,L+"/REV-"+u2,f"{P}/specs/{u2}.brief.md"],FIXG(u2)+" GLM FIX: signatures were given per category, not per clip. Provide the source description quote AND a measured signature for EVERY indexed clip (all walk, idle, wave, punch, jump, run entries), with the numbers per clip in CLIPS.json and the fixture command per clip in the receipt."+NIGHT,[],"high",[f"{W}/RETURN_REPORT.md"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night46.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
