"""Bend the machined antenna stems and carry each star with its moving tip."""
import math

import bpy
from mathutils import Quaternion, Vector

START, END = 241, 278
SIDES = ("Right", "Left")
STEM = "machined stem"
STAR = "rounded star"
NAME = "U5 | antenna flex"
# Opposing wind-up, delayed unload after the hop, and two progressively smaller
# rebounds. Each side has its own phase and damping.
CURVES = {
    "Right": [(241, 0.), (245, -.25), (248, -.42), (252, .18), (255, .98),
              (258, .55), (261, -.56), (264, -.24), (267, .26), (270, -.11),
              (273, .05), (278, 0.)],
    "Left": [(241, 0.), (246, -.21), (250, -.35), (254, .28), (257, .88),
             (260, .52), (263, -.46), (266, -.19), (269, .21), (272, -.09),
             (275, .03), (278, 0.)],
}


def object_name(side, part):
    return f"{side} antenna | {part}"


def average(points):
    return sum(points, Vector((0, 0, 0))) / len(points)


def geometry(scene, side):
    stem = scene.objects[object_name(side, STEM)]
    star = scene.objects[object_name(side, STAR)]
    floor = min(v.co.z for v in stem.data.vertices)
    base_indices = [v.index for v in stem.data.vertices if v.co.z < floor + .009]
    base = average([stem.data.vertices[i].co for i in base_indices])
    tip = average([v.co for v in star.data.vertices])
    return stem, star, base_indices, base, tip


def add(scene):
    scene.frame_set(255)
    graph = bpy.context.evaluated_depsgraph_get()
    rig = scene.objects["Armature"].evaluated_get(graph)
    head = rig.pose.bones["bone_5"]
    deform = rig.matrix_world @ head.matrix @ head.bone.matrix_local.inverted() @ rig.matrix_world.inverted()
    image_right = scene.camera.evaluated_get(graph).matrix_world.to_3x3().col[0]
    for side in SIDES:
        stem, star, _, base, tip = geometry(scene, side)
        shaft = tip - base
        to_world = deform @ stem.matrix_world
        lean = to_world.to_3x3().inverted() @ image_right
        lean = (lean - shaft.normalized() * lean.dot(shaft.normalized())).normalized()
        rotation = Quaternion(shaft.cross(lean).normalized(), math.radians(24))
        tip_delta = lean * (.40 * shaft.length)
        for obj in (stem, star):
            keys = obj.data.shape_keys
            prior = keys.key_blocks["Follow-through"]
            curve = keys.animation_data.action.fcurves.find(prior.path_from_id("value"))
            if curve is None or any(frame < 240 and abs(value) > 1e-8
                                    for frame, value in (k.co for k in curve.keyframe_points)):
                raise ValueError(f"{obj.name}: unexpected U4 antenna channel")
            curve.mute = True
            prior.value = 0.
            flex = obj.shape_key_add(name=NAME)
            flex.slider_min, flex.slider_max = -1., 1.
            for src, dst in zip(obj.data.vertices, flex.data, strict=True):
                p = src.co
                if obj == star:
                    dst.co = tip + tip_delta + rotation @ (p - tip)
                else:
                    t = max(0., min(1., (p.z - base.z - .006) / (tip.z - base.z - .006)))
                    dst.co = p + tip_delta * t**2
            for frame, value in CURVES[side]:
                flex.value = value
                flex.keyframe_insert(data_path="value", frame=frame)
            curve = keys.animation_data.action.fcurves.find(flex.path_from_id("value"))
            for key in curve.keyframe_points:
                key.interpolation = "BEZIER"
                key.handle_left_type = key.handle_right_type = "AUTO_CLAMPED"
            curve.update()


def rigid_control(scene):
    for side in SIDES:
        for part in (STEM, STAR):
            obj = scene.objects[object_name(side, part)]
            obj.data.shape_keys.animation_data_clear()
            for name in (NAME, "Follow-through"):
                obj.data.shape_keys.key_blocks[name].value = 0.
