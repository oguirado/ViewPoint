"""Build the CRT light from the incumbent's animated shader and record protected scene facts."""
import hashlib
import math
from pathlib import Path
import struct
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from contract import (BASE, DIRECTION_FRAMES, EARLY, EVIDENCE, EVENT, LAST, LIGHT, ONSET_SOURCE,
                      REACTION, RUNTIME, SCREEN, STRENGTH, TAKE, U1B, U2, U4, U5, sha,
                      verify_inherited, write)
from scope import GIB, available, closed_window

for folder in (U1B, U2, U4, U5):
    sys.path.insert(0, str(folder))
from cut_rules import evaluate as check_cuts
from face_axis import ArmWitness
from geometry_gate import distal_indices, hand_sample
from overlap import NAME as ANTENNA_FLEX, SIDES, STAR, STEM, object_name
from rig_contract import ARMATURE, VISOR
from scene_adapter import capture
from view import Raster, View

POWER_WATTS = 220.0
COLOR = (0.32, 0.79, 1.0)
FRONT = Vector((0, -1, 0))
ANCHOR_FRAMES = (1, 29, 55, 152, 174, 193, 203, 215, 218, 219, 221, 222, 228, 239, 240, 250, 255, 263, 278, 288)


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        import json
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        raise RuntimeError("Blender checkpoint refused")


def screen_input(scene):
    tree = scene.objects[SCREEN].active_material.node_tree
    socket = tree.nodes[ONSET_SOURCE].inputs[STRENGTH]
    if socket.is_linked:
        raise ValueError("CRT phosphor source is not an animated scalar socket")
    return tree, socket


def panel(scene):
    graph = bpy.context.evaluated_depsgraph_get()
    obj = scene.objects[SCREEN].evaluated_get(graph)
    points = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
    near_y = min(p.y for p in points)
    front = [p for p in points if p.y <= near_y + .016]
    if len(front) < 3:
        raise ValueError("CRT front face lacks geometry")
    return (sum(front, Vector()) / len(front),
            max(p.x for p in points) - min(p.x for p in points),
            max(p.z for p in points) - min(p.z for p in points))


def mount(scene):
    _, socket = screen_input(scene)
    levels = {}
    for frame in range(1, LAST+1):
        scene.frame_set(frame)
        levels[frame] = float(socket.default_value)
    dark, lit = levels[EVENT-1], levels[EVENT]
    if not lit > dark or max(levels[f] for f in range(1, EVENT)) > dark + 1e-6:
        raise ValueError("incumbent phosphor onset disagrees with factory event")
    scene.frame_set(EVENT)
    center, width, height = panel(scene)
    light = bpy.data.lights.new(LIGHT, "AREA")
    source = bpy.data.objects.new(LIGHT, light)
    scene.collection.objects.link(source)
    source.location = center + .035 * FRONT
    source.rotation_euler = FRONT.to_track_quat("-Z", "Y").to_euler()
    light.shape = "RECTANGLE"
    light.size, light.size_y = width * .89, height * .89
    light.color = COLOR
    light.use_shadow = True
    light.use_custom_distance = True
    light.cutoff_distance = 3.1
    driver = light.driver_add("energy").driver
    driver.type = "SCRIPTED"
    var = driver.variables.new()
    var.name = "phosphor"
    var.type = "SINGLE_PROP"
    target = var.targets[0]
    target.id_type = "MATERIAL"
    target.id = scene.objects[SCREEN].active_material
    target.data_path = "node_tree." + socket.path_from_id("default_value")
    driver.expression = (f"{POWER_WATTS} * min(1.0, max(0.0, "
                         f"(phosphor - {dark!r}) / {(lit-dark)!r})) if frame >= {EVENT} else 0.0")
    scene.frame_set(EVENT)
    return source, levels, {"material": scene.objects[SCREEN].active_material.name,
                           "path": target.data_path, "driver": driver.expression,
                           "dark_strength": dark, "ignition_strength": lit, "center_m": list(center),
                           "rectangle_m": [light.size, light.size_y], "modeled_color": list(COLOR),
                           "power_watts": POWER_WATTS, "source_offset_m": .035,
                           "screen_front_world": list(FRONT), "cutoff_m": light.cutoff_distance}


