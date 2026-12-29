"""Machine a spherical race with geodesic facets and a coarse outer housing."""
from collections import Counter, defaultdict
from itertools import product
from math import atan2, ceil, cos, pi, radians, sin, sqrt

import bmesh
from mathutils import Matrix


def unit_triangles(frequency):
    base = bmesh.new()
    bmesh.ops.create_icosphere(base, subdivisions=1, radius=1)
    for face in base.faces:
        a, b, c = (vertex.co for vertex in face.verts)
        rows = [[(a+(b-a)*(i/frequency)+(c-a)*(j/frequency)).normalized()
                 for j in range(frequency-i+1)] for i in range(frequency+1)]
        for i in range(frequency):
            for j in range(frequency-i):
                yield [rows[i][j], rows[i+1][j], rows[i][j+1]]
                if j+1 < frequency-i:
                    yield [rows[i][j+1], rows[i+1][j], rows[i+1][j+1]]
    base.free()


def clip(polygon, axis, limit, upper):
    result = []
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        x, y = a.dot(axis), b.dot(axis)
        a_inside = x <= limit if upper else x >= limit
        b_inside = y <= limit if upper else y >= limit
        if a_inside:
            result.append(a)
        if a_inside != b_inside:
            boundary = a.lerp(b, (limit-x)/(y-x))
            across = (boundary - axis*boundary.dot(axis)).normalized()
            result.append(axis*limit + across*sqrt(max(0., 1-limit*limit)))
    return result


def make(assembly, name, bone, center, axis, radius, clearance, opening, sides, pitch):
    axis = axis.normalized()
    x, y = assembly.frame_basis(axis)
    frame = Matrix((x, y, axis)).transposed()
    rear = radians(174)
    upper, lower = cos(opening), cos(rear)
    inner_radius = radius + clearance
    thickness = min(.006, .16*radius)
    vertices, faces, lookup = [], [], defaultdict(list)
    angles = {upper: [], lower: []}
    neighbour_offsets = tuple(product((-1, 0, 1), repeat=3))
    snap = 3e-6

    def vertex(point):
        cell = tuple(int(coord/snap) for coord in point)
        for dx, dy, dz in neighbour_offsets:
            for index, existing in lookup.get((cell[0]+dx, cell[1]+dy, cell[2]+dz), ()):
                if (point-existing).length <= snap:
                    return index
        index = len(vertices)
        vertices.append(point * inner_radius)
        lookup[cell].append((index, point))
        return index

    for triangle in unit_triangles(6 if radius >= .04 else 4):
        oriented = [frame @ direction for direction in triangle]
        polygon = clip(clip(oriented, axis, upper, True), axis, lower, False)
        if len(polygon) < 3:
            continue
        ids = list(dict.fromkeys(vertex(p) for p in polygon))
        if len(ids) >= 3:
            faces.extend(tuple((ids[0], ids[i], ids[i+1])) for i in range(1, len(ids)-1))

    counts = Counter(tuple(sorted((a, b))) for face in faces
                     for a, b in zip(face, face[1:] + face[:1]))
    for edge, count in counts.items():
        if count > 2:
            raise RuntimeError(f"duplicated geodesic race edge: {name}")
        if count != 1:
            continue
        near = min(angles, key=lambda bound: abs(vertices[edge[0]].dot(axis)/inner_radius - bound))
        if any(abs(vertices[v].dot(axis)/inner_radius - near) > 1e-5 for v in edge):
            raise RuntimeError(f"ragged geodesic race edge outside bore: {name}")
        angles[near].extend(edge)
    for boundary, ring in angles.items():
        if len(set(ring)) < 3:
            raise RuntimeError(f"missing geodesic toolpath ring: {name}")
        angles[boundary] = sorted(set(ring), key=lambda i: atan2(vertices[i].dot(y), vertices[i].dot(x)))
    outer_radius = inner_radius + thickness
    outer_rings = []
    n = max(3, ceil((rear-opening) / radians(29)))
    for i in range(n+1):
        theta = opening + (rear-opening)*i/n
        if i in (0, n):
            inner = angles[upper if i == 0 else lower]
            ring_points = [vertices[j] * (outer_radius/inner_radius) for j in inner]
        else:
            count = max(8, sides//2)
            ring_points = [outer_radius*(axis*cos(theta)+sin(theta)*
                           (-x*cos(2*pi*j/count)-y*sin(2*pi*j/count))) for j in range(count)]
        outer_rings.append(list(range(len(vertices), len(vertices)+len(ring_points))))
        vertices.extend(ring_points)
    for a, b in zip(outer_rings, outer_rings[1:]):
        assembly.join_rings(faces, a, b)
    assembly.join_rings(faces, angles[upper], outer_rings[0])
    assembly.join_rings(faces, angles[lower], outer_rings[-1])
    return assembly.mesh(name, bone, vertices, faces, assembly.BUSH, origin=center, smooth=True), thickness
