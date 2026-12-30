"""Author a return-only reach using the retained contact rig and camera."""
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "view-u5"))
from contact import ARM, CAP, HAND, PAD, seek, solve_elbow, source_samples, swing_pose

PHASES = (13, 5, 13, 4)
REQUIRED = sum(PHASES)


def smooth(t):
    return t * t * (3 - 2 * t)


def beat(first, frame):
    stop = first + PHASES[0]
    leave = stop + PHASES[1]
    rest = leave + PHASES[2]
    if frame <= stop:
        return smooth((frame-first) / PHASES[0])
    if frame <= leave:
        return 1.
    if frame <= rest:
        return 1 - smooth((frame-leave) / PHASES[2])
    return 0.


def make_phrase(scene, first, last, camera, contact_frame, normal_gap, lateral, vertical):
    """Fit the closing action to the evaluated rig, physical cap and return view."""
    if last - first < REQUIRED:
        raise ValueError(f"closing budget {last-first} intervals cannot fit {REQUIRED}")
    neutral = source_samples(scene, [first])[first]
    reference = source_samples(scene, [contact_frame])[contact_frame]
    ref_wrist = (reference[0] @ reference[1][ARM[-1]]).to_quaternion()
    graph = seek(scene, first)
    retained_camera = scene.camera.evaluated_get(graph)
    if retained_camera.original != camera:
        raise ValueError("the supplied camera is not the active return camera")
    cap_obj = scene.objects[CAP].evaluated_get(graph)
    cap_axis = cap_obj.matrix_world.to_3x3().col[2].normalized()
    cap_up = cap_obj.matrix_world.to_3x3().col[1].normalized()
    if cap_up.z < 0:
        cap_up.negate()
    _, _, neutral_points, cap, _ = neutral
    screen_right = retained_camera.matrix_world.to_3x3().col[0].normalized()
    cap_side = cap_up.cross(cap_axis).normalized()
    if cap_side.dot(screen_right) < 0:
        cap_side.negate()
    pad_target = cap - normal_gap * cap_axis + lateral * cap_side + vertical * cap_up
    refs = source_samples(scene, range(first, last+1))
    rig = scene.objects["Armature"]
    channel_rows = {}
    rotations = {}
    targets = []
    for frame, (world, poses, points, _, bases) in refs.items():
        amount = beat(first, frame)
        if not amount:
            solved = bases
        else:
            orig = {name: world @ poses[name] for name in ARM}
            shoulder, elbow, wrist = [orig[name].translation for name in ARM]
            hand_rot = orig[ARM[-1]].to_quaternion()
            tilt = hand_rot.slerp(ref_wrist, amount * .88) @ hand_rot.inverted()
            pad = points[PAD].lerp(pad_target, amount)
            # Lead with the hand in the clear side of the crop before closing on PLAY.
            pad += (screen_right * .045 - cap_axis * .052) * (4 * amount * (1-amount))
            target = pad - tilt @ (points[PAD]-wrist)
            new_elbow = solve_elbow(shoulder, elbow, wrist, target)
            upper = (elbow-shoulder).rotation_difference(new_elbow-shoulder)
            lower = (wrist-elbow).rotation_difference(target-new_elbow)
            posed = (swing_pose(orig[ARM[0]], shoulder, upper),
                     swing_pose(orig[ARM[1]], new_elbow, lower),
                     swing_pose(orig[ARM[2]], target, tilt))
            solved = {}
            parent = poses["bone_6"]
            for name, matrix in zip(ARM, posed, strict=True):
                bone = rig.pose.bones[name]
                pose = world.inverted() @ matrix
                solved[name] = bone.bone.convert_local_to_pose(
                    pose, bone.bone.matrix_local, parent_matrix=parent,
                    parent_matrix_local=bone.parent.bone.matrix_local, invert=True)
                parent = pose
            targets.append([frame, list(pad)])
        for name, basis in solved.items():
            translation, rotation, _ = basis.decompose()
            rotation.make_compatible(rotations.get(name, bases[name].to_quaternion()))
            rotations[name] = rotation
            for prop, values in (("location", translation), ("rotation_quaternion", rotation)):
                for index, value in enumerate(values):
                    channel_rows.setdefault((rig.pose.bones[name].path_from_id(prop), index), []).append((frame,value))
    return channel_rows, {"cap_world_m": list(cap), "target_world_m": list(pad_target),
                          "rest_pad_world_m": list(neutral_points[PAD]), "targets": targets}


def bake(scene, channel_rows, first):
    action = scene.objects["Armature"].animation_data.action
    for (path, index), samples in channel_rows.items():
        curve = action.fcurves.find(path, index=index)
        if curve is None or any(key.co.x >= first for key in curve.keyframe_points):
            raise ValueError(f"retained channel has no append-only room: {path}[{index}]")
        anchors = {key.co.x: (key.handle_left.copy(), key.handle_right.copy(),
                              key.handle_left_type, key.handle_right_type)
                   for key in curve.keyframe_points}
        for frame, value in samples:
            if frame == first:
                value = curve.evaluate(frame)
            key = curve.keyframe_points.insert(frame, value, options={"FAST"})
            key.interpolation = "LINEAR"
        curve.update()
        for key in curve.keyframe_points:
            if key.co.x in anchors:
                left, right, _, _ = anchors[key.co.x]
                key.handle_left_type = key.handle_right_type = "FREE"
                key.handle_left, key.handle_right = left, right
