"""Measure whether a retained scene actually lands its gaze on the CRT."""
from math import degrees
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"view-u11"))
from contract import FRAMES, read, sha, write
from eyes import preparation
from witness import capture, checkpoint


def main(path):
    if ROOT not in path.parents:
        raise ValueError("the port witness must remain inside this lane")
    scene = bpy.context.scene
    blend = Path(bpy.data.filepath)
    receipt = read(blend.parent/"evidence/factory-receipt.json")
    if (receipt["status"],receipt["rc"],receipt["candidate_artifacts"]["take.blend"]) != (
            "PASS_TECHNICAL",0,sha(blend)):
        raise ValueError("the retained scene lacks an exact technical receipt")
    rows = {}
    for frame in FRAMES:
        checkpoint()
        facts = capture(scene,frame)
        graph = bpy.context.evaluated_depsgraph_get()
        _,_,_,_,crt,_ = preparation(scene,graph)
        eyes = facts["eyes"].values()
        angles = [degrees(Vector(eye["axis_world"]).angle(crt-Vector(eye["position_m"]))) for eye in eyes]
        rows[frame] = {"maximum_crt_aim_error_deg":max(angles),"minimum_crt_advantage_deg":
                       min(eye["aim_error_deg"]-angle for eye,angle in zip(eyes,angles,strict=True))}
    land = None
    for frame in reversed(FRAMES):
        row = rows[frame]
        if row["maximum_crt_aim_error_deg"] > 4 or row["minimum_crt_advantage_deg"] < 7:
            break
        land = frame
    passed = land is not None and FRAMES[-1]-land >= 8
    write(path,{"source_scene_sha256":sha(blend),"valid_terminal_crt_hold":passed,
                "gaze_at_screen_frame":land,"frames":rows})
    if not passed:
        raise ValueError("HOLD: the retained performance does not land and hold its gaze on the CRT")


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--")+1]).resolve())
