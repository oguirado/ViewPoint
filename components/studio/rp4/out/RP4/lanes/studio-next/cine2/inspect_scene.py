import json
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

root = Path(__file__).resolve().parent
scene = bpy.context.scene
names = list(scene.objects)
rows = []
for obj in names:
    row = dict(name=obj.name, type=obj.type, parent=obj.parent.name if obj.parent else None,
               scale=list(obj.scale), location=list(obj.location), hidden=obj.hide_render,
               modifiers=[(m.name, m.type) for m in obj.modifiers])
    if obj.type == "MESH":
        row.update(vertices=len(obj.data.vertices), faces=len(obj.data.polygons),
                   materials=[(s.material.name, s.material.diffuse_color[:]) if s.material else None for s in obj.material_slots],
                   local_bounds=list(map(list, obj.bound_box)),
                   weights=[g.name for g in obj.vertex_groups])
    rows.append(row)
projections = {}
for frame in (36, 127, 210, 214, 219, 232, 240, 251, 270, 288):
    scene.frame_set(frame)
    cam = scene.camera
    projections[frame] = {}
    for obj in names:
        if obj.type not in {"MESH", "EMPTY"} or obj.hide_render:
            continue
        verts = [obj.matrix_world @ Vector(b) for b in obj.bound_box] if obj.type == "MESH" else [obj.matrix_world.translation]
        uv = [world_to_camera_view(scene, cam, point) for point in verts]
        projections[frame][obj.name] = [round(min(v.x for v in uv)*1920, 1),
                                       round((1-max(v.y for v in uv))*1080, 1),
                                       round(max(v.x for v in uv)*1920, 1),
                                       round((1-min(v.y for v in uv))*1080, 1)]
settings = {name: getattr(scene.eevee, name) for name in dir(scene.eevee)
            if name.startswith(("use_", "motion_blur_", "taa_"))}
settings["render_motion_blur"] = getattr(scene.render, "use_motion_blur", None)
settings["version"] = bpy.app.version_string
(root/"evidence"/"scene-inspect.json").write_text(json.dumps(dict(settings=settings, objects=rows, projections=projections), indent=2)+"\n")
