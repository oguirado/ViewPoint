import sys
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path('../view-u1').resolve()))
from rig_contract import ARMATURE, EYES, cap_location
s=bpy.context.scene
print("BLENDER", bpy.app.version_string)
print("RENDER", s.render.engine, s.render.resolution_x,s.render.resolution_y,s.render.pixel_aspect_x,s.render.pixel_aspect_y)
print("CAMS", [(o.name,o.data.type, o.data.lens, o.data.sensor_fit, o.data.shift_x, o.data.dof.use_dof) for o in s.objects if o.type=="CAMERA"])
print("CUTS", [(m.name,m.frame,m.camera.name if m.camera else None) for m in s.timeline_markers])
print("COMP", [(n.name,n.bl_idname) for n in s.node_tree.nodes])
print("CAP", [(m.name if m else None) for m in s.objects["PLAY Button"].data.materials])
print("FONTS", [o.name for o in s.objects if o.type=="FONT"])
print("LIGHTS", [(o.name, tuple(o.location),o.data.type) for o in s.objects if o.type=="LIGHT"])
print("GEOM",[(o.name, tuple(o.location), tuple(o.dimensions)) for o in s.objects if o.type=='MESH' and ('Hand' in o.name or 'hand' in o.name or 'Room' in o.name or 'Wall' in o.name)])
for f in (54,140,150,161,174,193,200):
 s.frame_set(f)
 dg=bpy.context.evaluated_depsgraph_get()
 rig=s.objects[ARMATURE].evaluated_get(dg)
 print("FRAME", f, s.camera.name, "cap",tuple(cap_location(s,dg)))
 print("BONES", [(b.name,tuple((rig.matrix_world @ b.matrix).translation)) for b in rig.pose.bones if b.name.startswith('bone_')])
 for side,(name,mesh) in EYES.items():
  m=rig.matrix_world @ rig.pose.bones[name].matrix
  axis=(m.to_3x3() @ Vector((0,1,0))).normalized()
  for k in (.007,.018,.035,.055):
   point=m.translation+k*axis
   hit, pos, norm, idx, obj, ext = s.ray_cast(dg,point,axis)
   print(side,k,tuple(point), obj.name if hit else None, (pos-point).length if hit else None)
