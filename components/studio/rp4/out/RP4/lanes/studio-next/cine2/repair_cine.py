"""Refit the close-up hardware in rest space while retaining the source rig and edit."""
import json
from math import cos, pi, sin, tau
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from inspect_mesh import rig_signature

SCENE = bpy.context.scene
ARM = SCENE.objects["Armature"]
STUDIO = SCENE.objects["GemDroid Studio"]
Z_AXIS = Vector((0, 0, 1))
BLUE = (0.027, 0.205, 0.385)


def enamel(name, rgb, metallic=.25, roughness=.29, gradient=None, gradient_axis="Z"):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Coat Weight"].default_value = .28
    bsdf.inputs["Coat Roughness"].default_value = .26
    if gradient:
        coord = tree.nodes.new("ShaderNodeTexCoord")
        separate = tree.nodes.new("ShaderNodeSeparateXYZ")
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (*rgb, 1)
        ramp.color_ramp.elements[1].color = (*gradient, 1)
        tree.links.new(coord.outputs["Generated"], separate.inputs[0])
        tree.links.new(separate.outputs[gradient_axis], ramp.inputs[0])
        tree.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def orient_mesh(mesh, flat_faces=()):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    for face in bm.faces:
        face.smooth = face.index not in flat_faces
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def rig_mesh(name, mesh, weighting):
    obj = bpy.data.objects.new(name, mesh)
    SCENE.collection.objects.link(obj)
    obj.parent = ARM
    for bone, weights in weighting.items():
        group = obj.vertex_groups.new(name=bone)
        for weight, indices in weights.items():
            if weight > 0:
                group.add(indices, weight, "REPLACE")
    mod = obj.modifiers.new("Source skeletal motion", "ARMATURE")
    mod.object = ARM
    return obj


def surface_of_revolution(name, profile, materials, make_point, *, sides=128, loop=False):
    """Each (height, radius, material) row starts one surface strip."""
    verts = []
    rings = []
    for height, radius, _ in profile:
        count = sides if radius else 1
        rings.append(list(range(len(verts), len(verts) + count)))
        verts.extend(make_point(height, radius * cos(tau * i / sides), radius * sin(tau * i / sides))
                     for i in range(count))
    faces = []
    strips = []
    for i in range(len(rings) if loop else len(rings) - 1):
        low, high = rings[i], rings[(i + 1) % len(rings)]
        start = len(faces)
        for j in range(sides):
            k = (j + 1) % sides
            if len(low) == 1:
                face = (low[0], high[k], high[j])
            elif len(high) == 1:
                face = (low[j], low[k], high[0])
            else:
                face = (low[j], low[k], high[k], high[j])
            faces.append(face)
        strips.append((start, profile[i][2], profile[i][0] == profile[(i + 1) % len(profile)][0]))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    for material in materials:
        mesh.materials.append(material)
    flat = set()
    for start, index, planar in strips:
        for p in mesh.polygons[start:start + sides]:
            p.material_index = index
            if planar:
                flat.add(p.index)
    orient_mesh(mesh, flat)
    return mesh, rings


def rigid(mesh, bone):
    return rig_mesh(mesh.name, mesh, {bone: {1.0: list(range(len(mesh.vertices)))}})


def replace_mesh(obj, mesh):
    obj.modifiers.clear()
    obj.data = mesh


def repair_skin():
    bm = bmesh.new()
    bm.from_mesh(STUDIO.data)
    group = bm.verts.layers.deform.active
    deleted = []
    for v in bm.verts:
        x, _, z = v.co
        dominant = max(v[group].items(), key=lambda row: row[1])[0]
        if (dominant == 5 and z > 1.135) or (dominant in (8, 9) and x < -.480 and z < .850):
            deleted.append(v)
    bmesh.ops.delete(bm, geom=deleted, context="VERTS")
    bm.to_mesh(STUDIO.data)
    bm.free()
    for name in ("Right forearm end plate", "Right hand end plate"):
        SCENE.objects[name].hide_render = True
    return {"removed_legacy_vertices": len(deleted)}


