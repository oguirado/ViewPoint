"""Inspect the accepted rig, prop surfaces and source contact."""
import json
from pathlib import Path

import bpy
from mathutils import Vector

scene = bpy.context.scene
rig = scene.objects["Armature"]
hand = scene.objects["Continuous right hand and cuff"]

def tup(vector):
    return [round(x, 6) for x in vector]

def shape(obj, graph):
    ev = obj.evaluated_get(graph)
    points = [ev.matrix_world @ v.co for v in ev.data.vertices]
    ends = [[min(p[i] for p in points), max(p[i] for p in points)] for i in range(3)]
    return {"aabb": ends, "n": len(points), "matrix": [tup(row) for row in ev.matrix_world],
            "parents": [obj.parent.name if obj.parent else None, obj.parent_type, obj.parent_bone],
            "constraints": [(c.name, c.type) for c in obj.constraints],
            "modifiers": [(m.name, m.type) for m in obj.modifiers]}

names = [o.name for o in scene.objects if any(term in o.name.lower()
         for term in ("play", "button", "crt", "antenna", "right hand", "right wrist", "right forearm", "upper arm"))]
data = {"render": [scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
                   scene.eevee.taa_render_samples, scene.render.use_motion_blur],
        "bones": {b.name: [b.parent.name if b.parent else None, b.rotation_mode,
                           [(c.name, c.type, c.influence) for c in b.constraints], b.length]
                  for b in rig.pose.bones},
        "actions": {o.name: [o.animation_data.action.name if o.animation_data.action else None,
                            len(o.animation_data.drivers), len(o.animation_data.nla_tracks)]
                    for o in [rig, *(scene.objects[n] for n in names)] if o.animation_data},
        "meshes": {}, "frames": {}}
distal = [v.index for v in hand.data.vertices if v.co.z < .60]
for f in (202, 203, 206, 209, 211, 212, 213, 214, 215, 216, 217, 218, 219, 220, 221,
          222, 223, 224, 225, 228, 230, 235, 239, 240, 245, 248, 252, 257, 265, 273, 288):
    scene.frame_set(f)
    graph = bpy.context.evaluated_depsgraph_get()
    he = hand.evaluated_get(graph)
    cap = scene.objects["PLAY Button"].evaluated_get(graph)
    pts = [he.matrix_world @ he.data.vertices[i].co for i in distal]
    tip = max(pts, key=lambda p:p.y)
    re = rig.evaluated_get(graph)
    data["frames"][f] = {"tip": tup(tip), "distal_count":len(pts),
        "front": min((cap.matrix_world @ v.co).y for v in cap.data.vertices),
        "arm": {n: [tup(re.matrix_world @ re.pose.bones[n].head),
                     tup(re.pose.bones[n].rotation_quaternion)] for n in ("bone_7","bone_8","bone_9")},
        "camera": scene.camera.name}
    if f == 215:
        data["meshes"] = {n:shape(scene.objects[n], graph) for n in names if scene.objects[n].type == "MESH"}
        data["hand_local_extremes"] = [[min(v.co[i] for v in hand.data.vertices),
                                       max(v.co[i] for v in hand.data.vertices)] for i in range(3)]
        data["tip_cluster"] = [[i, *tup(he.matrix_world @ he.data.vertices[i].co)]
                               for i in sorted(distal,key=lambda i: (he.matrix_world @ he.data.vertices[i].co).y)[-20:]]
        data["prop"] = {n: {"loc": tup(scene.objects[n].location),
                            "parent": str(scene.objects[n].parent),
                            "groups": [(m.name, m.type) for m in scene.objects[n].modifiers]}
                        for n in ("PLAY Button","PLAY triangle")}
        data["antenna_local"] = {n: [tup(scene.objects[n].location),
          [[min(v.co[i] for v in scene.objects[n].data.vertices),
            max(v.co[i] for v in scene.objects[n].data.vertices)] for i in range(3)],
          [tup(r) for r in scene.objects[n].matrix_parent_inverse]]
          for n in names if "antenna" in n.lower()}
Path("evidence/probe.json").write_text(json.dumps(data, indent=2)+"\n")
