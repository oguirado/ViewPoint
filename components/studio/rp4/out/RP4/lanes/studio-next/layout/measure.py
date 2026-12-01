"""Reopen layout_pkg.blend and render evidence with Cycles on the CPU (no GPU, no GL context).

modes (all after `--`):
  info                                   -> scene facts JSON on stdout
  masks  --out DIR --cams A,B [--frames 1,2]   ID composites + solo references at 1920x1080, geometry.json
  clay   --out DIR --cams A,B --frames ... --pct 50 --samples 48
  shadow --out DIR --cam A --frames ... --pct 50
"""
import hashlib
import json
import math
from pathlib import Path
import sys
import time

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

LEAF = Path(__file__).resolve().parent
sys.path.insert(0, str(LEAF))
import snlayout_model as M  # noqa: E402
from contact import cap_face, contact_clearance  # noqa: E402

GROUPS = {"hand": ("Glove {s}", "Glove {s} wrist", "Forearm {s}"), "cap": ("PLAY cap", "PLAY glyph", "PLAY housing"),
          "screen": ("CRT Screen",)}


def arg(name, default=None, cast=str):
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if name in argv:
        return cast(argv[argv.index(name) + 1])
    return default


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def no_gpu():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    return {"compute_device_type": prefs.compute_device_type, "scene_device": bpy.context.scene.cycles.device,
            "dev_dri_present": Path("/dev/dri").exists(), "dev_nvidia_present": any(Path("/dev").glob("nvidia*"))}


def settings(scene, width, height, samples, denoise, view):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = denoise
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    scene.cycles.filter_width = 0.01 if not denoise else 1.5
    scene.cycles.max_bounces = 0 if not denoise else 6
    scene.render.resolution_x, scene.render.resolution_y = M.W_PX, M.H_PX
    scene.render.resolution_percentage = round(100 * width / M.W_PX)
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    scene.render.dither_intensity = 0.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = view
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0


def swap(material_of):
    for obj in meshes():
        mat = material_of(obj)
        obj.data.materials.clear()
        obj.data.materials.append(mat)


def render(scene, path):
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def evaluated_points(obj, deps, *, triangles=False):
    evaluated = obj.evaluated_get(deps)
    mesh = evaluated.to_mesh()
    world = evaluated.matrix_world
    try:
        points = np.array([list(world @ v.co) for v in mesh.vertices])
        if not triangles:
            return points
        mesh.calc_loop_triangles()
        faces = np.array([tuple(tri.vertices) for tri in mesh.loop_triangles], dtype=int)
        return points, faces
    finally:
        evaluated.to_mesh_clear()


def evaluated_contact(scene, deps, side):
    axis = M.unit(M.CAP_AXIS)
    points, faces = evaluated_points(scene.objects["PLAY cap"], deps, triangles=True)
    glove = []
    for name in (f"Glove {side}", f"Glove {side} wrist"):
        vertices, indices = evaluated_points(scene.objects[name], deps, triangles=True)
        glove.append(vertices[indices])
    return contact_clearance(cap_face(points, faces, axis), np.concatenate(glove), axis)


