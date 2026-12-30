"""Refit the native assembly against registered commands and archived SET motion."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import product
import json
from math import acos, asin, ceil, cos, degrees, log2, pi, radians, sin, sqrt
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = Path(__file__).resolve().parent
ORACLE = ROOT.parent / "pose-oracle"
sys.path[:0] = [str(ROOT), str(ORACLE / "blender")]
import rigkit as rk

SELECTION = ORACLE / "fixtures/selection.json"
ASSEMBLY_KEY = "sn_b_joint"


def read(path):
    return json.loads(path.read_text())


def geometry_poses(rig):
    maps = read(ORACLE / "fixtures/joints.candidate.json")["joints"]
    poses = {"rest": {name: matrix.copy() for name, matrix in rig.rest.items()}}
    for item in read(SELECTION)["poses"]:
        source = read(ORACLE / item["path"])
        command = {maps[semantic]["bone"]: value for semantic, value in source["joints"].items()
                   if semantic in maps}
        poses[item["pose_id"]] = rk.targets(rig, command)[0]
    archived = read(ROOT / "evidence/fitting-probe.json")["frames"]
    archived = {f"SET-{key}": {name: np.array(value) for name, value in row.items()}
                for key, row in sorted(archived.items(), key=lambda item: int(item[0]))}
    return poses, archived


def basis_grid(count):
    i = np.arange(count) + .5
    z = 1 - 2*i / count
    az = i*pi*(3 - sqrt(5))
    length = np.sqrt(1-z*z)
    return np.column_stack((length*np.cos(az), length*np.sin(az), z))


def rotation_envelope(joint, poses, archive):
    parent, child = (f"bone_{joint[k]}" for k in ("bone_parent", "bone_child"))
    moving = np.array([p[child][:3, :3] for p in (*poses.values(), *archive.values())])
    fixed = np.array([p[parent][:3, :3] for p in (*poses.values(), *archive.values())])
    transforms = fixed.transpose((0, 2, 1)) @ moving
    old_stem = np.array(joint["stem_axis_local"])
    old_mouth = np.array(joint["mouth_axis_local"])
    grid = basis_grid(420)
    stems = np.vstack((old_stem, grid[grid @ old_stem >= cos(radians(64))]))
    mouths = np.vstack((old_mouth, grid[grid @ old_mouth >= cos(radians(105))]))
    mouth_penalty = .08 * np.degrees(np.arccos(np.clip(mouths @ old_mouth, -1, 1)))
    best = (float("inf"), None, None)
    for stem in stems:
        swing = np.degrees(np.arccos(np.clip(((transforms @ stem) @ mouths.T).min(0), -1, 1)))
        cost = swing + mouth_penalty + .12*degrees(np.arccos(np.clip(stem @ old_stem, -1, 1)))
        i = int(cost.argmin())
        choice = (float(cost[i]), stem, mouths[i])
        if choice[0] < best[0]:
            best = choice
    _, stem, mouth = best
    excursion = np.degrees(np.arccos(np.clip((transforms @ stem) @ mouth, -1, 1)))
    return Vector(stem), Vector(mouth), float(max(excursion[:len(poses)])), float(max(excursion[len(poses):]))


def fit_bearings(assembly, meta, poses, archive, guards, rebuild, waist, guarded):
    for joint in meta["joints"]:
        qualifier = joint["name"]
        parent = joint["bone_parent"]
        child = joint["bone_child"]
        old_parent_centre = Vector(joint["parent_center_local"])
        centre = assembly.REST[parent].inverted() @ assembly.CENTERS[child]
        stem, mouth, registered_swing, archive_swing = rotation_envelope(joint, poses, archive)
        r = joint["ball_radius_m"]
        stem_ratio = .135
        clearance = joint["race_clearance_m"]
        swing = max(registered_swing, archive_swing)
        opening = min(112., swing + degrees(asin(stem_ratio)) + 2.0)
        stop = opening - degrees(asin(stem_ratio))
        old_socket = bpy.data.objects[joint["socket"]]
        old_stem = bpy.data.objects[joint["stem"]]
        old_axis = Vector(joint["mouth_axis_local"])
        old_stem_axis = Vector(joint["stem_axis_local"])
        if stop < swing:
            raise RuntimeError(f"{qualifier} travel cannot be cut into a retained spherical seat: {swing:.2f}°")
        for obj in (old_socket, old_stem):
            bpy.data.objects.remove(obj, do_unlink=True)
        new_socket, thickness = assembly.cup(joint["socket"], parent, centre, mouth, r, clearance,
                                            radians(opening), joint["sides"], 10 if r >= .04 else 14)
        stem_start = stem*(r*.94)
        stem_end = stem*(r+.017)
        width = r*stem_ratio
        new_stem = assembly.loft(joint["stem"], child, stem_start, stem_end,
                                 [(0, width, width), (1, width, width)], assembly.STEEL,
                                 sides=16, square=2)
        bpy.data.objects[joint["ball"]].location = (0, 0, 0)
        reanchor_mount(bpy.data.objects[joint["boss"]],
                       old_parent_centre, -old_axis, centre, -mouth, r)
        if rebuild:
            replace_mount(assembly, f"{qualifier} | fixed socket mount", parent, centre, -mouth,
                          r + thickness + .008, min(r*.35, .016), qualifier.endswith(".hip"), waist)
            replace_mount(assembly, f"{qualifier} | fixed ball mount", child, Vector(), stem,
                          r + .015, r * stem_ratio*.92, False, waist)
        else:
            reanchor_mount(bpy.data.objects[f"{qualifier} | fixed socket mount"],
                           old_parent_centre, -old_axis, centre, -mouth, r)
            reanchor_mount(bpy.data.objects[f"{qualifier} | fixed ball mount"],
                           Vector(), old_stem_axis, Vector(), stem, r)
        joint.update({"socket": new_socket.name, "stem": new_stem.name, "stem_ratio": stem_ratio,
                      "mouth_axis_local": list(mouth), "stem_axis_local": list(stem),
                      "parent_center_local": list(centre), "socket_thickness_m": thickness,
                      "mouth_half_angle_deg": opening, "swing_hard_stop_deg": stop,
                      "max_fitted_swing_deg": swing, "registered_swing_deg": registered_swing,
                      "archived_swing_deg": archive_swing})
        if guards:
            crown = weather_crown(assembly, joint, child, stem, swing, guarded)
            joint["weather_crown"] = crown.name
        print("BEARING", qualifier, f"registered={registered_swing:.3f}",
              f"SET={archive_swing:.3f}", f"stop={stop:.3f}", flush=True)




def replace_mount(assembly, name, bone, origin, axis, length, width, hip, lowered):
    """Rebuild the machined taper around its new bearing-side axis."""
    original = bpy.data.objects[name]
    last_ring = [v.co.copy() for v in list(original.data.vertices)[-10:]]
    endpoint = sum(last_ring, Vector()) / len(last_ring)
    if hip:
        outward = -1 if name.startswith("R.") else 1
        endpoint = assembly.REST[bone].inverted() @ Vector((outward*.083, .003, .395 if lowered else .43))
    bpy.data.objects.remove(original, do_unlink=True)
    start = origin + axis*length
    if (endpoint - start).length < width:
        endpoint = start + axis*(2*width)
    return assembly.loft(name, bone, start, endpoint,
                         [(0, width, width), (.38, width*1.12, width*1.12),
                          (1, width*1.38, width*1.25)], assembly.BUSH, sides=12)


def install_pelvis(assembly, lowered):
    """Carry the hip sockets on a rigid crossmember driven by the pelvis."""
    in_pelvis = assembly.REST[0].inverted()
    z = .395 if lowered else .43
    a = in_pelvis @ Vector((-.108, .003, z))
    b = in_pelvis @ Vector((.103, .003, z))
    return assembly.loft("GemDroid | pelvis crossmember", 0, a, b,
                         [(0, .019, .014), (.18, .026, .016), (.82, .026, .016),
                          (1, .019, .014)], assembly.BUSH, sides=16)


def regularize(assembly, obj, voxel, goal, operator=False):
    """Resolve self-crossing exterior folds and project back the baked atlas."""
    old = obj.data
    has_atlas = assembly.PBR.name in old.materials
    before = len(old.polygons)
    if operator == "sampled":
        from closed_surface import rebuild
        result = rebuild(old, max(voxel, .003) if has_atlas else voxel)
    else:
        mod = obj.modifiers.new("Closed manufacturing surface", "REMESH")
        if operator:
            mod.mode = "SMOOTH"
            mod.octree_depth = min(9, max(5, ceil(log2(max(obj.dimensions) / voxel))))
            mod.scale = .99
            mod.sharpness = 1.
            mod.use_remove_disconnected = False
        else:
            mod.mode = "VOXEL"
            mod.voxel_size = voxel
        mod.use_smooth_shade = True
        bpy.context.view_layer.update()
        result = bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        obj.modifiers.remove(mod)
    if not result.polygons:
        bpy.data.meshes.remove(result)
        raise RuntimeError(f"manufacturing remesh lost part: {obj.name}")
    remeshed = len(result.polygons)
    result.materials.clear()
    result.materials.append(assembly.PBR if has_atlas else assembly.BUSH)
    obj.data = result
    try:
        if operator is True:
            mend_remesh(obj)
        assembly.simplify(obj, goal)
        if operator:
            mend_remesh(obj)
        if has_atlas:
            for layer in list(obj.data.uv_layers):
                obj.data.uv_layers.remove(layer)
            assembly.project(obj, obj["bone_id"])
        outward(obj)
    except RuntimeError as error:
        rejected = obj.data
        obj.data = old
        bpy.data.meshes.remove(rejected)
        print("REGULARIZE REJECT", obj.name, str(error), flush=True)
        return
    bpy.data.meshes.remove(old)
    print("REGULARIZE", obj.name, before, remeshed, len(obj.data.polygons), flush=True)


def weather_crown(assembly, joint, child, axis, swing, guarded=False):
    """Add a moving labyrinth lip outside the fixed spherical race."""
    radius = joint["ball_radius_m"]
    if guarded:
        stand_off, sides, count = (.0025, 16, 4) if radius < .025 else (.0066, 16, 4)
        wall = .0017 if radius < .025 else .0024
    else:
        if radius < .025:
            stand_off, sides, pitch = .0024, 16, 25
        else:
            stand_off, sides, pitch = .0040, 20, 21
        count = ceil(min(124, 169 - swing) / pitch)
        wall = .0014
    fixed_outer = radius + joint["race_clearance_m"] + joint["socket_thickness_m"]
    trim = radians(min(124, 169 - swing))
    x, y = assembly.frame_basis(axis)
    verts, faces, rings = [], [], []
    for r, amounts in ((fixed_outer + stand_off + wall, range(count + 1)),
                       (fixed_outer + stand_off, range(count, -1, -1))):
        for i in amounts:
            theta = trim * i / count
            n = sides if i else 1
            rings.append(list(range(len(verts), len(verts) + n)))
            verts.extend(r*(axis*cos(theta) + sin(theta)*(x*cos(2*pi*j/n) + y*sin(2*pi*j/n)))
                         for j in range(n))
    for a, b in zip(rings, rings[1:]):
        if len(a) == 1:
            faces.extend((a[0], b[i], b[(i+1) % len(b)]) for i in range(len(b)))
        elif len(b) == 1:
            faces.extend((a[i], b[0], a[(i+1) % len(a)]) for i in range(len(a)))
        else:
            assembly.join_rings(faces, a, b)
    return assembly.mesh(f'{joint["name"]} | moving labyrinth crown', child,
                         verts, faces, assembly.BUSH, smooth=True)


def fit_treads(meta, collection, rig, rest, reference_frame):
    """Align registered rest tread faces with the SET's Z-up floor."""
    geometry = {part.obj.name: part for part in parts(collection, rig, rest, reference_frame)}
    for side, name in meta["soles"].items():
        part = geometry[name]
        points = part.local @ part.rest_object[:3, :3].T + part.rest_object[:3, 3]
        low = float(points[:, 2].min())
        adjustment = .00005 - low
        up = np.linalg.solve(part.rest_object[:3, :3], [0., 0., adjustment])
        for vertex in part.obj.data.vertices:
            vertex.co += Vector(up)
        part.obj.data.update()
        meta["sole_suspension"][side]["rest_floor_tread_adjustment_m"] = adjustment
        print("TREAD", side, f"rest floor adjustment={adjustment*1000:.3f} mm", flush=True)


