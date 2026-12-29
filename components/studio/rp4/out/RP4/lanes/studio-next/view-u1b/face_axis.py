"""Rest frame, face seating, and evaluated face-axis witnesses."""
from itertools import product
from math import atan2, degrees

import bpy
from mathutils import Matrix, Quaternion, Vector

from rig_contract import ARMATURE, DOME, EYES, FACE_MESHES, VISOR

UP = Vector((0, 0, 1))
SHOULDERS = ("bone_6", "bone_10")
TOES = ("bone_16", "bone_20")
VISOR_LIMIT_DEG = 3.0
EYE_MIRROR_LIMIT_MM = 1.0


def frame_from_rig(rig):
    bones = rig.data.bones
    right, left = (bones[name].head_local for name in SHOULDERS)
    lateral = left - right
    lateral.z = 0
    lateral.normalize()
    forward = UP.cross(lateral)
    toe_direction = sum((bones[name].tail_local - bones[name].head_local
                         for name in TOES), Vector())
    if forward.dot(toe_direction) < 0:
        forward.negate()
    return (left + right) / 2, forward, lateral


def mesh_points(obj, graph):
    evaluated = obj.evaluated_get(graph)
    transform = evaluated.matrix_world
    return [transform @ vertex.co for vertex in evaluated.data.vertices]


def landmark(obj, graph):
    evaluated = obj.evaluated_get(graph)
    return evaluated.matrix_world @ evaluated.data.vertices[obj["front_center_vertex"]].co


def rest_geometry(scene):
    """Read neutral physical landmarks with the rig already set to REST."""
    rig = scene.objects[ARMATURE]
    graph = bpy.context.evaluated_depsgraph_get()
    origin, forward, lateral = frame_from_rig(rig)
    transform = rig.matrix_world
    origin = transform @ origin
    forward, lateral, up = ((transform.to_3x3() @ axis).normalized() for axis in (forward, lateral, UP))
    dome = mesh_points(scene.objects[DOME], graph)
    midpoints = []
    for axis in (forward, up):
        positions = [point.dot(axis) for point in dome]
        midpoints.append((min(positions) + max(positions)) / 2)
    center = origin + (midpoints[0] - origin.dot(forward)) * forward + (midpoints[1] - origin.dot(up)) * up
    face = landmark(scene.objects[VISOR], graph)
    eyes = {side: landmark(scene.objects[name], graph) for side, (_, name) in EYES.items()}
    return center, forward, lateral, up, face, eyes


def measure_rest(scene):
    rig = scene.objects[ARMATURE]
    previous = rig.data.pose_position
    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    try:
        center, forward, lateral, up, face, eyes = rest_geometry(scene)
        direction = (face - center).normalized()
        right = eyes["Right"] - center
        mirrored = right - 2 * right.dot(lateral) * lateral
        return {
            "center_m": list(center), "forward_world": list(forward), "up_world": list(up),
            "sagittal_normal_world": list(lateral), "visor_center_m": list(face),
            "neutral_visor_angle_deg": degrees(atan2(direction.cross(forward).length, direction.dot(forward))),
            "eye_front_center_m": {side: list(point) for side, point in eyes.items()},
            "eye_mirror_error_mm": 1000 * (mirrored - (eyes["Left"] - center)).length,
            "eye_height_above_origin_mm": {side: 1000 * (point - center).dot(up) for side, point in eyes.items()},
            "shoulder_bones": SHOULDERS, "forward_sign_toe_bones": TOES,
        }
    finally:
        rig.data.pose_position = previous
        bpy.context.view_layer.update()


def move_in_rest(obj, transform):
    rig = obj.parent
    bone = rig.data.bones[obj.parent_bone]
    if bone.use_relative_parent:
        raise ValueError(f"unexpected relative bone parent on {obj.name}")
    parent = rig.matrix_world @ bone.matrix_local @ Matrix.Translation((0, bone.length, 0))
    obj.matrix_parent_inverse = parent.inverted() @ transform @ parent @ obj.matrix_parent_inverse


def reseat(scene):
    rig = scene.objects[ARMATURE]
    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    center, forward, lateral, up, face, eyes = rest_geometry(scene)
    radial = face - center
    radial -= up * radial.dot(up)
    desired = center + radial.length * forward
    yaw = Quaternion(up, atan2(radial.cross(forward).dot(up), radial.dot(forward)))
    transform = Matrix.Translation(desired) @ yaw.to_matrix().to_4x4() @ Matrix.Translation(-face)
    for name in (*FACE_MESHES, *(name for _, name in EYES.values())):
        move_in_rest(scene.objects[name], transform)
    bpy.context.view_layer.update()
    # Refine the rigidly transferred paired sockets to exact symmetry. Keep each
    # old lens-to-socket offset by applying the same side-specific correction.
    graph = bpy.context.evaluated_depsgraph_get()
    right, left = (landmark(scene.objects[EYES[side][1]], graph) - center for side in EYES)
    mirror = lambda point: point - 2 * point.dot(lateral) * lateral
    symmetric_right = (right + mirror(left)) / 2
    for side, offset in (("Right", symmetric_right - right), ("Left", mirror(symmetric_right) - left)):
        name = EYES[side][1]
        for part in (name, f"{name} recess"):
            move_in_rest(scene.objects[part], Matrix.Translation(offset))
    bpy.context.view_layer.update()
    return [list(row) for row in transform]


