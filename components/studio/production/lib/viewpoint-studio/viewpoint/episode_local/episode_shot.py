# SPDX-License-Identifier: AGPL-3.0-only
"""Blender-side episode adapter: bind the native scene, selected clip and camera, render and reopen."""
import math
import json
import os
import signal
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from viewpoint.episode_local import common as C
from viewpoint.episode_local import gpu, host, reopen

SCHEMA = "viewpoint.episode-shot/v1"
TRANSFORM_TOLERANCE = 1e-5
STAMPS = ("use_stamp", "use_stamp_date", "use_stamp_time", "use_stamp_render_time", "use_stamp_frame",
          "use_stamp_frame_range", "use_stamp_memory", "use_stamp_hostname", "use_stamp_camera", "use_stamp_lens",
          "use_stamp_scene_time", "use_stamp_marker", "use_stamp_filename", "use_stamp_note",
          "use_stamp_sequencer_strip", "use_stamp_labels")


def close(actual, expected):
    return all(abs(left - right) <= TRANSFORM_TOLERANCE for left, right in zip(actual, expected, strict=True))


def bind_camera(scene, camera, activate):
    """Check the declared camera against native data before setting or reading the active camera."""
    obj = scene.objects.get(camera["name"])
    C.require(obj is not None and obj.type == "CAMERA", "camera_binding_mismatch")
    aimed = (Vector(camera["target_m"]) - Vector(camera["location_m"])).to_track_quat("-Z", "Y").to_euler()
    C.require(obj.parent is None and not obj.constraints and obj.animation_data is None
              and obj.data.animation_data is None and obj.data.type == "PERSP"
              and obj.data.sensor_fit == "AUTO" and obj.data.shift_x == obj.data.shift_y == 0
              and close(obj.location, camera["location_m"]) and close(obj.rotation_euler, aimed)
              and obj.data.lens == camera["lens_mm"] and obj.data.sensor_width == camera["sensor_width_mm"],
              "camera_binding_mismatch")
    if activate:
        scene.camera = obj
    C.require(scene.camera is obj, "camera_binding_mismatch")
    return {"name": obj.name, "lens_mm": obj.data.lens, "sensor_width_mm": obj.data.sensor_width,
            "location_m": list(obj.location), "rotation_euler_rad": list(obj.rotation_euler)}


def apply_clip(scene, clip):
    actor = scene.objects.get(clip["actor"])
    signal_obj = scene.objects.get(clip["signal"])
    C.require(actor is not None and signal_obj is not None, "clip_binding_mismatch")
    for obj in (actor, signal_obj):
        obj.animation_data_clear()
    for key in clip["keys"]:
        actor.location = key["location"]
        actor.keyframe_insert(data_path="location", frame=key["frame"])
        signal_obj.hide_render = not key["signal_on"]
        signal_obj.keyframe_insert(data_path="hide_render", frame=key["frame"])
    actor.animation_data.action.name = clip["name"]
    signal_obj.animation_data.action.name = clip["name"] + "-signal"
    for curve in actor.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"


def read_clip(scene, clip):
    actor = scene.objects[clip["actor"]]
    signal_obj = scene.objects[clip["signal"]]
    action = actor.animation_data.action
    C.require(action.name == clip["name"] and signal_obj.animation_data.action.name == clip["name"] + "-signal"
              and not actor.animation_data.nla_tracks and not signal_obj.animation_data.nla_tracks,
              "clip_binding_mismatch")
    C.require(close(action.frame_range, [clip["keys"][0]["frame"], clip["keys"][-1]["frame"]]),
              "clip_binding_mismatch")
    for key in clip["keys"]:
        scene.frame_set(key["frame"])
        C.require(close(actor.location, key["location"]) and signal_obj.hide_render != key["signal_on"],
                  "clip_binding_mismatch")
    return {"name": action.name, "range": list(action.frame_range), "fcurves": len(action.fcurves)}


