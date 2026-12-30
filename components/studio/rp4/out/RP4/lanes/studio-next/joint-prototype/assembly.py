"""Author rigid, atlas-fitted GemDroid bearings and exterior in the archived SET."""
from collections import defaultdict
import json
from math import acos, asin, ceil, cos, degrees, pi, radians, sin, sqrt
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform
import numpy as np

ROOT = Path(__file__).resolve().parent
RIG = bpy.data.objects["Armature"]
SKIN = bpy.data.objects["GemDroid Studio"]
SCENE = bpy.context.scene
PBR = SKIN.data.materials[0]
CONTROL = [SKIN, *(o for o in SCENE.objects if o.type == "MESH" and o.name.startswith("Right "))]
CANDIDATE = bpy.data.collections.new("GemDroid template | mechanical assemblies")
SCENE.collection.children.link(CANDIDATE)
REST = {int(b.name.split("_")[1]): b.matrix_local.copy() for b in RIG.data.bones}
CENTERS = {i: mat.translation.copy() for i, mat in REST.items()}
FOLLOWS = {}
PROJECTORS = {}
# Bore radius, parent's bone, child's bone, following landmark and semantic ID.
JOINTS = [
    (.055, 6, 7, 8, "R.shoulder"), (.050, 7, 8, 9, "R.elbow"),
    (.044, 8, 9, None, "R.wrist"), (.055, 10, 11, 12, "L.shoulder"),
    (.050, 11, 12, 13, "L.elbow"), (.044, 12, 13, None, "L.wrist"),
    (.020, 0, 14, 15, "R.hip"), (.018, 14, 15, 16, "R.knee"),
    (.046, 15, 16, None, "R.ankle"), (.020, 0, 18, 19, "L.hip"),
    (.018, 18, 19, 20, "L.knee"), (.046, 19, 20, None, "L.ankle"),
]
STEM_RATIO = .20


def unit(v):
    return v.normalized()


def material(name, color, metal, rough):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    return mat


BEARING = material("GemDroid | blued bearing steel", (.059, .112, .154), .62, .34)
BUSH = material("GemDroid | bead-blasted socket housing", (.175, .206, .221), .67, .42)
TREAD = material("GemDroid | graphite tread", (.024, .028, .031), .12, .62)
STEEL = material("GemDroid | brushed stainless lip", (.31, .34, .37), .72, .29)


def link(name, data, bone=None, origin=None):
    obj = bpy.data.objects.new(name, data)
    CANDIDATE.objects.link(obj)
    if bone is not None:
        if bone not in FOLLOWS:
            follow = link(f"Motion | bone_{bone}", None)
            follow.empty_display_size = .021
            constraint = follow.constraints.new("COPY_TRANSFORMS")
            constraint.target = RIG
            constraint.subtarget = f"bone_{bone}"
            FOLLOWS[bone] = follow
        obj.parent = FOLLOWS[bone]
        obj.matrix_parent_inverse = Matrix.Identity(4)
        obj.location = origin if origin is not None else Vector((0, 0, 0))
        obj["bone_id"] = bone
    return obj


def build_projectors():
    SKIN.data.calc_loop_triangles()
    uv = SKIN.data.uv_layers.active.data
    owners = {v.index: int(SKIN.vertex_groups[max(v.groups, key=lambda group: group.weight)
                                                 .group].name.split("_")[1])
              for v in SKIN.data.vertices}
    poly = defaultdict(list)
    for tri in SKIN.data.loop_triangles:
        poly[owners[tri.vertices[0]]].append((tuple(tri.vertices), tuple(uv[i].uv.copy() for i in tri.loops)))
    world = [v.co.copy() for v in SKIN.data.vertices]
    for bone, faces in poly.items():
        PROJECTORS[bone] = (BVHTree.FromPolygons(world, [p[0] for p in faces], all_triangles=True),
                            faces, world)
    return owners


