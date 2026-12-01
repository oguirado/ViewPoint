import bpy
from mathutils.bvhtree import BVHTree
s=bpy.context.scene
a=bpy.data.objects['GemDroid | original baked torso']
b=bpy.data.objects['L.upper leg | pressure shell']

def bounds(x):
    return [[min(v[i] for v in x),max(v[i] for v in x)] for i in range(3)]
def surface(x,m):
    p=[m@v.co for v in x.data.vertices]
    x.data.calc_loop_triangles()
    t=[tuple(t.vertices) for t in x.data.loop_triangles]
    return p,t,BVHTree.FromPolygons(p,t,all_triangles=True)

from mathutils import Matrix
p,t,tree=surface(a,Matrix.Identity(4))
print('TORSO',bounds(p))
for f in (1,26,38,60,97,121,145,163,165,169,181,190,288):
    s.frame_set(f)
    q,u,other=surface(b,a.matrix_world.inverted()@b.matrix_world)
    pairs=tree.overlap(other)
    if pairs:
        print(f,len(pairs),bounds(q),bounds([p[k] for i,j in pairs for k in t[i]]))
