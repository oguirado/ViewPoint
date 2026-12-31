"""Render the verified Reaction frames with the incumbent's CPU beauty settings."""
from pathlib import Path
import sys
import time

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import ARRIVE, DEPART, EVIDENCE, FRAMES, HEIGHT, LANES, RUNTIME, TAKE, WIDTH, read, sha, write
from witness import checkpoint

sys.path.insert(0, str(LANES / "view-u1b"))
from render_take import software_renderer


def main():
    preflight = read(EVIDENCE / "pose-gate.json")
    scene_hash = sha(TAKE)
    if preflight["rc"] != 0 or preflight["scene_sha256"] != scene_hash:
        raise ValueError("the candidate scene has no passing pose gate")
    scene = bpy.context.scene
    expected = (WIDTH, HEIGHT, 100, "BLENDER_EEVEE", 24, True)
    facts = (scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
             scene.render.engine, scene.eevee.taa_render_samples, scene.eevee.use_motion_blur)
    if facts != expected or Path(bpy.data.filepath).resolve() != TAKE:
        raise ValueError("the Reaction render requires the pinned U10 CPU settings")
    scene.render.use_sequencer = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    image = scene.render.image_settings
    image.file_format, image.color_mode, image.color_depth, image.compression = "PNG", "RGB", "8", 12
    scene.node_tree.nodes["VIEW | coverage output"].mute = True
    output = RUNTIME / "renders"
    output.mkdir(exist_ok=True)
    code = sha(Path(__file__))
    witnesses = {}
    extrema = (FRAMES[0], DEPART, ARRIVE, 266, FRAMES[-1])
    for frame in (*extrema, *(f for f in FRAMES if f not in extrema)):
        checkpoint()
        png = output / f"{frame:04d}.png"
        receipt = EVIDENCE / "render" / f"{frame:04d}.json"
        if receipt.is_file() and png.is_file():
            saved = read(receipt)
            if (saved["scene_sha256"], saved["render_sha256"], saved["png_sha256"]) == (
                    scene_hash, code, sha(png)):
                witnesses[frame] = sha(receipt)
                print(f"Verified completed Reaction frame {frame}", flush=True)
                continue
        pending = png.with_suffix(".pending.png")
        scene.frame_set(frame)
        scene.render.filepath = str(pending)
        started = time.monotonic()
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise ValueError(f"render failed for Reaction frame {frame}")
        renderer = software_renderer()
        pending.replace(png)
        duration = round(time.monotonic() - started, 3)
        write(receipt, {"frame": frame, "png": str(png.relative_to(TAKE.parent)),
                        "png_sha256": sha(png), "scene_sha256": scene_hash, "render_sha256": code,
                        "camera": scene.camera.name, "renderer": renderer, "wall_seconds": duration})
        witnesses[frame] = sha(receipt)
        print(f"Rendered Reaction frame {frame} in {duration:.2f} s", flush=True)
    write(EVIDENCE / "render.json", {"rc": 0, "scene_sha256": scene_hash, "frames": witnesses})


if __name__ == "__main__":
    main()
