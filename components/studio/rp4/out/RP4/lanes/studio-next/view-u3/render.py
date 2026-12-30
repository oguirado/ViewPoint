"""Render the restaged shots and the synchronized U2 alternate views on CPU."""
import hashlib
import json
from pathlib import Path
import sys
import time

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scope import available, closed_window, GIB
from shot_geometry import (CUTS, FILM, ROOT, capture_performance, cast)
from render_take import software_renderer
from view import (EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M, OBLIQUE_CAMERA, OBLIQUE_LENS_MM,
                  Raster, View, capture, study_camera)

RUNTIME = ROOT / ".runtime"
STUDY = RUNTIME / "study"
DELIVERY_SAMPLES = 24
FIRST, LAST = 140, 200
STUDY_FILM = Raster(512, 484)


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def checkpoint(mode):
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({"reason": "Toro window" if night else "RAM checkpoint",
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["python3", "scope.py", mode, "take.blend",
                                           "--python", "render.py", "--", mode]}), flush=True)
        raise RuntimeError("render checkpoint refused")


def cached(path, scene_sha, files):
    if not path.is_file():
        return False
    row = json.loads(path.read_text())
    if (row["scene_sha256"] != scene_sha or row["render_code_sha256"] != sha(Path(__file__))
            or set(row["files"]) != {str(p.relative_to(ROOT)) for p in files}
            or any(not p.is_file() or sha(p) != row["files"][str(p.relative_to(ROOT))] for p in files)):
        raise RuntimeError(f"stale render receipt {path}")
    return True


def receipt(frame, path, files, renderer, started, extra):
    row = {"frame": frame, "scene_sha256": sha(Path(bpy.data.filepath)),
           "render_code_sha256": sha(Path(__file__)), "renderer": renderer,
           "elapsed_s": time.monotonic() - started,
           "files": {str(p.relative_to(ROOT)): sha(p) for p in files}} | extra
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    temp.replace(path)


def render_image(scene, destination):
    temp = destination.with_name(destination.stem + ".pending.png")
    scene.render.filepath = str(temp)
    bpy.ops.render.render(write_still=True)
    temp.replace(destination)


def delivery(scene, requested, pilot=False):
    base = RUNTIME / "pilot" if pilot else RUNTIME
    beauty, coverage, receipts = (base / name for name in ("beauty", "mattes", "delivery"))
    for folder in (beauty, coverage, receipts):
        folder.mkdir(parents=True, exist_ok=True)
    output = scene.node_tree.nodes["VIEW | coverage output"]
    output.base_path = str(coverage)
    scene.eevee.taa_render_samples = 8 if pilot else DELIVERY_SAMPLES
    scene.render.resolution_percentage = 50 if pilot else 100
    scene.render.use_sequencer = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 12
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    digest = sha(Path(bpy.data.filepath))
    renderer = None
    for frame in requested:
        checkpoint("pilot" if pilot else "delivery")
        path = receipts / f"{frame:04d}.json"
        image = beauty / f"{frame:04d}.png"
        mattes = [coverage / f"eye-{side}-{frame:04d}.png" for side in ("left", "right")]
        if cached(path, digest, [image, *mattes]):
            continue
        started = time.monotonic()
        scene.frame_set(frame)
        view = View.from_object(scene.camera, bpy.context.evaluated_depsgraph_get(),
                                Raster.from_scene(scene))
        render_image(scene, image)
        if renderer is None:
            renderer = software_renderer()
        receipt(frame, path, [image, *mattes], renderer, started,
                {"camera": scene.camera.name, "view": view.to_record(),
                 "samples": scene.eevee.taa_render_samples,
                 "motion_blur": scene.eevee.use_motion_blur,
                 "shutter_frames": scene.eevee.motion_blur_shutter})
        print(f"U3 {frame}: {time.monotonic() - started:.2f} s", flush=True)