def open_scene(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    C.require(not bpy.data.libraries and all(image.packed_file or image.source in {"GENERATED", "VIEWER"}
                                           for image in bpy.data.images if image.name != "Render Result"),
              "external_scene_dependencies")
    return bpy.context.scene


def render_settings(scene, settings):
    render = scene.render
    render.engine = "BLENDER_WORKBENCH"
    scene.display.render_aa = "OFF"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_cavity = True
    scene.display.shading.show_shadows = True
    scene.display.shading.background_type = "WORLD"
    render.resolution_x, render.resolution_y = settings["pixels"]
    render.resolution_percentage = 100
    render.fps, render.fps_base = settings["fps"], 1
    render.threads_mode, render.threads = "FIXED", 2
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    for name in STAMPS:
        if hasattr(render, name):
            setattr(render, name, False)
    render.filepath = "//"
    scene.frame_start, scene.frame_end = settings["source"]


def render_frame(scene, frame, target, renderer=None):
    if renderer is not None:
        return renderer.render(frame, target) | {"file": target.name, "sha256": C.sha_file(target)}
    scene.frame_set(frame)
    scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)
    return {"frame": frame, "file": target.name, "sha256": C.sha_file(target)}


def run(settings, work):
    where = Path(settings["artifact_root"])
    shot = settings["shot"]
    mode = settings["mode"]
    camera = C.load(C.pin(where, shot["camera"], "camera_substitution"))
    clip = C.load(C.pin(where, shot["clip"], "clip_substitution"))
    production = settings.get("profile") == "prod-gpu"
    options = settings.get("gpu", {})
    receipt = {"schema": SCHEMA, "status": "PASS", "mode": mode, "shot": shot["id"],
               "binding_sha256": settings["binding_sha256"], "blender": bpy.app.version_string,
               "engine": "BLENDER_WORKBENCH",
               "input_pins": {name: shot[name] for name in ("scene", "clip", "camera")},
               "pixels": settings["pixels"], "fps": settings["fps"]}
    blend = work / "shot.blend"
    if mode == "render":
        scene = open_scene(C.pin(where, shot["scene"], "scene_substitution"))
        receipt["camera"] = bind_camera(scene, camera, activate=True)
        apply_clip(scene, clip)
        receipt["clip"] = read_clip(scene, clip)
        render_settings(scene, settings)
        if production:
            receipt.update(device=gpu.configure_with_retry(bpy, scene, options.get("engine"), options.get("samples")),
                           profile="prod-gpu", engine=scene.render.engine, gpu=options)
        scene["episode_binding_sha256"] = settings["binding_sha256"]
        scene.frame_set(scene.frame_start)
        bpy.ops.file.pack_all()
        bpy.data.libraries.write(str(blend), {scene}, path_remap="RELATIVE_ALL", fake_user=True)
        frames = work / "frames"
        frames.mkdir()
        receipt["frames"] = []
        renderer = gpu.Renderer(bpy, scene) if production else None
        for frame in range(scene.frame_start, scene.frame_end + 1):
            receipt["frames"].append(render_frame(scene, frame, frames / f"{frame:04d}.png", renderer))
            if settings["interrupt"]:
                C.write(work / "interrupted.json", {"pid": os.getpid(), **receipt["frames"][-1]})
                os.kill(os.getpid(), signal.SIGKILL)
        if renderer:
            renderer.close()
    else:
        original = C.load(work / "shot-receipt.json")
        C.require(C.sha_file(blend) == original["blend_sha256"], "saved_scene_changed")
        scene = open_scene(blend)
        if production:
            C.require(original.get("profile") == "prod-gpu" and original.get("gpu") == options,
                      "HOLD_REOPEN", "production settings changed")
            gpu.verify_backend(scene, gpu.engine(options.get("engine")), gpu.samples(options.get("samples")))
            receipt.update(device=gpu.configure_with_retry(bpy, scene, options.get("engine"), options.get("samples")),
                           profile="prod-gpu", engine=scene.render.engine, gpu=options)
        C.require(scene["episode_binding_sha256"] == settings["binding_sha256"]
                  and (scene.frame_start, scene.frame_end) == tuple(settings["source"])
                  and (scene.render.resolution_x, scene.render.resolution_y) == tuple(settings["pixels"])
                  and scene.render.fps == settings["fps"] and scene.render.fps_base == 1
                  and scene.render.engine == receipt["engine"], "saved_scene_binding_mismatch")
        receipt["camera"] = bind_camera(scene, camera, activate=False)
        receipt["clip"] = read_clip(scene, clip)
        C.require(receipt["camera"] == original["camera"] and receipt["clip"] == original["clip"],
                  "saved_scene_binding_mismatch")
        first = original["frames"][0]
        renderer = gpu.Renderer(bpy, scene) if production else None
        try:
            witness = render_frame(scene, first["frame"], work / "witness.png", renderer)
        finally:
            if renderer:
                renderer.close()
        if production:
            reference = Path(settings.get("reference_frames", work / "frames")) / first["file"]
            witness["comparison"] = reopen.compare(bpy, reference, first["sha256"], work / "witness.png")
        else:
            C.require(witness["sha256"] == first["sha256"], "reopen_render_diverged")
        receipt["witness"] = witness
    receipt["blend_sha256"] = C.sha_file(blend)
    return receipt


