"""Author the final support transfer and shoulder-led reach on U6's rig."""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import BASE, CONTROLS, END, EVIDENCE, PLANT, RUNTIME, START, TAKE, sha, verify_inherited, write
from scope import GIB, available, closed_window

ARM = (6, 7, 8, 9)
NAMES = {index: f"bone_{index}" for index in (0, 1, 4, 5, *ARM, 10, 14, 18)}
UP = Vector((0, 0, 1))


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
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


def smooth(a, b, t):
    u = min(1., max(0., (t-a)/(b-a)))
    return u*u*(3.-2.*u)


def weight(a, b, c, d, t):
    return smooth(a, b, t)*(1.-smooth(c, d, t))


def local_shift(rig, bone, delta):
    basis = bone.bone.matrix_local if bone.parent is None else (
        bone.parent.matrix @ bone.parent.bone.matrix_local.inverted() @ bone.bone.matrix_local)
    return (rig.matrix_world @ basis).to_3x3().inverted() @ delta


def world_head(rig, bone):
    return rig.matrix_world @ bone.head


def retime(time, index, mode):
    if mode == "early-wrist":
        lead = {6: 3., 7: 4., 8: 8., 9: 10.}[index]
        return time + lead*weight(151, 167, 174, 197, time)
    delay = {6: 5., 7: 5.5, 8: 6.5, 9: 7.}[index]
    return time - delay*weight(170, 179, 183, 199, time)


def rotate_world(rig, bone, axis, degrees):
    orientation = (rig.matrix_world @ bone.matrix).to_quaternion()
    bone.rotation_quaternion @= Quaternion(orientation.inverted() @ axis, math.radians(degrees))


def bake(scene, mode):
    rig = scene.objects["Armature"]
    bones = {i: rig.pose.bones[name] for i, name in NAMES.items()}

    def root_at(t):
        seek(scene, t)
        return world_head(rig, bones[0])

    start, stop = root_at(START), root_at(PLANT)
    route = (stop - start).xy.normalized().to_3d()
    travel = (stop - start).dot(route)

    def settle_at(t):
        seek(scene, t)
        return world_head(rig, rig.pose.bones["bone_3"])

    settled = settle_at(181)
    seek(scene, PLANT)
    toward_support = (world_head(rig, rig.pose.bones["bone_20"]) - settled).xy.normalized().to_3d()
    channels = {}
    curves = {(c.data_path, c.array_index): c for c in rig.animation_data.action.fcurves}
    for quarter in range(START*4 + 1, END*4):
        t = quarter/4
        if quarter % 80 == 0:
            checkpoint()
        arm = {}
        for index in ARM:
            seek(scene, retime(t, index, mode))
            arm[index] = (bones[index].location.copy(), bones[index].rotation_quaternion.copy())
        seek(scene, t)
        root = world_head(rig, bones[0])
        delta = Vector((0, 0, 0))
        touched = {}
        if t < PLANT:
            u = (t-START)/(PLANT-START)
            distance = travel*u if mode == "coast" else travel*(2*u-u*u)
            along = (root-start).dot(route)
            introduce = 1. if mode == "coast" else smooth(START, START+5, t)
            delta = route * ((distance-along)*introduce)
            for index in (0, 14, 18):
                correction = delta if index == 0 else -delta
                bones[index].location += local_shift(rig, bones[index], correction)
                touched[index] = ("location",)
        # Keep the head gimbal and both oculars in the inherited world pose.
        chest = world_head(rig, rig.pose.bones["bone_3"])
        seat_weight = weight(167, 177, 183, 193, t)
        lean = weight(157, 170, 174, 181, t)
        chest_delta = delta + seat_weight * (settled - (chest + delta) + .038*toward_support + .027*UP)
        chest_delta += lean * (.028*toward_support - .028*UP)
        body_delta = chest_delta - delta
        bones[1].location += local_shift(rig, bones[1], body_delta)
        bones[4].location += local_shift(rig, bones[4], -chest_delta)
        touched[1] = touched[4] = ("location",)
        for index, (location, rotation) in arm.items():
            bones[index].location = location
            bones[index].rotation_quaternion = rotation
            touched[index] = ("location", "rotation_quaternion")
        bpy.context.view_layer.update()
        lift = weight(178, 185, 189, 199, t)
        rotate_world(rig, bones[6], UP, -4*lift)
        rotate_world(rig, bones[7], Vector((0, 1, 0)), -5*lift)
        rotate_world(rig, bones[10], Vector((1, 0, 0)), -4*seat_weight)
        touched[10] = ("rotation_quaternion",)

        for index, names in touched.items():
            bone = bones[index]
            for name in names:
                for component, value in enumerate(getattr(bone, name)):
                    channel = (bone.path_from_id(name), component)
                    channels.setdefault(channel, []).append((t, value))
    for channel, values in channels.items():
        curve = curves[channel]
        existing = {round(point.co.x, 6): point for point in curve.keyframe_points}
        for t, value in values:
            if t in existing:
                existing[t].co.y = value
        for t, value in values:
            if t not in existing:
                curve.keyframe_points.insert(t, value, options={"FAST"}).interpolation = "LINEAR"
        curve.update()
    return len(channels)


def main():
    verify_inherited()
    rows = {}
    for mode in (*CONTROLS, "candidate"):
        checkpoint()
        scene = reopen(BASE)
        curves = bake(scene, mode)
        seek(scene, START)
        path = TAKE if mode == "candidate" else RUNTIME / f"{mode}.blend"
        pending = path.with_suffix(".pending.blend")
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(pending), compress=True, relative_remap=False)
        pending.replace(path)
        rows[mode] = {"path": str(path.relative_to(TAKE.parent)), "sha256": sha(path), "curves": curves}
        print(f"{mode}: {curves} channels", flush=True)
    write(EVIDENCE / "build.json", {"rc": 0, "incumbent_sha256": sha(BASE), "scenes": rows,
                                    "exclusive_edit_bounds": [START, END], "edit_subframe_step": .25})


if __name__ == "__main__":
    main()
