"""Measure U4 head-relative antenna motion and the original overlap channels."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy

from geometry_gate import antenna_metrics
from scene import FILM, View, antenna_summary

scene = bpy.context.scene
for obj in scene.objects:
    if "antenna" not in obj.name:
        continue
    print(obj.name, "bind groups", [(g.index,g.name) for g in obj.vertex_groups])
    data = obj.data.shape_keys
    print([(k.name,k.value,k.relative_key.name) for k in data.key_blocks] if data else None)
    if data and data.animation_data and data.animation_data.action:
        for curve in data.animation_data.action.fcurves:
            print(curve.data_path, [(round(k.co.x,2),round(k.co.y,3)) for k in curve.keyframe_points])
geo = antenna_metrics(scene, View, FILM)
print(antenna_summary(geo))
for side, rows in geo.items():
    print(side, [(r["frame"], [round(x,1) for x in r["tip_delta_mm"]]) for r in rows])
