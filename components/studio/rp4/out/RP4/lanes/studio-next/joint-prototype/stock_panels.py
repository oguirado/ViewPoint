"""Rebuild the baked pressure panels as closed machined shells."""
import bmesh
from mathutils import Vector


def rebuild(assembly, obj, bone, floor=None):
    source = obj.data
    points = [vertex.co.copy() for vertex in source.vertices]
    if floor is not None:
        to_world = assembly.REST[bone]
        heights = [(to_world @ point).z for point in points]
        retained = [point for point, height in zip(points, heights) if height >= floor]
        for edge in source.edges:
            a, b = edge.vertices
            if (heights[a] < floor) != (heights[b] < floor):
                retained.append(points[a].lerp(points[b], (floor-heights[a])/(heights[b]-heights[a])))
        points = retained
    bm = bmesh.new()
    for vertex in points:
        bm.verts.new(vertex)
    result = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
    unused = set(result["geom_unused"]) | set(result["geom_interior"])
    bmesh.ops.delete(bm, geom=[vert for vert in unused if isinstance(vert, bmesh.types.BMVert)], context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    if not bm.faces or any(not edge.is_manifold for edge in bm.edges):
        raise RuntimeError(f"nonmanifold pressure shell: {obj.name}")
    bm.to_mesh(source)
    bm.free()
    source.materials.clear()
    source.materials.append(assembly.PBR)
    for face in source.polygons:
        face.material_index = 0
        face.use_smooth = True
    for layer in list(source.uv_layers):
        source.uv_layers.remove(layer)
    assembly.project(obj, bone)
    source.calc_loop_triangles()
    print("STOCK PANEL", obj.name, len(source.loop_triangles), flush=True)
