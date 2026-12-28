"""Read the incumbent's evaluated CRT, actor, rig, and render settings."""
from pathlib import Path
import json
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "view-u2"))
from view import Raster, View


def bounds(obj):
    points = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
    center = sum(points, Vector((0, 0, 0))) / len(points)
    return list(center), [min(v[i] for v in points) for i in range(3)], [
        max(v[i] for v in points) for i in range(3)
    ]


def animation(data):
    if data is None or not data.animation_data:
        return []
    action = data.animation_data.action
    if not action:
        return []
    return [[curve.data_path, curve.array_index,
             [[*key.co, key.interpolation] for key in curve.keyframe_points]]
            for curve in action.fcurves]


def main():
    scene = bpy.context.scene
    result = {
        "version": bpy.app.version_string,
        "objects": [[obj.name, obj.type, [m.name if m else None for m in getattr(obj.data, "materials", [])]]
                    for obj in scene.objects],
        "markers": [[marker.name, marker.frame, marker.camera.name if marker.camera else None]
                    for marker in scene.timeline_markers],
        "frames": {},
        "lights": [[obj.name, obj.data.type, obj.data.energy, list(obj.location),
                    list(obj.rotation_euler), animation(obj), animation(obj.data)]
                   for obj in scene.objects if obj.type == "LIGHT"],
        "view": [scene.view_settings.view_transform, scene.view_settings.look, scene.view_settings.exposure],
        "render": [scene.render.engine, scene.eevee.taa_render_samples, scene.eevee.use_motion_blur],
    }
    names = [obj.name for obj in scene.objects if any(term in obj.name.lower() for term in
             ("crt", "chest", "right hand", "instrument visor", "floor", "wall", "play button", "torso"))]
    for f in (203, 215, 217, 218, 219, 221, 222, 228, 239, 240, 251, 263, 287):
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        view = View.from_object(scene.camera, graph, Raster.from_scene(scene))
        frame = {"camera": scene.camera.name, "objects": {}}
        for name in names:
            obj = scene.objects[name].evaluated_get(graph)
            center, low, high = bounds(obj)
            frame["objects"][name] = {
                "center": center, "bounds": [low, high],
                "pixel": view.project(center).pixel, "matrix": [list(r) for r in obj.matrix_world],
                "material_nodes": [
                    [material.name, animation(material.node_tree),
                     [[node.name, node.type, [[i.name, i.default_value] for i in node.inputs
                                             if i.type == "VALUE" and "strength" in i.name.lower()]]
                      for node in material.node_tree.nodes]]
                    for material in getattr(obj.data, "materials", []) if material and material.use_nodes
                ] if "CRT Screen" == name else [],
            }
        result["frames"][f] = frame
    (ROOT / "evidence" / "incumbent-probe.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