def reduce_triangles(assembly, collection, protected, budget=31980):
    """Spend the cap on precision races and the baked silhouette first."""
    rows = []
    for obj in collection.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        obj.data.calc_loop_triangles()
        rows.append((obj, len(obj.data.loop_triangles)))
    current = sum(size for _, size in rows)
    print("TRIANGLES before reduction", current, flush=True)
    if current <= budget:
        return
    candidates = [(obj, size) for obj, size in rows if obj.name not in protected
                  and not obj.name.endswith(("load-bearing sole", "original baked torso",
                                             "original baked head", "original baked glove"))
                  and size > 68]
    movable = sum(size for _, size in candidates)
    ratio = (budget - (current - movable)) / movable
    if not 0 < ratio <= 1:
        raise RuntimeError(f"cannot reduce to triangle budget while preserving the critical geometry: {current}")
    for obj, size in candidates:
        original = obj.data.copy()
        try:
            assembly.simplify(obj, max(24, int(size * ratio)))
            mend_remesh(obj)
            outward(obj)
        except RuntimeError as error:
            rejected = obj.data
            obj.data = original
            bpy.data.meshes.remove(rejected)
            print("LOD REJECT", obj.name, str(error), flush=True)
        else:
            bpy.data.meshes.remove(original)


def reanchor_mount(obj, origin, axis, new_origin, new_axis, radius):
    # Rotate the bearing-side ring and blend towards the installed armor attachment.
    rotation = axis.rotation_difference(new_axis)
    is_boss = obj.name.endswith("rear bearing boss")
    projection = [(v.co - origin).dot(axis) for v in obj.data.vertices]
    if not projection:
        return
    low, high = min(projection), max(projection)
    for vertex, along in zip(obj.data.vertices, projection):
        relative = vertex.co - origin
        if is_boss:
            mix = 1.
        else:
            mix = 1 - max(0., min(1., (along-low)/max(high-low, .001)))
        vertex.co = (vertex.co.lerp(new_origin + rotation @ relative, mix))
    obj.data.update()


