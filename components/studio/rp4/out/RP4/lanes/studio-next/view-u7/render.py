"""Render edited frames, eye coverage and the named contrasts in CPU Eevee."""
from pathlib import Path
import sys
import time

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import EDIT_FRAMES, EVIDENCE, ROOT, RUNTIME, TAKE, U1B, read, sha, write
from motion import checkpoint, reopen

sys.path.insert(0, str(U1B))
from render_take import software_renderer

CONTROL_FRAMES = {"coast": (164,), "early-wrist": (171, 183)}


def render_frames(scene_path, frames, name, matte=False):
    scene = reopen(scene_path)
    base = RUNTIME / name
    beauty, coverage = base / "beauty", base / "mattes"
    receipts = EVIDENCE / "render" / name
    for folder in (beauty, coverage, receipts):
        folder.mkdir(parents=True, exist_ok=True)
    output = scene.node_tree.nodes["VIEW | coverage output"]
    output.base_path = str(coverage)
    output.mute = not matte
    scene.render.use_sequencer = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    if (scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
            scene.render.engine, scene.eevee.taa_render_samples, scene.eevee.use_motion_blur) != (
            1920, 1080, 100, "BLENDER_EEVEE", 24, True):
        raise ValueError("unexpected inherited CPU render configuration")
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 12
    scene_hash, code_hash = sha(scene_path), sha(ROOT / "render.py")
    output_rows = []
    renderer = None
    for frame in frames:
        checkpoint()
        image = beauty / f"{frame:04d}.png"
        receipt = receipts / f"{frame:04d}.json"
        matte_paths = [coverage / f"eye-{side}-{frame:04d}.png" for side in ("left", "right")] if matte else []
        outputs = (image, *matte_paths)
        if receipt.is_file() and all(path.is_file() for path in outputs):
            row = read(receipt)
            if (row["scene_sha256"] == scene_hash and row["render_code_sha256"] == code_hash
                    and row["files"] == {str(path.relative_to(ROOT)): sha(path) for path in outputs}):
                output_rows.append(row)
                continue
        scene.frame_set(frame)
        tmp = image.with_name(f"{image.stem}.pending.png")
        scene.render.filepath = str(tmp)
        start = time.monotonic()
        result = bpy.ops.render.render(write_still=True)
        if "FINISHED" not in result:
            raise ValueError(f"{name} frame {frame}: Blender render did not finish")
        if renderer is None:
            renderer = software_renderer()
        tmp.replace(image)
        row = {"frame": frame, "path": str(image.relative_to(ROOT)), "scene_sha256": scene_hash,
               "render_code_sha256": code_hash, "renderer": renderer,
               "samples": scene.eevee.taa_render_samples, "motion_blur": scene.eevee.use_motion_blur,
               "shutter_frames": scene.eevee.motion_blur_shutter, "camera": scene.camera.name,
               "files": {str(path.relative_to(ROOT)): sha(path) for path in outputs},
               "elapsed_seconds": time.monotonic() - start}
        write(receipt, row)
        output_rows.append(row)
        print(f"{name} {frame} rendered in {row['elapsed_seconds']:.2f} s", flush=True)
    return output_rows


def main():
    controls = {name: render_frames(RUNTIME / f"{name}.blend", frames, name)
                for name, frames in CONTROL_FRAMES.items()}
    candidate = render_frames(TAKE, EDIT_FRAMES, "candidate", matte=True)
    write(EVIDENCE / "render.json", {"candidate_scene_sha256": sha(TAKE), "candidate_frames": candidate,
          "control_frames": controls, "rc": 0})


if __name__ == "__main__":
    main()