def view_direction(scene, graph, source, anchor, actual_visor):
    view = View.from_object(scene.camera, graph, Raster.from_scene(scene))
    if not isinstance(view, View):
        raise ValueError(f"U2 failed to resolve camera {scene.camera.name}")
    center, _, _ = panel(scene)
    expected = (center + .035*FRONT - anchor).normalized()
    source_point = source.evaluated_get(graph).matrix_world.translation
    measured = (source_point - anchor).normalized()
    view_axis = view.view_matrix.to_3x3() @ measured
    world_axis = (view.world_from_camera.to_3x3() @ view_axis).normalized()
    visor_projection = view.project(actual_visor)
    return {"camera": view.name, "incoming_world": list(world_axis),
            "incoming_camera": list(view_axis), "matches_crt": world_axis.dot(expected),
            "source_m": list(source_point), "source_px": view.project(source_point).pixel,
            "visor_px": visor_projection.pixel, "visor_status": visor_projection.status,
            "crt_px": view.project(center).pixel, "rig_anchor_m": list(anchor)}


def signal(scene, source, anchor):
    energy, directions = {}, {}
    for f in range(1, LAST+1):
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        energy[f] = source.evaluated_get(graph).data.energy
        if f in DIRECTION_FRAMES:
            visor = Vector(capture(scene, f)["face_axis"]["visor_landmark_m"])
            directions[f] = view_direction(scene, graph, source, anchor, visor)
    return {"energy_watts": energy, "directions": directions}


def inherited(scene):
    digest = hashlib.sha256()
    for f in range(1, LAST+1):
        if f % 48 == 0:
            checkpoint()
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        rig = scene.objects[ARMATURE].evaluated_get(graph)
        camera = scene.camera.evaluated_get(graph)
        d = camera.data
        values = [d.lens, d.sensor_width, d.sensor_height, d.shift_x, d.shift_y,
                  d.dof.focus_distance, d.dof.aperture_fstop, float(d.dof.use_dof)]
        digest.update(camera.name.encode())
        for matrix in (rig.matrix_world, camera.matrix_world, *(bone.matrix for bone in rig.pose.bones)):
            values += [v for row in matrix for v in row]
        for name in ("PLAY Button", SCREEN, *(object_name(side, part) for side in SIDES for part in (STEM, STAR))):
            obj = scene.objects[name].evaluated_get(graph)
            values += [v for row in obj.matrix_world for v in row]
            keys = obj.data.shape_keys
            if keys is not None and ANTENNA_FLEX in keys.key_blocks:
                values.append(keys.key_blocks[ANTENNA_FLEX].value)
        _, phosphor = screen_input(scene)
        values.append(phosphor.default_value)
        for obj in scene.objects:
            if obj.type == "LIGHT" and obj.name != LIGHT:
                ev = obj.evaluated_get(graph)
                digest.update(obj.name.encode())
                values += [v for row in ev.matrix_world for v in row] + [ev.data.energy, *ev.data.color]
        digest.update(struct.pack(f"<{len(values)}f", *values))
    indices = distal_indices(scene)
    witness = ArmWitness(scene)
    protected = {}
    for frame in ANCHOR_FRAMES:
        facts = capture(scene, frame, witness if frame in (193, 203, 219, 240, 250) else None)
        graph = bpy.context.evaluated_depsgraph_get()
        if 215 <= frame <= 228:
            facts["play_contact"] = hand_sample(scene, graph, indices)
        protected[frame] = facts
    return {"camera_pose_prop_room_lights_sha256": digest.hexdigest(), "landmarks": protected}


def save_scene(scene, path):
    scene.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, copy=True)
    if not path.is_file():
        raise ValueError(f"Blender save did not create {path}")


def reopen(path):
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False):
        raise ValueError(f"could not open {path}")
    return bpy.context.scene


