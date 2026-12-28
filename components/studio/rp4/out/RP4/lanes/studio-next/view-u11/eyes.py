"""Derive restrained ocular aim and a readable, visor-seated lens translation."""
from math import degrees, radians
import sys

import bpy
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree

from contract import ARRIVE, DEPART, FRAMES, LANES, REACTION

sys.path.insert(0, str(LANES / "view-u1b"))
from face_axis import landmark, mesh_points
from rig_contract import ARMATURE, EYES, EYE_LIMIT, HEAD, VISOR, cap_location, smooth

SCREEN = "CRT Screen"
FORWARD = Vector((0, 1, 0))
TRAVEL_M = .048
PLAY_BIAS_M = .020


def targets(scene, graph, head, pivot):
    cap = cap_location(scene, graph)
    screen = scene.objects[SCREEN].evaluated_get(graph)
    points = [Vector(point) for point in screen.bound_box]
    local_eye = screen.matrix_world.inverted() @ (head @ pivot)
    y = max(p.y for p in points) if local_eye.y > 0 else min(p.y for p in points)
    panel = [point for point in points if abs(point.y-y) < 1e-5]
    crt = screen.matrix_world @ (sum(panel, Vector()) / len(panel))
    return cap, crt


def preparation(scene, graph):
    rig = scene.objects[ARMATURE].evaluated_get(graph)
    head = rig.matrix_world @ rig.pose.bones[HEAD].matrix
    inverse = head.inverted()
    center = inverse @ landmark(scene.objects[VISOR], graph)
    cap, crt = targets(scene, graph, head, center)
    play_direction = (inverse @ cap - center).normalized()
    screen_direction = (inverse @ crt - center).normalized()
    tangent = Vector((screen_direction.x-play_direction.x, screen_direction.y-play_direction.y, 0))
    if tangent.length < .03:
        raise ValueError("the PLAY and CRT directions are indistinguishable across the visor")
    return rig, head, inverse, cap, crt, tangent.normalized()


def front_surface(scene, graph, inverse):
    obj = scene.objects[VISOR].evaluated_get(graph)
    points = [inverse @ point for point in mesh_points(scene.objects[VISOR], graph)]
    return BVHTree.FromPolygons(points, [tuple(p.vertices) for p in obj.data.polygons])


def front_z(surface, location):
    point, _, _, _ = surface.ray_cast(Vector((location.x, location.y, location.z+.15)),
                                      Vector((0, 0, -1)), .30)
    if point is None:
        raise ValueError(f"lens center is outside the visor surface: {list(location)}")
    return point.z


def angular_aim(world, target):
    aim = world.to_quaternion().inverted() @ (target-world.translation).normalized()
    turn = FORWARD.rotation_difference(aim)
    if turn.w < 0:
        turn.negate()
    return Quaternion(turn.axis, min(turn.angle, radians(EYE_LIMIT-.25)))


def solution(scene, mode, *, travel=TRAVEL_M):
    if mode not in ("candidate", "frozen", "opposite"):
        raise ValueError(f"unsupported eye animation {mode}")
    # Anchor the staging direction to the targets at the cut. In the hold,
    # only the modest change of target angle as the head moves steers the eyes.
    scene.frame_set(REACTION)
    graph = bpy.context.evaluated_depsgraph_get()
    _, _, _, _, _, start_direction = preparation(scene, graph)
    plan = {}
    cut_aim = {}
    for frame in FRAMES:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        rig, head, inverse, cap, crt, _ = preparation(scene, graph)
        surface = front_surface(scene, graph, inverse)
        amount = smooth(frame, DEPART, ARRIVE)
        sign = {"candidate": 1, "frozen": 0, "opposite": -1}[mode]
        plan[frame] = {}
        for side, (bone, mesh) in EYES.items():
            joint = rig.pose.bones[bone]
            world = rig.matrix_world @ joint.matrix
            rest_world = world.copy()
            rest_world = rest_world @ joint.rotation_quaternion.inverted().to_matrix().to_4x4()
            center = inverse @ landmark(scene.objects[mesh], graph)
            direction = start_direction * (-PLAY_BIAS_M + sign * travel * amount)
            destination = center + direction
            direction.z = front_z(surface, destination) - front_z(surface, center)
            offset = head.to_3x3() @ direction
            rest_world.translation += offset
            location = rest_world.to_3x3().inverted() @ offset
            if frame == REACTION:
                cut_aim[side] = angular_aim(rest_world, cap)
            play = cut_aim[side]
            screen = angular_aim(rest_world, crt)
            if mode == "opposite":
                delta = play.rotation_difference(screen)
                if delta.w < 0:
                    delta.negate()
                aim = play @ Quaternion(delta.axis, -min(delta.angle*amount, radians(12)))
            else:
                aim = play.slerp(screen, amount*sign)
            if degrees(aim.angle) > EYE_LIMIT:
                aim = Quaternion(aim.axis, radians(EYE_LIMIT-.25))
            recess = scene.objects[f"{mesh} recess"].evaluated_get(graph)
            # Map the same surface translation through the accessory's
            # inherited parent basis, retaining its original local motion.
            recess_parent = recess.matrix_world @ recess.matrix_basis.inverted()
            recess_location = recess.location + recess_parent.to_3x3().inverted() @ offset
            plan[frame][side] = (joint.location + location, aim, recess_location)
    return plan


def apply(scene, plan):
    rig = scene.objects[ARMATURE]
    guard = REACTION-.5
    scene.frame_set(REACTION-1, subframe=.5)
    channels = []
    for side, (name, mesh) in EYES.items():
        bone, recess = rig.pose.bones[name], scene.objects[f"{mesh} recess"]
        for owner, path in ((bone, "location"), (bone, "rotation_quaternion"), (recess, "location")):
            if not owner.keyframe_insert(path, frame=guard, group="Reaction ocular"):
                raise ValueError(f"cannot key {owner.name} {path}")
            action = (rig if owner == bone else recess).animation_data.action
            full_path = owner.path_from_id(path)
            curves = [curve for curve in action.fcurves if curve.data_path == full_path]
            channels.extend(curves)
            # A newly keyed channel extrapolates its guard value throughout the
            # prefix. An existing channel keeps its original keys and handles.
            for curve in curves:
                before = [key for key in curve.keyframe_points if key.co.x < guard]
                if before and before[-1].co.x >= REACTION-1:
                    raise ValueError(f"incumbent owns the Reaction boundary for {full_path}")
    for frame, poses in plan.items():
        scene.frame_set(frame)
        for side, (name, mesh) in EYES.items():
            bone, recess = rig.pose.bones[name], scene.objects[f"{mesh} recess"]
            bone.location, bone.rotation_quaternion, recess.location = poses[side]
            for owner, path in ((bone, "location"), (bone, "rotation_quaternion"), (recess, "location")):
                if not owner.keyframe_insert(path, frame=frame, group="Reaction ocular"):
                    raise ValueError(f"cannot key {owner.name} {path}")
    for curve in channels:
        for key in curve.keyframe_points:
            if key.co.x >= guard:
                key.interpolation = "LINEAR"
        curve.update()