def display_settings(scene):
    view = scene.view_settings
    return {"device": scene.display_settings.display_device, "view": view.view_transform,
            "look": view.look, "exposure": view.exposure, "gamma": view.gamma,
            "curve_mapping": view.use_curve_mapping,
            "image_color_management": scene.render.image_settings.color_management}


open_cuda_nodes = gpu.open_cuda_nodes  # A2–A5D worker compatibility


def retained_shot(job):
    """Render a retained, already baked Studio shot using the explicit A/B profile."""
    C.require(bpy.app.background, "background_blender_required")
    started = time.monotonic()
    scene_path = Path(job["scene"])
    C.require(C.sha_file(scene_path) == job["scene_sha256"], "HOLD_PAIR", "scene digest")
    scene = open_scene(scene_path)
    render = scene.render
    load_s = time.monotonic() - started
    C.require(scene.name == job["scene_name"]
              and [render.resolution_x, render.resolution_y, render.resolution_percentage]
              == [*job["resolution"], 100] and [render.fps, render.fps_base] == [job["fps"], 1]
              and not render.use_border and not render.use_motion_blur
              and [scene.frame_start, scene.frame_end] == job["take_frames"]
              and all(name in bpy.data.actions for name in job["actions"]), "HOLD_PAIR", "scene readback")
    C.require(display_settings(scene) == job["display"], "HOLD_COLOR", "scene display readback")
    profile = host.render_profile(job["profile"])
    offline_reference = job["reference"]
    C.require(render.engine == offline_reference["engine"], "HOLD_GATE_DET_DRIFT", "source engine")
    production = job.get("production")
    renderer = None
    if profile == "prod-gpu" and production:
        device = gpu.configure_with_retry(bpy, scene, production["engine"], production["samples"])
        if render.engine == "BLENDER_EEVEE":
            scene.eevee.taa_render_samples = offline_reference["samples"]
        samples = device.get("samples", offline_reference["samples"])
    elif profile == "prod-gpu":
        device = host.report_cuda(bpy, scene)
        scene.cycles.samples = job["candidate"]["samples"]
        samples = scene.cycles.samples
        scene.cycles.use_adaptive_sampling = False
        scene.cycles.use_animated_seed = False
    else:
        C.require(os.environ.get("GALLIUM_DRIVER") == "llvmpipe"
                  and os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "1"
                  and os.environ.get("OMP_NUM_THREADS") == "1"
                  and os.environ.get("CUDA_VISIBLE_DEVICES") == ""
                  and not host.cuda_devices() and not Path("/dev/dri").exists(),
                  "HOLD_GATE_DET_DRIFT", "effective reference environment")
        scene.eevee.taa_render_samples = offline_reference["samples"]
        samples = scene.eevee.taa_render_samples
        device = {"backend": "llvmpipe", "compute_device": "CPU", "devices": [], "denoiser": "OFF",
                  "omp_num_threads": os.environ["OMP_NUM_THREADS"], "software_gl": True}
    render.threads_mode, render.threads = "FIXED", job["threads"]
    render.use_sequencer = False
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    render.image_settings.compression = 12
    pending = [scene.node_tree] if scene.node_tree is not None else []
    seen = set()
    while pending:
        tree = pending.pop()
        if tree in seen:
            continue
        seen.add(tree)
        for node in tree.nodes:
            if node.type == "OUTPUT_FILE":
                node.mute = True
            elif node.type == "GROUP" and node.node_tree is not None:
                pending.append(node.node_tree)
    for name in STAMPS:
        if hasattr(render, name):
            setattr(render, name, False)
    folder = Path(job["output"])
    if profile == "prod-gpu" and production:
        renderer = gpu.Renderer(bpy, scene)
    results = []
    def frame_camera(frame):
        scene.frame_set(frame)
        camera = next(name for first, name in reversed(job["camera_cuts"]) if first <= frame)
        C.require(scene.camera and scene.camera.name == camera, "HOLD_PAIR", f"camera at {frame}")
        C.require(display_settings(scene) == job["display"], "HOLD_COLOR", f"display at {frame}")
        return camera

    for iteration in job["iterations"]:
        phase = folder / iteration
        phase.mkdir()
        rows = []
        began = time.monotonic()
        if renderer:
            # Bound intermediate EXRs and let Cycles keep its persistent data
            # while consecutive frames are captured before display rendering.
            frames = job["frames"]
            for start in range(0, len(frames), 12):
                targets = [(frame, phase / f"{frame:04d}.png") for frame in frames[start:start + 12]]
                cameras = {frame: frame_camera(frame) for frame, _ in targets}
                for row, (frame, target) in zip(renderer.render_batch(targets), targets, strict=True):
                    if job.get("reopen_frames"):
                        first = job["reopen_frames"][str(frame)]
                        row["comparison"] = reopen.compare(bpy, Path(first["path"]), first["sha256"], target)
                    rows.append(row | {"camera": cameras[frame], "sha256": C.sha_file(target)})
            results.append({"iteration": iteration, "elapsed_s": time.monotonic() - began, "frames": rows})
            continue
        for frame in job["frames"]:
            camera = frame_camera(frame)
            target = phase / f"{frame:04d}.png"
            print(f"VP_FRAME_BEGIN {iteration} {frame}", flush=True)
            render.filepath = str(target)
            start = time.monotonic()
            status = bpy.ops.render.render()
            rendered = time.monotonic()
            C.require(status == {"FINISHED"}, "HOLD_DEVICE", f"render incomplete at {frame}")
            bpy.data.images["Render Result"].save_render(str(target), scene=scene)
            written = time.monotonic()
            if profile == "prod-gpu":
                nodes = open_cuda_nodes()
                C.require("/dev/nvidiactl" in nodes and any(
                          node.removeprefix("/dev/nvidia").isdigit() for node in nodes),
                          "HOLD_DEVICE", f"no CUDA device handle after rendering frame {frame}")
                print("VP_CUDA_FRAME " + json.dumps({"frame": frame, "nodes": nodes}), flush=True)
            print(f"VP_FRAME_END {iteration} {frame}", flush=True)
            if profile == "gate-det" and "renderer" not in device:
                import gpu as blender_gpu
                device["renderer"] = blender_gpu.platform.renderer_get()
                C.require("llvmpipe" in device["renderer"].lower(), "HOLD_GATE_DET_DRIFT", "Mesa renderer")
                print("VP_DEVICE " + json.dumps(device, sort_keys=True), flush=True)
            rows.append({"frame": frame, "camera": camera, "render_s": rendered - start,
                         "write_s": written - rendered, "sha256": C.sha_file(target)})
        results.append({"iteration": iteration, "elapsed_s": time.monotonic() - began, "frames": rows})
    if renderer:
        renderer.close()
    C.write(folder / "blender.json", {"profile": profile, "engine": render.engine, "device": device,
            "display": display_settings(scene), "scene_sha256": job["scene_sha256"],
            "shot_sha256": job["shot_sha256"], "load_s": load_s, "blender": bpy.app.version_string,
            "resolution": job["resolution"], "fps": job["fps"], "iterations": results,
            "scene_name": scene.name, "samples": samples,
            "actions": [name for name in job["actions"] if name in bpy.data.actions]})


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    if args[0] == "--retained-shot":
        retained_shot(C.load(Path(args[1])))
        return
    settings = C.load(Path(args[0]))
    work = Path(settings["work"])
    profile = host.render_profile(settings.get("profile"))
    if profile == "gate-det":
        C.require(os.environ.get("GALLIUM_DRIVER") == "llvmpipe" and os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "1"
                  and not Path("/dev/dri").exists(), "software_render_unverified")
    else:
        settings["profile"] = profile
    try:
        result = run(settings, work)
    except C.Refusal as exc:
        result = {"schema": SCHEMA, "status": "REFUSED", "reason": exc.reason, "detail": str(exc)}
    name = "shot-receipt.json" if settings["mode"] == "render" else "reopen-receipt.json"
    C.write(work / name, result)


if __name__ == "__main__":
    main()
