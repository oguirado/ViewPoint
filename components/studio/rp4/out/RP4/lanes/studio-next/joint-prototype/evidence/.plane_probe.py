import bpy,bmesh
from mathutils import Vector
import numpy as np
s=bpy.context.scene
a=bpy.data.objects['GemDroid | original baked torso']
b=bpy.data.objects['L.upper leg | pressure shell']
local=[]
for i in range(1149):
    s.frame_set(i//4+1,subframe=i%4/4)
    m=a.matrix_world.inverted()@b.matrix_world
    local.extend(tuple(m@v.co) for v in b.data.vertices)
local=np.array(local)
print('extents',local.min(axis=0).tolist(),local.max(axis=0).tolist())
scores=[]
for x in np.arange(-1.5,1.51,.125):
    for z in np.arange(-1.5,1.51,.125):
        n=np.array([x,1,z]); n/=np.linalg.norm(n)
        cutoff=max(local@n)+.002
        bm=bmesh.new();bm.from_mesh(a.data)
        bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),dist=.000001,plane_co=Vector(n*cutoff),plane_no=Vector(n),clear_inner=True,clear_outer=False)
        bmesh.ops.holes_fill(bm,edges=[e for e in bm.edges if e.is_boundary],sides=0)
        bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
        if all(e.is_manifold for e in bm.edges):
            scores.append((bm.calc_volume(signed=True), x, z,cutoff))
        bm.free()
print('best',sorted(scores,reverse=True)[:18])
