"""Inspect the retained end pose before authorship."""
import bpy

scene = bpy.context.scene
obj = scene.objects["GemDroid Studio"]
print("GROUPS", [(g.index,g.name) for g in obj.vertex_groups])
print("WEIGHTS", [(v.index, [(g.group,round(g.weight,2)) for g in v.groups]) for v in list(obj.data.vertices)[::2000]])
for f in (215, 312, 313, 348):
    scene.frame_set(f)
    graph = bpy.context.evaluated_depsgraph_get()
    rig = scene.objects["Armature"].evaluated_get(graph)
    print("FRAME", f, scene.camera.name)
    for name in ("bone_2", "bone_6", "bone_7", "bone_8", "bone_9"):
        bone = rig.pose.bones[name]
        world = rig.matrix_world @ bone.matrix
        print(name, tuple(round(v, 4) for v in world.translation), bone.parent.name,
              tuple(round(v, 4) for v in world.to_scale()))
    for obj in scene.objects:
        if obj.type == "MESH":
            ev = obj.evaluated_get(graph)
            if obj.name in ("PLAY Button", "Continuous right hand and cuff") or f == 313:
                co = ev.matrix_world @ ev.data.vertices[130 if "cuff" in obj.name else 0].co
                print("mesh", obj.name, len(ev.data.vertices), tuple(round(v, 3) for v in co))
