"""Render the packed scene and collect readback of the actual animated cameras."""
import datetime
import json
import os
from pathlib import Path
import sys
import time
from zoneinfo import ZoneInfo

import bpy

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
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
                                           "--python", "render_cine.py", "--", mode]}), flush=True)
        raise RuntimeError(reason)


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


def render(mode):
    scene = bpy.context.scene
    spec = json.loads((ROOT / "SHOTS.json").read_text())
    matched_reaction = range(spec["shots"][-1]["frames"][0], spec["frame_count"] + 1)
    if mode == "delivery":
        frames = range(1, spec["frame_count"] + 1)
    elif mode == "software-benchmark":
        frames = [36, 127, 214, 219, 222, 232, 240, 251, 270]
    elif mode == "reaction-preview":
        frames = [240, 251, 270]
        scene.render.resolution_percentage = 50
    elif mode == "preview":
        frames = [20, 36, 64, 127, 193, 211, 215, 219, 225, 232, 240, 251, 270]
        scene.render.resolution_percentage = 50
        scene.eevee.taa_render_samples = 24
    elif mode in ("dark", "dark-preview"):
        frames = matched_reaction if mode == "dark" else [240, 251, 270]
        if mode == "dark-preview":
            scene.render.resolution_percentage = 50
            scene.eevee.taa_render_samples = 24
        for name in ("CINE · CRT practical", "CINE · CRT table spill"):
            lamp = scene.objects[name].data
            lamp.animation_data_clear()
            lamp.energy = 0
    else:
        raise ValueError(mode)
    destination = RUNTIME / mode
    destination.mkdir(parents=True, exist_ok=True)
    receipt = ROOT / "evidence" / f"{mode}-frames.jsonl"
    with receipt.open("w", buffering=1) as evidence:
        for frame in frames:
            checkpoint(mode)
            started = time.monotonic()
            scene.frame_set(frame)
            camera = scene.camera
            path = destination / f"{frame:04d}.png"
            scene.render.filepath = str(destination / "rendering.png")
            bpy.ops.render.render(write_still=True)
            if frame == frames[0]:
                verify_software(mode)
            os.replace(scene.render.filepath, path)
            row = {"frame": frame, "camera": camera.name, "focal_mm": camera.data.lens,
                   "position": list(camera.matrix_world.translation),
                   "practical_watts": scene.objects["CINE · CRT practical"].data.energy,
                   "screen_emission": scene.objects["CRT Screen"].active_material.node_tree.nodes[
                       "Principled BSDF"].inputs["Emission Strength"].default_value,
                   "seconds": round(time.monotonic() - started, 3)}
            evidence.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    render(sys.argv[sys.argv.index("--") + 1])