def mend_remesh(obj):
    """Close isolated octree boundary loops before using the mesh as armor."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    for _ in range(4):
        loose = [edge for edge in bm.edges if not edge.link_faces]
        bmesh.ops.delete(bm, geom=loose, context="EDGES")
        extras = {face for edge in bm.edges if len(edge.link_faces) > 2
                  for face in sorted(edge.link_faces, key=lambda item: item.calc_area())[:-2]}
        bmesh.ops.delete(bm, geom=list(extras), context="FACES")
        boundary = [edge for edge in bm.edges if edge.is_boundary]
        if not boundary and not extras:
            break
        caps = bmesh.ops.holes_fill(bm, edges=boundary, sides=0)["faces"]
        bmesh.ops.triangulate(bm, faces=caps, quad_method="BEAUTY", ngon_method="BEAUTY")
    count = sum(not edge.is_manifold for edge in bm.edges)
    bm.to_mesh(obj.data)
    bm.free()
    if count:
        raise RuntimeError(f"remesh left {count} open edges: {obj.name}")


def outward(obj):
    """Orient each closed connected solid outwards, including machined caps."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    pending = set(bm.faces)
    while pending:
        face = pending.pop()
        component = [face]
        for current in component:
            for edge in current.edges:
                for sibling in edge.link_faces:
                    if sibling in pending:
                        pending.remove(sibling)
                        component.append(sibling)
        bmesh.ops.recalc_face_normals(bm, faces=component)
        volume = sum(sum(
            loop.vert.co.dot(loop.link_loop_next.vert.co.cross(first))
            for loop in list(face.loops)[1:-1])
            for face in component for first in [face.loops[0].vert.co])
        if volume < 0:
            bmesh.ops.reverse_faces(bm, faces=component)
    if any(not edge.is_manifold for edge in bm.edges):
        bm.free()
        raise RuntimeError(f"open machined exterior: {obj.name}")
    bm.to_mesh(obj.data)
    bm.free()