def project(obj, bone):
    tree, source, points = PROJECTORS[bone]
    to_rest = REST[bone]
    projected = {}
    for v in obj.data.vertices:
        point, _, face, _ = tree.find_nearest(to_rest @ v.co)
        verts, uvs = source[face]
        try:
            projected[v.index] = barycentric_transform(
                point, *(points[i] for i in verts), *(Vector((*uv, 0)) for uv in uvs)).to_2d()
        except ValueError:
            projected[v.index] = uvs[0]
    layer = obj.data.uv_layers.new(name="GemDroid projected baked atlas")
    for loop in obj.data.loops:
        layer.data[loop.index].uv = projected[loop.vertex_index]


def mesh(name, bone, vertices, faces, mat, origin=None, smooth=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    bm = bmesh.new()
    bm.from_mesh(data)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(data)
    bm.free()
    obj = link(name, data, bone, origin)
    data.materials.append(mat)
    if smooth:
        for polygon in data.polygons:
            polygon.use_smooth = len(polygon.vertices) <= 4
    if mat == PBR:
        project(obj, bone)
    return obj


def frame_basis(axis, preferred=None):
    side = axis.cross(preferred if preferred is not None else Vector((0, 0, 1)))
    if side.length < .01:
        side = axis.cross(Vector((0, 1, 0)))
    side.normalize()
    return side, unit(axis.cross(side))


def ring_surface(faces, start, stop, sides, wrap=False):
    for a in range(start, stop):
        b = start if wrap and a == stop - 1 else a + 1
        faces.extend([(a*sides+i, a*sides+(i+1)%sides, b*sides+(i+1)%sides, b*sides+i)
                      for i in range(sides)])


def loft(name, bone, a, b, profiles, mat=PBR, sides=16, square=2.8, preferred=None, tip_offset=None):
    axis = unit(b - a)
    x, y = frame_basis(axis, preferred)
    verts = []
    for t, w, h in profiles:
        center = a.lerp(b, t)
        if t == 1 and tip_offset is not None:
            center += tip_offset
        for i in range(sides):
            angle = 2*pi*i/sides
            c, s = cos(angle), sin(angle)
            verts.append(center + x * (w*np.copysign(abs(c)**(2/square), c))
                         + y * (h*np.copysign(abs(s)**(2/square), s)))
    faces = [tuple(range(sides-1, -1, -1))]
    ring_surface(faces, 0, len(profiles)-1, sides)
    faces.append(tuple(range(len(verts)-sides, len(verts))))
    return mesh(name, bone, verts, faces, mat, smooth=True)


def sphere(name, bone, center, radius, sides, rows):
    verts = [Vector((0, 0, radius))]
    for j in range(1, rows):
        theta = pi*j/rows
        verts.extend(Vector((radius*sin(theta)*cos(2*pi*i/sides),
                             radius*sin(theta)*sin(2*pi*i/sides), radius*cos(theta)))
                     for i in range(sides))
    lower = len(verts)
    verts.append(Vector((0, 0, -radius)))
    part = []
    ring_surface(part, 0, rows-2, sides)
    faces = [tuple(i+1 for i in face) for face in part]
    faces.extend((0, i+1, (i+1)%sides+1) for i in range(sides))
    tail = lower-sides
    faces.extend((lower, tail+(i+1)%sides, tail+i) for i in range(sides))
    return mesh(name, bone, verts, faces, BEARING, origin=center, smooth=True)


def bearing_ball(name, bone, radius, frequency):
    base = bmesh.new()
    bmesh.ops.create_icosphere(base, subdivisions=1, radius=1)
    vertices, lookup, faces = [], {}, []

    def index(point):
        key = tuple(round(component, 6) for component in point)
        if key not in lookup:
            lookup[key] = len(vertices)
            vertices.append(point * radius)
        return lookup[key]

    for face in base.faces:
        a,b,c = (v.co for v in face.verts)
        rows = [[index((a+(b-a)*(i/frequency)+(c-a)*(j/frequency)).normalized())
                 for j in range(frequency-i+1)] for i in range(frequency+1)]
        for i in range(frequency):
            for j in range(frequency-i):
                faces.append((rows[i][j], rows[i+1][j], rows[i][j+1]))
                if j+1 < frequency-i:
                    faces.append((rows[i][j+1], rows[i+1][j], rows[i+1][j+1]))
    base.free()
    obj = mesh(name, bone, vertices, faces, BEARING, smooth=True)
    welded = bmesh.new()
    welded.from_mesh(obj.data)
    bmesh.ops.remove_doubles(welded, verts=list(welded.verts), dist=.000001)
    bmesh.ops.recalc_face_normals(welded, faces=list(welded.faces))
    welded.to_mesh(obj.data)
    welded.free()
    return obj


def join_rings(faces, a, b):
    i = j = 0
    while i < len(a) or j < len(b):
        step_a = (i+1)*len(b)
        step_b = (j+1)*len(a)
        p,q = a[i%len(a)], b[j%len(b)]
        if step_a == step_b:
            faces.append((p, a[(i+1)%len(a)], b[(j+1)%len(b)], q))
            i += 1
            j += 1
        elif step_a < step_b:
            faces.append((p, a[(i+1)%len(a)], q))
            i += 1
        else:
            faces.append((p, b[(j+1)%len(b)], q))
            j += 1


def cup(name, bone, center, axis, r, clearance, opening, sides, pitch):
    x, y = frame_basis(axis)
    # The closed annular shell exposes its actual inner spherical race at the mouth.
    # A small rear service bore avoids a pole and stays inside the fixed mounting boss.
    last = radians(176)
    rows = ceil((last-opening) / radians(pitch))
    thickness = min(.006, r*.16)
    angles = [opening + (last-opening)*i/rows for i in range(rows+1)]
    rings = [(theta, r+clearance, sides) for theta in angles]
    rings += [(angles[i], r+clearance+thickness, sides if i == 0 else sides//2)
              for i in sorted({0, *range(rows, -1, -3)}, reverse=True)]
    verts, faces, indices = [], [], []
    for theta, radius, count in rings:
        count = max(6, count//4) if theta >= radians(169) else count
        indices.append(list(range(len(verts), len(verts)+count)))
        verts.extend(radius*(axis*cos(theta)+sin(theta)*(x*cos(2*pi*j/count)+y*sin(2*pi*j/count)))
                     for j in range(count))
    for a,b in zip(indices, indices[1:]):
        join_rings(faces, a, b)
    lip_start = len(faces)
    join_rings(faces, indices[-1], indices[0])
    obj = mesh(name, bone, verts, faces, BUSH, origin=center, smooth=True)
    obj.data.materials.append(STEEL)
    for p in obj.data.polygons:
        if p.index >= lip_start:
            p.material_index = 1
    return obj, thickness


def original_panel(bone, owners, name, truncate_y=None):
    """Keep this region's original exterior and UVs, then close its fixed backing."""
    input_mesh = SKIN.data
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("Original GemDroid atlas")
    old_uv = input_mesh.uv_layers.active.data
    verts = {v.index: bm.verts.new(REST[bone].inverted() @ v.co)
             for v in input_mesh.vertices if owners[v.index] == bone}
    for face in input_mesh.polygons:
        if face.vertices[0] not in verts:
            continue
        try:
            new = bm.faces.new([verts[i] for i in face.vertices])
        except ValueError:
            continue
        for loop, source in zip(new.loops, face.loop_indices):
            loop[uv].uv = old_uv[source].uv
        new.smooth = True
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=.000002)
    if truncate_y is not None:
        bmesh.ops.bisect_plane(bm, geom=list(bm.verts)+list(bm.edges)+list(bm.faces),
                             dist=.000002, plane_co=(0,truncate_y,0), plane_no=(0,1,0),
                             clear_inner=True, clear_outer=False)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    # A welded seam can contain a third tiny face inherited from the rigid cut.
    # Remove that sliver and close the resulting loop on the machined backing.
    for _ in range(3):
        extras = {f for e in bm.edges if len(e.link_faces)>2
                  for f in sorted(e.link_faces, key=lambda f: f.calc_area())[:-2]}
        if not extras:
            break
        bmesh.ops.delete(bm, geom=list(extras), context="FACES")
        bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    obj = link(name, data, bone)
    data.materials.append(PBR)
    data.materials.append(BUSH)
    for p in data.polygons:
        if not p.use_smooth:
            p.material_index = 1
    return obj


def fit_axes(parent, child, downstream, poses):
    grid_i = np.arange(1152)+.5
    z = 1-2*grid_i/len(grid_i)
    angle = grid_i*pi*(3-sqrt(5))
    grid = np.column_stack((np.sqrt(1-z*z)*np.cos(angle), np.sqrt(1-z*z)*np.sin(angle), z))
    nominal_stem = (unit(REST[child].inverted().to_3x3() @ (CENTERS[downstream]-CENTERS[child]))
                    if downstream is not None else Vector((0,0,-1) if child in (16,20) else (0,1,0)))
    nominal_mouth = unit(REST[parent].inverted().to_3x3() @ (CENTERS[child]-CENTERS[parent]))
    stems = np.vstack((nominal_stem, grid[grid @ nominal_stem > cos(radians(37))][::3]))
    mouths = np.vstack((nominal_mouth, grid[grid @ nominal_mouth > cos(radians(82))]))
    rel = poses[:, parent, :3, :3].transpose(0, 2, 1) @ poses[:, child, :3, :3]
    best = None
    for stem in stems:
        reach = np.degrees(np.arccos(np.clip(np.min((rel @ stem) @ mouths.T, axis=0), -1, 1)))
        penalty = .15*np.degrees(np.arccos(np.clip(mouths @ nominal_mouth, -1, 1)))
        penalty += .18*degrees(acos(float(np.clip(stem @ nominal_stem, -1, 1))))
        i = int(np.argmin(reach + penalty))
        score = reach[i] + penalty[i]
        if best is None or score < best[0]:
            best = (score, float(reach[i]), Vector(stem), Vector(mouths[i]))
    return best[1:]


def author_joint(radius, parent, child, downstream, name, poses):
    max_swing, stem_axis, mouth_axis = fit_axes(parent, child, downstream, poses)
    opening = radians(ceil(max_swing + degrees(asin(STEM_RATIO)) + 7))
    if opening >= radians(88):
        raise RuntimeError(f"{name} cannot retain the ball at fitted travel")
    parent_center = REST[parent].inverted() @ CENTERS[child]
    if radius >= .055:
        sides, frequency, pitch, clearance = 36, 6, 10, .00056
    elif radius >= .04:
        sides, frequency, pitch, clearance = 32, 6, 10, .00055
    else:
        sides, frequency, pitch, clearance = 22, 4, 14, .00048
    ball = bearing_ball(f"{name} | ball", child, radius, frequency)
    socket, thickness = cup(f"{name} | socket", parent, parent_center, mouth_axis,
                            radius, clearance, opening, sides, pitch)
    boss_front = radius+thickness-.004
    boss_rear = radius+thickness+.018
    boss_front_width = radius*.25
    boss_width = radius*.55
    if name.endswith((".hip", ".knee")):
        boss_front = radius+clearance+.001
    if name == "R.ankle":
        boss_rear = radius+thickness+.014
        boss_front_width = radius*.16
        boss_width = radius*.20
    boss = loft(f"{name} | rear bearing boss", parent, parent_center-mouth_axis*boss_front,
                parent_center-mouth_axis*boss_rear,
                [(0,boss_front_width,boss_front_width), (1,boss_width,boss_width)], BUSH, sides=10, square=2)
    stem = loft(f"{name} | keyed stem", child, stem_axis*(radius*.92), stem_axis*(radius+.017),
                [(0,radius*STEM_RATIO,radius*STEM_RATIO), (1,radius*STEM_RATIO,radius*STEM_RATIO)],
                STEEL, sides=16, square=2)
    return {"name": name, "ball": ball.name, "socket": socket.name, "boss": boss.name, "stem": stem.name,
            "bone_parent": parent, "bone_child": child, "ball_radius_m": radius, "race_clearance_m": clearance,
            "parent_center_local": list(parent_center), "mouth_axis_local": list(mouth_axis),
            "stem_axis_local": list(stem_axis), "max_fitted_swing_deg": max_swing,
            "mouth_half_angle_deg": degrees(opening), "stem_ratio": STEM_RATIO,
            "swing_hard_stop_deg": degrees(opening)-degrees(asin(STEM_RATIO)),
            "twist": "free axial rotation of the spherical seat", "socket_thickness_m": thickness,
            "sides": sides,
            "rear_boss_fit":{"start_from_pivot_m":boss_front, "end_from_pivot_m":boss_rear,
                             "start_radius_m":boss_front_width, "end_radius_m":boss_width}}


def limb_housing(name, bone, a, b, radii):
    wa, wb = radii
    return loft(name, bone, a, b,
                [(0,.38*wa,.40*wa), (.16,.85*wa,.78*wa), (.30,wa,.91*wa),
                 (.66,wb,.83*wb), (.84,.82*wb,.70*wb), (1,.32*wb,.36*wb)])


def tread_and_boot(side, bone, stand_z):
    shift = -.037 if side == "R" else .030
    a, b = Vector((shift, .010, stand_z)), Vector((shift, .010, .022))
    profile = [(0,.104,.107), (.045,.111,.113), (.11,.111,.113), (.15,.104,.108)]
    sole = loft(f"{side}.boot | load-bearing sole", bone, a, b, profile, TREAD,
                sides=32, square=4.1)
    loft(f"{side}.boot | armored upper", bone, a, b,
         [(.11,.100,.105), (.16,.112,.117), (.37,.114,.115), (.55,.096,.103),
          (.74,.071,.079), (1,.036,.039)], sides=32, square=3.3)
    return sole.name


def bore_relief(target, bone, center, radius):
    """Cut a local clearance envelope while retaining the exterior atlas."""
    cutter = sphere("Temporary swept-seat clearance", bone, center, radius, 24, 12)
    cut(target, cutter)


def cut(target, cutter, solver="EXACT"):
    bpy.context.view_layer.update()
    mod = target.modifiers.new("Machined articulation relief", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = solver
    mod.object = cutter
    old = target.data
    dg = bpy.context.evaluated_depsgraph_get()
    data = bpy.data.meshes.new_from_object(target.evaluated_get(dg), preserve_all_data_layers=True,
                                           depsgraph=dg)
    if not data.polygons or not data.uv_layers:
        raise RuntimeError(f"articulation relief erased the exterior or atlas: {target.name}")
    target.modifiers.remove(mod)
    target.data = data
    bpy.data.meshes.remove(old)
    cutter_data = cutter.data
    bpy.data.objects.remove(cutter, do_unlink=True)
    bpy.data.meshes.remove(cutter_data)


def signed_volume(data):
    bm = bmesh.new()
    bm.from_mesh(data)
    value = bm.calc_volume(signed=True)
    bm.free()
    return value


def simplify(obj, target):
    obj.data.calc_loop_triangles()
    mod = obj.modifiers.new("Closed atlas LOD", "DECIMATE")
    mod.ratio = target / len(obj.data.loop_triangles)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    old = obj.data
    data = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), preserve_all_data_layers=True,
                                           depsgraph=dg)
    obj.modifiers.remove(mod)
    obj.data = data
    bpy.data.meshes.remove(old)


def machine_hip_pocket(torso, thighs):
    """Face the inside lower torso above the full matched thigh envelope."""
    padding = .002
    samples = 1149
    normal = Vector((-.25,1,-.5)).normalized()
    mesh_points = {obj.name: [v.co.copy() for v in obj.data.vertices] for obj in thighs}
    envelope = (-float("inf"),None,None)
    for i in range(samples):
        frame, sub = i//4+1, (i%4)/4
        SCENE.frame_set(frame, subframe=sub)
        inverse = torso.matrix_world.inverted()
        for thigh in thighs:
            transform = inverse @ thigh.matrix_world
            upper = max(normal.dot(transform @ point) for point in mesh_points[thigh.name])
            envelope = max(envelope,(upper,frame+sub,thigh.name))
    plane_offset = envelope[0]+padding
    before = signed_volume(torso.data)
    shell = bmesh.new()
    shell.from_mesh(torso.data)
    bmesh.ops.bisect_plane(shell, geom=list(shell.verts)+list(shell.edges)+list(shell.faces),
                           dist=.000001, plane_co=normal*plane_offset, plane_no=normal,
                           clear_inner=True, clear_outer=False)
    bmesh.ops.delete(shell, geom=[v for v in shell.verts if not v.link_faces], context="VERTS")
    caps = bmesh.ops.holes_fill(shell, edges=[e for e in shell.edges if e.is_boundary], sides=0)["faces"]
    for cap in caps:
        cap.material_index = 1
    bmesh.ops.recalc_face_normals(shell, faces=list(shell.faces))
    if not caps or any(not e.is_manifold for e in shell.edges):
        raise RuntimeError("the lower torso clearance face did not close the shell")
    after = shell.calc_volume(signed=True)
    if not before > 0 or not .95 <= after/before <= 1.00001:
        raise RuntimeError(f"hip relief changed the torso volume excessively: {before} to {after}")
    shell.to_mesh(torso.data)
    shell.free()
    return {"input_pose_samples":samples,"padding_mm":padding*1000,"plane_normal_torso_local":list(normal),
            "plane_offset_m":plane_offset,
            "worst_pose":envelope[1],"limiting_part":envelope[2],"torso_before_volume_m3":before,
            "torso_after_volume_m3":after,"torso_volume_preserved_fraction":after/before,
            "contact":"closed machined clearance plane fitted over the archived left thigh sweep"}


def make_exterior(joints, owners):
    torso = original_panel(1, owners, "GemDroid | original baked torso", truncate_y=-.166)
    head = original_panel(5, owners, "GemDroid | original baked head")
    simplify(head, 3450)
    simplify(torso, 1900)
    soles = {}
    by = {j["name"]: j for j in joints}
    for side, b in {"R": (6,7,8,9,14,15,16), "L": (10,11,12,13,18,19,20)}.items():
        clav, upper, fore, hand, thigh, shin, boot = b
        for bone, end, label, widths in [(upper, fore, "upper arm", (.108,.079)),
                                         (fore, hand, "forearm", (.078,.093)),
                                         (thigh, shin, "upper leg", (.024,.023)),
                                         (shin, boot, "lower leg", (.079,.088))]:
            v = REST[bone].inverted() @ CENTERS[end]
            progress = {upper:(.31,.74), fore:(.22,.69), thigh:(.57,.72), shin:(.23,.64)}
            a, z = progress[bone]
            start, tip = v*a, v*z
            part = limb_housing(f"{side}.{label} | pressure shell", bone, start, tip, widths)
            part["exterior_role"] = label
        glove = original_panel(hand, owners, f"{side}.hand | original baked glove", truncate_y=.011)
        soles[side] = tread_and_boot(side, boot, -.088643 if side == "R" else -.088508)
        upper_boot = bpy.data.objects[f"{side}.boot | armored upper"]
        for label, target, bone in (("wrist",glove,hand),("ankle",upper_boot,boot)):
            joint = by[f"{side}.{label}"]
            if label == "wrist":
                simplify(target, 440)
            bore_radius = joint["ball_radius_m"]+joint["socket_thickness_m"]+.0040
            bore_relief(target, bone, Vector(), bore_radius)
        # Tie each seat back to the carrying segment with a fixed, enclosed mount.
        for joint in [by[f"{side}.{label}"] for label in ("shoulder","elbow","wrist","hip","knee","ankle")]:
            parent, child = joint["bone_parent"], joint["bone_child"]
            radius = joint["ball_radius_m"]
            p = Vector(joint["parent_center_local"])
            axis = Vector(joint["mouth_axis_local"])
            stem = Vector(joint["stem_axis_local"])
            rear = p-axis*(radius+joint["socket_thickness_m"]+.012)
            if parent in (clav, 0):
                toward = unit(-p)
                target = p+toward*(.155 if parent == clav else .115)
                mat = PBR if parent in PROJECTORS else BUSH
            else:
                target = p*(.65 if parent == thigh else .56 if parent == shin else .52)
                mat = PBR
            rw = min(radius*.43, .022)
            near_width = rw*.68 if joint["name"] == "R.ankle" else rw
            if joint["name"] == "R.ankle":
                joint["socket_mount_stop_fit"] = {"near_radius_m":near_width,
                                                 "relieved_part":f"{side}.boot | armored upper"}
            tip_offset = None
            if joint["name"] == "R.hip":
                # Raise the far ring into the torso. Preserve the boss-side rings.
                tip_offset = Vector((0,-.055,0))
                joint["socket_mount_fit"] = {
                    "carrier":"GemDroid | original baked torso",
                    "endpoint_before_adjustment_socket_parent_local_m":list(target),
                    "endpoint_adjustment_socket_parent_local_m":list(tip_offset),
                }
            fixed = loft(f'{joint["name"]} | fixed socket mount', parent, rear, target,
                         [(0,near_width,near_width), (.32,near_width*1.09,near_width),
                          (1,rw*1.35,rw*1.2)], mat,
                         sides=10, square=2.5, tip_offset=tip_offset)
            if joint["name"] in ("R.elbow", "L.knee", "R.knee"):
                relief_radius = radius+(.0025 if radius > .04 else .0015)
                cutter = sphere("Temporary ball sweep clearance", parent, p, relief_radius, 16, 8)
                cut(fixed, cutter)
                joint["socket_mount_ball_clearance_cut_m"] = relief_radius
            terminal = child in (boot, hand)
            stem_end = stem*(radius+(.0155 if terminal else .014))
            if child == boot:
                target = Vector((0,-.030,-.072) if side == "R" else (.030,.010,-.070))
            elif child == hand:
                tree = BVHTree.FromPolygons([v.co.copy() for v in glove.data.vertices],
                                           [list(p.vertices) for p in glove.data.polygons])
                point, _, _, _ = tree.ray_cast(stem_end, stem)
                target = (point + stem*.008 if point is not None
                          else tree.find_nearest(stem*(radius+.045))[0])
            else:
                next_bone = {upper:fore, fore:hand, thigh:shin, shin:boot}[child]
                fraction = .65 if child == thigh else .50
                target = REST[child].inverted() @ CENTERS[next_bone] * fraction
            sw = radius*STEM_RATIO*.92
            if terminal:
                joint["ball_mount_fit"] = {
                    "carrier":upper_boot.name if child == boot else glove.name,
                    "start_child_local_m":list(stem_end),
                    "endpoint_child_local_m":list(target),
                    "purpose":"Route the fixed mount outside the swept socket mouth to preserve stem-first contact.",
                }
            loft(f'{joint["name"]} | fixed ball mount', child, stem_end, target,
                 [(0,sw,sw), (.40,sw*1.35,sw*1.35), (1,sw*1.60,sw*1.60)], PBR, sides=10, square=2.3)
    pocket = machine_hip_pocket(torso, [bpy.data.objects["L.upper leg | pressure shell"]])
    return soles, pocket


def fit_compliant_soles(soles):
    """Bake the passive leveling plate's small travel at the frozen stance samples."""
    motion = ROOT.parent/"incumbent/frozen/takes/run-mck55gvf/motion/animation-polish-motion.json"
    labels = json.loads(motion.read_text())["feet"]
    fit = {}
    for side, foot, bone in (("R","right",16),("L","left",20)):
        obj = bpy.data.objects[soles[side]]
        plate = link(f"{side}.boot | sole suspension", None)
        plate.empty_display_size = .016
        plate.parent = FOLLOWS[bone]
        obj.parent = plate
        plate.rotation_mode = "QUATERNION"
        plate["purpose"] = "Passive tread alignment against the SET floor inside bounded elastomer travel"
        positions = {r["frame"] for r in labels[foot]}
        base = min(v.co.z for v in obj.data.vertices)
        floor = bpy.data.objects["Floor"]
        zero = max((floor.matrix_world @ v.co).z for v in floor.data.vertices)
        worst_shift = worst_angle = 0.
        for i in range(1149):
            frame, sub = i//4+1,(i%4)/4
            SCENE.frame_set(frame, subframe=sub)
            if frame in positions and (not sub or frame+1 in positions):
                tp = RIG.matrix_world @ RIG.pose.bones[f"bone_{bone}"].matrix
                front = tp.to_3x3() @ Vector((0,1,0))
                front.z = 0
                front.normalize()
                up = Vector((0,0,1))
                right = unit(front.cross(up))
                upright = Matrix((right,front,up)).transposed().to_quaternion()
                r = tp.to_quaternion().inverted() @ upright
                z = zero-base+.000008
                plate.location = tp.inverted() @ Vector((tp.translation.x,tp.translation.y,z))
                plate.rotation_quaternion = r
                worst_shift = max(worst_shift, plate.location.length)
                worst_angle = max(worst_angle, degrees(r.angle))
            else:
                plate.location = (0,0,0)
                plate.rotation_quaternion = (1,0,0,0)
            plate.keyframe_insert("location", frame=frame+sub, group="Bounded sole travel")
            plate.keyframe_insert("rotation_quaternion", frame=frame+sub, group="Bounded sole travel")
        for fc in plate.animation_data.action.fcurves:
            for k in fc.keyframe_points:
                k.interpolation = "LINEAR"
        if worst_shift > .003 or worst_angle > 2:
            raise RuntimeError(f"{side} tread suspension exceeds 3 mm / 2 degree stop")
        plate["translation_limit_mm"] = 3.0
        plate["tilt_limit_deg"] = 2.0
        fit[side] = {"translation_max_mm":worst_shift*1000, "rotation_max_deg":worst_angle,
                     "bone":bone, "plate":plate.name}
    return fit


def main():
    frames = json.loads((ROOT/"evidence/fitting-probe.json").read_text())["frames"]
    poses = np.array([[frames[str(f)][f"bone_{i}"] for i in range(22)] for f in range(1,289)])
    owners = build_projectors()
    joints = [author_joint(*args, poses) for args in JOINTS]
    soles, pocket = make_exterior(joints, owners)
    suspension = fit_compliant_soles(soles)
    for obj in CONTROL:
        obj.hide_render = True
        obj.hide_set(True)
    meta = {"schema":"sn-b-joint.assembly.v1", "asset":"GemDroid template", "baseline":"run-mck55gvf",
            "handedness":"R=bone_7 side, L=bone_11 side", "joints":joints, "soles":soles,
            "sole_suspension":suspension,"hip_pocket":pocket,
            "incumbent_objects":[o.name for o in CONTROL],
            "collection":CANDIDATE.name, "material":PBR.name,
            "packed_atlas":["base-color", "metallic-roughness", "normal"],
            "fit":"Explicit assisted hard-surface construction. Baked UVs preserved on head, torso and gloves. New armor and mounting covers use nearest-triangle barycentric projection from the corresponding rigid shell."}
    SCENE["sn_b_joint"] = json.dumps(meta, sort_keys=True)
    SCENE.frame_set(1)
    bpy.context.view_layer.update()
    SCENE.render.filepath = "//"
    bpy.context.preferences.filepaths.save_version = 0
    target = Path(sys.argv[sys.argv.index("--")+1]).resolve()
    bpy.ops.wm.save_as_mainfile(filepath=str(target))
    (ROOT/"ASSEMBLY.json").write_text(json.dumps(meta, indent=2, sort_keys=True)+"\n")

if __name__ == "__main__":
    main()