def dome_shell():
    enamel_mat = enamel("Dome | lime gradient enamel", (.335, .515, .052), .17, .31,
                        (.040, .337, .077), gradient_axis="Y")
    underside = enamel("Dome | green edge gasket", (.081, .232, .071), .37, .34)
    profile = [
        (1.151, 0, 1), (1.151, .414, 1), (1.154, .425, 1), (1.160, .434, 0),
        (1.170, .438, 0), (1.184, .440, 0), (1.199, .440, 0), (1.225, .439, 0),
        (1.250, .434, 0), (1.275, .429, 0), (1.300, .423, 0), (1.325, .413, 0),
        (1.350, .400, 0), (1.375, .387, 0), (1.400, .372, 0), (1.425, .353, 0),
        (1.450, .334, 0), (1.475, .311, 0), (1.500, .279, 0), (1.520, .251, 0),
        (1.535, .220, 0), (1.549, .189, 0), (1.561, .152, 0), (1.570, .113, 0),
        (1.577, .073, 0), (1.580, .029, 0), (1.581, 0, 0),
    ]
    mesh, _ = surface_of_revolution("Dome | continuous enameled shell", profile, [enamel_mat, underside],
                                    lambda z, x, y: (x, y*.987 + .006, z), sides=160)
    rigid(mesh, "bone_5")


def neck_collar():
    trim = enamel("Neck | satin green alloy", (.077, .245, .103), .38)
    boot = enamel("Neck | spring-green enamel", (.19, .385, .068), .20, .33,
                  (.298, .443, .080))
    lip = enamel("Neck | olive seat", (.115, .255, .049), .31)
    profile = [
        (1.096, 0, 0), (1.096, .381, 0), (1.108, .420, 0),
        (1.127, .429, 1), (1.143, .428, 1), (1.156, .425, 1),
        (1.168, .424, 1), (1.181, .426, 2), (1.197, .421, 2),
        (1.209, .408, 2), (1.214, .387, 2), (1.214, 0, 2),
    ]
    mesh, rings = surface_of_revolution("Articulated neck seat", profile, [trim, boot, lip],
                                       lambda z, x, y: (x, y + .003, z))
    weights = {"bone_1": {}, "bone_5": {}}
    blends = (0, 0, 0, 0, .13, .28, .51, .76, .98, 1, 1, 1)
    for ring, blend in zip(rings, blends):
        weights["bone_1"].setdefault(1 - blend, []).extend(ring)
        weights["bone_5"].setdefault(blend, []).extend(ring)
    rig_mesh(mesh.name, mesh, weights)


