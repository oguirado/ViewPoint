"""Measure evaluated boot soles and rig motion from the frozen Face scene in Blender."""

import json
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


ROOT = Path.cwd()
scene = bpy.context.scene
rig = scene.objects["Armature"]
body = scene.objects["GemDroid Studio"]
groups = {group.name: group.index for group in body.vertex_groups}
boots = {}
for foot, bones in (("right", (16, 17)), ("left", (20, 21))):
    boot_groups = {groups[f"bone_{bone}"] for bone in bones}
    boots[foot] = np.array([v.index for v in body.data.vertices if v.co.z < .14
                            and sum(g.weight for g in v.groups if g.group in boot_groups) > .80])
    if not len(boots[foot]):
        raise RuntimeError(f"No sole vertices found for {foot}")

frames = []
depsgraph = bpy.context.evaluated_depsgraph_get()
for frame in range(scene.frame_start, scene.frame_end + 1):
    scene.frame_set(frame)
    evaluated = body.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        if len(mesh.vertices) != len(body.data.vertices):
            raise RuntimeError("Boot indices need a topology-preserving evaluated mesh")
        points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3)
        matrix = np.array(evaluated.matrix_world, dtype=np.float64)
        item = dict(frame=frame, root_z_m=round(rig.location.z, 6))
        for side, indices in boots.items():
            world = points[indices] @ matrix[:3, :3].T + matrix[:3, 3]
            sole = world[world[:, 2] <= world[:, 2].min() + .004]
            pos = sole.mean(axis=0)
            view = world_to_camera_view(scene, scene.camera, Vector(pos))
            item[side] = dict(sole_z_m=round(float(world[:, 2].min()), 6),
                              xy_m=[round(float(v), 6) for v in pos[:2]],
                              image_xy=[round(v, 5) for v in view[:2]])
        frames.append(item)
    finally:
        evaluated.to_mesh_clear()

path = ROOT / "evidence" / "sole-trace.json"
path.write_text(json.dumps(dict(scene=str(Path(bpy.data.filepath).resolve()),
                               camera_space_xy="normalized bottom-left origin",
                               sole_vertices={k: len(v) for k, v in boots.items()},
                               frames=frames), separators=(",", ":")) + "\n", encoding="utf-8")
print(path)