def reverse_reaction(scene, source, anchor):
    location, angles = source.location.copy(), source.rotation_euler.copy()
    for attribute in ("location", "rotation_euler"):
        source.keyframe_insert(attribute, frame=REACTION-1)
    opposite = (anchor-location)
    opposite.z = 0
    source.location = location + 2*opposite
    source.rotation_euler = (anchor-source.location).to_track_quat("-Z", "Y").to_euler()
    for attribute in ("location", "rotation_euler"):
        source.keyframe_insert(attribute, frame=REACTION)
    for curve in source.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "CONSTANT"
    if (source.location-location).length <= 0 or angles == source.rotation_euler:
        raise ValueError("opposite-side control had no effect")


def main():
    checkpoint()
    events, cuts = verify_inherited()
    if check_cuts(cuts["cut_table"])["derived"] != cuts["derived"]:
        raise ValueError("U4 action direction replay changed")
    scene = bpy.context.scene
    if Path(bpy.data.filepath).resolve() != BASE:
        raise ValueError("build requires the receipt-bound U6 scene")
    baseline = inherited(scene)
    source, levels, driver = mount(scene)
    anchors = [Vector(baseline["landmarks"][EVENT]["face_axis"]["visor_landmark_m"]),
               Vector(baseline["landmarks"][EVENT]["world_from_bone"]["bone_2"][3:12:4])]
    anchor = anchors[0].lerp(anchors[1], .45)
    source_before = inherited(scene)
    if baseline != source_before:
        raise ValueError("light authoring changed protected geometry, camera, contact, or room lights")
    candidate = signal(scene, source, anchor)
    if any(v != 0 for f, v in candidate["energy_watts"].items() if f < EVENT):
        raise ValueError("CRT spill leaked before frame 219")
    if candidate["energy_watts"][EVENT] < POWER_WATTS * .99:
        raise ValueError("CRT energy did not evaluate from the phosphor driver")
    save_scene(scene, TAKE)
    scene = reopen(TAKE)
    source = scene.objects[LIGHT]
    if candidate != signal(scene, source, anchor):
        raise ValueError("the saved candidate changed the animated phosphor dependency")
    if baseline != inherited(scene):
        raise ValueError("the saved candidate changed the incumbent performance or optics")
    early_path, reverse_path = RUNTIME / "early.blend", RUNTIME / "reverse.blend"
    curve = source.data.animation_data.drivers.find("energy")
    curve.driver.expression = f"{POWER_WATTS} if frame >= {EARLY} and frame < {EVENT} else ({driver['driver']})"
    early = signal(scene, source, anchor)
    save_scene(scene, early_path)
    scene = reopen(early_path)
    if early != signal(scene, scene.objects[LIGHT], anchor):
        raise ValueError("the saved early control changed its animated dependency")
    scene = reopen(TAKE)
    source = scene.objects[LIGHT]
    scene.frame_set(REACTION-1)
    reverse_reaction(scene, source, anchor)
    reverse = signal(scene, source, anchor)
    if reverse["energy_watts"] != candidate["energy_watts"]:
        raise ValueError("opposite-side control changed source timing")
    save_scene(scene, reverse_path)
    scene = reopen(reverse_path)
    if reverse != signal(scene, scene.objects[LIGHT], anchor):
        raise ValueError("the saved opposite control changed its animation")
    write(EVIDENCE / "build.json", {
        "rc": 0, "source_sha256": sha(BASE), "build_script_sha256": sha(ROOT / "scene.py"),
        "scenes": {name: {"path": str(path.relative_to(ROOT)), "sha256": sha(path)}
                   for name, path in (("candidate", TAKE), ("early", early_path), ("reverse", reverse_path))},
        "protected_events": events, "cuts": cuts["markers"], "cut_replay": cuts["derived"],
        "protected": baseline, "authored_source": driver, "phosphor_levels": levels,
        "evaluated": {"candidate": candidate, "early": early, "reverse": reverse}
    })


if __name__ == "__main__":
    main()
