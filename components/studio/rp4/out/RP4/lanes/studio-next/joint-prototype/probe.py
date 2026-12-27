"""Record the frozen SET objects, skeleton, and candidate fitting coordinates."""
import json
from pathlib import Path
import math

import bpy


def coords(vector):
    return [round(float(v), 6) for v in vector]


scene = bpy.context.scene
data = {"clock": [scene.frame_start, scene.frame_end, scene.render.fps, scene.unit_settings.scale_length],
        "camera": scene.camera.name, "objects": [], "armatures": {},
        "images": {image.name: [*image.size, bool(image.packed_file)] for image in bpy.data.images}}
scene.frame_set(1)
for obj in scene.objects:
    entry = {"name": obj.name, "type": obj.type, "parent": obj.parent.name if obj.parent else None,
             "parent_bone": obj.parent_bone, "hide_render": obj.hide_render}
    if obj.type == "MESH":
        entry.update({
            "vertices": len(obj.data.vertices),
            "bounds": [coords(obj.matrix_world @ __import__("mathutils").Vector(v)) for v in obj.bound_box],
            "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
            "modifiers": [[m.name, m.type] for m in obj.modifiers],
        })
    if obj.type == "ARMATURE":
        data["armatures"][obj.name] = {"matrix": list(map(coords, obj.matrix_world)), "bones": {},
                                       "frames": {}}
        for bone in obj.data.bones:
            data["armatures"][obj.name]["bones"][bone.name] = {
                "parent": bone.parent.name if bone.parent else None, "head": coords(bone.head_local),
                "tail": coords(bone.tail_local), "matrix": list(map(coords, bone.matrix_local))}
        for frame in (1, 49, 97, 145, 153, 163, 165, 169, 171, 181, 185, 288):
            scene.frame_set(frame)
            data["armatures"][obj.name]["frames"][frame] = {
                bone.name: {"head": coords(obj.matrix_world @ bone.head),
                            "tail": coords(obj.matrix_world @ bone.tail)}
                for bone in obj.pose.bones}
        scene.frame_set(1)
    data["objects"].append(entry)
Path("evidence/frozen-set-probe.json").write_text(json.dumps(data, indent=2) + "\n")