ARM_LIMIT_MM = 50.0
ARM_BONES = {
    "Right": tuple(f"bone_{n}" for n in range(6, 10)),
    "Left": tuple(f"bone_{n}" for n in range(10, 14)),
}
ARM_PARTS = {
    "Right": (
        "Right shoulder socket journal", "Right shoulder sleeve trunnion",
        "Right shoulder outer sleeve", "Right shoulder inner spindle",
        "Right forearm wrist socket", "Right hand wrist hub",
        "Right wrist outer sleeve", "Right wrist inner spindle",
        "Continuous right forearm shell", "Continuous right hand and cuff",
    ),
    "Left": (),
}


def skin_patches(body):
    """Include every polygon touched by a named arm weight, including blend edges."""
    groups = {group.index: group.name for group in body.vertex_groups
              if group.name in set(ARM_BONES["Right"]) | set(ARM_BONES["Left"])}
    influences = [{groups[group.group] for group in vertex.groups
                   if group.group in groups and group.weight > 0}
                  for vertex in body.data.vertices]
    patches = {name: set() for name in groups.values()}
    for polygon in body.data.polygons:
        bones = set().union(*(influences[index] for index in polygon.vertices))
        for bone in bones:
            patches[bone].update(polygon.vertices)
    if any(not any(patches.get(name) for name in bones) for bones in ARM_BONES.values()):
        raise ValueError("arm skin witness is incomplete")
    return {key: sorted(values) for key, values in patches.items() if values}


def projected_bounds(points, axes):
    bounds = []
    for axis in axes:
        projections = [point.dot(axis) for point in points]
        bounds.append((min(projections), max(projections)))
    return bounds


def box_bound(left, right):
    gaps = [max(0.0, b0 - a1, a0 - b1) for (a0, a1), (b0, b1) in zip(left, right)]
    return sum(gap * gap for gap in gaps) ** .5


class ArmWitness:
    """Conservative lower bounds for every evaluated visor-to-arm surface pair."""

    def __init__(self, scene):
        self.scene = scene
        self.body = scene.objects["GemDroid Studio"]
        self.patches = skin_patches(self.body)
        self.parts = {side: [scene.objects[name] for name in names] for side, names in ARM_PARTS.items()}

    def sample(self, graph, rig):
        from rig_contract import JEWELS, TORSO

        viewport = self.body.evaluated_get(graph)
        deform = rig.pose.bones[TORSO]
        body_frame = rig.matrix_world @ deform.matrix @ deform.bone.matrix_local.inverted()
        _, forward, _ = frame_from_rig(rig)
        up = (body_frame.to_3x3() @ UP).normalized()
        front = (body_frame.to_3x3() @ forward).normalized()
        side_axis = front.cross(up).normalized()
        front = up.cross(side_axis).normalized()
        body_axes = (side_axis, front, up)
        world_axes = (Vector((1, 0, 0)), Vector((0, 1, 0)), UP)
        panels = {name: mesh_points(self.scene.objects[name], graph)
                  for name in (VISOR, *JEWELS, *FACE_MESHES[1:])}
        diagonals = [Vector(coords).normalized() for coords in product((-1, 0, 1), repeat=3)
                     if any(coords) and next(x for x in coords if x) > 0]
        panel_bounds = {name: [projected_bounds(points, axes) for axes in (world_axes, body_axes)]
                        for name, points in panels.items()}
        output = {}
        for side, bones in ARM_BONES.items():
            parts = {f"{self.body.name}/{bone}": [viewport.matrix_world @ viewport.data.vertices[v].co
                                                  for v in self.patches[bone]]
                     for bone in bones if bone in self.patches}
            parts.update({obj.name: mesh_points(obj, graph) for obj in self.parts[side]})
            nearest = None
            for part, points in parts.items():
                boxes = [projected_bounds(points, axes) for axes in (world_axes, body_axes)]
                for panel, panel_boxes in panel_bounds.items():
                    bound = max(box_bound(a, b) for a, b in zip(boxes, panel_boxes))
                    if bound < .065:
                        # A projection on any unit axis can further certify separation.
                        panel_points = panels[panel]
                        axis = (sum(points, Vector()) / len(points) -
                                sum(panel_points, Vector()) / len(panel_points)).normalized()
                        for direction in (*diagonals, axis):
                            a, b = projected_bounds(points, (direction,)), projected_bounds(panel_points, (direction,))
                            bound = max(bound, box_bound(a, b))
                    report = {"lower_bound_mm": max(0.0, 1000 * bound - .01),
                              "arm_part": part, "visor_part": panel}
                    if nearest is None or report["lower_bound_mm"] < nearest["lower_bound_mm"]:
                        nearest = report
            output[side] = nearest
        return output
