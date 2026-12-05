# SPDX-License-Identifier: AGPL-3.0-only
"""Read evaluated image-space scene state and convert the cold EXR operands."""
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture import HERE, M, PREREG, R, RUN, START, prior
from denoise import convert_frame, read_pfm


def bind():
    doc = M.read(PREREG)
    first, last = doc["windows"]["clean"][0], doc["windows"]["event"][1]
    shot, _, _ = prior.binding()
    scene, _ = R.source(shot, prior.PILOT)
    return shot, scene, list(range(first, last + 1))


def animation(id_block):
    data = id_block.animation_data
    if data is None or data.action is None:
        return None
    return {"action": data.action.name, "channels": [
        {"path": curve.data_path, "axis": curve.array_index,
         "keys": [float(point.co.x) for point in curve.keyframe_points if 245 <= point.co.x <= 263]}
        for curve in data.action.fcurves
    ]}


def inspect(scene, frames):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    width, height = scene.render.resolution_x, scene.render.resolution_y
    rows = []
    objects = [obj for obj in scene.objects if not obj.hide_render]
    effects = ("FLUID", "PARTICLE_SYSTEM", "CLOTH", "DYNAMIC_PAINT", "OCEAN", "VOLUME_DISPLACE")
    materials = {mat for obj in objects for slot in obj.material_slots if (mat := slot.material)}
    shaders = {"EMISSION", "BSDF_PRINCIPLED", "VOLUME_PRINCIPLED", "VOLUME_SCATTER",
               "VOLUME_ABSORPTION", "BSDF_TRANSPARENT"}
    relevant = {"Color", "Strength", "Emission", "Emission Color", "Emission Strength",
                "Alpha", "Roughness", "Density", "Base Color"}

    def xyz(camera, point):
        co = world_to_camera_view(scene, camera, point)
        return [float(co.x * width), float((1 - co.y) * height), float(co.z)]

    for frame in frames:
        scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(depsgraph)
        dof = camera.data.dof
        focus = dof.focus_object
        focus_world = focus.evaluated_get(depsgraph).matrix_world.translation if focus else None
        angle = camera.matrix_world.to_quaternion()
        readings = {"name": camera.name, "world": list(camera.matrix_world.translation),
                    "quaternion": list(angle), "lens_mm": camera.data.lens,
                    "focus_m": dof.focus_distance,
                    "focus_object": focus.name if focus else None,
                    "focus_world": list(focus_world) if focus else None,
                    "focus_object_camera_depth": -(camera.matrix_world.inverted() @ focus_world).z if focus else None,
                    "dof": dof.use_dof, "fstop": dof.aperture_fstop,
                    "shift": [camera.data.shift_x, camera.data.shift_y]}
        observed = {}
        for obj in objects:
            evaluated = obj.evaluated_get(depsgraph)
            centre = xyz(camera, evaluated.matrix_world.translation)
            if evaluated.type == "LIGHT":
                readings.setdefault("lights", {})[obj.name] = {
                    "world": list(evaluated.matrix_world.translation), "energy": evaluated.data.energy,
                    "color": list(evaluated.data.color), "type": evaluated.data.type,
                }
            if evaluated.type == "ARMATURE":
                readings.setdefault("rig", {})[obj.name] = {
                    bone.name: xyz(camera, evaluated.matrix_world @ bone.head) for bone in evaluated.pose.bones
                }
            if evaluated.type not in {"MESH", "CURVE", "VOLUME"}:
                continue
            bounds = [xyz(camera, evaluated.matrix_world @ Vector(corner)) for corner in evaluated.bound_box]
            low, high = [min(point[0] for point in bounds), min(point[1] for point in bounds)], [
                max(point[0] for point in bounds), max(point[1] for point in bounds)
            ]
            if high[0] < 0 or high[1] < 0 or low[0] > width or low[1] > height or max(p[2] for p in bounds) < 0:
                continue
            keys = getattr(evaluated.data, "shape_keys", None)
            observed[obj.name] = {"origin_xyz": centre, "bbox_xyxy": low + high,
                                  "depth_range_m": [min(p[2] for p in bounds), max(p[2] for p in bounds)],
                                  "shape_values": {key.name: key.value for key in keys.key_blocks} if keys else {},
                                  "materials": [slot.material.name for slot in obj.material_slots if slot.material]}
        material_values = {}
        for material in sorted(materials, key=lambda mat: mat.name):
            if not material.use_nodes:
                continue
            material = material.evaluated_get(depsgraph)
            values = {}
            for node in material.node_tree.nodes:
                if node.type in shaders:
                    for socket in node.inputs:
                        if socket.name in relevant:
                            key = f"{node.name}.{socket.name}"
                            if socket.is_linked:
                                link = socket.links[0]
                                values[key] = {"source": link.from_node.name, "socket": link.from_socket.name}
                            else:
                                value = socket.default_value
                                values[key] = value if isinstance(value, (int, float)) else list(value)
                if node.type in {"VALUE", "RGB"}:
                    for socket in node.outputs:
                        value = socket.default_value
                        values[node.name] = value if isinstance(value, (int, float)) else list(value)
            if values:
                material_values[material.name] = values
        rows.append({"frame": frame, "camera": readings, "projected": observed, "materials": material_values})

    return {
        "scene": scene.name, "motion_blur": scene.render.use_motion_blur,
        "film_transparent": scene.render.film_transparent,
        "camera_markers": [{"frame": item.frame, "camera": item.camera.name}
                           for item in scene.timeline_markers if item.camera],
        "effects": {obj.name: [mod.type for mod in obj.modifiers if mod.show_render and mod.type in effects]
                    for obj in objects if obj.type == "VOLUME" or len(obj.particle_systems)
                    or any(mod.show_render and mod.type in effects for mod in obj.modifiers)},
        "world_volume_links": [link.from_node.name for node in scene.world.node_tree.nodes
                               if node.type == "OUTPUT_WORLD" for link in node.inputs["Volume"].links]
                               if scene.world and scene.world.use_nodes else [],
        "image_sequences": [{"name": img.name, "source": img.source} for img in bpy.data.images
                            if img.source in {"MOVIE", "SEQUENCE"}],
        "animation": {block.name_full: found for block in [*objects, *bpy.data.cameras,
                      *bpy.data.lights, *bpy.data.shape_keys, *(mat.node_tree for mat in materials if mat.use_nodes)]
                      if (found := animation(block))},
        "frames": rows,
    }


