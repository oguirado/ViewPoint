"""Inspect evaluated reaction landmarks for the camera solve."""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from contract import EVIDENCE, FRAMES, LANES, REACTION_CAMERA, write

sys.path[:0] = [str(LANES / lane) for lane in ("view-u1b", "view-u2")]
from scene_adapter import capture

scene = bpy.context.scene
rows = {}
for frame in FRAMES:
    facts = capture(scene, frame)
    camera = scene.camera
    assert camera.name == REACTION_CAMERA
    graph = bpy.context.evaluated_depsgraph_get()
    rig = scene.objects["Armature"].evaluated_get(graph)
    head = Vector(facts["face_axis"]["visor_landmark_m"])
    crt = scene.objects["CRT Screen"].matrix_world.translation
    root = rig.matrix_world @ rig.pose.bones["bone_0"].head
    rows[frame] = {"head": list(head), "root": list(root), "crt": list(crt), "cam": facts["camera"],
                   "forward": facts["face_axis"]["head_forward_world"],
                   "eyes": facts["eyes"], "shoulders": [list(rig.matrix_world @ rig.pose.bones[b].head)
                                                       for b in ("bone_7", "bone_11")]}
camera = scene.objects[REACTION_CAMERA]
objects = {obj.name: len(obj.data.vertices) for obj in scene.objects if obj.type == "MESH" and
           (obj.name.startswith(("Dome", "FACE", "Articulated neck")) or "shoulder" in obj.name)}
write(EVIDENCE / "probe.json", {"reaction": rows, "parts": objects,
      "camera": {"parent": bool(camera.parent), "constraints": [c.type for c in camera.constraints],
                 "animation": bool(camera.animation_data), "data_animation": bool(camera.data.animation_data),
                 "data_users": camera.data.users, "use_dof": camera.data.dof.use_dof,
                 "shared_shot_markers": [m.frame for m in scene.timeline_markers if m.camera == camera]}})
