"""Measure the body, usable face, and protected set on the delivery raster."""
import hashlib
import math
import struct
import sys

import bpy
from mathutils import Vector

from contract import LANDING, LANES, LAST, MASK_FRAMES, POSE_FRAMES, REACTION, read
from scope import GIB, available, closed_window
from acting import HEAD, TORSO

sys.path[:0] = [str(LANES / name) for name in ("view-u1b", "view-u2", "view-u4", "view-u5", "view-u6")]
from cut_rules import evaluate as check_cuts
from geometry_gate import distal_indices, hand_sample
from overlap import NAME, SIDES, STAR, STEM, object_name
from rig_contract import DOME, EYES, NECK, VISOR, flatten
from scene_adapter import capture
from stride import SoleSampler
from view import Raster, View

ACTOR = "GemDroid Studio"
SCREEN = "CRT Screen"
LIGHT = "U8 | CRT phosphor spill"
SHOULDERS = ("bone_7", "bone_11")
SET = (SCREEN, "CRT cabinet", "PLAY Button", "Back rail", "Stand deck")
STRIDE = 12
SOLE_FRAMES = (251, 255, 259, 263, 264, 265, LANDING, 267, 270, 278, 288)
CONTACT_FRAMES = (203, 215, 218, 219, 228, 229, 232, 236, 239, 240)


def checkpoint():
    import json
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        raise RuntimeError("Blender checkpoint refused")


def pack(digest, values):
    digest.update(struct.pack(f"<{len(values)}f", *values))


def projected(view, point):
    result = view.project(point)
    if result.pixel is None or result.depth_m <= 0:
        raise ValueError(f"unprojectable landmark for {view.name}")
    return Vector(result.pixel)


def hit(scene, graph, view, xy):
    ray = view.ray(xy)
    if not hasattr(ray, "direction"):
        return "outside_crop"
    ok, _, _, _, obj, _ = scene.ray_cast(graph, ray.origin, ray.direction, distance=view.optics.far_m)
    return obj.name if ok else None


