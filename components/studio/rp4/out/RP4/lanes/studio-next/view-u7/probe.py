"""Measure U6 delivery landmarks and identify its editable animation channels."""
import json
from pathlib import Path
import sys
import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "view-u2"))
from view import Raster, View

def main():
    scene = bpy.context.scene
    rig = scene.objects["Armature"]
    data = {}
    for frame in range(144, 217):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        actor = rig.evaluated_get(graph)
        view = View.from_object(scene.camera, graph, Raster(1920, 1080))
        row = {}
        for index in (0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 16, 20):
            point = actor.matrix_world @ actor.pose.bones[f"bone_{index}"].head
            row[str(index)] = [*point, *view.project(point).pixel]
        for name in ("PLAY Button", "CRT cabinet"):
            point = scene.objects[name].evaluated_get(graph).matrix_world.translation
            row[name] = [*point, *view.project(point).pixel]
        data[frame] = row
    channels = [[c.data_path, c.array_index, [round(k.co.x, 3) for k in c.keyframe_points if 143 <= k.co.x <= 206]]
                for c in rig.animation_data.action.fcurves]
    objects = [[ob.name, ob.parent.name if ob.parent else None]
               for ob in scene.objects if "hand" in ob.name.lower() or "cuff" in ob.name.lower()]
    label = Path(bpy.data.filepath).stem if "--" not in sys.argv else sys.argv[-1]
    if label not in ("incumbent", "take", "coast", "early-wrist"):
        raise ValueError(f"unknown probe label {label}")
    (ROOT / "evidence" / f"{label}-probe.json").write_text(json.dumps({
        "rows": data, "channels": channels, "objects": objects, "rig_origin": list(rig.location),
        "parents": {bone.name: bone.parent.name if bone.parent else None for bone in rig.pose.bones},
        "modes": {bone.name: bone.rotation_mode for bone in rig.pose.bones}}))

if __name__ == "__main__":
    if "--" in sys.argv and sys.argv[-1] == "all":
        for path, label in ((ROOT.parent / "view-u6" / "take.blend", "incumbent"),
                            (ROOT / ".runtime" / "coast.blend", "coast"),
                            (ROOT / ".runtime" / "early-wrist.blend", "early-wrist"), (ROOT / "take.blend", "take")):
            bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
            sys.argv[-1] = label
            main()
    else:
        main()
