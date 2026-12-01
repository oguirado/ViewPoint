"""Blender-only side script: bpy and standard library, no host package imports."""
import base64
from decimal import Decimal, ROUND_HALF_EVEN
import json
import math
import os
import sys


def quantise(value, scale):
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("nonfinite_state")
    return int((number * scale).to_integral_value(rounding=ROUND_HALF_EVEN))


def scene_state(bpy, paths=None):
    from mathutils import Vector
    from bpy_extras.object_utils import world_to_camera_view
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    names = None
    if paths is not None:
        names = set(path_parts(p)[1] for p in paths if len(path_parts(p)) > 1 and path_parts(p)[0] == "objects")
    objects = {}
    for obj in sorted(scene.objects, key=lambda o: o.name):
        if names is not None and obj.name not in names:
            continue
        evaluated = obj.evaluated_get(depsgraph)
        location, rotation, scale = evaluated.matrix_world.decompose()
        row = {"type": obj.type,
            "location_um": [quantise(v, 1000000) for v in obj.location],
            "rotation_mdeg": [quantise(Decimal(str(v)) * 180 / Decimal(str(math.pi)), 1000) for v in obj.rotation_euler],
            "scale_ppm": [quantise(v, 1000000) for v in obj.scale],
            "hide_render": int(obj.hide_render),
            "parent": obj.parent.name if obj.parent else "", "parent_type": obj.parent_type,
            "parent_bone": obj.parent_bone,
            "world_location_um": [quantise(v, 1000000) for v in location],
            "world_rotation_mdeg": [quantise(math.degrees(v), 1000) for v in rotation.to_euler()],
            "world_scale_ppm": [quantise(v, 1000000) for v in scale]}
        if obj.type == "ARMATURE":
            row["bones"] = {bone.name: {
                "head_world_um": [quantise(v, 1000000) for v in evaluated.matrix_world @ bone.head],
                "tail_world_um": [quantise(v, 1000000) for v in evaluated.matrix_world @ bone.tail]}
                for bone in evaluated.pose.bones}
        bbox = None
        if obj.type == "MESH":
            mesh = evaluated.to_mesh()
            try:
                points = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices]
                if points:
                    low = [min(v[i] for v in points) for i in range(3)]
                    high = [max(v[i] for v in points) for i in range(3)]
                    row["world_bbox_min_um"] = [quantise(v, 1000000) for v in low]
                    row["world_bbox_max_um"] = [quantise(v, 1000000) for v in high]
                    bbox = [Vector((x, y, z)) for x in (low[0], high[0])
                            for y in (low[1], high[1]) for z in (low[2], high[2])]
            finally:
                evaluated.to_mesh_clear()
        elif hasattr(evaluated, "bound_box") and any(tuple(v) != (-1, -1, -1) for v in evaluated.bound_box):
            bbox = [evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box]
        if bbox and scene.camera:
            projected = [world_to_camera_view(scene, scene.camera, point) for point in bbox]
            visible = [point for point in projected if point.z > 0]
            row["view_depth_um"] = quantise(sum(p.z for p in projected) / len(projected), 1000000)
            row["view_ppm"] = projected_fraction(visible)
        objects[obj.name] = row
    return {"frame_current": scene.frame_current, "objects": objects}


def projected_fraction(points):
    if not points:
        return 0
    left, right = min(p.x for p in points), max(p.x for p in points)
    bottom, top = min(p.y for p in points), max(p.y for p in points)
    area = (right-left) * (top-bottom)
    clipped = max(0, min(1, right)-max(0, left)) * max(0, min(1, top)-max(0, bottom))
    return min(1000000, max(0, quantise(clipped / area, 1000000))) if area > 0 else 0


def path_parts(path):
    return ([p.replace("~1", "/").replace("~0", "~") for p in path[1:].split("/")]
            if path.startswith("/") else path.split("."))


def lookup(state, path):
    for key in path_parts(path):
        if type(state) is list:
            if not key.isascii() or not key.isdigit() or str(int(key)) != key:
                raise ValueError("noncanonical_list_index:" + key)
            state = state[int(key)]
        else:
            state = state[key]
    return state


def apply(bpy, action):
    if type(action) is dict and action.get("op") == "set_frame":
        if set(action) != {"op", "frame"} or type(action["frame"]) is not int:
            raise ValueError("invalid_set_frame")
        bpy.context.scene.frame_set(action["frame"])
        bpy.context.view_layer.update()
        return
    if type(action) is not dict or action.get("op") not in ("set_location", "set_rotation", "set_scale", "hide"):
        raise ValueError("unsupported_action")
    obj = bpy.data.objects.get(action.get("object", ""))
    if obj is None:
        raise ValueError("object_not_found")
    field = {"set_location": "value_um", "set_rotation": "value_mdeg",
             "set_scale": "value_ppm", "hide": "value"}[action["op"]]
    if set(action) != {"op", "object", field}:
        raise ValueError("invalid_blender_action_fields")
    value = action.get(field)
    if action["op"] == "hide":
        if type(value) is not int or value not in (0, 1):
            raise ValueError("hide_requires_zero_one")
        obj.hide_render = bool(value)
    else:
        if type(value) is not list or len(value) != 3 or not all(type(v) is int for v in value):
            raise ValueError("transform_requires_integer_vector")
        value = ([math.radians(v / 1000) for v in value] if action["op"] == "set_rotation"
                 else [v / 1000000 for v in value])
        attr = {"set_location": "location", "set_rotation": "rotation_euler", "set_scale": "scale"}[action["op"]]
        setattr(obj, attr, value)
    bpy.context.view_layer.update()


