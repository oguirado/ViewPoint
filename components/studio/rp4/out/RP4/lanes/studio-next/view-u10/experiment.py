"""Measure camera options before producing the candidate."""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camera import sample_shot, solve, reverse_camera, visor_size
from contract import EVIDENCE, REACTION, write

scene = bpy.context.scene
rows, raster = sample_shot(scene)
camera, diagnostics, axis = solve(scene, rows, raster)
reverse = reverse_camera(rows, raster, camera, axis)
write(EVIDENCE / "options.json", {"position": list(camera.pose.translation), "lens_mm": camera.optics.lens_mm,
                                 "reverse": list(reverse.pose.translation),
                                 "frame_visor_px": [visor_size(cam.view(raster), rows[REACTION])
                                                    for cam in (camera, reverse)],
                                 "options": diagnostics})
