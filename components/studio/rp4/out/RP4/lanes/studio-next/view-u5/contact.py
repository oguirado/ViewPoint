"""Author the right-arm contact in the moving PLAY cap's frame."""
import math

import bpy
from mathutils import Matrix, Quaternion, Vector

HAND = "Continuous right hand and cuff"
CAP = "PLAY Button"
ARM = ("bone_7", "bone_8", "bone_9")
START, END = 208, 235
FIRST, LAST = 215, 228
PAD = 130
# Off-centre on the metal face to leave the raised graphic unoccluded at the pad.
ANCHOR_X, ANCHOR_Z = -.092, .030
CONTACT_GAP = .00055
BASE = (
    (208, 1., 0., 0., 0., 0.),
    (210, .70, .005, -.004, 0., 0.),
    (212, .40, .004, .006, 0., 0.),
    (213, .22, .002, .004, 0., 0.),
    (214, .10, .001, .002, 0., 0.),
    (215, 0., 0., 0., 0., 0.),
    (228, 0., 0., 0., 0., 0.),
    (229, .48, .007, .005, 0., 0.),
    (230, .80, .010, .008, 0., 0.),
    (232, 1., 0., 0., 0., 0.),
    (235, 1., 0., 0., 0., 0.),
)
POLISH = (
    (208, 1., 0., 0., 0., 0.),
    (210, .63, -.010, -.017, -8., -3.),
    (212, .31, -.004, -.008, -10., -4.),
    (213, .18, .001, -.003, -7., -3.),
    (214, .075, .001, .001, -3., -1.),
    (215, 0., 0., 0., 0., 0.),
    (228, 0., 0., 0., 0., 0.),
    (229, .40, .006, .012, 8., 4.),
    (230, .78, .015, .020, 14., 7.),
    (232, .97, .010, .018, 8., 4.),
    (235, 1., 0., 0., 0., 0.),
)


def seek(scene, time):
    frame = math.floor(time)
    scene.frame_set(frame, subframe=time - frame)
    return bpy.context.evaluated_depsgraph_get()


def cap_pose(scene, graph):
    obj = scene.objects[CAP].evaluated_get(graph)
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    face = min(p.y for p in points)
    centre = obj.matrix_world.translation.copy()
    # The prop's +local Z is toward the bezel. For this U4 pose it is +world Y.
    axis = obj.matrix_world.to_3x3().col[2].normalized()
    if (axis - Vector((0, 1, 0))).length > 1e-5:
        raise ValueError(f"U4 PLAY face axis changed: {axis}")
    centre.y = face
    return centre


def source_samples(scene, times):
    rig = scene.objects["Armature"]
    obj = scene.objects[HAND]
    indices = [v.index for v in obj.data.vertices if v.co.z < .60]
    if PAD not in indices:
        raise ValueError("U1B distal pad topology changed")
    result = {}
    for time in times:
        graph = seek(scene, time)
        arm = rig.evaluated_get(graph)
        world = arm.matrix_world.copy()
        poses = {name: arm.pose.bones[name].matrix.copy() for name in ("bone_6", *ARM)}
        hand = obj.evaluated_get(graph)
        points = {i: hand.matrix_world @ hand.data.vertices[i].co for i in indices}
        basis = {name: arm.pose.bones[name].matrix_basis.copy() for name in ARM}
        result[time] = (world, poses, points, cap_pose(scene, graph), basis)
    return result


def channels(time, keys, smooth):
    for (a, *left), (b, *right) in zip(keys, keys[1:]):
        if a <= time <= b:
            t = (time - a) / (b - a)
            values = [x + t * (y - x) for x, y in zip(left, right, strict=True)]
            if smooth:
                # A shape-preserving Hermite segment, with flat tangents at pauses
                # and the release/seating extrema.
                i = next(i for i, key in enumerate(keys) if key[0] == a)
                for j, (x, y) in enumerate(zip(left, right, strict=True)):
                    d = (y - x) / (b-a)
                    before = (x - keys[i-1][j+1]) / (a - keys[i-1][0]) if i else 0.
                    after = ((keys[i+2][j+1] - y) / (keys[i+2][0]-b)
                             if i+2 < len(keys) else 0.)
                    m = 2*d*before/(d+before) if d*before > 0 else 0.
                    n = 2*d*after/(d+after) if d*after > 0 else 0.
                    values[j] = (x*(2*t**3-3*t**2+1) + y*(-2*t**3+3*t**2)
                                 + (b-a)*(m*(t**3-2*t**2+t)+n*(t**3-t**2)))
            return values
    raise ValueError(f"contact timing outside authored span: {time}")


