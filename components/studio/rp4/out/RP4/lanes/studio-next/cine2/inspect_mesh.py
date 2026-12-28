from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
scene = bpy.context.scene
obj = scene.objects["GemDroid Studio"]
arm = scene.objects["Armature"]

def bound(vertices):
    return [[round(f(v[i] for v in vertices), 5) for i in range(3)] for f in (min, max)]

def rig_signature():
    def vector_bytes(values):
        return struct.pack("<" + "d" * len(values), *values)

    objects = sorted((o for o in scene.objects if o.animation_data and o.animation_data.action
                      or o.type in {"ARMATURE", "CAMERA", "LIGHT"}), key=lambda o: o.name)
    rows = []
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        digest = hashlib.sha256()
        for o in objects:
            digest.update(o.name.encode())
            digest.update(vector_bytes([v for row in o.matrix_world for v in row]))
            if o.type == "ARMATURE":
                for bone in o.pose.bones:
                    digest.update(vector_bytes([v for row in bone.matrix for v in row]))
            if o.type == "CAMERA":
                d = o.data
                focus = d.dof
                digest.update(vector_bytes([d.lens, d.sensor_width, d.sensor_height, d.shift_x,
                                            d.shift_y, focus.use_dof, focus.focus_distance,
                                            focus.aperture_fstop]))
                if focus.focus_object:
                    digest.update(vector_bytes(list(focus.focus_object.matrix_world.translation)))
            if o.type == "LIGHT":
                digest.update(vector_bytes([o.data.energy, *o.data.color]))
        rows.append({"frame": frame, "camera": scene.camera.name, "digest": digest.hexdigest()})
    return rows

def component_data(distance):
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    bmesh.ops.remove_doubles(mesh, verts=list(mesh.verts), dist=distance)
    mesh.verts.index_update()
    layer = mesh.verts.layers.deform.active
    seen = set()
    result = []
    for v in mesh.verts:
        if v in seen:
            continue
        component = [v]
        seen.add(v)
        for current in component:
            for edge in current.link_edges:
                other = edge.other_vert(current)
                if other not in seen:
                    seen.add(other)
                    component.append(other)
        if len(component) < 8:
            continue
        weights = Counter()
        for vert in component:
            weights.update(dict(vert[layer].items()))
        result.append(dict(vertices=len(component), boundary_edges=sum(e.is_boundary for v in component for e in v.link_edges)//2,
                           bounds=bound([v.co for v in component]),
                           strongest=[(obj.vertex_groups[i].name, round(w/len(component),3)) for i,w in weights.most_common(5)]))
    mesh.free()
    return sorted(result, key=lambda x:-x["vertices"])

if __name__ == "__main__":
    signature = rig_signature()
    scene.frame_set(1)
    data = {
        "scale": list(obj.matrix_world.to_scale()),
        "matrix_world": [list(r) for r in obj.matrix_world],
        "arm_world": [list(r) for r in arm.matrix_world],
        "bones": {b.name:{"head": list(b.head_local), "tail": list(b.tail_local)} for b in arm.data.bones},
        "dofs": {o.name: [o.data.lens, o.data.dof.use_dof, o.data.dof.aperture_fstop] for o in scene.objects if o.type=="CAMERA"},
        "components": component_data(0.000025),
    }
    (ROOT / "evidence" / "mesh-inspect.json").write_text(json.dumps(data, indent=2) + "\n")
    (ROOT / "evidence" / "source-motion.json").write_text(json.dumps(signature, indent=2) + "\n")
