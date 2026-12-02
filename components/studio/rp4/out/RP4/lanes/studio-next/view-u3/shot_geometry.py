"""Measure evaluated staging with the calibrated U2 projection and depth interface."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
U1B = ROOT.parent / "view-u1b"
U2 = ROOT.parent / "view-u2"
sys.path.insert(0, str(U1B))
from scene_adapter import capture as capture_performance
from rig_contract import ANTENNAS, EYES, HEAD, ROOT_BONE, VISOR, JEWELS, cap_location

sys.path.insert(0, str(U2))
from view import Optics, Raster, View, look_pose

FILM = Raster(1920, 1080)
CUTS = (1, 55, 203, 222, 240)
FOCUS_TRANSFER = (190, 197)
PROPS = ("CRT ", "Speaker slot", "Stand ", "Button ", "PLAY ", "U3 contrast prop")
FACE = (VISOR, *JEWELS, *(name for _, name in EYES.values()))
NEAR_SHELL_M = .12

# In each shot the positions and aims are independent rails. They do not inherit
# the gait's vertical oscillation or turn to follow individual eye movements.
RAILS = {
    1: {"name": "Notice", "end": 54, "lens_mm": 26, "fstop": 6.3,
        "position": ((1.26, -2.61, 1.52), (1.11, -2.45, 1.48)),
        "aim": ((-.32, .10, .95), (-.23, .12, .97))},
    55: {"name": "Approach", "end": 202, "lens_mm": 34, "fstop": 5.6,
         "position": ((1.40, -1.55, 1.37), (1.14, -.10, 1.04)),
         "aim": ((-.75, -.10, 1.07), (-.075, .08, 1.095))},
}


def ease(frame, start, end):
    t = min(1., max(0., (frame - start) / (end - start)))
    return t * t * (3 - 2 * t)


def rail_parameters(frame, start, variant=0):
    rail = RAILS[start]
    t = ease(frame, start, rail["end"])
    position = Vector(rail["position"][0]).lerp(Vector(rail["position"][1]), t)
    aim = Vector(rail["aim"][0]).lerp(Vector(rail["aim"][1]), t)
    if start == 55:
        position.y = RAILS[55]["position"][0][1] + 1.67 * ease(frame, 55, 174) - .22 * ease(frame, 169, 200)
        aim.z += .10 * (ease(frame, 101, 156) - ease(frame, 166, 191))
        aim.z += .045 * ease(frame, 171, 186)
    if variant == 1:
        position.y += .10 if start == 55 else -.22
        aim.x -= .09
    if variant == 2:
        position.y -= .13
        aim.z -= .06
    return position, aim


def axial_depth(view, point):
    return -(view.view_matrix @ Vector(point)).z


def cast(scene, graph, view, pixel, *, distance_m=None, from_near=True):
    """Return the first rendered mesh and its axial depth through a film pixel."""
    ray = view.ray(pixel)
    forward = -view.world_from_camera.to_3x3().col[2]
    inv_cosine = 1 / ray.direction.dot(forward)
    offset = view.optics.near_m * inv_cosine if from_near else 0
    limit = min(distance_m if distance_m is not None else view.optics.far_m,
                view.optics.far_m) * inv_cosine
    for _ in range(12):
        if offset >= limit:
            break
        hit, point, _, _, obj, _ = scene.ray_cast(
            graph, ray.origin + offset * ray.direction, ray.direction, distance=limit - offset)
        if not hit:
            break
        if not obj.hide_render:
            return obj.name, axial_depth(view, point)
        offset = (point - ray.origin).length + .0001
    return None, None


def mesh_geometry(scene, graph, name):
    obj = scene.objects[name].evaluated_get(graph)
    mesh = obj.data
    return obj, [obj.matrix_world @ vertex.co for vertex in mesh.vertices]


def bbox(projections):
    if any(projection.pixel is None for projection in projections):
        raise ValueError("unprojectable geometry")
    xy = [projection.pixel for projection in projections]
    return [min(p[0] for p in xy), min(p[1] for p in xy),
            max(p[0] for p in xy), max(p[1] for p in xy)]


def eye_patch(scene, graph, view, name, center):
    obj, points = mesh_geometry(scene, graph, name)
    mesh = obj.data
    mesh.calc_loop_triangles()
    projections = [view.project(point) for point in points]
    normal_matrix = obj.matrix_world.to_3x3().inverted().transposed()
    center_projection = view.project(center)
    visible = geometric = 0.
    prop_area = 0.
    blockers = {}
    exposed = []
    center_hit, center_depth = None, None
    if center_projection.status == "in_frame":
        center_hit, center_depth = cast(scene, graph, view, center_projection.pixel,
                                        distance_m=center_projection.depth_m + .018)
    for tri in mesh.loop_triangles:
        a, b, c = tri.vertices
        pa, pb, pc = (projections[i] for i in tri.vertices)
        if any(p.pixel is None for p in (pa, pb, pc)):
            continue
        surface = (points[a] + points[b] + points[c]) / 3
        if (normal_matrix @ tri.normal).dot(view.world_from_camera.translation - surface) <= 0:
            continue
        x, y = pa.pixel
        u, v = pb.pixel
        j, k = pc.pixel
        area = abs((u - x) * (k - y) - (v - y) * (j - x)) / 2
        if area < .002:
            continue
        geometric += area
        # The eyes include curved and recessed triangles. A first-hit depth
        # query tests the patch samples as well as the separate centre ray.
        if area >= 4:
            samples = [(points[i] * 4 + points[j] + points[k]) / 6
                       for i, j, k in ((a, b, c), (b, a, c), (c, a, b))]
        else:
            samples = [surface]
        for point in samples:
            p = view.project(point)
            if p.status != "in_frame":
                continue
            weight = area / len(samples)
            first, depth = cast(scene, graph, view, p.pixel, distance_m=p.depth_m + .0008)
            if depth is None:
                continue
            visibility = view.project(point, surface_depth_m=depth, depth_bias_m=.0008)
            if first == name and visibility.status == "in_frame":
                visible += weight
                exposed.append([*p.pixel, p.depth_m, weight])
            elif visibility.status == "occluded":
                blockers[first] = max(blockers.get(first, 0.), p.depth_m - depth)
                if first.startswith(PROPS):
                    prop_area += weight
    return {"visible_px2": visible, "front_patch_px2": geometric,
            "prop_blocked_px2": prop_area, "blocker_depth_gap_m": blockers,
            "center_px": center_projection.pixel, "center_depth_m": center_projection.depth_m,
            "center_first_hit": center_hit, "center_hit_depth_m": center_depth,
            "bounds_px": bbox(projections), "exposed_samples": exposed}


def near_shell(scene, graph, view):
    """Clip evaluated prop triangles to the lens's near viewing pyramid."""
    projection = view.projection_matrix
    px, py = projection[0], projection[1]
    near = view.optics.near_m
    planes = (
        lambda p: -p.z,
        lambda p: near + NEAR_SHELL_M + p.z,
        lambda p: px[0] * p.x + (px[2] - 1) * p.z,
        lambda p: -px[0] * p.x + (-px[2] - 1) * p.z,
        lambda p: py[1] * p.y + (py[2] - 1) * p.z,
        lambda p: -py[1] * p.y + (-py[2] - 1) * p.z,
    )
    closest = None
    for original in scene.objects:
        if original.type != "MESH" or original.hide_render:
            continue
        obj = original.evaluated_get(graph)
        transform = view.view_matrix @ obj.matrix_world
        bounds = [transform @ Vector(v) for v in obj.bound_box]
        if any(all(plane(v) < 0 for v in bounds) for plane in planes):
            continue
        mesh = obj.data
        mesh.calc_loop_triangles()
        vertices = [transform @ v.co for v in mesh.vertices]
        for tri in mesh.loop_triangles:
            polygon = [vertices[i] for i in tri.vertices]
            for plane in planes:
                clipped = []
                for a, b in zip(polygon, polygon[1:] + polygon[:1]):
                    d, e = plane(a), plane(b)
                    if d >= 0:
                        clipped.append(a)
                    if (d >= 0) != (e >= 0):
                        clipped.append(a.lerp(b, d / (d - e)))
                polygon = clipped
                if not polygon:
                    break
            if polygon:
                depth = min(-point.z for point in polygon)
                if closest is None or depth < closest["depth_m"]:
                    closest = {"object": original.name, "depth_m": depth,
                               "clearance_m": depth - near}
    return closest or {"object": None, "depth_m": near + NEAR_SHELL_M,
                       "clearance_m": NEAR_SHELL_M, "lower_bound": True}