def solve_elbow(shoulder, elbow, wrist, target):
    upper = (elbow - shoulder).length
    lower = (wrist - elbow).length
    direction = target - shoulder
    d = direction.length
    if not abs(upper - lower) + 1e-5 < d < upper + lower - 1e-5:
        raise ValueError(f"PLAY wrist target unreachable: {d:.6f} m")
    direction.normalize()
    pole = elbow - shoulder
    pole = (pole - direction * pole.dot(direction)).normalized()
    along = (upper**2 - lower**2 + d**2) / (2 * d)
    height = math.sqrt(upper**2 - along**2)
    return shoulder + along * direction + height * pole


def swing_pose(old, position, swing):
    result = swing.to_matrix().to_4x4() @ old
    result.translation = position
    return result


def solved_bases(rig, sample, time, stage):
    world, poses, pad_points, cap, basis = sample
    if time in (START, END):
        return basis
    keys = POLISH if stage == "polish" else BASE
    normal_weight, x, z, roll, yaw = channels(time, keys, stage != "blocking")
    tilt = (Quaternion(Vector((0, 0, 1)), math.radians(yaw)) @
            Quaternion(Vector((0, 1, 0)), math.radians(roll)))
    orig = {name: world @ poses[name] for name in ARM}
    shoulder, elbow, wrist = [orig[name].translation for name in ARM]
    distal_y = max((tilt @ (p-wrist)).y for p in pad_points.values())
    original_gap = cap.y - max(p.y for p in pad_points.values())
    actual_gap = CONTACT_GAP + normal_weight * (max(original_gap, CONTACT_GAP) - CONTACT_GAP)
    anchor = pad_points[PAD].copy()
    blend = 1 - normal_weight
    anchor.x += blend * (cap.x + ANCHOR_X - anchor.x) + x
    anchor.z += blend * (cap.z + ANCHOR_Z - anchor.z) + z
    pad_arm = tilt @ (pad_points[PAD] - wrist)
    target = Vector((anchor.x-pad_arm.x, cap.y-actual_gap-distal_y, anchor.z-pad_arm.z))
    new_elbow = solve_elbow(shoulder, elbow, wrist, target)
    upper = (elbow-shoulder).rotation_difference(new_elbow-shoulder)
    lower = (wrist-elbow).rotation_difference(target-new_elbow)
    posed = (swing_pose(orig[ARM[0]], shoulder, upper),
             swing_pose(orig[ARM[1]], new_elbow, lower),
             swing_pose(orig[ARM[2]], target, tilt))
    inv = world.inverted()
    result = {}
    parent_pose = poses["bone_6"]
    for name, matrix in zip(ARM, posed, strict=True):
        bone = rig.pose.bones[name]
        local_pose = inv @ matrix
        result[name] = bone.bone.convert_local_to_pose(
            local_pose, bone.bone.matrix_local, parent_matrix=parent_pose,
            parent_matrix_local=bone.parent.bone.matrix_local, invert=True)
        parent_pose = local_pose
    return result


def bake(scene, source, times, stage):
    rig = scene.objects["Armature"]
    channels_by_bone = {name: {"location": [], "rotation_quaternion": []} for name in ARM}
    for time in times:
        solved = solved_bases(rig, source[time], time, stage)
        for name, matrix in solved.items():
            translation, rotation, _ = matrix.decompose()
            baseline = source[time][4][name].to_quaternion()
            if baseline.dot(rotation) < 0:
                rotation.negate()
            channels_by_bone[name]["location"].append(tuple(translation))
            channels_by_bone[name]["rotation_quaternion"].append(tuple(rotation))
    action = rig.animation_data.action
    for name, bone_channels in channels_by_bone.items():
        bone = rig.pose.bones[name]
        for prop, values in bone_channels.items():
            path = bone.path_from_id(prop)
            for i, component in enumerate(zip(*values, strict=True)):
                curve = action.fcurves.find(path, index=i)
                if curve is None:
                    curve = action.fcurves.new(path, index=i, action_group=name)
                for key in list(curve.keyframe_points)[::-1]:
                    if START < key.co.x < END:
                        curve.keyframe_points.remove(key, fast=True)
                for t, value in zip(times, component, strict=True):
                    key = curve.keyframe_points.insert(t, value, options={"FAST", "NEEDED"}
                                                       if t in (START, END) else {"FAST"})
                    if key is not None and START <= key.co.x < END:
                        key.interpolation = "LINEAR"
                curve.update()
