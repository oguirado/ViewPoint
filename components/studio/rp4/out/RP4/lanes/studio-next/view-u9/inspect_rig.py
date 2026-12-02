"""Inspect U8B on the same raster and camera that will deliver U9."""
import json
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT.parent / name) for name in ("view-u1b", "view-u2", "view-u5")]

from overlap import NAME, SIDES, STAR, object_name
from scene_adapter import capture
from view import Raster, View


def main():
    scene = bpy.context.scene
    rig = scene.objects["Armature"]
    action = rig.animation_data.action
    result = {
        "actors": [[o.name, o.parent.name if o.parent else None,
                    [m.type for m in o.modifiers]] for o in scene.objects if o.type == "MESH"],
        "bones": {b.name: b.parent.name if b.parent else None for b in rig.pose.bones},
        "channels": {b.name: sorted({c.data_path.rsplit(".", 1)[-1] for c in action.fcurves
                                     if c.data_path.startswith(b.path_from_id() + ".")})
                     for b in rig.pose.bones},
        "constraints": {b.name: [c.type for c in b.constraints] for b in rig.pose.bones},
        "frames": {},
        "antenna": {},
    }
    for side in SIDES:
        keys = scene.objects[object_name(side, STAR)].data.shape_keys
        curve = keys.animation_data.action.fcurves.find(keys.key_blocks[NAME].path_from_id("value"))
        result["antenna"][side] = [list(k.co) for k in curve.keyframe_points]
    for frame in (214, 218, 219, 228, 230, 239, 240, 244, 249, 253, 257, 262, 265, 266, 270, 279, 288):
        facts = capture(scene, frame)
        graph = bpy.context.evaluated_depsgraph_get()
        view = View.from_object(scene.camera, graph, Raster.from_scene(scene))
        pose = rig.evaluated_get(graph)
        camera = scene.camera.evaluated_get(graph)
        crt = scene.objects["CRT Screen"].matrix_world.translation
        result["frames"][frame] = {
            "crt": [list(crt), view.project(crt).pixel],
            "camera": [scene.camera.name, list(camera.matrix_world.to_3x3().col[0]),
                       camera.data.dof.focus_distance, camera.data.dof.aperture_fstop],
            "bones": {b.name: [list(pose.matrix_world @ b.head),
                               view.project(pose.matrix_world @ b.head).pixel]
                      for b in pose.pose.bones},
            "eyes": facts["eyes"], "face": facts["face_axis"],
        }
    (ROOT / "evidence" / "incumbent-inspection.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
