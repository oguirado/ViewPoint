"""Render the study's alternate angles and a separate PLAY silhouette for the hold."""
import hashlib
import json
from pathlib import Path
import sys
import time

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from scope import available, closed_window, GIB
from view import (EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M, OBLIQUE_CAMERA, OBLIQUE_LENS_MM,
                  Raster, capture, study_camera)
from render_take import software_renderer

FIRST, LAST = 140, 200
STUDY_FILM = Raster(512, 484)
CAP_OBJECTS = {"PLAY Button", "PLAY triangle"}
OUT = ROOT / ".runtime" / "study"
HOLD_FIRST, HOLD_LAST = 174, 193


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        print(json.dumps({
            "reason": "Toro window" if night else "RAM checkpoint",
            "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
            "next_command": ["python3", "scope.py", "study", "../view-u1/take.blend",
                             "--python", "render_study.py"],
        }), flush=True)
        raise RuntimeError("study render checkpoint refused")


def play_mask(scene):
    """Write an auxiliary matte of the rendered cap and its printing via Cryptomatte."""
    tree = scene.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("CompositorNodeComposite")
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    tree.links.new(render_layers.outputs["Image"], output.inputs["Image"])
    coverage = tree.nodes.new("CompositorNodeCryptomatteV2")
    coverage.source = "RENDER"
    coverage.scene = scene
    coverage.layer_name = f"{scene.view_layers[0].name}.CryptoObject"
    coverage.matte_id = ",".join(sorted(CAP_OBJECTS))
    file = tree.nodes.new("CompositorNodeOutputFile")
    file.file_slots[0].path = "play-"
    file.format.file_format = "PNG"
    file.format.color_mode = "BW"
    file.format.color_depth = "8"
    file.base_path = str(OUT)
    tree.links.new(coverage.outputs["Matte"], file.inputs[0])
    return file


def main():
    provided = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    frames = list(map(int, provided)) if provided else list(range(FIRST, LAST + 1))
    if not frames or any(not FIRST <= frame <= LAST for frame in frames) or len(set(frames)) != len(frames):
        raise ValueError("invalid study frame list")
    OUT.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    hero_film = Raster.from_scene(scene)
    cuts = sorted((marker.frame, marker.camera) for marker in scene.timeline_markers if marker.camera)
    hero_cameras = [camera for _, camera in cuts]
    for marker in scene.timeline_markers:
        marker.camera = None
    eye = study_camera(scene, EYE_CAMERA, EYE_LENS_MM, EYE_NEAR_M)
    oblique = study_camera(scene, OBLIQUE_CAMERA, OBLIQUE_LENS_MM, .04)
    mask_node = play_mask(scene)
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
    main_hash = sha(Path(bpy.data.filepath))
    code_hash = {p: sha(ROOT / p) for p in ("view.py", "render_study.py")}
    renderer = None
    for frame in frames:
        checkpoint()
        row_path = OUT / f"frame-{frame:04d}.json"
        if row_path.exists():
            row = json.loads(row_path.read_text())
            if (row["scene_sha256"] == main_hash and row["code_sha256"] == code_hash
                    and all(sha(OUT / name) == digest for name, digest in row["files"].items())):
                continue
            raise ValueError(f"study cache stale at frame {frame}")
        started = time.monotonic()
        scene.camera = next(camera for cut, camera in reversed(cuts) if cut <= frame)
        row, views = capture(scene, frame, hero_cameras, eye=eye, oblique=oblique,
                             hero_raster=hero_film, study_raster=STUDY_FILM)
        eye_view = views[eye.name]
        ocular = row["eyes"]["Right"]
        source, axis = Vector(ocular["position_m"]), Vector(ocular["axis_world"])
        target = Vector(row["play_cap_position_m"])
        on_gaze_ray = source + axis
        prediction = eye_view.project(on_gaze_ray)
        cap_projection = eye_view.project(target)
        ray = eye_view.ray(prediction.pixel)
        graph = bpy.context.evaluated_depsgraph_get()
        hit, point, _, _, obj, _ = scene.ray_cast(graph, ray.origin + EYE_NEAR_M * ray.direction,
                                                 ray.direction)
        row["gaze"] = {
            "eye": ocular["bone"], "reticle_px": prediction.pixel,
            "point_on_evaluated_eye_ray_m": list(on_gaze_ray),
            "target_projection_px": cap_projection.pixel, "target_status": cap_projection.status,
            "first_hit": obj.name if hit else None, "hit_m": list(point) if hit else None,
        }
        files = []
        for label, camera in (("eye", eye), ("oblique", oblique)):
            scene.camera = camera
            is_matte = label == "eye" and HOLD_FIRST <= frame <= HOLD_LAST
            scene.view_layers[0].use_pass_cryptomatte_object = is_matte
            mask_node.mute = not is_matte
            scene.render.use_compositing = is_matte
            path = OUT / f"{label}-{frame:04d}.png"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            if renderer is None:
                renderer = software_renderer()
            if scene.camera != camera:
                raise RuntimeError(f"render switched away from {label} at {frame}")
            files.append(path)
            if is_matte:
                files.append(OUT / f"play-{frame:04d}.png")
        row.update(scene_sha256=main_hash, code_sha256=code_hash, cpu_renderer=renderer,
                   eevee_samples=scene.eevee.taa_render_samples,
                   files={p.name: sha(p) for p in files}, render_wall_seconds=round(time.monotonic() - started, 3))
        pending = row_path.with_suffix(".pending")
        pending.write_text(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        pending.replace(row_path)


if __name__ == "__main__":
    main()