def play_mask(scene):
    tree = scene.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("CompositorNodeComposite")
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    tree.links.new(render_layers.outputs["Image"], output.inputs["Image"])
    coverage = tree.nodes.new("CompositorNodeCryptomatteV2")
    coverage.source = "RENDER"
    coverage.scene = scene
    coverage.layer_name = f"{scene.view_layers[0].name}.CryptoObject"
    coverage.matte_id = "PLAY Button,PLAY triangle"
    file = tree.nodes.new("CompositorNodeOutputFile")
    file.file_slots[0].path = "play-"
    file.format.file_format = "PNG"
    file.format.color_mode = "BW"
    file.format.color_depth = "8"
    file.base_path = str(STUDY)
    tree.links.new(coverage.outputs["Matte"], file.inputs[0])


def study(scene, requested):
    STUDY.mkdir(parents=True, exist_ok=True)
    cuts = sorted((m.frame, m.camera) for m in scene.timeline_markers if m.camera)
    if tuple(frame for frame, _ in cuts) != CUTS:
        raise RuntimeError("invalid study cut map")
    for marker in scene.timeline_markers:
        marker.camera = None
    eye = study_camera(scene, EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M)
    oblique = study_camera(scene, OBLIQUE_CAMERA, OBLIQUE_LENS_MM, .04)
    play_mask(scene)
    scene.render.film_transparent = False
    scene.render.use_sequencer = False
    scene.render.use_border = False
    scene.render.resolution_x, scene.render.resolution_y = STUDY_FILM.size
    scene.render.resolution_percentage = 100
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 12
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.eevee.use_motion_blur = False
    scene.eevee.taa_render_samples = 4
    digest = sha(Path(bpy.data.filepath))
    renderer = None
    for frame in requested:
        checkpoint("study")
        started = time.monotonic()
        path = STUDY / f"frame-{frame:04d}.json"
        eye_path = STUDY / f"eye-{frame:04d}.png"
        oblique_path = STUDY / f"oblique-{frame:04d}.png"
        is_hold = 174 <= frame <= 193
        files = [eye_path, oblique_path]
        if is_hold:
            files.append(STUDY / f"play-{frame:04d}.png")
        if cached(path, digest, files):
            continue
        scene.camera = next(camera for cut, camera in reversed(cuts) if cut <= frame)
        row, views = capture(scene, frame, [camera for _, camera in cuts], eye=eye, oblique=oblique,
                             hero_raster=FILM, study_raster=STUDY_FILM)
        pov = views[eye.name]
        ocular = row["eyes"]["Right"]
        center, direction = Vector(ocular["position_m"]), Vector(ocular["axis_world"])
        gaze = pov.project(center + direction)
        target = pov.project(row["play_cap_position_m"])
        graph = bpy.context.evaluated_depsgraph_get()
        first, depth = cast(scene, graph, pov, gaze.pixel)
        row["gaze"] = {"eye": ocular["bone"], "reticle_px": gaze.pixel,
                       "target_projection_px": target.pixel, "target_status": target.status,
                       "first_hit": first, "first_hit_depth_m": depth}
        for camera, image in ((eye, eye_path), (oblique, oblique_path)):
            matte = camera == eye and is_hold
            scene.camera = camera
            scene.render.use_compositing = matte
            scene.view_layers[0].use_pass_cryptomatte_object = matte
            render_image(scene, image)
            if renderer is None:
                renderer = software_renderer()
            if scene.camera != camera:
                raise RuntimeError(f"incorrect study camera at frame {frame}")
        receipt(frame, path, files, renderer, started, row)
        print(f"U3 study {frame}: {time.monotonic() - started:.2f} s", flush=True)


if __name__ == "__main__":
    mode, *args = sys.argv[sys.argv.index("--") + 1:]
    frames = list(map(int, args)) if args else (list(range(FIRST, LAST + 1)) if mode == "study"
                                                else list(range(1, 203)))
    if mode not in {"delivery", "pilot", "study"} or len(set(frames)) != len(frames):
        raise ValueError("invalid render mode or duplicate frames")
    if mode == "study" and all(FIRST <= f <= LAST for f in frames):
        study(bpy.context.scene, frames)
    elif mode in {"delivery", "pilot"} and all(1 <= f <= 202 for f in frames):
        delivery(bpy.context.scene, frames, pilot=mode == "pilot")
    else:
        raise ValueError("frame range outside requested render mode")