def check_orientation(bpy, source, width, height):
    import numpy as np
    stats = {}
    for kind in ("beauty", "albedo", "normal"):
        pfm = read_pfm(source / f"{kind}.pfm", width, height, M.require)
        exr = bpy.data.images.load(str(source / f"{kind}.exr"), check_existing=False)
        try:
            exr.colorspace_settings.name = "Non-Color"
            pixels = np.empty((height, width, 4), dtype=np.float32)
            exr.pixels.foreach_get(pixels.ravel())
            rgb = pixels[:, :, :3]
            stats[kind] = {"direct_max_abs": float(np.max(np.abs(pfm - rgb))),
                           "flipped_max_abs": float(np.max(np.abs(pfm - rgb[::-1])))}
        finally:
            bpy.data.images.remove(exr)
    return stats


def worker(job_path):
    import bpy
    from viewpoint.episode_local import episode_shot as retained

    job = M.read(job_path)
    scene_path = Path(job["scene"])
    M.require(bpy.app.background and M.digest(scene_path) == job["shot"]["source"]["scene_sha256"],
              "HOLD_EVIDENCE", "bound headless scene")
    scene = retained.open_scene(scene_path)
    width, height = job["shot"]["resolution"]
    if job["mode"] == "scene":
        record = inspect(scene, job["frames"])
    else:
        record = {"frames": {}}
        for entry in job["entries"]:
            folder, source = Path(entry["folder"]), Path(entry["source"])
            if entry["convert"]:
                folder.mkdir()
                for kind in ("beauty", "albedo", "normal"):
                    (folder / f"{kind}.exr").symlink_to(source / f"{kind}.exr")
                paths = convert_frame(bpy, folder, width, height, M.require, M.digest)["files"]
            else:
                folder = source
                paths = {f"{kind}.{ext}": M.digest(folder / f"{kind}.{ext}")
                         for kind in ("beauty", "albedo", "normal") for ext in ("exr", "pfm")}
            record["frames"].setdefault(entry["label"], {})[str(entry["frame"])] = {
                "files": paths, "orientation": check_orientation(bpy, folder, width, height)
            }
    M.write(job_path.parent / "data.json", record)


def launch(mode, entries=()):
    shot, scene, frames = bind()
    target = RUN / mode
    target.mkdir()
    job = target / "job.json"
    M.write(job, {"mode": mode, "shot": shot, "scene": str(scene), "frames": frames, "entries": list(entries)})
    started = time.time_ns()
    M.require(M.digest(PREREG) == M.read(START)["prereg_sha256"] and started > M.read(START)["started_ns"],
              "HOLD_PREREG", "study start seal")
    argv = R.launch.studio_retained_shot_argv(Path(__file__), job, "gate-det", shot["threads"])
    _, wall, rss, scope = R.invoke(argv, target, [HERE.parent, R.STUDIO_RUNTIME, R.QA, scene.parent],
                                   log=target / "blender.log")
    prior.atomic_once(target / "receipt.json", {
        "prereg_sha256": M.digest(PREREG), "start_sha256": M.digest(START), "started_ns": started,
        "worker_sha256": M.digest(Path(__file__)), "scene_sha256": M.digest(scene), "argv": argv,
        "wall_s": wall, "rss_kib": rss, "scope": scope,
        "files": {name: M.digest(target / name) for name in ("job.json", "data.json", "blender.log")},
    }, 0o444)


if __name__ == "__main__":
    if "--" in sys.argv:
        worker(Path(sys.argv[sys.argv.index("--") + 2]))
    else:
        launch("scene")
