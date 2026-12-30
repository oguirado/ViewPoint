"""Factory scene build for the Foley-timed GemDroid walk and its two controls."""
from pathlib import Path
import math
import sys

import bpy
import numpy as np
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASE, END, EVIDENCE, ROOT, RUNTIME, SOUND, START, TAKE, WINDOWS, read, sha, verify_inherited, write
from retarget import CHAINS, load_reference
from scope import GIB, available, closed_window

TORSO = ("bone_1", "bone_2", "bone_3")
UPPER = (*TORSO, *(f"bone_{i}" for i in range(6, 14)))
FORWARD = Vector((1, 0, 0))
LATERAL = Vector((0, 1, 0))
UP = Vector((0, 0, 1))


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        import json
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["./run.sh"]}), flush=True)
        sys.exit(7)


def seek(scene, time):
    frame = math.floor(time)
    scene.frame_set(frame, subframe=time - frame)
    return bpy.context.evaluated_depsgraph_get()


def reopen(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    return bpy.context.scene


def smooth(x):
    x = max(0, min(1, x))
    return x * x * (3 - 2 * x)


def phase_at(t):
    if t < 66:
        return "left", (t - 46) / 20
    i = min(len(WINDOWS) - 1, (int(t) - 66) // 20)
    start, side = WINDOWS[i]
    return side, (t - start) / 20


def local_pose(rig, names):
    return {name: (rig.pose.bones[name].location.copy(),
                   rig.pose.bones[name].rotation_quaternion.copy()) for name in names}


class SoleSampler:
    """Track the outsole vertices named by the locked sound witness."""
    def __init__(self, body):
        self.body = body
        groups = {group.name: group.index for group in body.vertex_groups}
        self.indices = {}
        for side, (_, _, chain) in CHAINS.items():
            group_ids = {groups[f"bone_{index}"] for index in chain[-2:]}
            self.indices[side] = np.array([
                v.index for v in body.data.vertices if v.co.z < .14
                and sum(g.weight for g in v.groups if g.group in group_ids) > .80])
        trace = read(SOUND / "evidence" / "sole-trace.json")
        if {side: len(indices) for side, indices in self.indices.items()} != trace["sole_vertices"]:
            raise ValueError("sole topology differs from the Foley witness")

    def sample(self, graph):
        evaluated = self.body.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        try:
            if len(mesh.vertices) != len(self.body.data.vertices):
                raise ValueError("evaluated boot topology changed")
            points = np.empty(len(mesh.vertices)*3, dtype=np.float32)
            mesh.vertices.foreach_get("co", points)
            points = points.reshape(-1, 3)
            matrix = np.array(evaluated.matrix_world, dtype=np.float64)
            output = {}
            for side, indices in self.indices.items():
                world = points[indices] @ matrix[:3, :3].T + matrix[:3, 3]
                height = world[:, 2].min()
                patch = world[world[:, 2] <= height + .004]
                output[side] = {"z_m": float(height), "xy_m": patch[:, :2].mean(axis=0).tolist()}
            return output
        finally:
            evaluated.to_mesh_clear()


def local_shift(rig, bone, world_delta):
    parent = bone.parent
    basis = parent.matrix @ parent.bone.matrix_local.inverted() @ bone.bone.matrix_local
    return (rig.matrix_world @ basis).to_3x3().inverted() @ world_delta


def rotate_world(rig, bone, axis, radians):
    current_world = (rig.matrix_world @ bone.matrix).to_quaternion()
    bone.rotation_quaternion = bone.rotation_quaternion @ Quaternion(current_world.inverted() @ axis, radians)


def aim_elbow(rig, shoulder, elbow, offset):
    bpy.context.view_layer.update()
    world = rig.matrix_world @ shoulder.matrix
    direction = (rig.matrix_world @ elbow.head) - world.translation
    move = direction.rotation_difference(direction + offset)
    rotation = world.to_quaternion()
    shoulder.rotation_quaternion = shoulder.rotation_quaternion @ rotation.inverted() @ move @ rotation


def swing(rig, side, u, shape, source, phase):
    rotations, controls, landing, count, mapping = source
    suffix, _, chain = CHAINS[side]
    source_end = landing[side]
    source_start = source_end - round(.42*count)
    a, b, c = [controls[side][j % count][0]
               for j in (source_start, round(source_start + .42*count*u), source_end)]
    arc = b - a.lerp(c, u)
    ratio = .5 * sum(mapping[f"{part}_{suffix}"]["length_ratio"] for part in ("thigh", "calf"))
    delta = shape * ratio * Vector((-.20*arc.y, .12*arc.x, .25*arc.z))
    knee = rig.pose.bones[f"bone_{chain[1]}"]
    knee.location += local_shift(rig, knee, delta*.31)
    bpy.context.view_layer.update()
    ankle = rig.pose.bones[f"bone_{chain[2]}"]
    ankle.location += local_shift(rig, ankle, delta*.69)
    ankle.rotation_quaternion = ankle.rotation_quaternion @ Quaternion().slerp(rotations[ankle.name][phase], shape*.20)
    return (knee.name, ankle.name)


def fit(rig, t, weight, contacts, source):
    rotations, _, landing, count, _ = source
    side, phase = phase_at(t)
    other = "left" if side == "right" else "right"
    i = round(landing[side] + phase * ((landing[other] - landing[side]) % count)) % count
    sign = 1 if side == "left" else -1
    load = smooth((phase - .10) / .32) * smooth((.95 - phase) / .26) * weight
    chest = rig.pose.bones["bone_1"]
    chest.location += local_shift(rig, chest, load * (.081*sign*LATERAL + .018*FORWARD - .015*UP))
    rotate_world(rig, chest, FORWARD, -sign * math.radians(4) * load)
    touched = set(TORSO)
    for name, gain in (("bone_2", .38), ("bone_3", .55)):
        bone = rig.pose.bones[name]
        bone.rotation_quaternion = bone.rotation_quaternion @ Quaternion().slerp(rotations[name][i], weight*gain)
    bpy.context.view_layer.update()
    for arm_side, (_, arm, _) in CHAINS.items():
        answer = 1 if arm_side == other else -1
        for index, gain in zip(arm[:3], (.30, .30, .36), strict=True):
            name = f"bone_{index}"
            bone = rig.pose.bones[name]
            bone.rotation_quaternion = bone.rotation_quaternion @ Quaternion().slerp(rotations[name][i], weight*gain)
            if index == arm[0]:
                rotate_world(rig, bone, UP, sign * math.radians(4) * load)
            if index == arm[1]:
                elbow = rig.pose.bones[f"bone_{arm[2]}"]
                aim_elbow(rig, bone, elbow, answer * load * (.095*FORWARD + .065*UP))
            if index == arm[2]:
                rotate_world(rig, bone, LATERAL, -answer * math.radians(6) * load)
            touched.add(name)
    for contact in contacts:
        start, touch = contact["swing_start"] - 1, contact["frame"]
        if start < t < touch:
            u = (t - start) / (touch - start)
            shape = math.sin(math.pi*u) ** 2 * weight
            touched.update(swing(rig, contact["foot"], u, shape, source, i))
    return touched


def bake(scene, variant, ref, source=None):
    rig = scene.objects["Armature"]
    curves = {(c.data_path, c.array_index): c for c in rig.animation_data.action.fcurves}
    contacts = read(SOUND / "CUES.json")["foot_contacts"]
    keys = {}
    for step in range(START*4 + 1, END*4):
        t = step/4
        if step % 40 == 0:
            checkpoint()
        seek(scene, t)
        weight = smooth((t - START) / 8) * smooth((END - t) / 9)
        if variant == "frozen":
            touched = UPPER
            for name in UPPER:
                bone = rig.pose.bones[name]
                x, q = ref[name]
                current = bone.rotation_quaternion
                bone.location = bone.location.lerp(x, weight)
                bone.rotation_quaternion = current.slerp(q if current.dot(q) >= 0 else -q, weight)
        elif variant == "slide":
            touched = ()
            if 69 <= t <= 84:
                bone = rig.pose.bones["bone_16"]
                bone.location += local_shift(rig, bone, LATERAL*(.040*math.sin(math.pi*(t-69)/15)))
                touched = (bone.name,)
        else:
            touched = fit(rig, t, weight, contacts, source)
        for name in touched:
            bone = rig.pose.bones[name]
            for property_name in ("location", "rotation_quaternion"):
                identifier = bone.path_from_id(property_name)
                for component, value in enumerate(getattr(bone, property_name)):
                    keys.setdefault((identifier, component), []).append((t, value))
    for channel, values in keys.items():
        curve = curves[channel]
        existing = {round(point.co.x, 6): point.co.x for point in curve.keyframe_points}
        for t, value in values:
            options = {"FAST", "REPLACE"} if t in existing else {"FAST"}
            point = curve.keyframe_points.insert(t, value, options=options)
            point.interpolation = "LINEAR"
        curve.update()
    return len(keys)


def build():
    verify_inherited()
    scene = bpy.context.scene
    source = load_reference(scene)
    scene = reopen(BASE)
    seek(scene, 76)
    ref = local_pose(scene.objects["Armature"], UPPER)
    artifacts = {}
    variants = (("candidate", BASE, TAKE, "candidate"), ("frozen", TAKE, RUNTIME / "frozen.blend", "frozen"),
                ("slide", TAKE, RUNTIME / "slide.blend", "slide"),
                ("frozen_incumbent", BASE, RUNTIME / "frozen-incumbent.blend", "frozen"))
    for name, parent, path, variant in variants:
        scene = reopen(parent)
        count = bake(scene, variant, ref, source)
        seek(scene, 76)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        artifacts[name] = {"sha256": sha(path), "curves": count}
        print(f"{name}: {count} curves", flush=True)
    write(EVIDENCE / "build.json", {
        "scenes": artifacts, "bone_map_sha256": sha(ROOT / "BONEMAP.json"), "incumbent_sha256": sha(BASE),
        "edit_exclusive_bounds": [START, END], "edit_subframe_step": .25, "rc": 0,
    })


if __name__ == "__main__":
    build()