def press_hardware():
    cuff = enamel("Forearm | gradient teal enamel", (.024, .257, .30), .23, .29,
                  (.055, .345, .167))
    rim = enamel("Wrist | brushed teal alloy", (.087, .335, .37), .48, .26)
    glove = enamel("Hand | cobalt enamel", (.015, .094, .235), .27, .31, BLUE)
    cuff_edge = enamel("Hand | anodized cobalt trim", (.040, .245, .423), .46, .23)
    gasket = enamel("Wrist | recessed elastomer", (.023, .058, .083), .06, .43)
    origin_x, origin_y = -.604, .0057

    def sleeve(z, x, y):
        return origin_x + x, origin_y + y, z

    profile = [
        (.642, 0, 0), (.642, .094, 0), (.643, .100, 1), (.647, .105, 1),
        (.653, .108, 1), (.659, .109, 1), (.668, .109, 0), (.832, .109, 0),
        (.839, .108, 0), (.846, .104, 0), (.853, .094, 0), (.853, 0, 0),
    ]
    mesh, _ = surface_of_revolution("Continuous right forearm shell", profile, [cuff, rim], sleeve)
    rigid(mesh, "bone_8")

    profile = [
        (.477, 0, 0), (.477, .014, 0), (.480, .028, 0), (.486, .048, 0),
        (.495, .065, 0), (.508, .080, 0), (.522, .093, 0), (.544, .104, 0),
        (.562, .108, 0), (.598, .109, 0), (.612, .109, 0),
        (.619, .108, 1), (.626, .108, 1), (.629, .109, 1), (.633, .112, 1),
        (.639, .112, 1), (.645, .110, 1), (.648, .105, 2), (.650, .100, 2),
        (.652, .093, 0), (.652, 0, 0),
    ]
    mesh, _ = surface_of_revolution("Continuous right hand and cuff", profile, [glove, cuff_edge, gasket], sleeve)
    SCENE.frame_set(215)
    bone = ARM.pose.bones["bone_9"]
    transform = ARM.matrix_world @ bone.matrix @ bone.bone.matrix_local.inverted()
    old_tip = Vector((-.5845590234, .0248310156, .4832136929))
    target = (transform @ old_tip).y
    hand_tip = max((transform @ v.co).y for v in mesh.vertices if v.co.z < .60)
    correction = (target - hand_tip) / transform[1][2]
    if abs(correction) > .02:
        raise RuntimeError(f"Hand refit would move the original contact by {correction:.5f} m")
    for vert in mesh.vertices:
        amount = max(0, min(1, (.56 - vert.co.z) / .05))
        vert.co.z += correction * amount
    mesh.update()
    rigid(mesh, "bone_9")
    new_tip = max((transform @ v.co).y for v in mesh.vertices if v.co.z < .60)

    old = SCENE.objects["PLAY Button"]
    amber = old.active_material
    cap = [
        (-.026, 0, 0), (-.026, .128, 0), (-.025, .133, 0), (-.023, .137, 0),
        (-.019, .13936, 0), (.044, .13936, 0), (.048, .137, 0),
        (.051, .133, 0), (.051, 0, 0),
    ]
    mesh, _ = surface_of_revolution("PLAY | continuous rounded cap", cap, [amber], lambda z, x, y: (x, y, z),
                                    sides=192)
    replace_mesh(old, mesh)
    old = SCENE.objects["Button collar"]
    steel = old.active_material
    collar = [
        (.153, .1467, 0), (.153, .1601, 0), (.154, .1616, 0), (.155, .16214, 0),
        (.195, .16214, 0), (.196, .1617, 0), (.197, .1601, 0), (.197, .1467, 0),
        (.196, .1451, 0), (.195, .1447, 0), (.155, .1447, 0), (.154, .1451, 0),
    ]
    mesh, _ = surface_of_revolution("PLAY | continuous bezel", collar, [steel],
                                    lambda y, x, z: (.22 + x, y, .91 + z), sides=192, loop=True)
    replace_mesh(old, mesh)
    return {"source_hand_press_y_m": target, "refitted_hand_press_y_m": new_tip,
            "press_plane_error_mm": abs(target - new_tip) * 1000}


def rounded_polygon(points, corner=.13):
    result = []
    for i, center in enumerate(points):
        before = center.lerp(points[i - 1], corner)
        after = center.lerp(points[(i + 1) % len(points)], corner)
        for t in (0, .25, .5, .75, 1):
            result.append((1 - t)**2 * before + 2 * t * (1 - t) * center + t**2 * after)
    return result