def ensure_camera(bpy, scene):
    """Preserve a source scene's camera; configure only our fallback."""
    if scene.camera is None:
        camera = bpy.data.objects.new("VQA3D_Camera", bpy.data.cameras.new("VQA3D_Camera"))
        scene.collection.objects.link(camera)
        scene.camera = camera
        camera.location = (5, -7, 5)
        camera.rotation_euler = (math.radians(60), 0, math.radians(35))
        camera.data.type = "ORTHO"
        camera.data.ortho_scale = 8


def enum_ids(owner, key):
    # RNA static lists can be empty for dynamic enums; invalid assignment exposes
    # Blender's context-dependent list without relying on a hardcoded catalogue.
    import ast
    try:
        setattr(owner, key, "__VQA3D_INVALID_ENUM__")
    except (TypeError, ValueError) as exc:
        message = str(exc)
        if "not found in" in message:
            tail = message.split("not found in", 1)[1].strip()
            try:
                return list(ast.literal_eval(tail))
            except (ValueError, SyntaxError):
                pass
    return [item.identifier for item in owner.bl_rna.properties[key].enum_items]


def render_capabilities(bpy):
    scene = bpy.context.scene
    engines = enum_ids(scene.render, "engine")
    transforms = enum_ids(scene.view_settings, "view_transform")
    looks = {}
    original = scene.view_settings.view_transform
    for transform in transforms:
        scene.view_settings.view_transform = transform
        looks[transform] = enum_ids(scene.view_settings, "look")
    scene.view_settings.view_transform = original
    devices, denoisers = {}, []
    addon = bpy.context.preferences.addons.get("cycles")
    if addon:
        prefs = addon.preferences
        for device_type in enum_ids(prefs, "compute_device_type"):
            try:
                prefs.compute_device_type = device_type
                prefs.refresh_devices()
                for device in prefs.devices:
                    devices.setdefault(device.type, [])
                    if device.name not in devices[device.type]:
                        devices[device.type].append(device.name)
            except Exception:
                continue
        denoisers = enum_ids(scene.cycles, "denoiser")
    return {"engines": engines, "cycles_devices": devices, "denoisers": denoisers,
            "view_transforms": transforms, "looks": looks}


def gpu_probe(bpy):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 8
    prefs = bpy.context.preferences.addons["cycles"].preferences
    selected = None
    for device_type in enum_ids(prefs, "compute_device_type"):
        if device_type == "NONE":
            continue
        try:
            prefs.compute_device_type = device_type
            prefs.refresh_devices()
            if any(d.type != "CPU" for d in prefs.devices):
                selected = device_type
                break
        except Exception:
            continue
    if selected is None:
        raise RuntimeError("no_cycles_gpu_device")
    for device in prefs.devices:
        device.use = device.type != "CPU"
    bpy.ops.render.render()
    return True


def main():
    import bpy
    request_path, response_path = sys.argv[sys.argv.index("--") + 1:]
    with open(request_path, encoding="utf-8") as stream:
        request = json.load(stream)
    scene = bpy.context.scene
    mode = request["mode"]
    if mode == "init":
        # Saved on the scratch scene, so reopening cannot relabel fallback as scene.
        scene["vqa3d_camera_source"] = "scene" if scene.camera else "fallback"
        ensure_camera(bpy, scene)
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = request["width"]
    scene.render.resolution_y = request["height"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_file_extension = False
    scene.render.film_transparent = False
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "OBJECT"
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    if mode == "act":
        apply(bpy, request["action"])
    if mode in ("init", "act"):
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath)
    result = {"ok": True, "runtime_version": bpy.app.version_string,
              "camera_source": scene.get("vqa3d_camera_source", "scene") if scene.camera else "none",
              "camera_name": scene.camera.name if scene.camera else ""}
    if mode == "sample":
        frames, paths = request["frames"], request["paths"]
        if not 1 <= len(frames) <= 2000 or any(type(f) is not int for f in frames):
            raise ValueError("invalid_sample_frames")
        result["samples"] = {}
        for frame in frames:
            scene.frame_set(frame)
            state = scene_state(bpy, paths)
            result["samples"][str(frame)] = {path: lookup(state, path) for path in paths}
    elif mode == "render_caps":
        result["render_capabilities"] = render_capabilities(bpy)
    elif mode == "gpu_probe":
        result["gpu_render_ok"] = gpu_probe(bpy)
    elif mode != "capture":
        result["state"] = scene_state(bpy)
    if mode == "capture":
        bpy.ops.render.render()
        # save_render writes into an anonymous RAM file: no PNG disk artifact.
        fd = os.memfd_create("vqa3d-frame.png")
        try:
            bpy.data.images["Render Result"].save_render("/proc/self/fd/" + str(fd), scene=scene)
            os.lseek(fd, 0, os.SEEK_SET)
            with os.fdopen(os.dup(fd), "rb") as stream:
                result["frame_png_base64"] = base64.b64encode(stream.read()).decode("ascii")
        finally:
            os.close(fd)
        # Read evaluated geometry after Workbench has finished consuming the
        # depsgraph; avoid clearing temporary evaluated meshes before rendering.
        result["state"] = scene_state(bpy)
    with open(response_path, "w", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
