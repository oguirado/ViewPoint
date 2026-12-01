"""Write a deliberately damaged scratch copy of layout_pkg.blend (negative controls for the gate).

  keyed_camera <out.blend>                       lens 40 -> 49 mm keyed on CAM_M (camera not fixed)
  early_contact <out.blend> <first> <contact>    SN_PROXY holds its contact pose on frames first..contact-1, so the glove
                                                 rests on the cap face before the declared contact frame
"""
import sys
from pathlib import Path

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
mode, out = argv[0], Path(argv[1]).resolve()
if mode == "keyed_camera":
    data = bpy.data.objects["CAM_M"].data
    for frame, lens in ((1, 40.0), (145, 49.0)):
        data.lens = lens
        data.keyframe_insert("lens", frame=frame)
elif mode == "parented_camera":
    scene = bpy.context.scene
    cam = scene.objects["CAM_M"]
    bpy.context.view_layer.update()
    world = cam.matrix_world.copy()
    parent = bpy.data.objects.new("Indirect camera control", None)
    scene.collection.objects.link(parent)
    cam.parent = parent
    cam.matrix_world = world
    for frame, x in ((1, 0.0), (145, 0.25), (288, 0.0)):
        parent.location.x = x
        parent.keyframe_insert("location", index=0, frame=frame)
elif mode == "lateral_miss":
    import json
    scene = bpy.context.scene
    side = json.loads(scene["sn_motion"])["arm"]
    for name in (f"Glove {side}", f"Glove {side} wrist"):
        obj = scene.objects[name]
        curve = obj.animation_data.action.fcurves.find("location", index=0)
        if curve is None:
            raise RuntimeError(f"missing lateral curve: {name}")
        for key in curve.keyframe_points:
            key.co.y += 0.4
            key.handle_left.y += 0.4
            key.handle_right.y += 0.4
        curve.update()
elif mode == "stationary_cap":
    scene = bpy.context.scene
    import json
    scene.frame_set(json.loads(scene["sn_motion"])["contact"])
    for name in ("PLAY cap", "PLAY glyph"):
        obj = scene.objects[name]
        rest = obj.matrix_world.copy()
        obj.animation_data_clear()
        obj.matrix_world = rest
elif mode == "retimed":
    import json
    shift = int(argv[2])
    scene = bpy.context.scene
    motion = json.loads(scene["sn_motion"])
    for beat in ("antic_frame", "contact", "bottomed", "hold_end", "release", "settle", "screen_on"):
        motion[beat] += shift
    for action in bpy.data.actions:
        for curve in action.fcurves:
            for key in curve.keyframe_points:
                key.co.x += shift
                key.handle_left.x += shift
                key.handle_right.x += shift
            curve.update()
    scene["sn_motion"] = json.dumps(motion, sort_keys=True)
elif mode == "early_contact":
    first, contact = int(argv[2]), int(argv[3])
    touched = 0
    for obj in bpy.data.collections["SN_PROXY"].objects:
        action = obj.animation_data.action if obj.animation_data else None
        if not action:
            continue
        for curve in action.fcurves:
            if curve.data_path not in ("location", "rotation_quaternion"):
                continue
            keys = {int(round(k.co[0])): k for k in curve.keyframe_points}
            if contact not in keys:
                raise RuntimeError(f"no key at the contact frame on {obj.name}")
            held = keys[contact].co[1]
            for frame, key in keys.items():
                if first <= frame < contact:
                    delta = held - key.co[1]
                    key.co[1] = held
                    key.handle_left[1] += delta
                    key.handle_right[1] += delta
                    touched += 1
            curve.update()
    if not touched:
        raise RuntimeError("no proxy keys in the frame window")
else:
    raise RuntimeError("unknown damage mode")
bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=False)
print("DAMAGE_OK", mode, str(out))