def rank(obj, mechanical_names):
    name = obj.name
    if name in mechanical_names or name.endswith("load-bearing sole"):
        return 100
    if name.endswith(("original baked head", "original baked glove")):
        return 90
    if name.endswith("original baked torso"):
        return 75
    if name in {"GemDroid | pelvis crossmember", "spine | rear bearing boss"}:
        return 78
    if name.endswith("moving labyrinth crown"):
        return 64
    if name.endswith(("pressure shell", "armored upper")):
        return 50
    return 25


@dataclass
class Part:
    obj: object
    carrier: str
    local: np.ndarray
    faces: np.ndarray
    rest_object: np.ndarray


def parts(collection, rig, rest_matrices, reference_frame):
    result = []
    for obj in sorted(collection.all_objects, key=lambda o: o.name):
        if obj.type != "MESH" or obj.hide_render:
            continue
        carrier = rk.rigid_carrier(obj, rig)
        if not carrier:
            raise RuntimeError(f"unbound mesh: {obj.name}")
        obj.data.calc_loop_triangles()
        faces = np.array([tuple(t.vertices) for t in obj.data.loop_triangles])
        verts = np.array([tuple(v.co) for v in obj.data.vertices])
        from_bone = np.linalg.inv(reference_frame[carrier]) @ rk.np_mat(obj.matrix_world)
        result.append(Part(obj, carrier, verts, faces, rest_matrices[carrier] @ from_bone))
    return result


