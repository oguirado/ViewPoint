"""Render only the verified return cut with the same CPU Eevee settings."""
import hashlib
import json
from pathlib import Path
import sys
import time

import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent/"view-u1b"))
sys.path.insert(0, str(ROOT))
from geometry import RETURN, checkpoint, write
from render_take import software_renderer


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def main():
    scene = bpy.context.scene
    runtime = ROOT/".runtime"
    source = Path(bpy.data.filepath).resolve()
    design = read(runtime/"preflight.json")
    controls = read(runtime/"controls.json")
    if (design["stats"]["failed"] or any(controls[k]["failed"] != [k] for k in ("visibility","contact"))
            or design["candidate_scene_sha256"] != sha(source)):
        raise ValueError("the candidate scene lacks a passing preflight and independent controls")
    first, _, _, _, last = design["stats"]["boundaries"]
    if (scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
            scene.render.engine, scene.render.fps, scene.render.fps_base, scene.frame_end) != (
            1920,1080,100,"BLENDER_EEVEE",24,1.,last):
        raise ValueError("delivery settings differ from U12R")
    renders = runtime/"renders"
    receipts = ROOT/"evidence/render"
    renders.mkdir(exist_ok=True)
    receipts.mkdir(exist_ok=True)
    scene.render.use_sequencer = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    image = scene.render.image_settings
    image.file_format, image.color_mode, image.color_depth, image.compression = "PNG","RGB","8",12
    scene.node_tree.nodes["VIEW | coverage output"].mute = True
    seals = {"scene_sha256":sha(source), "render_sha256":sha(Path(__file__))}
    for frame in range(first,last+1):
        png = renders/f"{frame:04d}.png"
        receipt = receipts/f"{frame:04d}.json"
        identity = {**seals,"frame":frame,"camera":RETURN}
        if receipt.is_file() and png.is_file():
            known = read(receipt)
            if all(known.get(k) == v for k,v in {**identity,"png_sha256":sha(png)}.items()):
                print(f"Verified completed return frame {frame}",flush=True)
                continue
        checkpoint()
        scene.frame_set(frame)
        if scene.camera.name != RETURN:
            raise ValueError(f"frame {frame} fell outside the retained return camera")
        start = time.monotonic()
        pending = png.with_suffix(".pending.png")
        scene.render.filepath = str(pending)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"frame {frame} did not render")
        renderer = software_renderer()
        pending.replace(png)
        write(receipt,{**identity,"png_sha256":sha(png),"cpu_renderer":renderer,
                       "wall_seconds":round(time.monotonic()-start,3)})
        print(f"Rendered return frame {frame}",flush=True)


if __name__ == "__main__":
    main()
