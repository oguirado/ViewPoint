"""Inspect pinned target and local UAL anatomy in Blender."""
import json
from pathlib import Path
import bpy

ROOT = Path(__file__).resolve().parent
GLB = ROOT / ".runtime" / "assets" / "Universal Animation Library[Standard]" / "Unreal-Godot" / "UAL1_Standard.glb"


def inspect(rig):
    return {"object": rig.name, "matrix": [list(r) for r in rig.matrix_world],
            "action": rig.animation_data.action.name if rig.animation_data and rig.animation_data.action else None,
            "nla": [t.name for t in rig.animation_data.nla_tracks] if rig.animation_data else [],
            "bones": {b.name: {"parent": b.parent.name if b.parent else None,
                              "head": list(b.head_local), "tail": list(b.tail_local),
                              "constraints": [(c.name, c.type) for c in rig.pose.bones[b.name].constraints]}
                      for b in rig.data.bones}}


scene = bpy.context.scene
rig = scene.objects["Armature"]
body = [o for o in scene.objects if any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
result = {"version": bpy.app.version_string, "target": inspect(rig),
          "targets": [o.name for o in body],
          "meshes": [o.name for o in scene.objects if o.type == "MESH"],
          "camera_constraints": {o.name: [(c.name, c.type, getattr(getattr(c, "target", None), "name", None)) for c in o.constraints] for o in scene.objects if o.type == "CAMERA"},
          "render": [scene.render.engine, scene.eevee.taa_render_samples, scene.render.resolution_x, scene.render.resolution_y],
          "markers": [(m.frame, m.name, m.camera.name if m.camera else None) for m in scene.timeline_markers]}
action = rig.animation_data.action
result["target_curves"] = {p: sorted({round(k.co.x, 3) for c in action.fcurves if c.data_path == p for k in c.keyframe_points}) for p in set(c.data_path for c in action.fcurves)}
result["target_frames"] = {}
for t in (28,29,30,39,46,49,56,66,76,86,96,106,116,126,136,145,146,148,149,155,172,174,181,193,201):
    scene.frame_set(t)
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = rig.evaluated_get(graph)
    result["target_frames"][t] = {b.name: list(evaluated.matrix_world @ b.head) for b in evaluated.pose.bones}
old = set(bpy.data.objects)
old_actions = set(bpy.data.actions)
bpy.ops.import_scene.gltf(filepath=str(GLB))
result["sources"] = [inspect(o) for o in set(bpy.data.objects) - old if o.type == "ARMATURE"]
result["actions"] = {a.name: {"range": list(a.frame_range), "curves": len(a.fcurves)} for a in set(bpy.data.actions)-old_actions}
(ROOT / "evidence" / "probe.json").write_text(json.dumps(result, indent=2))