def motion_digest(motion):
    encoded = json.dumps(motion, sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def face_centre(scene):
    cap = scene.objects["PLAY cap"]
    axis = M.CAP_AXIS
    points = evaluated_points(cap, bpy.context.evaluated_depsgraph_get())
    depths = points @ axis
    face = points[np.abs(depths - depths.min()) < 1e-6]
    if len(face) < 3:
        raise ValueError("evaluated_cap_front_face_missing")
    return face.mean(axis=0)


def stroke_probe(scene, cameras, motion):
    """Sample the evaluated front face at both beats, in world and camera space."""
    frames = {"rest": motion["contact"], "bottomed": motion["bottomed"]}
    points = {}
    projected = {camera.name: {} for camera in cameras}
    old_frame = scene.frame_current
    for beat, frame in frames.items():
        scene.frame_set(frame)
        points[beat] = face_centre(scene)
        deps = bpy.context.evaluated_depsgraph_get()
        for camera in cameras:
            uv = world_to_camera_view(scene, camera.evaluated_get(deps), Vector(points[beat]))
            if uv.z <= 0:
                raise ValueError(f"cap_face_behind_camera:{camera.name}:{frame}")
            projected[camera.name][beat] = [uv.x * M.W_PX, (1 - uv.y) * M.H_PX]
    scene.frame_set(old_frame)
    rest, pressed = points["rest"], points["bottomed"]
    delta = pressed - rest
    travel = float(delta @ M.CAP_AXIS)
    rows = {}
    for camera in cameras:
        evaluated = camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        pos = np.array(evaluated.matrix_world.translation)
        view = M.unit(pos - rest)
        visible = float(np.linalg.norm(delta - (delta @ view) * view))
        uv = projected[camera.name]
        horizontal = M.unit((pos[0] - 0.935, pos[1] - 0.311, 0.0))
        screen_width = abs(float(horizontal[1]))
        rows[camera.name] = {
            "source": "evaluated_PLAY_cap_front_face", "frames": frames,
            "world_m": {beat: point.tolist() for beat, point in points.items()}, "pixel_xy": uv,
            "stroke_travel_mm": round(travel * 1000, 3),
            "stroke_visible_mm": round(visible * 1000, 2),
            "stroke_projection_factor": round(visible / np.linalg.norm(delta), 4) if travel > 1e-6 else 0.0,
            "stroke_px": round(float(np.linalg.norm(np.subtract(uv["bottomed"], uv["rest"]))), 3),
            "screen_width_factor": round(screen_width, 4),
            "view_angle_off_cap_axis_deg": round(math.degrees(math.acos(min(abs(float(M.CAP_AXIS @ view)), 1.0))), 2),
            "azimuth_off_tv_normal_deg": round(math.degrees(math.acos(min(screen_width, 1.0))), 2),
        }
    return rows


def camera_facts(obj):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    matrix = evaluated.matrix_world
    data = evaluated.data
    return {"name": obj.name, "lens": data.lens, "sensor": data.sensor_width, "fit": data.sensor_fit,
            "location": [round(float(v), 6) for v in matrix.translation],
            "rotation_quaternion": [round(float(v), 8) for v in matrix.to_quaternion()],
            "rotation_euler_xyz": [round(float(v), 8) for v in matrix.to_euler("XYZ")],
            "forward": [round(float(v), 6) for v in (matrix.to_quaternion() @ Vector((0, 0, -1)))],
            "pos": [float(v) for v in matrix.translation],
            "rot": [[float(matrix[r][c]) for c in range(3)] for r in range(3)],
            "animated_object": bool(obj.animation_data and obj.animation_data.action),
            "animated_data": bool(obj.data.animation_data and obj.data.animation_data.action)}


def camera_scan(scene, cameras):
    """Check the evaluated world and projection matrices on every native shot frame."""
    render = scene.render
    old_frame, old_subframe = scene.frame_current, scene.frame_subframe
    rows, first = {}, {}
    try:
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            deps = bpy.context.evaluated_depsgraph_get()
            for obj in cameras:
                evaluated = obj.evaluated_get(deps)
                world = np.asarray(evaluated.matrix_world, dtype=float)
                projection = np.asarray(evaluated.calc_matrix_camera(
                    deps, x=render.resolution_x, y=render.resolution_y,
                    scale_x=render.pixel_aspect_x, scale_y=render.pixel_aspect_y), dtype=float)
                kind = evaluated.data.type
                if world.shape != (4, 4) or projection.shape != (4, 4) or not (
                        np.isfinite(world).all() and np.isfinite(projection).all()):
                    raise ValueError(f"camera_evaluation_invalid:{obj.name}:{frame}")
                if frame == scene.frame_start:
                    first[obj.name] = world, projection, kind
                    rows[obj.name] = camera_facts(obj) | {
                        "first_frame": frame, "last_frame": scene.frame_end, "samples": 0,
                        "first_changed_frame": None, "world_max_delta": 0.0, "projection_max_delta": 0.0,
                        "world_at_start": world.tolist(), "projection_at_start": projection.tolist(),
                    }
                base_world, base_projection, base_kind = first[obj.name]
                row = rows[obj.name]
                world_delta = float(np.max(np.abs(world - base_world)))
                projection_delta = float(np.max(np.abs(projection - base_projection)))
                row["world_max_delta"] = max(row["world_max_delta"], world_delta)
                row["projection_max_delta"] = max(row["projection_max_delta"], projection_delta)
                row["samples"] += 1
                if (world_delta or projection_delta or kind != base_kind) and row["first_changed_frame"] is None:
                    row["first_changed_frame"] = frame
    finally:
        scene.frame_set(old_frame, subframe=old_subframe)
    return rows


def plain(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "keys"):
        return {k: plain(value[k]) for k in value.keys()}
    return [plain(v) for v in value]


def mode_info():
    scene = bpy.context.scene
    cams = {o.name: camera_facts(o) for o in scene.objects if o.type == "CAMERA"}
    tri = sum(len(o.data.polygons) for o in meshes())
    info = {"blender": bpy.app.version_string, "gpu": no_gpu(), "frame_range": [scene.frame_start, scene.frame_end],
            "fps": scene.render.fps / scene.render.fps_base, "resolution": [scene.render.resolution_x, scene.render.resolution_y],
            "active_camera": scene.camera.name if scene.camera else None, "cameras": cams,
            "collections": {c.name: sorted(o.name for o in c.objects) for c in scene.collection.children},
            "objects": len(scene.objects), "triangles": tri,
            "keyed": sorted(o.name for o in meshes() if o.animation_data and o.animation_data.action),
            "markers": {m.name: m.frame for m in scene.timeline_markers},
            "contact_shadow_lights": {o.name: {"use_contact_shadow": getattr(o.data, "use_contact_shadow", None),
                                               "distance": getattr(o.data, "contact_shadow_distance", None)} for o in scene.objects if o.type == "LIGHT"},
            "eevee": {"use_gtao": getattr(scene.eevee, "use_gtao", None), "gtao_distance": getattr(scene.eevee, "gtao_distance", None)},
            "scene_props": {k: plain(scene[k]) for k in scene.keys() if k != "_RNA_UI" and k != "sn_motion"},
            "sn_motion": json.loads(scene["sn_motion"])}
    print("INFO_JSON " + json.dumps(info, default=plain))


def temporary_cameras(specs):
    """Create cameras from spec dicts (theta/elev/dist/lens/target or pos/euler/lens); never saved."""
    import sweep
    created = []
    for spec in specs:
        cam = sweep.camera_from_spec(spec)
        data = bpy.data.cameras.new(spec["name"])
        data.lens = spec["lens"]
        data.sensor_width = M.SENSOR_MM
        data.sensor_fit = "HORIZONTAL"
        data.clip_start, data.clip_end = 0.06, 60.0
        obj = bpy.data.objects.new(spec["name"], data)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = tuple(float(v) for v in cam["pos"])
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = Matrix([list(r) for r in cam["rot"]]).to_quaternion()
        created.append(obj)
    bpy.context.view_layer.update()
    return created


def mode_masks(out, cams, frames, specs=None):
    scene = bpy.context.scene
    out.mkdir(parents=True, exist_ok=True)
    if specs:
        cams = [o.name for o in temporary_cameras(specs)]
    settings(scene, M.W_PX, M.H_PX, 1, False, "Standard")
    world = scene.world
    background = world.node_tree.nodes["Background"]
    background.inputs["Strength"].default_value = 0.0
    swap(lambda o: bpy.data.materials[f"SN id {o['sn_part']}"])
    motion = json.loads(scene["sn_motion"])
    ordered = [motion[key] for key in ("antic_frame", "contact", "bottomed", "hold_end", "release", "settle")]
    if (not all(type(frame) is int for frame in ordered)
            or not (scene.frame_start <= ordered[0] < ordered[1] < ordered[2] <= ordered[3] < ordered[4] < ordered[5]
                    <= scene.frame_end)
            or any(not scene.frame_start <= frame <= scene.frame_end for frame in frames)):
        raise ValueError("motion_beats_out_of_order_or_bounds")
    side = motion["arm"]
    groups = {k: [n.format(s=side) for n in v] for k, v in GROUPS.items()}
    cameras = [scene.objects[name] for name in cams]
    log = {"mode": "masks", "schema": "rp4.sn-layout-masks/v3", "gpu": no_gpu(),
           "motion": motion, "motion_sha256": motion_digest(motion), "cameras": {}, "geometry": {},
           "stroke": stroke_probe(scene, cameras, motion), "frames": frames,
           "shot_frame_range": [scene.frame_start, scene.frame_end]}
    scans = camera_scan(scene, cameras)
    for cam_name in cams:
        scene.camera = bpy.data.objects[cam_name]
        cam_dir = out / cam_name
        cam_dir.mkdir(exist_ok=True)
        t0 = time.time()
        count = 0
        for frame in frames:
            scene.frame_set(frame)
            scene.camera = bpy.data.objects[cam_name]
            deps = bpy.context.evaluated_depsgraph_get()
            render(scene, cam_dir / f"{frame:03d}_composite.png")
            count += 1
            for group, names in groups.items():
                for obj in meshes():
                    obj.hide_render = obj.name not in names
                render(scene, cam_dir / f"{frame:03d}_ref_{group}.png")
                count += 1
            for obj in meshes():
                obj.hide_render = False
            # geometry facts from the evaluated scene
            robot = np.vstack([evaluated_points(o, deps) for o in meshes() if o["sn_part"] in ("body", "arm", "hand")])
            camera = scene.camera.evaluated_get(deps)
            uv = np.array([list(world_to_camera_view(scene, camera, Vector(p))) for p in robot])
            log["geometry"].setdefault(cam_name, {})[str(frame)] = evaluated_contact(scene, deps, side) | {
                "robot_bbox": [round(float(uv[:, 0].min() * M.W_PX), 1), round(float((1 - uv[:, 1].max()) * M.H_PX), 1),
                               round(float(uv[:, 0].max() * M.W_PX), 1), round(float((1 - uv[:, 1].min()) * M.H_PX), 1)],
                "robot_fully_in_front": bool((uv[:, 2] > 0).all())}
        log["cameras"][cam_name] = scans[cam_name] | {"renders": count, "seconds": round(time.time() - t0, 1)}
    (out / "masks_log.json").write_text(json.dumps(log, indent=1, sort_keys=True))
    print("MASKS_DONE " + json.dumps({k: v["seconds"] for k, v in log["cameras"].items()}))


def mode_clay(out, cams, frames, pct, samples):
    scene = bpy.context.scene
    out.mkdir(parents=True, exist_ok=True)
    settings(scene, M.W_PX * pct // 100, M.H_PX * pct // 100, samples, False, "AgX")
    log = {"mode": "clay", "gpu": no_gpu(), "samples": samples, "percent": pct, "frames": {}}
    for cam_name in cams:
        scene.camera = bpy.data.objects[cam_name]
        for frame in frames:
            t0 = time.time()
            scene.frame_set(frame)
            path = out / f"{cam_name}_{frame:03d}.png"
            render(scene, path)
            log["frames"][path.name] = round(time.time() - t0, 1)
            print("CLAY", path.name, log["frames"][path.name], flush=True)
    (out / "clay_log.json").write_text(json.dumps(log, indent=1, sort_keys=True))


def mode_shadow(out, cam, frames, pct):
    """Contact-shadow probes: full clay, robot hidden, bare room, and a floor-labelled ID image."""
    scene = bpy.context.scene
    out.mkdir(parents=True, exist_ok=True)
    scene.camera = bpy.data.objects[cam]
    scene_hash = hashlib.sha256(Path(bpy.data.filepath).read_bytes()).hexdigest()
    log = {"schema": "rp4.sn-layout-shadows/v1", "mode": "shadow", "gpu": no_gpu(),
           "blend_sha256": scene_hash, "camera": cam, "percent": pct, "frames": {}, "images": {},
           "camera_facts": camera_scan(scene, [scene.camera])[cam]}
    robot = [o for o in meshes() if o["sn_part"] in ("body", "arm", "hand")]
    for frame in frames:
        t0 = time.time()
        scene.frame_set(frame)
        scene.camera = bpy.data.objects[cam]
        settings(scene, M.W_PX * pct // 100, M.H_PX * pct // 100, 256, False, "AgX")
        render(scene, out / f"{frame:03d}_full.png")
        for o in robot:
            o.hide_render = True
        render(scene, out / f"{frame:03d}_norobot.png")
        for o in meshes():
            if o.name not in ("Floor", "Back wall", "Left wall", "Back skirting", "Left skirting"):
                o.hide_render = True
        render(scene, out / f"{frame:03d}_bare.png")
        for o in meshes():
            o.hide_render = False
        settings(scene, M.W_PX * pct // 100, M.H_PX * pct // 100, 1, False, "Standard")
        clay = {o.name: o.data.materials[0] for o in meshes()}
        background = scene.world.node_tree.nodes["Background"]
        strength = background.inputs["Strength"].default_value
        background.inputs["Strength"].default_value = 0.0
        swap(lambda o: bpy.data.materials[f"SN id {o['sn_part']}"])
        bpy.data.objects["Floor"].data.materials.clear()
        floor_mat = bpy.data.materials.get("SN id floor")
        if floor_mat is None:
            floor_mat = bpy.data.materials.new("SN id floor")
            floor_mat.use_nodes = True
            tree = floor_mat.node_tree
            tree.nodes.remove(tree.nodes["Principled BSDF"])
            node = tree.nodes.new("ShaderNodeEmission")
            node.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1.0)
            tree.links.new(node.outputs["Emission"], tree.nodes["Material Output"].inputs["Surface"])
        bpy.data.objects["Floor"].data.materials.append(floor_mat)
        render(scene, out / f"{frame:03d}_floormask.png")
        background.inputs["Strength"].default_value = strength
        for o in meshes():
            o.data.materials.clear()
            o.data.materials.append(clay[o.name])
        log["frames"][str(frame)] = round(time.time() - t0, 1)
        for suffix in ("full", "norobot", "bare", "floormask"):
            path = out / f"{frame:03d}_{suffix}.png"
            log["images"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        print("SHADOW", frame, log["frames"][str(frame)], flush=True)
    (out / "shadow_log.json").write_text(json.dumps(log, indent=1, sort_keys=True))


def main():
    mode = sys.argv[sys.argv.index("--") + 1]
    if mode == "info":
        mode_info()
    elif mode == "camera-scan":
        scene = bpy.context.scene
        cameras = [scene.objects[name] for name in arg("--cams").split(",")]
        print("CAMERA_SCAN_JSON " + json.dumps(camera_scan(scene, cameras), sort_keys=True))
    elif mode == "contact-probe":
        scene = bpy.context.scene
        motion = json.loads(scene["sn_motion"])
        scene.frame_set(motion["contact"])
        contact = evaluated_contact(scene, bpy.context.evaluated_depsgraph_get(), motion["arm"])
        print("CONTACT_JSON " + json.dumps(contact, sort_keys=True))
    elif mode == "masks":
        frames = [int(v) for v in (arg("--frames") or "").split(",") if v] or None
        if frames is None:
            motion = json.loads(bpy.context.scene["sn_motion"])
            frames = sorted(set(range(motion["antic_frame"] - 1, motion["contact"] + 1))
                            | {motion["bottomed"], motion["hold_end"], motion["release"], motion["release"] + 3, motion["settle"]})
        specs = None
        if arg("--specs"):
            specs = json.loads(Path(arg("--specs")).read_text())
        mode_masks(Path(arg("--out")).resolve(), (arg("--cams") or "").split(","), frames, specs)
    elif mode == "clay":
        mode_clay(Path(arg("--out")).resolve(), arg("--cams").split(","),
                  [int(v) for v in arg("--frames").split(",")], int(arg("--pct", "50")), int(arg("--samples", "256")))
    elif mode == "shadow":
        mode_shadow(Path(arg("--out")).resolve(), arg("--cam"), [int(v) for v in arg("--frames").split(",")], int(arg("--pct", "50")))


if __name__ == "__main__":
    main()