def axis_distance(root, target, camera):
    axis = Vector(target) - Vector(root)
    lateral = Vector(camera) - Vector(root)
    return (axis.x * lateral.y - axis.y * lateral.x) / axis.xy.length


def root_position(row):
    return row["world_from_bone"][ROOT_BONE][3:12:4]


def focus_for(frame, start, view, row):
    depths = {side: axial_depth(view, eye["lens_landmark_m"])
              for side, eye in row["eyes"].items()}
    near = min(depths, key=depths.get)
    # A continuous face-plane anchor avoids hunting when the order flips.
    # Notice uses the eye pair; Approach weights the near limb of the visor.
    weight = .5 if start == 1 else .27
    face = min(depths.values()) * (1 - weight) + max(depths.values()) * weight
    play = axial_depth(view, row["play_cap_position_m"])
    t = ease(frame, *FOCUS_TRANSFER) if start == 55 else 0
    return near, depths, play, face * (1 - t) + play * t


def circle_of_confusion(view, depth_m, focus_m, fstop):
    focal_m = view.optics.lens_mm * .001
    px_per_m = view.raster.width / (view.optics.sensor_width_mm * .001)
    return (px_per_m * focal_m**2 * abs(depth_m - focus_m) /
            (fstop * depth_m * (focus_m - focal_m)))


