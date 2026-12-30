"""Render the Reaction and featherable, full-density head plates for the earlier scenes."""
import datetime
import json
from math import ceil, floor
import os
from pathlib import Path
import sys
import time
from zoneinfo import ZoneInfo

import bpy
from bpy_extras.object_utils import world_to_camera_view

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
SCENE = bpy.context.scene

WIDTH, HEIGHT = (1920,1080)
VISOR = "FACE | curved instrument visor"
HEAD_SHELLS = ("Dome | continuous enameled shell", "Articulated neck seat",
               "Right antenna | machined stem", "Left antenna | machined stem",
               "Right antenna | rounded star", "Left antenna | rounded star")


GIB = 1024**3

def checkpoint(mode):
    with open("/proc/meminfo") as meminfo:
        available = next(int(line.split()[1]) * 1024 for line in meminfo if line.startswith("MemAvailable:"))
    local = datetime.datetime.now(ZoneInfo("Europe/Madrid")).time()
    night = datetime.time(0, 10) <= local < datetime.time(8, 45)
    if night or available < 20 * GIB:
        reason = "Toro window" if night else "RAM checkpoint"
        print(json.dumps({"reason": reason,
                          "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
                          "next_command": ["python3", "scope.py", mode, "take.blend",
                                           "--python", "render_face.py", "--", mode]}), flush=True)
        raise SystemExit(2)


def verify_software(mode):
    maps = Path("/proc/self/maps").read_text().splitlines()
    libraries = sorted({line.split()[-1] for line in maps
                        if any(term in line for term in ("dri.so", "libEGL_", "libnvidia", "libgallium"))})
    devices = []
    for descriptor in Path("/proc/self/fd").iterdir():
        try:
            target = os.readlink(descriptor)
        except FileNotFoundError:
            continue
        if target.startswith(("/dev/dri/", "/dev/nvidia")):
            devices.append(target)
    renderer = None
    try:
        import gpu
        renderer = gpu.platform.renderer_get()
    except (RuntimeError, SystemError):
        pass
    result = {"libraries": libraries, "graphics_devices": sorted(set(devices)),
              "driver": os.environ.get("GALLIUM_DRIVER"), "renderer": renderer}
    (ROOT / "evidence" / f"{mode}-graphics.json").write_text(json.dumps(result, indent=2) + "\n")
    if (devices or result["driver"] != "llvmpipe" or
        not any(term in name for name in libraries for term in ("libgallium", "swrast_dri.so", "libdril_dri.so")) or
        (renderer and "llvmpipe" not in renderer.lower()) or
        not any("libEGL_mesa" in name for name in libraries) or
        any("libEGL_nvidia" in name for name in libraries)):
        raise RuntimeError("Mesa software rendering could not be proved")


def patch_box(frame):
    names = (VISOR,)
    margin = 49
    if 8 <= frame <= 51:
        names += HEAD_SHELLS
        margin = 70  # The plate includes both the new and the original tilt.
    graph = bpy.context.evaluated_depsgraph_get()
    points = []
    for name in names:
        obj = SCENE.objects[name].evaluated_get(graph)
        points.extend(world_to_camera_view(SCENE,SCENE.camera,obj.matrix_world @ v.co)
                      for v in obj.data.vertices)
    xs = [p.x*WIDTH for p in points]
    ys = [(1-p.y)*HEIGHT for p in points]
    return (max(0,floor(min(xs))-margin),max(0,floor(min(ys))-margin),
            min(WIDTH,ceil(max(xs))+margin),min(HEIGHT,ceil(max(ys))+margin))


def render(kind):
    runtime = ROOT/".runtime"
    directory = runtime/kind
    directory.mkdir(exist_ok=True)
    receipt = ROOT/"evidence"/f"{kind}-frames.jsonl"
    phases = list(range(240,289))
    if kind == "preview":
        phases = [29,127,195,240,254,259,266,276,288]
        SCENE.render.resolution_percentage = 44
        SCENE.eevee.taa_render_samples = 12
    elif kind == "delivery":
        # Establish the plate dimensions before the full Reaction batch.
        priority = [127,29,240,251,259,266,288]
        phases = priority + [f for f in phases + list(range(1,203)) if f not in priority]
    else:
        raise ValueError(kind)
    completed = set()
    if receipt.is_file() and kind == "delivery":
        for line in receipt.read_text().splitlines():
            row = json.loads(line)
            if not (directory/f'{row["frame"]:04d}.png').is_file():
                raise RuntimeError("render receipt missing its image")
            completed.add(row["frame"])
    with receipt.open("a" if completed else "w", buffering=1) as log:
        proved = False
        for frame in phases:
            if frame in completed:
                continue
            checkpoint(kind)
            started = time.monotonic()
            SCENE.frame_set(frame)
            render = SCENE.render
            box = patch_box(frame) if kind == "delivery" and frame < 203 else None
            render.use_border = render.use_crop_to_border = box is not None
            if box:
                left, top, right, bottom = box
                # Blender rounds the border down. Bias inside the destination pixel.
                render.border_min_x = (left+.2)/WIDTH if left else 0
                render.border_max_x = (right+.2)/WIDTH if right < WIDTH else 1
                render.border_min_y = (HEIGHT-bottom+.2)/HEIGHT if bottom < HEIGHT else 0
                render.border_max_y = (HEIGHT-top+.2)/HEIGHT if top else 1
            output = directory/"rendering.png"
            render.filepath = str(output)
            bpy.ops.render.render(write_still=True)
            if not proved:
                verify_software(kind)
                proved = True
            os.replace(output, directory/f"{frame:04d}.png")
            log.write(json.dumps({"frame": frame, "camera": SCENE.camera.name,
                                  "lens_mm": SCENE.camera.data.lens, "box": box,
                                  "samples": SCENE.eevee.taa_render_samples,
                                  "denoise_mix": SCENE.node_tree.nodes["Mix"].inputs[0].default_value,
                                  "shutter_frames": SCENE.eevee.motion_blur_shutter,
                                  "seconds": round(time.monotonic()-started,3)})+"\n")


if __name__ == "__main__":
    render(sys.argv[sys.argv.index("--")+1])