def collision_envelopes(geometry, poses, rest, mechanical_names):
    by_target = defaultdict(list)
    for pose_name, pose in poses.items():
        prefab = {bone: pose[bone] @ np.linalg.inv(rest[bone]) for bone in pose}
        positioned = [(part, prefab[part.carrier] @ part.rest_object) for part in geometry]
        world = [(part, transform, part.local @ transform[:3, :3].T + transform[:3, 3])
                 for part, transform in positioned]
        frame = [(part, transform, pts, pts.min(0), pts.max(0)) for part, transform, pts in world]
        trees = {}
        for i, (a, at, av, alo, ahi) in enumerate(frame):
            for j, (b, bt, bv, blo, bhi) in enumerate(frame[i+1:], i+1):
                if a.carrier == b.carrier or (ahi < blo).any() or (bhi < alo).any():
                    continue
                if i not in trees:
                    trees[i] = rk.tree_of(av, a.faces)
                if j not in trees:
                    trees[j] = rk.tree_of(bv, b.faces)
                pairs = trees[i].overlap(trees[j])
                if not pairs:
                    continue
                ia, ib = np.asarray(pairs).T
                kinds, depths = rk.tri_tri_batch(av[a.faces[ia]], bv[b.faces[ib]])
                crossing = (kinds == "cross") & (depths > .00042)
                if not crossing.any():
                    continue
                if rank(a.obj, mechanical_names) > rank(b.obj, mechanical_names):
                    target, cutter, t, c, triangles = b, a, bt, at, a.faces[ia[crossing]]
                else:
                    target, cutter, t, c, triangles = a, b, at, bt, b.faces[ib[crossing]]
                if rank(target.obj, mechanical_names) >= 90:
                    print("PROTECTED COLLISION", pose_name, target.obj.name, cutter.obj.name,
                          float(depths[crossing].max()), flush=True)
                    continue
                rel = np.linalg.inv(t) @ c
                cloud = cutter.local @ rel[:3, :3].T + rel[:3, 3]
                # Use the full swept cap for small convex solids. For a long part
                # retain only the connected region around the actual crossing.
                if len(cloud) > 220:
                    involved = cloud[np.unique(triangles)]
                    pads = .018 + float(depths[crossing].max())
                    keep = ((cloud >= involved.min(0) - pads) & (cloud <= involved.max(0) + pads)).all(1)
                    cloud = cloud[keep]
                if len(cloud) >= 4:
                    by_target[target.obj.name].append((cutter.obj.name, pose_name, cloud))
    return by_target


