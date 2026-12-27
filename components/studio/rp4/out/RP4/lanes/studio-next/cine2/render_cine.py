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


def render(mode, *args):
    scene = bpy.context.scene
    if mode == "surface-proof":
        schedule = [(36, 12, None), (251, 12, None), (288, 12, None)]
    elif mode == "control-and-proof":
        schedule = [(36, 12, None), (251, 1, 0.0)]

    elif mode == "scout":
        schedule = [(36, None, None), (127, None, None), (214, None, None),
                    (219, None, None), (240, None, None), (251, None, None),
                    (270, None, None)]
    elif mode == "noise-control":
        schedule = [(251, 1, 0.0)]
    elif mode == "delivery":
        priority = (288, 240, 251, 214, 219)
        frames = list(priority) + [f for f in range(scene.frame_start, scene.frame_end + 1)
                                   if f not in priority]
        schedule = [(frame, int(args[0]) if args else None, None) for frame in frames]
    else:
        raise ValueError(mode)
    destination = RUNTIME / mode
    destination.mkdir(parents=True, exist_ok=True)
    receipt = ROOT / "evidence" / f"{mode}-frames.jsonl"
    resume = mode == "delivery" and receipt.is_file()
    done = set()
    if resume:
        for line in receipt.read_text().splitlines():
            item = json.loads(line)
            frame = item["frame"]
            if not (destination / f"{frame:04d}.png").is_file():
                raise RuntimeError(f"Render receipt is missing its image for frame {frame}")
            done.add(frame)
    work = [(f, samples, mix) for f, samples, mix in schedule if f not in done]
    with receipt.open("a" if resume else "w", buffering=1) as evidence:
        for frame, samples, denoise in work:
            checkpoint(mode)
            if samples:
                scene.eevee.taa_render_samples = samples
            if denoise is not None:
                scene.node_tree.nodes["Mix"].inputs[0].default_value = denoise
            started = time.monotonic()
            scene.frame_set(frame)
            camera = scene.camera
            path = destination / f"{frame:04d}.png"
            scene.render.filepath = str(destination / "rendering.png")
            bpy.ops.render.render(write_still=True)
            if frame == work[0][0]:
                verify_software(mode)
            os.replace(scene.render.filepath, path)
            row = {"frame": frame, "camera": camera.name, "focal_mm": camera.data.lens,
                   "depth_of_field": camera.data.dof.use_dof, "f_stop": camera.data.dof.aperture_fstop,
                   "eevee_samples": scene.eevee.taa_render_samples,
                   "denoise_mix": scene.node_tree.nodes["Mix"].inputs[0].default_value,
                   "motion_blur": scene.eevee.use_motion_blur,
                   "shutter_frames": scene.eevee.motion_blur_shutter,
                   "seconds": round(time.monotonic() - started, 3)}
            evidence.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    render(*sys.argv[sys.argv.index("--") + 1:])