def cut_stone(name, origin, axis, points, profile, materials, corner):
    front = axis.normalized()
    right = front.cross(Z_AXIS).normalized()
    up = right.cross(front).normalized()
    outline = rounded_polygon(points, corner)
    verts = [origin + front * depth + factor * (right * p.x + up * p.y)
             for depth, factor, _ in profile for p in outline]
    faces = []
    n = len(outline)
    for i in range(len(profile) - 1):
        for j in range(n):
            k = (j + 1) % n
            faces.append((i*n+j, i*n+k, (i+1)*n+k, (i+1)*n+j))
    faces.extend([tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    for mat in materials:
        mesh.materials.append(mat)
    for p in mesh.polygons:
        row = min(p.index // n, len(profile) - 1)
        p.material_index = profile[row][2]
    orient_mesh(mesh, set(range(len(faces))))
    rigid(mesh, "bone_5")


def head_hardware():
    socket = enamel("Head hardware | smoked titanium", (.054, .103, .094), .65, .24)
    edge = enamel("Head hardware | polished champagne", (.35, .243, .112), .58, .24)
    gem = enamel("Head hardware | lilac glass", (.46, .284, .63), .38, .23)
    gem_face = enamel("Head hardware | lilac face", (.46, .322, .64), .31, .24)
    stem_mat = enamel("Antennae | green enamel", (.123, .381, .071), .35, .23)
    for sign, side in ((-1, "Right"), (1, "Left")):
        axis = Vector((sign * .44, .018, .898)).normalized()
        # Remain partly embedded through the original antenna root.
        origin = Vector((sign * .218, .006, 1.532))
        cross = Vector((0, 1, 0))
        perp = axis.cross(cross).normalized()
        profile = [
            (-.009, 0, 0), (-.009, .037, 0), (.016, .038, 0), (.024, .036, 1),
            (.029, .032, 1), (.035, .024, 2), (.191, .020, 2),
            (.203, .021, 1), (.210, .018, 1), (.217, .012, 0), (.217, 0, 0),
        ]
        mesh, _ = surface_of_revolution(f"{side} antenna | machined stem", profile, [socket, edge, stem_mat],
                                       lambda z, x, y: origin + axis*z + cross*x + perp*y, sides=64)
        rigid(mesh, "bone_5")
        star = [Vector(((.037 if i % 2 == 0 else .019) * sin(pi*i/5),
                        (.037 if i % 2 == 0 else .019) * cos(pi*i/5)))
                for i in range(10)]
        cut_stone(f"{side} antenna | rounded star", origin + axis * .232, Vector((sign*.12, -.87, .47)),
                  star, [(-.021,.69,0),(-.012,.95,1),(-.006,1,1),(.004,1,2),
                         (.013,.82,2),(.018,.55,3)], [socket, edge, gem, gem_face], .22)

        face = Vector((sign*.237, -.2760, 1.4135))
        normal = Vector((sign*.58, -.61, .54)).normalized()
        diamond = [Vector(p) for p in ((-.069, .002), (0, -.061), (.069, -.002), (0, .061))]
        cut_stone(f"{side} visor | sealed beveled jewel", face, normal, diamond,
                  [(-.025,1.06,0),(.006,1.06,0),(.012,1.016,1),(.014,.94,1),
                   (.020,.82,2),(.030,.65,2),(.032,.52,3)], [socket, edge, gem, gem_face], .16)


def configure(samples, denoise):
    SCENE.eevee.taa_render_samples = samples
    SCENE.eevee.use_motion_blur = True
    SCENE.eevee.motion_blur_shutter = .30
    SCENE.eevee.motion_blur_steps = 1
    SCENE.node_tree.nodes.get("Mix").inputs[0].default_value = denoise
    SCENE.render.image_settings.compression = 12
    SCENE.render.filepath = "//.runtime/delivery/"


def main():
    samples, blend = sys.argv[sys.argv.index("--") + 1:]
    geometry = repair_skin()
    dome_shell()
    neck_collar()
    geometry.update(press_hardware())
    head_hardware()
    configure(int(samples), float(blend))
    after = rig_signature()
    before = json.loads((ROOT / "evidence/source-motion.json").read_text())
    if after != before:
        diff = [r["frame"] for r, original in zip(after, before) if r != original]
        raise RuntimeError(f"Motion, lighting or camera changed on frames {diff[:10]}")
    (ROOT / "evidence/motion-identity.json").write_text(json.dumps(
        {"signature_equal": True, "frames": len(after), "cut_frames": [
            n["frame"] for o, n in zip(after, after[1:]) if o["camera"] != n["camera"]]}) + "\n")
    (ROOT / "evidence/geometry.json").write_text(json.dumps(geometry, indent=2) + "\n")
    SCENE.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "take.blend"), compress=True)


if __name__ == "__main__":
    main()
