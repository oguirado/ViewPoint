"""Resumable native-raster CPU beauty render and input fixtures."""
from pathlib import Path
import sys
import time

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import END, EVIDENCE, HEIGHT, INSERT, LANES, RETURN, RUNTIME, WIDTH, read, sha, write
from scene import GATE, MODE, SCREEN, checkpoint

sys.path.insert(0, str(LANES / "view-u1b"))
from render_take import software_renderer


def render(scene, frame, path, seal, scene_sha, variant):
    checkpoint()
    digest = sha(Path(__file__))
    if seal.is_file() and path.is_file():
        row = read(seal)
        if (row["scene_sha256"], row["render_sha256"], row["png_sha256"], row["variant"]) == (
                scene_sha, digest, sha(path), variant):
            print(f"Verified completed {variant} frame {frame}", flush=True)
            return
    scene.frame_set(frame)
    start = time.monotonic()
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending.png")
    scene.render.filepath = str(pending)
    if "FINISHED" not in bpy.ops.render.render(write_still=True):
        raise ValueError(f"{variant} frame {frame} render failed")
    renderer = software_renderer()
    pending.replace(path)
    write(seal, {"frame": frame, "variant": variant, "camera": scene.camera.name,
                 "scene_sha256": scene_sha, "render_sha256": digest, "png_sha256": sha(path),
                 "cpu_renderer": renderer, "wall_seconds": round(time.monotonic()-start,3)})
    print(f"Rendered {variant} frame {frame}", flush=True)


def main(mode):
    source = Path(bpy.data.filepath)
    scene_sha = sha(source)
    design = read(source.parent/"projection.json")
    if design["failed"] or design["candidate_scene_sha256"] != scene_sha:
        raise ValueError("the candidate scene lacks a passing projection")
    scene = bpy.context.scene
    if (scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
            scene.render.engine, scene.render.fps, scene.frame_end) != (
            WIDTH, HEIGHT, 100, "BLENDER_EEVEE", 24, END):
        raise ValueError("the scene does not use the inherited delivery settings")
    scene.render.use_sequencer = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    image = scene.render.image_settings
    image.file_format, image.color_mode, image.color_depth, image.compression = "PNG", "RGB", "8", 12
    scene.node_tree.nodes["VIEW | coverage output"].mute = True
    pilot_frame = INSERT + 2
    for frame in ((pilot_frame, RETURN) if mode == "pilot" else range(INSERT, END+1)):
        render(scene, frame, RUNTIME/"renders"/f"{frame:04d}.png",
               EVIDENCE/"render"/f"{frame:04d}.json", scene_sha, "candidate")
    if mode == "pilot":
        screen = scene.objects[SCREEN].active_material.node_tree
        screen.nodes[MODE].outputs[0].default_value = 1
        render(scene, pilot_frame, RUNTIME/"uniform.png", EVIDENCE/"uniform-render.json", scene_sha, "uniform")
        screen.nodes[MODE].outputs[0].default_value = 0
        socket = screen.nodes[GATE].outputs[0]
        early = design["press_ignition_frames"][0]-1
        socket.default_value = 1
        socket.keyframe_insert("default_value",frame=early)
        scene.frame_set(early)
        write(EVIDENCE/"early-control.json", {"frame": early, "reveal_level": float(socket.default_value),
                                              "scene_sha256": scene_sha})
    elif mode != "render":
        raise ValueError("unknown render phase")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--")+1])
