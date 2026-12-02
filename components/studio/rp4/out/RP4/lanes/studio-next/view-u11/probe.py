"""Inspect the retained ocular rig geometry and the cut-space targets."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "view-u1b"))
from face_axis import landmark, mesh_points
from rig_contract import ARMATURE, EYES, HEAD, VISOR, cap_location

scene = bpy.context.scene
rig = scene.objects[ARMATURE]
output = {}
for frame in (239, 240, 244, 249, 259, 266, 274, 288):
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    ev = rig.evaluated_get(graph)
    head = ev.matrix_world @ ev.pose.bones[HEAD].matrix
    local = head.inverted()
    crt = scene.objects["CRT Screen"].evaluated_get(graph)
    row = {"play": list(local @ cap_location(scene, graph)), "crt": list(local @ crt.matrix_world.translation),
           "crt_bounds": [list(point) for point in crt.bound_box],
           "head_axes": [list(head.to_3x3().col[i]) for i in range(3)], "camera": list(local @ scene.camera.matrix_world.translation)}
    for side, (bone, name) in EYES.items():
        eye = ev.pose.bones[bone]
        row[side] = {"q": list(eye.rotation_quaternion), "basis_loc": list(eye.location),
                     "bone": list(local @ (ev.matrix_world @ eye.matrix).translation)}
        for part in (name, f"{name} recess", VISOR):
            obj = scene.objects[part]
            mesh = obj.evaluated_get(graph)
            points = [local @ point for point in mesh_points(obj, graph)]
            row[side][part] = {"parent": obj.parent_bone, "origin": list(local @ mesh.matrix_world.translation),
                               "vertices": len(points), "landmark": list(local @ landmark(obj, graph)) if obj.get("front_center_vertex") is not None else None,
                               "bbox": [[min(p[i] for p in points), max(p[i] for p in points)] for i in range(3)],
                               "modifiers": [m.type for m in obj.modifiers]}
    output[frame] = row
output["action"] = [{"path": c.data_path, "axis": c.array_index,
                     "keys": [list(k.co) for k in c.keyframe_points if k.co.x >= 233],
                     "range": list(c.range()), "extrapolation": c.extrapolation}
                    for c in rig.animation_data.action.fcurves if "ocular" in c.data_path]
(ROOT / "evidence/probe.json").write_text(json.dumps(output,indent=2) + "\n")
