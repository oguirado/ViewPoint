"""Reopen the packed SET and render a bounded press interval."""
import json
from pathlib import Path
import sys

import bpy

output = Path(sys.argv[sys.argv.index("--") + 1])
devices = Path("/dev")
if (devices / "dri").exists() or any(devices.glob("nvidia*")):
    raise RuntimeError("GPU devices present in the render process")
scene = bpy.context.scene
if (scene.render.engine != "BLENDER_EEVEE" or scene.camera is None
        or (scene.frame_start, scene.frame_end) != (1, 288)
        or scene.render.fps / scene.render.fps_base != 24):
    raise RuntimeError("unexpected frozen SET clock, camera or engine")
if bpy.data.libraries or any(image.source == "FILE" and not image.packed_file
                             for image in bpy.data.images):
    raise RuntimeError("frozen SET has an external library or texture")

scene.render.resolution_x, scene.render.resolution_y = 640, 360
scene.render.resolution_percentage = 100
scene.render.threads_mode = "FIXED"
scene.render.threads = 4
scene.eevee.taa_render_samples = 16
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"

for frame in range(157, 181):
    scene.frame_set(frame)
    scene.render.filepath = str(output / "frames" / f"{frame - 1:03d}.png")
    bpy.ops.render.render(write_still=True)

(output / "set-reopen.json").write_text(json.dumps({
    "engine": scene.render.engine, "gpu_devices_present": False, "camera": scene.camera.name,
    "blender_version": bpy.app.version_string, "taa_render_samples": scene.eevee.taa_render_samples,
    "packed_file_images": [
        image.name for image in bpy.data.images if image.source == "FILE"
    ],
}, sort_keys=True) + "\n", encoding="utf-8")