def silhouette(scene, graph, view):
    keep = {ACTOR, DOME, NECK, VISOR, "FACE | smile phosphor"}
    keep.update(name for _, name in EYES.values())
    keep.update(obj.name for obj in scene.objects if "shoulder" in obj.name or "visor |" in obj.name)
    # Sample actual frontmost evaluated visible geometry. Antenna and wrists
    # cannot count toward silhouette coverage.
    values = bytearray()
    for y in range(STRIDE // 2, view.raster.height, STRIDE):
        for x in range(STRIDE // 2, view.raster.width, STRIDE):
            values.append(hit(scene, graph, view, (x, y)) in keep)
    return values.hex()


def pose_row(scene, graph, view, rig, frame):
    def bone(name):
        return rig.matrix_world @ rig.pose.bones[name].head

    torso = bone(TORSO)
    shoulders = [bone(name) for name in SHOULDERS]
    center = (shoulders[0] + shoulders[1]) / 2
    crt = scene.objects[SCREEN].matrix_world.translation
    anchor = projected(view, crt)
    facts = capture(scene, frame)
    camera = scene.camera.evaluated_get(graph).data
    lens_m = camera.lens / 1000
    focus = camera.dof.focus_distance
    eyes = {}
    for side, row in facts["eyes"].items():
        point = projected(view, row["lens_landmark_m"])
        depth = row["lens_center_camera_depth_m"]
        coc_px = (view.raster.width / (camera.sensor_width / 1000) * lens_m**2 *
                  abs(depth - focus) / (camera.dof.aperture_fstop * depth * (focus - lens_m)))
        eyes[side] = {"xy": list(point), "hit": hit(scene, graph, view, point),
                      "mesh": row["mesh"], "play_error_deg": row["aim_error_deg"],
                      "coc_px": coc_px}
    head = Vector(facts["face_axis"]["visor_landmark_m"])
    direction = Vector(facts["face_axis"]["head_forward_world"])
    aim = math.degrees(direction.angle(crt - head))
    antenna = {}
    for side in SIDES:
        parts = [scene.objects[object_name(side, part)].evaluated_get(graph) for part in (STEM, STAR)]
        antenna[side] = [float(obj.data.shape_keys.key_blocks[NAME].value) for obj in parts]
    return {"shoulders_world": [list(point) for point in shoulders],
            "shoulder_center_world": list(center), "torso_world": list(torso),
            "shoulders_px": [list(projected(view, point) - anchor) for point in shoulders],
            "shoulder_center_px": list(projected(view, center) - anchor),
            "torso_local": flatten(rig.pose.bones[TORSO].matrix_basis),
            "head_px": list(projected(view, head)),
            "set_px": list(anchor), "set_world": list(crt), "eyes": eyes,
            "head_to_crt_deg": aim, "antenna": antenna}


def gather(scene, variant):
    poses, masks, feet, contact, light = {}, {}, {}, {}, {}
    locked, before, legs = hashlib.sha256(), hashlib.sha256(), hashlib.sha256()
    sampler = SoleSampler(scene.objects[ACTOR])
    indices = distal_indices(scene)
    markers = [[m.frame, m.camera.name] for m in sorted(scene.timeline_markers, key=lambda mark: mark.frame)]
    policy = read(LANES / "view-u4/CUTS.json")
    cuts = check_cuts(policy["cut_table"])
    if cuts["derived"] != policy["derived"] or markers != policy["markers"]:
        raise ValueError(f"inherited cut contract failed: {cuts['derived']} {markers}")
    for frame in range(1, LAST + 1):
        if frame % 16 == 0:
            checkpoint()
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        rig = scene.objects["Armature"].evaluated_get(graph)
        camera = scene.camera.evaluated_get(graph)
        data = camera.data
        view = View.from_object(scene.camera, graph, Raster.from_scene(scene))
        locked.update(camera.name.encode())
        pack(locked, flatten(camera.matrix_world) +
             [data.lens, data.sensor_width, data.sensor_height, data.shift_x, data.shift_y,
              data.dof.focus_distance, data.dof.aperture_fstop, float(data.dof.use_dof)])
        for name in SET:
            pack(locked, flatten(scene.objects[name].evaluated_get(graph).matrix_world))
        for obj in scene.objects:
            if obj.type == "LIGHT":
                ev = obj.evaluated_get(graph)
                strength = ev.data.energy
                pack(locked, flatten(ev.matrix_world) + [strength, *ev.data.color])
                if obj.name == LIGHT:
                    light[frame] = strength
        tree = scene.objects[SCREEN].active_material.node_tree
        pack(locked, [tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value])
        for bone in rig.pose.bones:
            if frame <= REACTION - 1:
                pack(before, flatten(bone.matrix))
            if bone.name == "bone_0" or bone.name in {f"bone_{i}" for i in range(14, 22)}:
                pack(legs, flatten(rig.matrix_world @ bone.matrix))
        if frame in POSE_FRAMES:
            poses[frame] = pose_row(scene, graph, view, rig, frame)
        if frame in MASK_FRAMES:
            masks[frame] = silhouette(scene, graph, view)
        if frame in SOLE_FRAMES:
            feet[frame] = sampler.sample(graph)
        if frame in CONTACT_FRAMES:
            contact[frame] = hand_sample(scene, graph, indices)
    return {"variant": variant, "poses": poses, "silhouettes": masks, "mask_stride_px": STRIDE,
            "feet": feet, "contact_release": contact, "pre_reaction_rig_sha256": before.hexdigest(),
            "camera_set_lights_sha256": locked.hexdigest(), "legs_sha256": legs.hexdigest(),
            "cut_predicates": cuts["derived"], "markers": markers,
            "ignition": min(frame for frame, energy in light.items() if energy > 0),
            "render": [scene.render.resolution_x, scene.render.resolution_y,
                       scene.render.resolution_percentage, scene.render.fps,
                       scene.render.engine, scene.eevee.taa_render_samples, scene.eevee.use_motion_blur]}