def hull_object(name, points, matrix, collection, padding=.001):
    points = np.unique(points.round(6), axis=0)
    offsets = np.array(list(product((-padding, padding), repeat=3)))
    bm = bmesh.new()
    for point in (points[None, :, :] + offsets[:, None, :]).reshape((-1, 3)):
        bm.verts.new(point)
    hull = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
    unused = set(hull["geom_unused"]) | set(hull["geom_interior"])
    bmesh.ops.delete(bm, geom=[g for g in unused if isinstance(g, bmesh.types.BMVert)], context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.matrix_world = matrix
    return obj


def mill(target, cloud, collection, padding=.001):
    cutter = hull_object("Swept clearance tool", cloud, target.matrix_world.copy(), collection, padding)
    before = len(target.data.polygons)
    mod = target.modifiers.new("Registered swept clearance", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = "EXACT"
    mod.object = cutter
    bpy.context.view_layer.update()
    data = bpy.data.meshes.new_from_object(target.evaluated_get(bpy.context.evaluated_depsgraph_get()),
                                           preserve_all_data_layers=True, depsgraph=bpy.context.evaluated_depsgraph_get())
    target.modifiers.remove(mod)
    cutter_mesh = cutter.data
    bpy.data.objects.remove(cutter, do_unlink=True)
    bpy.data.meshes.remove(cutter_mesh)
    bm = bmesh.new()
    bm.from_mesh(data)
    usable = bool(bm.faces) and all(edge.is_manifold for edge in bm.edges) and abs(bm.calc_volume()) > 1e-10
    bm.free()
    if usable:
        old = target.data
        target.data = data
        bpy.data.meshes.remove(old)
        outward(target)
    else:
        bpy.data.meshes.remove(data)
    print("MILL", target.name, before, len(target.data.polygons), "cut" if usable else "held", flush=True)


def author(source, target, guards, rebuild, waist, sampled, guarded, geodesic, stock):
    # Reuse the read-only FK implementation for fit input, then reopen the
    # source without clearing the original SET motion and camera.
    scan = rk.open_authored(str(source))
    poses, archive = geometry_poses(scan)
    rest = scan.rest
    bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False)
    import assembly
    if geodesic:
        from functools import partial
        from geodesic_race import make
        assembly.cup = partial(make, assembly)
    scene = bpy.context.scene
    meta = json.loads(scene[ASSEMBLY_KEY])
    collection = bpy.data.collections[meta["collection"]]
    bpy.data.collections.remove(assembly.CANDIDATE)
    assembly.CANDIDATE = collection
    assembly.FOLLOWS = {int(obj.name.removeprefix("Motion | bone_")): obj
                        for obj in collection.objects if obj.name.startswith("Motion | bone_")}
    scene.frame_set(1)
    bpy.context.view_layer.update()
    reference_frame = {pb.name: rk.np_mat(pb.matrix) for pb in assembly.RIG.pose.bones}
    fit_bearings(assembly, meta, poses, archive, guards, rebuild, waist, guarded)
    if geodesic:
        for joint in meta["joints"]:
            outward(bpy.data.objects[joint["socket"]])
    remesher = "sampled" if sampled else waist
    if rebuild:
        install_pelvis(assembly, waist)
        if waist:
            from waist_bearing import install
            from functools import partial
            install(assembly, meta, poses, archive, rotation_envelope,
                    partial(weather_crown, guarded=guarded))
        assembly.build_projectors()
        if geodesic or stock:
            from fork_repair import repair
            reference = read(ORACLE / "fixtures/registration.incumbent.json")
            repair(assembly, bpy.data.objects["GemDroid | original baked head"], reference, Vector)
        if stock:
            from stock_panels import rebuild as stock_panel
            stock_panel(assembly, bpy.data.objects["GemDroid | original baked head"], 5)
            stock_panel(assembly, bpy.data.objects["GemDroid | original baked torso"], 1, floor=.53)
        else:
            for part in (("torso",) if guarded else ("head", "torso")):
                shell = bpy.data.objects[f"GemDroid | original baked {part}"]
                regularize(assembly, shell, .0025 if part == "head" else .0035,
                           3400 if part == "head" else 2250, operator=remesher)
    bpy.context.view_layer.update()
    fit_treads(meta, collection, assembly.RIG, rest, reference_frame)
    for obj in collection.objects:
        if obj.type == "MESH":
            outward(obj)
    bpy.context.view_layer.update()
    shape_keys = ("socket", "ball", "stem", "weather_crown") if guarded else ("socket", "ball", "stem")
    protected = {joint[key] for joint in meta["joints"] for key in shape_keys if key in joint}
    fit_poses = {**poses, **{k: archive[k] for k in archive if (int(k[4:])-1) % 12 == 0}}
    milled = set()
    for phase in range(3 if rebuild else 2):
        geometry = parts(collection, assembly.RIG, rest, reference_frame)
        envelopes = collision_envelopes(geometry, fit_poses, rest, protected)
        print("CLEARANCE PASS", phase, len(envelopes), flush=True)
        for name, impacts in sorted(envelopes.items()):
            groups = defaultdict(list)
            for cutter, pose, points in impacts:
                groups[cutter].append(points)
            for clouds in groups.values():
                mill(bpy.data.objects[name], np.concatenate(clouds), collection, .0025 if waist else .001)
                milled.add(name)
        bpy.context.view_layer.update()
    if rebuild:
        for name in sorted(milled):
            obj = bpy.data.objects[name]
            if name.endswith("moving labyrinth crown") or (sampled and name.endswith("pelvis crossmember")):
                continue
            if name.endswith("original baked torso"):
                regularize(assembly, obj, .0038 if stock else .0027, 1500 if stock else 2400,
                           operator=remesher)
            elif "mount" in name or "boss" in name:
                regularize(assembly, obj, .0010, 100, operator=remesher)
            else:
                regularize(assembly, obj, .0019, min(450, max(120, 2*len(obj.data.polygons))), operator=remesher)
        bpy.context.view_layer.update()
    reduce_triangles(assembly, collection, protected, 31500 if guarded else (30900 if waist else 31980))
    if waist and not sampled:
        bpy.context.view_layer.update()
        envelopes = collision_envelopes(parts(collection, assembly.RIG, rest, reference_frame),
                                        poses, rest, protected)
        for name, impacts in sorted(envelopes.items()):
            if not name.endswith("original baked torso"):
                continue
            groups = defaultdict(list)
            for cutter, _, points in impacts:
                groups[cutter].append(points)
            for clouds in groups.values():
                mill(bpy.data.objects[name], np.concatenate(clouds), collection, .0015)
    for obj in collection.objects:
        if obj.type == "MESH":
            obj.data.calc_loop_triangles()
    total = sum(len(obj.data.loop_triangles) for obj in collection.objects
                if obj.type == "MESH" and not obj.hide_render)
    print("TRIANGLES baked", total, flush=True)
    scene[ASSEMBLY_KEY] = json.dumps(meta, sort_keys=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(target))
    target.with_suffix(".assembly.json").write_text(json.dumps(meta, indent=2, sort_keys=True)+"\n")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--")+1:]
    source, target = (Path(p).resolve() for p in args[:2])
    if not target.is_relative_to(ROOT / "evidence"):
        raise RuntimeError("write target must be lane-local evidence")
    author(source, target, guards='--guards' in args[2:], rebuild='--rebuild' in args[2:],
           waist='--waist' in args[2:], sampled='--sampled' in args[2:],
           guarded='--keep-crowns' in args[2:], geodesic='--geodesic' in args[2:],
           stock='--stock-panels' in args[2:])
