"""Sample a solid from its boundary and extract a closed, welded isosurface."""
from functools import lru_cache
from itertools import product

import bpy
from mathutils.bvhtree import BVHTree
import numpy as np

CORNERS = tuple((i & 1, (i >> 1) & 1, (i >> 2) & 1) for i in range(8))
TETRAHEDRA = ((0, 1, 3, 7), (0, 3, 2, 7), (0, 2, 6, 7),
              (0, 6, 4, 7), (0, 4, 5, 7), (0, 5, 1, 7))


@lru_cache(maxsize=256)
def facets(pattern):
    points = np.asarray(CORNERS)
    faces = []
    for tetra in TETRAHEDRA:
        inside = [i for i in tetra if pattern & (1 << i)]
        outside = [i for i in tetra if not pattern & (1 << i)]
        if not inside or not outside:
            continue
        if len(inside) != 2:
            polygon = [points[i] + points[j] for i, j in product(inside, outside)]
        else:
            a, b = inside
            u, v = outside
            polygon = [points[a] + points[u], points[a] + points[v],
                       points[b] + points[v], points[b] + points[u]]
        normal = np.cross(polygon[1] - polygon[0], polygon[2] - polygon[0])
        direction = points[outside].mean(axis=0) - points[inside].mean(axis=0)
        if normal @ direction < 0:
            polygon.reverse()
        faces.append(tuple(tuple(int(v) for v in point) for point in polygon))
    return tuple(faces)


def volume(mesh, spacing):
    coords = [tuple(v.co) for v in mesh.vertices]
    mesh.calc_loop_triangles()
    tris = [tuple(t.vertices) for t in mesh.loop_triangles]
    p = np.asarray(coords)
    minimum, maximum = p.min(0), p.max(0)
    origin = minimum - 2.31*spacing
    nx, ny, nz = np.ceil((maximum - origin) / spacing).astype(int) + 3
    if nx * ny * nz > 36_000_000:
        raise RuntimeError(f"local closure volume exceeds allocation: {mesh.name}")
    tree = BVHTree.FromPolygons(coords, tris, all_triangles=True)
    result = np.zeros((nx, ny, nz), dtype=np.uint8)
    step = max(1e-7, spacing*1e-4)
    start, top = origin[0], maximum[0] + spacing
    odd = 0
    for j in range(1, ny-1):
        y = origin[1] + j*spacing
        for k in range(1, nz-1):
            z = origin[2] + k*spacing
            hits = []
            x = start
            while x < top:
                hit, _, _, _ = tree.ray_cast((x, y, z), (1, 0, 0), top-x)
                if hit is None:
                    break
                hits.append(float(hit.x))
                x = float(hit.x) + step
                if len(hits) > 128:
                    raise RuntimeError(f"ambiguous closure ray: {mesh.name}")
            if len(hits) % 2:
                odd += 1
                continue
            for lo, hi in zip(hits[::2], hits[1::2]):
                first = max(1, int(np.ceil((lo - start) / spacing)))
                end = min(nx-1, int(np.floor((hi - start) / spacing)) + 1)
                result[first:end, j, k] = 1
    if odd > (ny-2)*(nz-2)*.015:
        raise RuntimeError(f"inconsistent solid parity in {mesh.name}: {odd} rays")
    return result, origin, odd


def rebuild(mesh, spacing):
    solid, origin, odd = volume(mesh, spacing)
    case = np.zeros(tuple(n-1 for n in solid.shape), dtype=np.uint8)
    for i, (x, y, z) in enumerate(CORNERS):
        case |= solid[x:case.shape[0]+x, y:case.shape[1]+y, z:case.shape[2]+z] << i
    lookup, vertices, faces = {}, [], []
    for index in np.argwhere((case != 0) & (case != 255)):
        x, y, z = map(int, index)
        for polygon in facets(int(case[x, y, z])):
            face = []
            for i, j, k in polygon:
                key = (2*x+i, 2*y+j, 2*z+k)
                vertex = lookup.get(key)
                if vertex is None:
                    vertex = len(vertices)
                    lookup[key] = vertex
                    vertices.append(key)
                face.append(vertex)
            faces.append(face)
    if not faces:
        raise RuntimeError(f"empty sampled exterior: {mesh.name}")
    result = bpy.data.meshes.new(mesh.name + " | closed solid")
    result.from_pydata(np.asarray(vertices) * (spacing/2) + origin, [], faces)
    result.update()
    print("SAMPLED SOLID", mesh.name, solid.shape, odd, len(faces), flush=True)
    return result
