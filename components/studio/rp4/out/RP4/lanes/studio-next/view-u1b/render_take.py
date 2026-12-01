"""Render full-frame beauty and object coverage from one Blender scene evaluation."""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from rig_contract import COVERAGE_OUTPUTS
from scope import available, closed_window, GIB


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def software_renderer():
    try:
        import gpu
        renderer = gpu.platform.renderer_get()
    except (RuntimeError, SystemError):
        renderer = None
    libraries = Path("/proc/self/maps").read_text().splitlines()
    has_mesa = any("libEGL_mesa" in row for row in libraries)
    has_software = any("libgallium" in row or "swrast_dri.so" in row or
                       "libdril_dri.so" in row for row in libraries)
    has_nvidia = any("libEGL_nvidia" in row for row in libraries)
    targets = []
    for descriptor in Path("/proc/self/fd").iterdir():
        try:
            target = os.readlink(descriptor)
        except FileNotFoundError:
            continue
        if target.startswith(("/dev/dri/", "/dev/nvidia")):
            targets.append(target)
    if (targets or has_nvidia or not has_mesa or not has_software or
            os.environ.get("GALLIUM_DRIVER") != "llvmpipe" or
            (renderer and "llvmpipe" not in renderer.lower())):
        raise RuntimeError(f"CPU Eevee renderer could not be proved: {renderer}, {targets}")
    return renderer or "llvmpipe (Mesa EGL, environment and open device check)"


def checkpoint():
    night = closed_window()
    if night or available() < 20 * GIB:
        refusal = {
            "reason": "Toro window" if night else "RAM checkpoint",
            "retry_when": "08:45 Europe/Madrid" if night else "MemAvailable >= 20 GiB",
            "next_command": ["python3", "scope.py", "delivery", "take.blend",
                             "--python", "render_take.py"],
        }
        print(json.dumps(refusal), flush=True)
        raise RuntimeError(refusal["reason"])


def main():
    scene = bpy.context.scene
    config = ROOT / ".runtime"
    beauty_dir = config / "beauty"
    mask_dir = ROOT / "evidence" / "coverage"
    beauty_dir.mkdir(exist_ok=True)
    mask_dir.mkdir(exist_ok=True)
    receipt = ROOT / "evidence" / "render-frames.jsonl"
    output = scene.node_tree.nodes["VIEW | coverage output"]
    output.base_path = str(mask_dir)
    render = scene.render
    if (render.resolution_x, render.resolution_y, render.resolution_percentage,
            render.engine, scene.eevee.taa_render_samples, len(scene.view_layers),
            render.use_border, render.use_sequencer) != (
                1920, 1080, 100, "BLENDER_EEVEE", 24, 1, False, False):
        raise RuntimeError("unexpected render settings")
    prioritised = [29, 127, 145, 181, 240, 259, 174, 219, 232, 150, 156]
    all_frames = prioritised + [f for f in range(1, 289) if f not in prioritised]
    if "--" in sys.argv:
        requested = [int(frame) for frame in sys.argv[sys.argv.index("--") + 1:]]
        if not requested or len(requested) != len(set(requested)) or any(f not in all_frames for f in requested):
            raise ValueError("expected unique delivery frame numbers")
        all_frames = requested
    scene_hash = sha(Path(bpy.data.filepath))
    done = {}
    if receipt.exists():
        for line in receipt.read_text().splitlines():
            saved = json.loads(line)
            if saved["scene_sha256"] != scene_hash or saved["frame"] in done:
                raise RuntimeError("render receipt belongs to another scene or has duplicates")
            for name, digest in saved["files"].items():
                if sha(ROOT / name) != digest:
                    raise RuntimeError(f"render receipt digest mismatch: {name}")
            done[saved["frame"]] = saved
    with receipt.open("a", buffering=1) as receipts:
        renderer = None
        for frame in all_frames:
            if frame in done:
                continue
            checkpoint()
            started = time.monotonic()
            scene.frame_set(frame)
            path = beauty_dir / f"{frame:04d}.png"
            pending = beauty_dir / "pending.png"
            paths = [mask_dir / f"{group}-{frame:04d}.png" for group in COVERAGE_OUTPUTS]
            for mask in paths:
                mask.unlink(missing_ok=True)
            render.filepath = str(pending)
            bpy.ops.render.render(write_still=True)
            if renderer is None:
                renderer = software_renderer()
            pending.replace(path)
            files = {str(file.relative_to(ROOT)): sha(file) for file in [path, *paths]}
            row = {
                "frame": frame, "scene_sha256": scene_hash, "files": files,
                "camera": scene.camera.name, "renderer": renderer,
                "samples": scene.eevee.taa_render_samples, "motion_blur": scene.eevee.use_motion_blur,
                "shutter_frames": scene.eevee.motion_blur_shutter,
                "seconds": round(time.monotonic() - started, 3),
            }
            receipts.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
