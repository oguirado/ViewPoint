"""Measure the actual evaluated hand, rendered prop triangles and local joints."""
import math

import bpy
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree

from contact import ARM, CAP, FIRST, HAND, LAST, PAD, seek
import overlap

COLLAR = "Button collar"
LOGO = "PLAY triangle"
FRONT = (CAP, LOGO, COLLAR, "Button enclosure", "CRT cabinet", "CRT front trim",
         "CRT glass gasket", "CRT Screen")
PLANT_MM = 1.35
SLIP_MM = 2.
ARM_DELTA_DEG = (44., 48., 58.)
ARM_LOCATION_DELTA_MM = 2.5


def geometry(scene, graph, name):
    obj = scene.objects[name].evaluated_get(graph)
    mesh = obj.to_mesh()
    try:
        xyz = [obj.matrix_world @ vertex.co for vertex in mesh.vertices]
        mesh.calc_loop_triangles()
        faces = [tuple(tri.vertices) for tri in mesh.loop_triangles]
        return xyz, faces
    finally:
        obj.to_mesh_clear()


def bounds(xyz):
    return [(min(p[i] for p in xyz), max(p[i] for p in xyz)) for i in range(3)]


def bvh(xyz, faces):
    return BVHTree.FromPolygons(xyz, faces, all_triangles=True, epsilon=0.)


def emission(scene):
    crt = scene.objects["CRT Screen"].active_material.node_tree.nodes["Principled BSDF"]
    return crt.inputs["Emission Strength"].default_value


def fingerprint(scene, graph):
    rig = scene.objects["Armature"].evaluated_get(graph)
    camera = scene.camera.evaluated_get(graph)
    prop = scene.objects[CAP].evaluated_get(graph)
    optics = camera.data

    def flat(matrix):
        return [v for row in matrix for v in row]

    return [camera.name, optics.type, optics.sensor_fit, optics.dof.use_dof,
            *flat(camera.matrix_world), optics.lens, optics.shift_x, optics.shift_y,
            optics.sensor_width, optics.sensor_height, optics.dof.focus_distance,
            optics.dof.aperture_fstop, *flat(prop.matrix_world), *flat(rig.matrix_world),
            emission(scene),
            *[value for bone in rig.pose.bones if bone.name not in ARM
              for value in flat(bone.matrix)],
            *[value for obj in scene.objects if obj.type == "LIGHT"
              for ev in [obj.evaluated_get(graph)]
              for value in [*flat(ev.matrix_world), ev.data.energy, *ev.data.color]]]


def distal_indices(scene):
    return [v.index for v in scene.objects[HAND].data.vertices if v.co.z < .60]


