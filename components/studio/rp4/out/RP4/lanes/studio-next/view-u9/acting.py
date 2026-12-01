"""Layer the recoil and curiosity lean over the existing upper-body performance."""
import math
import sys

from mathutils import Matrix, Quaternion, Vector

from contract import LANES, LAST, REACTION

sys.path.insert(0, str(LANES / "view-u5"))
from overlap import CURVES, NAME, SIDES, STAR, STEM, object_name

TORSO = "bone_2"
HEAD = "bone_5"
RECOIL = ((240, 0), (241, .14), (244, .83), (247, 1), (250, .88),
          (255, .89), (258, .77), (263, .74), (266, .73),
          (269, .34), (273, -.56), (278, -1), (288, -1))
EARLY_RECOIL = ((211, 0), (213, .14), (216, .83), (218, 1), (224, .66),
                (231, .28), (239, 0), *RECOIL)


def ease(keys, frame):
    for (a, x), (b, y) in zip(keys, keys[1:]):
        if a <= frame <= b:
            t = (frame - a) / (b - a)
            return x + (y - x) * t * t * (3 - 2 * t)
    return keys[0][1] if frame < keys[0][0] else keys[-1][1]


def hinge(scene, rig, frame, variant, frozen):
    torso, head = (rig.pose.bones[name] for name in (TORSO, HEAD))
    world = rig.matrix_world
    in_armature = world.inverted()
    root = world @ torso.matrix
    if variant == "frozen":
        local = frozen
        goal = torso.bone.convert_local_to_pose(
            local, torso.bone.matrix_local, parent_matrix=torso.parent.matrix,
            parent_matrix_local=torso.parent.bone.matrix_local)
        changed = world @ goal
        counter = 1.0
    else:
        amount = ease(EARLY_RECOIL if variant == "early" else RECOIL, frame)
        screen = scene.objects["CRT Screen"].matrix_world.translation
        away = root.translation - screen
        away.z = 0
        away.normalize()
        pivot_axis = Vector((0, 0, 1)).cross(away)
        pitch = Quaternion(pivot_axis, math.radians((31 if amount > 0 else 17) * amount))
        changed = pitch.to_matrix().to_4x4() @ root
        changed.translation = root.translation + away * (.069 * amount if amount > 0 else .024 * amount)
        counter = .89
    offset = in_armature @ changed @ root.inverted() @ world
    torso_pose = in_armature @ changed
    head_pose = offset @ head.matrix
    head_world = world @ head_pose
    original_world = world @ head.matrix
    tilt = head_world.to_quaternion().slerp(original_world.to_quaternion(), counter)
    # A small head lead at the end brings the gaze back toward the CRT.
    curiosity = ease(((266, 0), (276, 1), (288, 1)), frame)
    tilt = Quaternion((0, 0, 1), math.radians(3) * curiosity) @ tilt
    head_pose = in_armature @ Matrix.LocRotScale(head_world.translation, tilt, original_world.to_scale())
    return {
        TORSO: (torso, torso_pose, torso.parent.matrix),
        HEAD: (head, head_pose, offset @ head.parent.matrix),
    }


def replace_suffix(curve, first, samples):
    old = [key for key in curve.keyframe_points if key.co.x <= first]
    if not old or old[-1].co.x != first:
        # Insert a boundary from the original fitted curve. The previous
        # range is also independently compared against the incumbent.
        curve.keyframe_points.insert(first, curve.evaluate(first))
    anchors = {key.co.x: (key.handle_left.copy(), key.handle_right.copy())
               for key in curve.keyframe_points if key.co.x <= first}
    for index in reversed(range(len(curve.keyframe_points))):
        key = curve.keyframe_points[index]
        if key.co.x > first:
            curve.keyframe_points.remove(key, fast=True)
    for frame, value in samples:
        key = curve.keyframe_points.insert(frame, value, options={"FAST"})
        key.interpolation = "LINEAR"
    curve.update()
    for key in curve.keyframe_points:
        if key.co.x in anchors:
            key.handle_left_type = key.handle_right_type = "FREE"
            key.handle_left, key.handle_right = anchors[key.co.x]
        if key.co.x == first:
            key.interpolation = "LINEAR"


def torso_and_head(scene, bpy, variant):
    rig = scene.objects["Armature"]
    first = EARLY_RECOIL[0][0] if variant == "early" else REACTION
    scene.frame_set(REACTION)
    frozen = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones[TORSO].matrix_basis.copy()
    action = rig.animation_data.action
    samples = {}
    previous = {}
    for tick in range(first * 4 + 1, (LAST + 1) * 4):
        frame, quarter = divmod(tick, 4)
        scene.frame_set(frame, subframe=quarter / 4)
        evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        poses = hinge(scene, evaluated, tick / 4, variant, frozen)
        for name, (bone, desired, parent) in poses.items():
            basis = bone.bone.convert_local_to_pose(
                desired, bone.bone.matrix_local, parent_matrix=parent,
                parent_matrix_local=bone.parent.bone.matrix_local, invert=True)
            position, rotation, _ = basis.decompose()
            rotation.make_compatible(previous.get(name, bone.rotation_quaternion))
            previous[name] = rotation.copy()
            for channel, values in (("location", position), ("rotation_quaternion", rotation)):
                for index, value in enumerate(values):
                    key = (rig.pose.bones[name].path_from_id(channel), index)
                    samples.setdefault(key, []).append((tick / 4, value))
    for (path, index), keys in samples.items():
        curve = action.fcurves.find(path, index=index)
        if curve is None:
            raise ValueError(f"missing authored incumbent channel {path}[{index}]")
        replace_suffix(curve, first, keys)
    scene.frame_set(REACTION)


def antenna(scene):
    """Keep the U5 stem/star geometry and time the damped drag to U9's body."""
    for side in SIDES:
        source = CURVES[side]
        cue = 263 if side == "Right" else 264
        rebound_index = min(range(len(source)), key=lambda index: source[index][1])
        curve_points = []
        for index, (frame, value) in enumerate(source):
            if index == rebound_index:
                frame = cue
            elif index == rebound_index + 1:
                frame = max(frame, cue + 2)
            drag = ease(RECOIL, frame - 2) - ease(RECOIL, frame)
            curve_points.append((frame, max(-1, min(1, value + .22 * drag))))
        curve_points.insert(1, (243, -.13 if side == "Right" else -.08))
        # After the new lean reaches its pose, the U5 shapes return to neutral.
        curve_points[-1] = (281, 0.)
        for part in (STEM, STAR):
            keys = scene.objects[object_name(side, part)].data.shape_keys
            flex = keys.key_blocks[NAME]
            curve = keys.animation_data.action.fcurves.find(flex.path_from_id("value"))
            for point in reversed(range(len(curve.keyframe_points))):
                curve.keyframe_points.remove(curve.keyframe_points[point], fast=True)
            for frame, value in curve_points:
                key = curve.keyframe_points.insert(frame, value, options={"FAST"})
                key.interpolation = "BEZIER"
                key.handle_left_type = key.handle_right_type = "AUTO_CLAMPED"
            curve.update()
