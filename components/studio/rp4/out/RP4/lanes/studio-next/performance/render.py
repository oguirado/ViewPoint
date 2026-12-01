"""Render the reopened CPU Eevee scenes and check the memory floor during the take."""
import datetime
import json
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from perf_paths import OUTPUT


def checkpoint():
    current = datetime.datetime.now(ZoneInfo("Europe/Madrid")).time()
    if datetime.time(0, 10) <= current < datetime.time(8, 45):
        raise RuntimeError("toro_window")
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:") and int(line.split()[1]) >= 20 * (1 << 20):
            return
    raise RuntimeError("insufficient_ram_at_checkpoint")


mode, = sys.argv[sys.argv.index("--")+1:]
scene = bpy.context.scene
probe = mode == "priority"
stage = {"priority": "final", "miss_full": "miss", "miss_tail": "miss"}.get(mode, mode)
if scene.get("curve_stage") != stage or not scene.camera or scene.camera.animation_data:
    raise RuntimeError("wrong_reopened_scene")
scene.render.threads_mode = "FIXED"
scene.render.threads = 8
expected = ((640, 360), "BLENDER_EEVEE", 24, 1, 288)
actual = ((scene.render.resolution_x, scene.render.resolution_y), scene.render.engine,
          scene.render.fps, scene.frame_start, scene.frame_end)
if expected != actual or os.environ.get("GALLIUM_DRIVER") != "llvmpipe":
    raise RuntimeError("render_binding_mismatch")
entry_niceness = os.nice(0)
if entry_niceness != int(os.environ["PERF_PARENT_NICE"]):
    raise RuntimeError("blender_launch_niceness_mismatch")
if probe:
    checkpoint()
    scene.frame_set(195)
    bpy.ops.render.render(write_still=False)
    print(json.dumps({"entry_niceness": entry_niceness, "after_render_niceness": os.nice(0),
                      "frame": 195, "mode": "priority"}, sort_keys=True), flush=True)
    sys.exit(0)
output = OUTPUT / ".runtime" / ("frames_" + mode)
output.mkdir(parents=True, exist_ok=True)
first, last = {"miss": (175, 222), "miss_tail": (223, 288)}.get(mode, (1, 288))
for frame in range(first, last+1):
    if frame == first or frame % 12 == 0:
        checkpoint()
    scene.frame_set(frame)
    scene.render.filepath = str(output / f"{frame:03d}.png")
    bpy.ops.render.render(write_still=True)
checkpoint()
print(json.dumps({"frame_range_inclusive": [first, last], "frames": last-first+1,
                  "niceness": os.nice(0), "resolution": [640, 360], "engine": scene.render.engine, "fps": 24}, sort_keys=True))
