"""Extend the frozen Face take with a bone-driven eye/head/torso gaze beat."""
from math import atan2, radians
from pathlib import Path
import sys
import json

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from rig_contract import (
    ARMATURE, DOME, DOME_AOV, EYES, EYE_CUE, EYE_LIMIT, GIMBAL, HEAD, HEAD_CUE, HEAD_LIMIT,
    MASK_GROUPS, RELEASE, TORSO, TORSO_CUE, TORSO_LIMIT, UP, cap_location, smooth,
)


from face_axis import frame_from_rig, landmark, measure_rest, reseat


def bind_eyes(scene, rig):
    scene.frame_set(1)
    head = rig.pose.bones[HEAD]
    rest = head.bone.matrix_local.copy()
    old_anchors = {}
    pivots = {}
    _, forward, _ = frame_from_rig(rig)
    graph = bpy.context.evaluated_depsgraph_get()
    for side, (_, name) in EYES.items():
        mesh = scene.objects[name]
        # Recover the underlying rest-space anchor without disturbing expression animation.
        old_anchors[side] = mesh.matrix_world @ mesh.matrix_basis.inverted()
        pivots[side] = rig.matrix_world.inverted() @ landmark(mesh, graph)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = rig.data.edit_bones
    for side, (bone_name, mesh_name) in EYES.items():
        eye = bones.new(bone_name)
        eye.parent = bones[HEAD]
        # Axis +Y follows the original visor's face normal. Pivot near the front
        # surface of the lens so steering keeps the aqua element seated in its recess.
        eye.head = pivots[side]
        eye.tail = eye.head + forward * .045
        eye.align_roll(UP)
        eye.use_deform = False
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()
    for side, (bone_name, mesh_name) in EYES.items():
        mesh = scene.objects[mesh_name]
        basis = mesh.matrix_basis.copy()
        mesh.parent_bone = bone_name
        mesh.matrix_parent_inverse = Matrix.Identity(4)
        bpy.context.view_layer.update()
        parent_anchor = mesh.matrix_world @ basis.inverted()
        mesh.matrix_parent_inverse = parent_anchor.inverted() @ old_anchors[side]
        rig.pose.bones[bone_name].rotation_mode = "QUATERNION"
    bpy.context.view_layer.update()
    assert rest == rig.pose.bones[HEAD].bone.matrix_local


def bone_rotation(rig, bone, world_delta):
    world = (rig.matrix_world @ bone.matrix).to_quaternion()
    return bone.rotation_quaternion @ world.inverted() @ world_delta @ world


def at_angle(q, limit):
    if q.w < 0:
        q.negate()
    angle = q.angle
    return Quaternion(q.axis, min(angle, radians(limit))) if angle > 1e-7 else Quaternion()


def head_front(rig, head, forward):
    return (rig.matrix_world @ head.matrix @ head.bone.matrix_local.inverted()).to_3x3() @ forward


