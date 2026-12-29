"""Re-evaluate the shipped camera scene and construct isolated negative controls."""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shot_geometry import (CUTS, EYES, FILM, FOCUS_TRANSFER, ROOT, U1B, View,
                           axial_depth, axis_distance, bbox, capture_performance, cast,
                           look_pose, mesh_geometry, near_shell, root_position, sample)
from rig_contract import HEAD_CUE, EYE_CUE, TORSO_CUE

SCENE = bpy.context.scene


def snapshot(frame):
    row = capture_performance(SCENE, frame)
    camera = SCENE.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
    view = View.from_object(camera, bpy.context.evaluated_depsgraph_get(), FILM)
    return row, camera, view


def compact(measurement):
    for eye in measurement["eyes"].values():
        del eye["exposed_samples"]
    return measurement


def measure(frame, axis_start):
    row, camera, view = snapshot(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    data = camera.data.dof
    return row, camera, view, sample(SCENE, graph, view, row, data.focus_distance,
                                     data.aperture_fstop, axis_start)


def screen_surface(graph):
    # This is the actual camera-facing CRT glass surface.
    _, verts = mesh_geometry(SCENE, graph, "CRT Screen")
    y_front = min(point.y for point in verts)
    front = [point for point in verts if point.y < y_front + .016]
    return sum(front, Vector()) / len(front), verts


def screen_visibility(row, graph, view):
    center, verts = screen_surface(graph)
    projected = view.project(center)
    first, depth = (cast(SCENE, graph, view, projected.pixel)
                    if projected.status == "in_frame" else (None, None))
    head = Vector(row["face_axis"]["head_forward_world"])
    origin = Vector(row["face_axis"]["visor_landmark_m"])
    return {"first_hit": first, "first_hit_depth_m": depth, "screen_px": projected.pixel,
            "bbox_px": bbox([view.project(v) for v in verts]),
            "head_to_screen_xy_deg": math.degrees(head.xy.angle((center - origin).xy)),
            "head_forward_xy_deg": math.degrees(math.atan2(head.y, head.x))}


def wrap_angle_delta(before, after):
    return abs((before - after + 180) % 360 - 180)


def run_geometry(axis_start, profile_only=False):
    markers = sorted((m.frame, m.camera.name) for m in SCENE.timeline_markers if m.camera)
    if tuple(frame for frame, _ in markers) != CUTS:
        raise RuntimeError("cut markers differ from the source timing")
    records, untouched, previous = [], [], None
    peak_rotation = {str(start): 0. for start in CUTS}
    peak_speed = peak_rotation.copy()
    max_bone, max_eye, max_untouched_camera = 0., 0., 0.
    for frame in range(1, 203 if profile_only else 289):
        source = json.loads((U1B / "facts" / f"{frame:04d}.json").read_text())
        if frame <= 202:
            row, camera, view, result = measure(frame, axis_start)
            result = compact(result)
            graph = bpy.context.evaluated_depsgraph_get()
            if frame < 55:
                result["dark_screen"] = screen_visibility(row, graph, view)
            play_query = (cast(SCENE, graph, view, result["play_px"])
                          if result["play_status"] == "in_frame" else (None, None))
            result["play_first_hit"], result["play_first_hit_depth_m"] = play_query
            result["view"] = view.to_record()
            records.append(result)
        else:
            row, camera, view = snapshot(frame)
            untouched.append({"frame": frame, "camera": camera.name,
                              "action_side_fixed_m": axis_distance(
                                  axis_start, row["play_cap_position_m"], view.world_from_camera.translation),
                              "action_side_instant_m": axis_distance(
                                  root_position(row), row["play_cap_position_m"],
                                  view.world_from_camera.translation)})
            camera_source = source["camera"]
            actual = row["camera"]
            if actual["object"] != camera_source["object"] or actual["sensor_fit"] != camera_source["sensor_fit"]:
                raise RuntimeError("untouched camera identity changed")
            for key in ("world_from_camera", "sensor_mm", "shift_xy"):
                max_untouched_camera = max(max_untouched_camera,
                                           *(abs(a-b) for a,b in zip(actual[key], camera_source[key])))
            for key in ("lens_mm", "focus_distance_m", "aperture_fstop"):
                max_untouched_camera = max(max_untouched_camera, abs(actual[key] - camera_source[key]))
        axis_sample = records[-1] if frame <= 202 else untouched[-1]
        tv, _ = screen_surface(bpy.context.evaluated_depsgraph_get())
        axis_sample["tv_axis_fixed_m"] = axis_distance(axis_start, tv, view.world_from_camera.translation)
        axis_sample["tv_axis_instant_m"] = axis_distance(root_position(row), tv, view.world_from_camera.translation)
        if row["camera"]["object"] != source["camera"]["object"]:
            raise RuntimeError(f"source cut mismatch {frame}")
        for name, matrix in source["world_from_bone"].items():
            max_bone = max(max_bone, *(abs(a-b) for a,b in zip(row["world_from_bone"][name], matrix)))
        for side in EYES:
            for field in ("position_m", "axis_world", "lens_landmark_m"):
                max_eye = max(max_eye, *(abs(a-b) for a,b in zip(row["eyes"][side][field],
                                                                source["eyes"][side][field])))
        start = str(max(cut for cut in CUTS if cut <= frame))
        pose = view.world_from_camera
        if previous is not None and previous[0] == start:
            peak_speed[start] = max(peak_speed[start], 24 * (pose.translation - previous[1].translation).length)
            a, b = pose.to_quaternion(), previous[1].to_quaternion()
            peak_rotation[start] = max(peak_rotation[start],
                                       24 * wrap_angle_delta(0, math.degrees(a.rotation_difference(b).angle)))
        previous = start, pose.copy()
    return {"frames": records, "untouched": untouched, "cuts": markers,
            "max_bone_matrix_delta": max_bone, "max_eye_fact_delta": max_eye,
            "max_untouched_camera_delta": max_untouched_camera,
            "rail_peak_speed_m_per_s": peak_speed, "rail_peak_rotation_deg_per_s": peak_rotation}


def fixture_plane(name, view, x, y, depth, width, height):
    points = []
    forward = -view.world_from_camera.to_3x3().col[2]
    for dx, dy in ((-width/2,-height/2),(width/2,-height/2),(width/2,height/2),(-width/2,height/2)):
        ray = view.ray((x + dx, y + dy))
        points.append(ray.origin + ray.direction * (depth / ray.direction.dot(forward)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], [(0, 1, 2, 3)])
    mesh.update()
    prop = bpy.data.objects.new(name, mesh)
    SCENE.collection.objects.link(prop)
    bpy.context.view_layer.update()
    return prop


def remove_prop(prop):
    data = prop.data
    bpy.data.objects.remove(prop, do_unlink=True)
    bpy.data.meshes.remove(data)
    bpy.context.view_layer.update()


def negative_geometry(axis_start):
    frame = 80
    row, camera, view, base = measure(frame, axis_start)
    side = base["nearer_eye"]
    eye = base["eyes"][side]
    center_x, center_y = eye["center_px"]
    x, y, depth, _ = max(eye["exposed_samples"],
                         key=lambda item: abs(center_x - item[0]) - .35 * abs(center_y - item[1]))
    prop = fixture_plane("U3 contrast prop | eye edge", view, x, y, depth - .16, 13, 16)
    graph = bpy.context.evaluated_depsgraph_get()
    blocked = sample(SCENE, graph, view, row, base["focus_distance_m"], base["fstop"], axis_start)
    remove_prop(prop)
    corner_baseline = near_shell(SCENE, bpy.context.evaluated_depsgraph_get(), view)
    prop = fixture_plane("U3 contrast prop | near corner", view, 1910, 12, .026, 12, 12)
    corner = near_shell(SCENE, bpy.context.evaluated_depsgraph_get(), view)
    remove_prop(prop)

    # Reflect the real camera across the fixed axis, holding the sampled body pose and optics.
    forward = (Vector(row["play_cap_position_m"]) - Vector(axis_start)).xy.normalized()
    perpendicular = Vector((-forward.y, forward.x, 0))
    position = view.world_from_camera.translation - 2 * base["action_side_fixed_m"] * perpendicular
    aim = view.world_from_camera @ Vector((0, 0, -base["focus_distance_m"]))
    crossed = View.build("U3 contrast camera | across axis", look_pose(position, aim), view.optics, FILM)
    crossed_distance = axis_distance(axis_start, row["play_cap_position_m"], crossed.world_from_camera.translation)
    return {"edge": {"frame": frame, "nearer_eye": side,
                     "base": compact(base)["eyes"][side], "mutant": compact(blocked)["eyes"][side],
                     "expected_eye": row["eyes"][side]["mesh"]},
            "corner": {"base": corner_baseline, "mutant": corner},
            "axis": {"frame": frame, "base_m": base["action_side_fixed_m"], "mutant_m": crossed_distance,
                     "view": crossed.to_record()}}


def main():
    mode, path = sys.argv[sys.argv.index("--") + 1:]
    axis_start = root_position(snapshot(1)[0])
    if mode == "geometry":
        row = run_geometry(axis_start)
    elif mode == "profile":
        row = run_geometry(axis_start, profile_only=True)
    elif mode == "contrasts":
        row = negative_geometry(axis_start)
    else:
        raise ValueError(f"unknown measurement {mode}")
    output = Path(path).resolve()
    if ROOT not in output.parents:
        raise ValueError("measurement path outside the lane")
    output.parent.mkdir(exist_ok=True, parents=True)
    pending = output.with_suffix(".pending")
    pending.write_text(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    pending.replace(output)


if __name__ == "__main__":
    main()