def sample(scene, graph, view, row, focus, fstop, axis_start, *, with_near=True):
    eyes = {side: eye_patch(scene, graph, view, values["mesh"], values["lens_landmark_m"])
            for side, values in row["eyes"].items()}
    near = min(eyes, key=lambda side: eyes[side]["center_depth_m"])
    visor = bbox([view.project(v) for name in FACE for v in mesh_geometry(scene, graph, name)[1]])
    antennae = bbox([view.project(v) for name in ANTENNAS
                     for v in mesh_geometry(scene, graph, name)[1]])
    target = row["play_cap_position_m"]
    play = view.project(target)
    root = root_position(row)
    width, height = view.raster.size
    stage_direction = view.project(target).pixel[0] - (visor[0] + visor[2]) / 2
    if stage_direction >= 0:
        lead = (width - visor[2]) / width
    else:
        lead = visor[0] / width
    facing = (view.world_from_camera.translation - Vector(row["face_axis"]["visor_landmark_m"])).normalized()
    head = Vector(row["face_axis"]["head_forward_world"])
    head_projection = view.project(Vector(row["face_axis"]["visor_landmark_m"]) + .25 * head)
    visor_center = view.project(row["face_axis"]["visor_landmark_m"])
    ret = {"frame": row["frame"], "eyes": eyes, "nearer_eye": near, "visor_bbox_px": visor,
           "antennae_bbox_px": antennae, "headroom_share": visor[1] / height,
           "antenna_headroom_share": antennae[1] / height, "lead_room_share": lead,
           "screen_direction_to_play_px": stage_direction, "play_px": play.pixel,
           "play_status": play.status, "play_depth_m": play.depth_m,
           "head_facing_angle_deg": math.degrees(head.angle(facing)),
           "projected_head_direction_px": [a - b for a, b in zip(head_projection.pixel, visor_center.pixel)],
           "focus_distance_m": focus, "fstop": fstop,
           "blur_eye_px": {side: circle_of_confusion(view, eye["center_depth_m"], focus, fstop)
                           for side, eye in eyes.items()},
           "blur_play_px": circle_of_confusion(view, play.depth_m, focus, fstop),
           "action_side_fixed_m": axis_distance(axis_start, target, view.world_from_camera.translation),
           "action_side_instant_m": axis_distance(root, target, view.world_from_camera.translation)}
    if with_near:
        ret["near_shell"] = near_shell(scene, graph, view)
    return ret


def virtual_camera(camera, graph, frame, start, variant=0):
    baseline = View.from_object(camera, graph, FILM)
    rail = RAILS[start]
    opts = Optics("PERSP", rail["lens_mm"], baseline.optics.sensor_width_mm,
                  baseline.optics.sensor_height_mm, baseline.optics.sensor_fit,
                  0., 0., baseline.optics.near_m, baseline.optics.far_m)
    return View.build(camera.name, look_pose(*rail_parameters(frame, start, variant)), opts, FILM)