def add_gaze(scene, rig, rest_center):
    _, forward, _ = frame_from_rig(rig)
    start = EYE_CUE - 1
    torso, head = rig.pose.bones[TORSO], rig.pose.bones[HEAD]
    baseline = {}
    for frame in range(start, RELEASE + 1):
        scene.frame_set(frame)
        baseline[frame] = (torso.rotation_quaternion.copy(), head.rotation_quaternion.copy(),
                           head.location.copy())
    graph = bpy.context.evaluated_depsgraph_get()
    head_rest_inverse = head.bone.matrix_local.inverted()
    head_pivot = head_rest_inverse @ GIMBAL
    face_origin = head_rest_inverse @ (rig.matrix_world.inverted() @ Vector(rest_center))
    torso_limit = radians(TORSO_LIMIT - 2.5)
    for frame, (torso_q, head_q, head_pos) in baseline.items():
        scene.frame_set(frame)
        torso.rotation_quaternion = torso_q
        head.rotation_quaternion, head.location = head_q, head_pos
        bpy.context.view_layer.update()
        target = cap_location(scene, graph)
        torso_amount = smooth(frame, TORSO_CUE - 1, 173) * (1 - smooth(frame, 194, RELEASE))
        if torso_amount:
            front = head_front(rig, torso, forward)
            toward_cap = target - (rig.matrix_world @ torso.matrix).translation
            yaw = atan2(front.cross(toward_cap).z, front.xy.dot(toward_cap.xy))
            torso.rotation_quaternion = bone_rotation(
                rig, torso, Quaternion(UP, max(-torso_limit, min(torso_limit, yaw)) * torso_amount))
            torso.keyframe_insert("rotation_quaternion", frame=frame)
            bpy.context.view_layer.update()
        head_amount = smooth(frame, HEAD_CUE - 1, 171) * (1 - smooth(frame, 194, RELEASE))
        if head_amount:
            front = head_front(rig, head, forward).normalized()
            origin = rig.matrix_world @ head.matrix @ face_origin
            target_dir = (target - origin).normalized()
            turn = front.rotation_difference(target_dir)
            delta = Quaternion().slerp(at_angle(turn, HEAD_LIMIT - .5), head_amount)
            pivot_before = head.matrix @ head_pivot
            head.rotation_quaternion = bone_rotation(rig, head, delta)
            bpy.context.view_layer.update()
            shifted = head.matrix.copy()
            shifted.translation += pivot_before - shifted @ head_pivot
            head.location = rig.convert_space(pose_bone=head, matrix=shifted,
                                              from_space="POSE", to_space="LOCAL").translation
            head.keyframe_insert("rotation_quaternion", frame=frame)
            head.keyframe_insert("location", frame=frame)
            bpy.context.view_layer.update()
        eye_amount = smooth(frame, EYE_CUE - 1, 152) * (1 - smooth(frame, 194, RELEASE))
        for bone_name, _ in EYES.values():
            eye = rig.pose.bones[bone_name]
            eye.rotation_quaternion = Quaternion()
            bpy.context.view_layer.update()
            world = rig.evaluated_get(graph).matrix_world @ rig.evaluated_get(graph).pose.bones[bone_name].matrix
            to_cap = (target - world.translation).normalized()
            local_target = world.to_quaternion().inverted() @ to_cap
            delta = Vector((0, 1, 0)).rotation_difference(local_target)
            eye.rotation_quaternion = Quaternion().slerp(at_angle(delta, EYE_LIMIT - .25), eye_amount)
            eye.keyframe_insert("rotation_quaternion", frame=frame)
    paths = {rig.pose.bones[name].path_from_id("rotation_quaternion")
             for name, _ in EYES.values()}
    for curve in rig.animation_data.action.fcurves:
        if curve.data_path in paths:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"


def cryptomatte(scene):
    tree = scene.node_tree
    layer = scene.view_layers[0]
    layer.use_pass_cryptomatte_object = True
    layer.pass_cryptomatte_depth = 6
    # Keep a dome-only shader pass as an independent witness for the head matte.
    aov = layer.aovs.add()
    aov.name = DOME_AOV
    aov.type = "VALUE"
    for material in scene.objects[DOME].data.materials:
        node = material.node_tree.nodes.new("ShaderNodeOutputAOV")
        node.name = DOME_AOV
        node.inputs["Value"].default_value = 1
    output = tree.nodes.new("CompositorNodeOutputFile")
    output.name = "VIEW | coverage output"
    output.base_path = "//.runtime/masks/"
    output.format.file_format = "PNG"
    output.format.color_mode = "BW"
    output.file_slots.clear()
    for group, names in MASK_GROUPS.items():
        matte = tree.nodes.new("CompositorNodeCryptomatteV2")
        matte.name = f"VIEW | {group} coverage"
        matte.layer_name = f"{layer.name}.CryptoObject"
        matte.matte_id = ", ".join(names)
        output.file_slots.new(f"{group}-")
        tree.links.new(matte.outputs["Matte"], output.inputs[-1])
    output.file_slots.new("dome-aov-")
    tree.links.new(tree.nodes["Render Layers"].outputs[DOME_AOV], output.inputs[-1])


def main():
    scene = bpy.context.scene
    rig = scene.objects[ARMATURE]
    scene.frame_set(1)
    rest_transform = reseat(scene)
    bind_eyes(scene, rig)
    rest = measure_rest(scene)
    rest["rest_world_face_transform"] = rest_transform
    rest["schema"] = "rp4.sn-view-u1b.rest/v1"
    rest["coordinates"] = "Blender world meters; neutral armature REST pose"
    rest["dome_height_definition"] = "Dome mesh bounds midpoint projected onto the rig's up axis"
    rest["eye_labels"] = "Inherited view-u1 object and ocular bone identifiers"
    rest["lens_hemisphere_by_body_arm"] = {"FACE | Right eye": "Left", "FACE | Left eye": "Right"}
    (ROOT / "rest-frame.json").write_text(json.dumps(rest, indent=2) + "\n")
    rig.data.pose_position = "POSE"
    bpy.context.view_layer.update()
    add_gaze(scene, rig, rest["center_m"])
    cryptomatte(scene)
    scene.frame_set(1)
    scene.render.use_sequencer = False
    scene.render.filepath = "//.runtime/beauty/"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "take.blend"), compress=True)


if __name__ == "__main__":
    main()
