"""Export evaluated GemDroid facts at one-based integer Blender frames."""
import json
from math import atan2, degrees
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from rig_contract import ARMATURE, EYES, HEAD, TORSO, VISOR, cap_location, flatten
from face_axis import ArmWitness, frame_from_rig, landmark as mesh_landmark

OCULAR_AXIS = Vector((0, 1, 0))


def capture(scene, frame, witness=None):
    """Evaluate the scene at absolute time and return world-space rig and camera facts."""
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    rig = scene.objects[ARMATURE].evaluated_get(graph)
    camera = scene.camera.evaluated_get(graph)
    target = cap_location(scene, graph)
    eyes = {}
    for side, (bone_name, mesh_name) in EYES.items():
        bone = rig.pose.bones[bone_name]
        world = rig.matrix_world @ bone.matrix
        center = world.translation
        axis = (world.to_3x3() @ OCULAR_AXIS).normalized()
        lens = scene.objects[mesh_name].evaluated_get(graph)
        landmark = lens.matrix_world @ lens.data.vertices[lens["front_center_vertex"]].co
        projected = world_to_camera_view(scene, camera, landmark)
        sightline = (target - center).normalized()
        eyes[side] = {
            "bone": bone_name,
            "mesh": mesh_name,
            "position_m": list(center),
            "axis_world": list(axis),
            "aim_error_deg": degrees(atan2(axis.cross(sightline).length, axis.dot(sightline))),
            "lens_landmark_m": list(landmark),
            "lens_center_image_xy": [projected.x, 1 - projected.y],
            "lens_center_camera_depth_m": projected.z,
        }
    _, forward, _ = frame_from_rig(rig)
    directions = {}
    for bone_name in (HEAD, TORSO):
        pose = rig.pose.bones[bone_name]
        posed = rig.matrix_world @ pose.matrix @ pose.bone.matrix_local.inverted()
        directions[bone_name] = (posed.to_3x3() @ forward).normalized()
    head, body = directions[HEAD], directions[TORSO]
    visor = mesh_landmark(scene.objects[VISOR], graph)
    facts = {
        "schema": "rp4.sn-view-u1b.frame/v1",
        "frame": frame,
        "seconds": (frame - scene.frame_start) * scene.render.fps_base / scene.render.fps,
        "camera": {
            "object": camera.name,
            "world_from_camera": flatten(camera.matrix_world),
            "lens_mm": camera.data.lens,
            "sensor_mm": [camera.data.sensor_width, camera.data.sensor_height],
            "sensor_fit": camera.data.sensor_fit,
            "shift_xy": [camera.data.shift_x, camera.data.shift_y],
            "focus_distance_m": camera.data.dof.focus_distance,
            "aperture_fstop": camera.data.dof.aperture_fstop,
        },
        "world_from_bone": {bone.name: flatten(rig.matrix_world @ bone.matrix) for bone in rig.pose.bones},
        "eyes": eyes,
        "play_cap_position_m": list(target),
        "face_axis": {
            "visor_landmark_m": list(visor),
            "head_forward_world": list(head),
            "body_forward_world": list(body),
            "head_relative_yaw_deg": degrees(atan2(body.cross(head).z, body.xy.dot(head.xy))),
        },
    }
    if witness is not None:
        facts["face_axis"]["visor_arm_clearance"] = witness.sample(graph, rig)
    return facts


def serialise(row):
    return json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"


def main():
    arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    target = (ROOT / (arguments[0] if arguments else "facts")).resolve()
    if ROOT not in target.parents:
        raise ValueError("facts export must stay inside the unit")
    first, last = (map(int, arguments[1:]) if len(arguments) > 1 else
                   (bpy.context.scene.frame_start, bpy.context.scene.frame_end))
    if not 1 <= first <= last <= 288:
        raise ValueError("facts frame range outside the take")
    target.mkdir(parents=True, exist_ok=True)
    witness = ArmWitness(bpy.context.scene)
    for frame in range(first, last + 1):
        row = capture(bpy.context.scene, frame, witness)
        path = target / f"{frame:04d}.json"
        pending = path.with_suffix(".pending")
        pending.write_text(serialise(row), encoding="utf-8")
        pending.replace(path)


if __name__ == "__main__":
    main()