def reference(scene):
    locked = {}
    local = {}
    for step in range(8, 288*8+1, 8):
        graph = seek(scene, step/8)
        locked[str(step//8)] = fingerprint(scene, graph)
    for step in range(208*8, 235*8+1):
        graph = seek(scene, step/8)
        rig = scene.objects["Armature"].evaluated_get(graph)
        local[str(step)] = [[list(rig.pose.bones[n].rotation_quaternion),
                             list(rig.pose.bones[n].location)] for n in ARM]
    return {"locked": locked, "locals": local}


def first_hit(trees, x, z, y):
    direction = Vector((0., 1., 0.))
    origin = Vector((x, min(y-.012, .075), z))
    hits = []
    for name, tree in trees.items():
        hit, _, _, distance = tree.ray_cast(origin, direction, .39)
        if hit is not None:
            hits.append((distance, name, hit.y))
    return min(hits) if hits else (None, None, None)


def hand_sample(scene, graph, indices):
    xyz, faces = geometry(scene, graph, HAND)
    tip_idx = max(indices, key=lambda i: xyz[i].y)
    tip = xyz[tip_idx]
    pad = xyz[PAD]
    hand_bounds = bounds(xyz)
    trees, overlaps = {}, {}
    hand_tree = None
    for name in FRONT:
        points, triangles = geometry(scene, graph, name)
        box = bounds(points)
        ray_candidate = box[0][0] <= tip.x <= box[0][1] and box[2][0] <= tip.z <= box[2][1]
        intersect = all(a <= d and c <= b for (a, b), (c, d) in zip(hand_bounds, box, strict=True))
        if ray_candidate or intersect:
            tree = bvh(points, triangles)
            if ray_candidate:
                trees[name] = tree
            if intersect:
                if hand_tree is None:
                    hand_tree = bvh(xyz, faces)
                pairs = hand_tree.overlap(tree)
                if pairs:
                    overlaps[name] = len(pairs)
    _, hit, surface = first_hit(trees, tip.x, tip.z, tip.y)
    cap = scene.objects[CAP].evaluated_get(graph)
    local = cap.matrix_world.inverted() @ pad
    return {"tip_mm": [1000*x for x in tip], "pad_tangent_mm": [1000*local.x, 1000*local.y],
            "first_feature": hit, "gap_mm": 1000*(surface-tip.y) if surface is not None else None,
            "bvh_intersections": overlaps}


def pose_deviation(scene, graph, source_row):
    rig = scene.objects["Armature"].evaluated_get(graph)
    angular, locations = [], []
    for name, (q, p) in zip(ARM, source_row, strict=True):
        bone = rig.pose.bones[name]
        dot = abs(bone.rotation_quaternion.normalized().dot(Quaternion(q).normalized()))
        angular.append(math.degrees(2*math.acos(min(1., dot))))
        locations.append(1000*(bone.location-Vector(p)).length)
    return angular, locations


def evaluate(scene, reference_data, contacts=None, *, protected=True):
    failures, rows = set(), []
    largest = [0.] * 3
    location_max = 0.
    indices = distal_indices(scene)
    contact_steps = list(range(208*8, 235*8+1)) if contacts is None else contacts
    anchor = None
    for step in contact_steps:
        time = step/8
        graph = seek(scene, time)
        row = hand_sample(scene, graph, indices)
        row["frame"] = time
        if row["bvh_intersections"]:
            failures.add("between_keys_penetration" if step % 8 else "keyed_penetration")
        if FIRST <= time <= LAST:
            if row["first_feature"] != CAP:
                failures.add("wrong_contact_feature")
            gap = row["gap_mm"]
            if gap is None or gap < 0 or gap > PLANT_MM:
                failures.add("plant_gap")
            if anchor is None:
                anchor = Vector(row["pad_tangent_mm"])
            row["slip_mm"] = (Vector(row["pad_tangent_mm"]) - anchor).length
            if row["slip_mm"] > SLIP_MM:
                failures.add("tangential_slip")
        elif row["gap_mm"] is not None and row["gap_mm"] <= 0.02:
            failures.add("unplanned_touch")
        angles, positions = pose_deviation(scene, graph, reference_data["locals"][str(step)])
        largest = [max(a,b) for a,b in zip(largest, angles, strict=True)]
        location_max = max(location_max, *positions)
        if any(a > b for a,b in zip(angles, ARM_DELTA_DEG, strict=True)) or max(positions) > ARM_LOCATION_DELTA_MM:
            failures.add("joint_bounds")
        rows.append(row)
    result = {"samples": rows, "joint_max_rotation_delta_deg": dict(zip(ARM, largest, strict=True)),
              "joint_max_local_translation_delta_mm": location_max}
    if protected:
        locked_delta = 0.
        ignition = None
        for frame in range(1, 289):
            graph = seek(scene, frame)
            current = fingerprint(scene, graph)
            original = reference_data["locked"][str(frame)]
            if current[:4] != original[:4]:
                failures.add("camera_assignment")
            locked_delta = max(locked_delta, *(abs(x-y) for x,y in zip(current[4:], original[4:], strict=True)))
            if ignition is None and emission(scene) >= .05:
                ignition = frame
        markers = [[m.frame, m.camera.name] for m in scene.timeline_markers if m.camera]
        planted = [row["frame"] for row in rows
                   if row["frame"].is_integer() and row["first_feature"] == CAP
                   and row["gap_mm"] is not None and 0 <= row["gap_mm"] <= PLANT_MM]
        if not planted or planted[0] != FIRST or planted[-1] != LAST:
            failures.add("contact_event")
        if ignition != 219:
            failures.add("ignition_event")
        if locked_delta > 5e-6:
            failures.add("protected_channels")
        result.update({"ignition": ignition, "locked_max_delta": locked_delta,
                       "plant_integer_frames": planted, "markers": markers})
    result["failures"] = sorted(failures)
    return result


def antenna_metrics(scene, view_type, film):
    from rig_contract import HEAD
    info = {}
    names = {side: overlap.geometry(scene, side) for side in overlap.SIDES}
    baseline = {}
    for frame in range(overlap.START, overlap.END+1):
        graph = seek(scene, frame)
        rig = scene.objects["Armature"].evaluated_get(graph)
        head = (rig.matrix_world @ rig.pose.bones[HEAD].matrix).inverted()
        view = view_type.from_object(scene.camera, graph, film)
        for side, (stem, star, indices, _, _) in names.items():
            vertices, _ = geometry(scene, graph, star.name)
            root, _ = geometry(scene, graph, stem.name)
            tip = overlap.average(vertices)
            root_centre = overlap.average([root[i] for i in indices])
            if frame == overlap.START:
                baseline[side] = (head @ tip, head @ root_centre)
                info[side] = []
            htip, hroot = baseline[side]
            delta = head @ tip - htip
            base_delta = head @ root_centre - hroot
            p, q = view.project(tip), view.project(head.inverted() @ htip)
            pixels = math.dist(p.pixel, q.pixel) if p.pixel and q.pixel else None
            info[side].append({"frame": frame, "tip_delta_mm": [1000*x for x in delta],
                               "base_delta_mm": 1000*base_delta.length, "tip_travel_mm": 1000*delta.length,
                               "shift_px": pixels, "in_frame": p.status == "in_frame"})
    return info
