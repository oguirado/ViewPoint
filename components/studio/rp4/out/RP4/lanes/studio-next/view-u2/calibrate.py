"""Exercise live cameras and render independently positioned calibration targets."""
from dataclasses import asdict, replace
import json
from math import cos, degrees, dist, pi, sin
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Quaternion, Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from view import (EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M,
                  OBLIQUE_CAMERA, OBLIQUE_LENS_MM, U1, Optics, Raster, View,
                  Unresolved, capture, eye_pose, look_pose, study_camera)
from rig_contract import ARMATURE, EYES, HEAD
from render_study import STUDY_FILM, checkpoint, sha
from render_take import software_renderer

SHOT_FRAMES = (29, 174, 214, 228, 266)
SEEK_FRAMES = (193, 55, 160, 231, 174, 1, 200, 161, 240, 203, 222, 288)
MARKERS = (
    (.274, .296, .64, (1, 0, 0)),
    (.479, .314, 1.27, (0, 1, 0)),
    (.681, .279, 2.28, (0, 0, 1)),
    (.311, .624, 1.83, (0, 1, 1)),
    (.543, .674, 2.89, (1, 0, 1)),
    (.723, .574, 3.71, (1, 1, 0)),
)
MOUNT_TOL = 1e-5
SEEK_TOL = 1e-6


def scene_cameras(scene):
    cameras = [marker.camera for marker in sorted(scene.timeline_markers, key=lambda m: m.frame)
               if marker.camera]
    if len(cameras) != len(SHOT_FRAMES) or len(set(cameras)) != len(SHOT_FRAMES):
        raise ValueError("expected five unique shot cameras")
    return cameras


def setup(scene):
    originals = scene_cameras(scene)
    eye = study_camera(scene, EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M)
    oblique = study_camera(scene, OBLIQUE_CAMERA, OBLIQUE_LENS_MM, .04)
    return originals, eye, oblique


def evaluation(scene, frame, originals, eye, oblique):
    return capture(scene, frame, originals, eye=eye, oblique=oblique,
                   hero_raster=Raster.from_scene(scene), study_raster=STUDY_FILM)


def max_delta(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return float("inf")
        return max((max_delta(a[k], b[k]) for k in a), default=0)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return float("inf")
        return max((max_delta(u, v) for u, v in zip(a, b)), default=0)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b)
    return 0 if a == b else float("inf")


