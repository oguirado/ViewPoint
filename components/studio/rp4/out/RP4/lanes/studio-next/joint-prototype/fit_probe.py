"""Read the frozen skin's rigid part ownership and sampled bone transforms."""
from collections import Counter, defaultdict
from pathlib import Path
import json

import bpy
from mathutils import Vector

scene = bpy.context.scene
rig = bpy.data.objects["Armature"]
skin = bpy.data.objects["GemDroid Studio"]
owners = [skin.vertex_groups[max(v.groups, key=lambda g: g.weight).group].name if v.groups
          else "unassigned" for v in skin.data.vertices]
local = defaultdict(list)
faces = Counter()
for v, owner in zip(skin.data.vertices, owners):
    local[owner].append(rig.data.bones[owner].matrix_local.inverted() @ skin.matrix_world @ v.co
                        if owner in rig.data.bones else v.co)
for p in skin.data.polygons:
    faces[','.join(sorted({owners[i] for i in p.vertices}))] += 1
data = {"faces": dict(faces), "groups": {}, "frames": {}}
for name, vertices in local.items():
    data["groups"][name] = {"count": len(vertices),
                            "bounds": [[round(fn(v[i] for v in vertices), 6) for fn in (min,max)]
                                       for i in range(3)]}
for frame in range(1, 289):
    scene.frame_set(frame)
    data["frames"][frame] = {bone.name: [[float(v) for v in row] for row in rig.matrix_world @ bone.matrix]
                             for bone in rig.pose.bones}
for ob in scene.objects:
    if ob.type == "LIGHT":
        print("LIGHT", ob.name, ob.data.energy)
for node in skin.data.materials[0].node_tree.nodes:
    print("PBR", node.name, getattr(getattr(node, "image",None),"name",None))
print("SKIN", skin.matrix_world, skin.matrix_parent_inverse)
Path("evidence/fitting-probe.json").write_text(json.dumps(data, separators=(",",":")) + "\n")
