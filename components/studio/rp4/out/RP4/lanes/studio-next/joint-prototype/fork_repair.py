"""Refit the closed fork blades while preserving the baked helmet and tip landmarks."""
from itertools import product

import bmesh
from mathutils.bvhtree import BVHTree
import numpy as np


def hull(source):
    bm = bmesh.new()
    for point in source:
        bm.verts.new(point)
    if len(bm.verts) < 4:
        bm.free()
        return None
    result = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
    unused = set(result["geom_unused"]) | set(result["geom_interior"])
    bmesh.ops.delete(bm, geom=[v for v in unused if isinstance(v, bmesh.types.BMVert)], context="VERTS")
    bm.verts.index_update()
    vertices = [tuple(v.co) for v in bm.verts]
    faces = [tuple(v.index for v in face.verts) for face in bm.faces]
    valid = bool(faces) and all(edge.is_manifold for edge in bm.edges) and abs(bm.calc_volume()) > 1e-10
    bm.free()
    return (vertices, faces) if valid else None


def fit_blade(assembly, clusters, reference):
    tree = [BVHTree.FromPolygons(*geometry) for geometry in clusters]
    local_tips = [assembly.REST[5].inverted() @ point for point in reference]
    return max(min(part.find_nearest(point)[-1] for part in tree) for point in local_tips)


def candidates(points):
    yield [points]
    low, high = points.min(0), points.max(0)
    for axis, count in product((0, 1, 2), (2, 3)):
        bounds = np.linspace(low[axis], high[axis], count + 1)
        yield [points[(points[:, axis] >= lo - .007) & (points[:, axis] <= hi + .007)]
               for lo, hi in zip(bounds, bounds[1:])]


def repair(assembly, obj, reference, vector):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    pending = set(bm.faces)
    remove = []
    replacements = []
    while pending:
        group = [pending.pop()]
        for face in group:
            for edge in face.edges:
                for neighbor in edge.link_faces:
                    if neighbor in pending:
                        pending.remove(neighbor)
                        group.append(neighbor)
        verts = {v for face in group for v in face.verts}
        if len(verts) < 4:
            remove.extend(group)
            continue
        if len(verts) > 200:
            continue
        points = np.asarray([v.co.copy() for v in verts])
        world = assembly.REST[5] @ vector(points.mean(0))
        side = "left" if world.x >= 0 else "right"
        target = [vector(point) for point in reference["fork_tips"][side]["points_m"]]
        trials = []
        for sections in candidates(points):
            parts = [hull(section) for section in sections]
            if all(parts):
                distance = fit_blade(assembly, parts, target)
                trials.append((distance, parts))
        if not trials:
            continue
        distance, parts = min(trials, key=lambda row: row[0])
        print("FORK FIT", side, f"maximum={1000*distance:.3f} mm", flush=True)
        if distance <= reference["tip_tolerance_m"] - .00005:
            remove.extend(group)
            replacements.extend((side, geometry) for geometry in parts)
    bmesh.ops.delete(bm, geom=remove, context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    for i, (side, (vertices, faces)) in enumerate(replacements):
        assembly.mesh(f"GemDroid | {side} fork blade {i + 1}", 5,
                      vertices, faces, assembly.PBR, smooth=True)