def poses(mode, out):
    scene = bpy.context.scene
    originals, eye, oblique = setup(scene)
    test_frame = 174
    before, views = evaluation(scene, test_frame, originals, eye, oblique)
    eye_before = views[eye.name].world_from_camera
    graph = bpy.context.evaluated_depsgraph_get()
    rig = scene.objects[ARMATURE]
    evaluated = rig.evaluated_get(graph)
    head_before = evaluated.matrix_world @ evaluated.pose.bones[HEAD].matrix
    frozen_head_mount = head_before.inverted() @ eye_before
    eye_joint = rig.pose.bones[EYES["Right"][0]]
    if eye_joint.rotation_mode != "QUATERNION":
        raise ValueError("eye perturbation needs a quaternion pose")
    eye_joint.rotation_quaternion = eye_joint.rotation_quaternion @ Quaternion((0, 0, 1), .19)
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = rig.evaluated_get(graph)
    head_after = evaluated.matrix_world @ evaluated.pose.bones[HEAD].matrix
    # Read the driven optical axis directly from the evaluated joint.
    joint = evaluated.matrix_world @ evaluated.pose.bones[eye_joint.name].matrix
    axis = (joint.to_3x3() @ Vector((0, 1, 0))).normalized()
    expected_origin = joint.translation + .007 * axis
    if mode == "negative":
        eye.matrix_world = head_after @ frozen_head_mount
    else:
        eye.matrix_world = eye_pose(scene, graph)
    graph.update()
    actual = View.from_object(eye, graph, STUDY_FILM).world_from_camera
    actual_axis = (actual.to_3x3() @ Vector((0, 0, -1))).normalized()
    mount = {
        "frame": test_frame,
        "mount": eye.name, "intended_bone": eye_joint.name,
        "tested_parent": HEAD if mode == "negative" else eye_joint.name,
        "origin_error_m": (actual.translation - expected_origin).length,
        "forward_vector_error": (actual_axis - axis).length,
        "head_matrix_delta": max_delta(list(map(list, head_before)), list(map(list, head_after))),
        "ocular_motion_deg": degrees(Vector(before["eyes"]["Right"]["axis_world"]).angle(axis)),
    }
    mount["accepted"] = max(mount["origin_error_m"], mount["forward_vector_error"]) < MOUNT_TOL
    if mount["head_matrix_delta"] > SEEK_TOL or mount["ocular_motion_deg"] < 5:
        raise ValueError("eye-only negative contrast is invalid")

    source_path = bpy.data.filepath
    bpy.ops.wm.open_mainfile(filepath=source_path, load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    originals, eye, oblique = setup(scene)
    sequential = {}
    snapshot_path = out / "snapshots.jsonl"
    with snapshot_path.open("w", encoding="utf-8") as records:
        for frame in range(scene.frame_start, scene.frame_end + 1):
            row, _ = evaluation(scene, frame, originals, eye, oblique)
            if frame in (*SEEK_FRAMES, 159):
                sequential[frame] = row
            records.write(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    bpy.ops.wm.open_mainfile(filepath=source_path, load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    originals, eye, oblique = setup(scene)
    seeks = []
    for frame in SEEK_FRAMES:
        sought, _ = evaluation(scene, frame, originals, eye, oblique)
        compare = sought
        source_frame = frame
        if mode == "negative" and frame == 160:
            source_frame = frame - 1
            previous = sequential[source_frame]
            compare = {**sought, "world_from_bone": previous["world_from_bone"],
                       "eyes": previous["eyes"], "views": previous["views"]}
        delta = max_delta(sequential[frame], compare)
        seeks.append(dict(frame=frame, pose_source_frame=source_frame,
                          max_component_delta=delta, accepted=delta <= SEEK_TOL))
    return mount, seeks, scene, originals, eye, oblique


def camera_declarations(scene, originals, eye, oblique):
    film = Raster(640, 448)
    cropped = Raster(640, 448, 1, 1.25, (80, 56, 560, 392))
    portrait = Raster(448, 640, 1, 1, (56, 80, 392, 560))
    cases = []
    for frame, camera in zip(SHOT_FRAMES, originals):
        evaluation(scene, frame, originals, eye, oblique)
        graph = bpy.context.evaluated_depsgraph_get()
        obj = camera.evaluated_get(graph)
        cases.append((camera.name, frame, obj.matrix_world.copy(), Optics.from_camera(obj.data), film))
    evaluation(scene, 174, originals, eye, oblique)
    graph = bpy.context.evaluated_depsgraph_get()
    for camera, raster in ((eye, STUDY_FILM), (oblique, STUDY_FILM)):
        obj = camera.evaluated_get(graph)
        cases.append((camera.name, 174, obj.matrix_world.copy(), Optics.from_camera(obj.data), raster))
    free = look_pose((2.18, -.63, 1.42), (-.26, .51, .92))
    base = Optics.from_camera(oblique.data)
    roll = Quaternion((0, 0, 1), .39).to_matrix().to_4x4()
    cases += [
        ("Free / shifted vertical fit + crop", None, free @ roll,
         replace(base, lens_mm=40, sensor_fit="VERTICAL", sensor_width_mm=37, sensor_height_mm=23,
                 shift_x=.143, shift_y=-.081), cropped),
        ("Free / shifted horizontal fit + crop", None, free,
         replace(base, lens_mm=32, sensor_fit="HORIZONTAL", shift_x=-.073, shift_y=.119), cropped),
        ("Free / shifted portrait AUTO + crop", None, free,
         replace(base, lens_mm=34, sensor_fit="AUTO", shift_x=.094, shift_y=.065), portrait),
    ]
    return cases


def add_disc(scene, cam, local_point, radius, rgb, marker_id):
    count = 64
    vertices = [(local_point.x + radius * cos(2 * pi * i / count),
                 local_point.y + radius * sin(2 * pi * i / count), local_point.z) for i in range(count)]
    mesh = bpy.data.meshes.new(f"fiducial {marker_id}")
    mesh.from_pydata(vertices, [], [tuple(range(count))])
    material = bpy.data.materials.new(f"fiducial {marker_id} emission")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    glow = nodes.new("ShaderNodeEmission")
    glow.inputs["Color"].default_value = (*rgb, 1)
    output = nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(glow.outputs[0], output.inputs["Surface"])
    mesh.materials.append(material)
    obj = bpy.data.objects.new(mesh.name, mesh)
    scene.collection.objects.link(obj)
    obj.matrix_world = cam.matrix_world


def measure_raster(path, view, markers):
    """Find fiducial centroids from actual render pixels, then use the View inverse."""
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = tuple(image.size)
    if (width, height) != view.raster.size or image.channels != 4:
        raise ValueError(f"rendered fixture raster mismatch: {path.name}")
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    rgba = pixels.reshape((height, width, 4))[::-1]
    colors = rgba[:, :, :3] > .5
    alpha = rgba[:, :, 3]
    for marker in markers:
        selected = (alpha > .05) & np.all(colors == marker["color_rgb"], axis=2)
        y, x = np.nonzero(selected)
        weights = alpha[selected]
        if len(weights) < 50:
            raise RuntimeError(f"missing marker {marker['id']} in {path.name}")
        observed = (float(np.average(x + .5, weights=weights)),
                    float(np.average(y + .5, weights=weights)))
        ray = view.ray(observed)
        if isinstance(ray, Unresolved):
            raise RuntimeError(ray.reason)
        offset = Vector(marker["world_m"]) - ray.origin
        marker.update(observed_px=observed, marker_pixel_count=len(weights),
                      reprojection_error_px=dist(marker["predicted_px"], observed),
                      inverse_ray_distance_mm=1000 * offset.cross(ray.direction).length,
                      inverse_ray_parameter_m=offset.dot(ray.direction))


def make_fixture(host_scene, index, case, mode, out):
    checkpoint()
    name, frame, pose, optics, film = case
    case_id = f"fixture-{index:02d}"
    scene = bpy.data.scenes.new(case_id)
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 12
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = film.width, film.height
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x, scene.render.pixel_aspect_y = film.pixel_aspect_x, film.pixel_aspect_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    if film.crop:
        x0, y0, x1, y1 = film.bounds
        scene.render.use_border = scene.render.use_crop_to_border = True
        scene.render.border_min_x, scene.render.border_max_x = x0 / film.width, x1 / film.width
        scene.render.border_min_y, scene.render.border_max_y = (film.height - y1) / film.height, (film.height - y0) / film.height
    cam = study_camera(scene, case_id, optics.lens_mm, optics.near_m)
    cam.matrix_world = pose.normalized()
    d = cam.data
    d.clip_end = optics.far_m
    d.shift_x, d.shift_y = optics.shift_x, optics.shift_y
    d.sensor_width, d.sensor_height = optics.sensor_width_mm, optics.sensor_height_mm
    d.sensor_fit = optics.sensor_fit
    scene.camera = cam
    bpy.context.window.scene = scene
    graph = bpy.context.evaluated_depsgraph_get()
    actual_blender_projection = cam.calc_matrix_camera(graph, x=film.width, y=film.height,
                           scale_x=film.pixel_aspect_x, scale_y=film.pixel_aspect_y)
    # Fixture centers are authored on Blender's independent live framing planes.
    corners = [corner / -corner.z for corner in d.view_frame(scene=scene)]
    left, right = min(c.x for c in corners), max(c.x for c in corners)
    bottom, top = min(c.y for c in corners), max(c.y for c in corners)
    normal = View.from_object(cam, graph, film)
    wrong = mode == "negative" and optics.sensor_fit == "VERTICAL"
    selected = View.build(name, pose, replace(optics, sensor_fit="HORIZONTAL"), film) if wrong else normal
    markers = []
    for marker_id, (rx, ry, z, rgb) in enumerate(MARKERS, 1):
        local = Vector((z * (left + rx * (right - left)), z * (top - ry * (top - bottom)), -z))
        world = cam.matrix_world @ local
        add_disc(scene, cam, local, z * (right - left) * (12 / film.width), rgb, marker_id)
        pixel = selected.project(world)
        if pixel.status not in ("in_frame", "outside_crop"):
            raise ValueError(f"{name} cannot project marker {marker_id}: {pixel.status}")
        markers.append(dict(id=marker_id, color_rgb=rgb, world_m=list(world),
                            predicted_px=pixel.pixel, predicted_status=pixel.status,
                            camera_depth_m=pixel.depth_m))
    center = normal.world_from_camera @ Vector((0, 0, -1))
    center_ray = normal.ray(normal.project(center).pixel)
    depth_tests = {
        "behind": normal.project(normal.world_from_camera @ Vector((0, 0, 1))).status,
        "near": normal.project(normal.world_from_camera @ Vector((0, 0, -optics.near_m * .5))).status,
        "far": normal.project(normal.world_from_camera @ Vector((0, 0, -optics.far_m * 2))).status,
        "outside_crop": normal.project(normal.world_from_camera @ Vector((10, 0, -1))).status,
        "sampled_depth": normal.project(center, surface_depth_m=.5).status,
        "edge_ray": normal.ray((film.size[0], 0)).status,
        "center_ray_dot": (center - center_ray.origin).normalized().dot(center_ray.direction),
    }
    panorama = View.build("unsupported control", pose, replace(optics, type="PANO"), film)
    if not isinstance(panorama, Unresolved):
        raise RuntimeError("unsupported panoramic optics should be unresolved")
    scene.render.filepath = str(out / f"{case_id}.png")
    bpy.ops.render.render(write_still=True, scene=scene.name)
    renderer = software_renderer()
    measure_raster(Path(scene.render.filepath), selected, markers)
    bpy.context.window.scene = host_scene
    bpy.data.scenes.remove(scene)
    return dict(id=case_id, name=name, frame=frame, optics=asdict(optics),
                tested_sensor_fit=selected.optics.sensor_fit, png=f"{case_id}.png",
                png_sha256=sha(out / f"{case_id}.png"), renderer=renderer, markers=markers,
                view=selected.to_record(), blender_projection_delta=max_delta(
                    list(map(list, selected.projection_matrix)), list(map(list, actual_blender_projection))),
                depth_tests=depth_tests, unsupported_optics=asdict(panorama))


def main():
    mode, dest = sys.argv[sys.argv.index("--") + 1:]
    out = Path(dest).resolve()
    if ROOT not in out.parents or mode not in ("positive", "negative"):
        raise ValueError("invalid mode or output outside the lane")
    out.mkdir(parents=True, exist_ok=True)
    mount, seeks, scene, originals, eye, oblique = poses(mode, out)
    fixtures = [make_fixture(scene, i, case, mode, out) for i, case in enumerate(
                camera_declarations(scene, originals, eye, oblique), 1)]
    data = {"mode": mode, "scene_sha256": sha(U1 / "take.blend"),
            "mount": mount, "seek": seeks, "fixtures": fixtures,
            "mount_tolerance": MOUNT_TOL, "seek_tolerance": SEEK_TOL,
            "snapshots_sha256": sha(out / "snapshots.jsonl")}
    (out / "calibration-source.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
