"""Machine final bearing pockets after shell reduction and restore solid mount profiles."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from assembly_revision import (
    ASSEMBLY_KEY, basis_grid, geometry_poses, mill, outward, parts,
    reduce_triangles, rk,
)
from stock_panels import rebuild as stock_panel


def targets(objs, rest, reference, positions, collection, padding):
    """Cut the envelope of registered and archived obstacle positions."""
    geometry = {p.obj.name: p for p in parts(collection, bpy.data.objects["Armature"], rest, reference)}
    for name, other_names in objs.items():
        target = geometry[name]
        over = []
        inv_rest_target = np.linalg.inv(rest[target.carrier])
        for other in other_names:
            cutter = geometry[other]
            for matrices in positions:
                a = matrices[target.carrier] @ inv_rest_target @ target.rest_object
                b = matrices[cutter.carrier] @ np.linalg.inv(rest[cutter.carrier]) @ cutter.rest_object
                m = np.linalg.inv(a) @ b
                over.append(cutter.local @ m[:3, :3].T + m[:3, 3])
        if over:
            cloud = np.concatenate(over)
            corners = np.unique(np.argmax(cloud @ basis_grid(80).T, axis=0))
            mill(target.obj, cloud[corners], collection, padding)


def main(source, destination):
    scan = rk.open_authored(str(source))
    poses, archive = geometry_poses(scan)
    rest = scan.rest
    bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False)
    import assembly

    scene = bpy.context.scene
    meta = json.loads(scene[ASSEMBLY_KEY])
    collection = bpy.data.collections[meta["collection"]]
    bpy.data.collections.remove(assembly.CANDIDATE)
    assembly.CANDIDATE = collection
    assembly.FOLLOWS = {int(obj.name.removeprefix("Motion | bone_")): obj
                        for obj in collection.objects if obj.name.startswith("Motion | bone_")}
    assembly.build_projectors()
    scene.frame_set(1)
    bpy.context.view_layer.update()
    reference = {pb.name: rk.np_mat(pb.matrix) for pb in assembly.RIG.pose.bones}
    repaired = {
        "R.forearm | pressure shell": 8,
        "L.forearm | pressure shell": 12,
        "R.upper arm | pressure shell": 7,
        "R.elbow | fixed socket mount": 7,
        "L.elbow | rear bearing boss": 11,
    }
    for name, bone in repaired.items():
        obj = bpy.data.objects[name]
        stock_panel(assembly, obj, bone)
        if name.endswith("pressure shell"):
            centre = sum((v.co for v in obj.data.vertices), Vector()) / len(obj.data.vertices)
            for v in obj.data.vertices:
                v.co = centre + (v.co - centre)*.88
        outward(obj)
    precision = {joint[key] for joint in meta["joints"]
                 for key in ("socket", "ball", "stem", "weather_crown") if key in joint}
    articulate = {"GemDroid | original baked torso": ("spine | rear bearing boss",)}
    positions = [*poses.values(), *[m for key,m in archive.items() if (int(key[4:])-1) % 12 == 0]]
    bpy.context.view_layer.update()
    geometry = {p.obj.name: p for p in parts(collection, assembly.RIG, rest, reference)}
    for name, bone, radius in (("GemDroid | original baked torso", "bone_1", .058),
                                ("R.boot | armored upper", "bone_16", .056)):
        panel = geometry[name]
        transform = np.linalg.inv(panel.rest_object)
        centre = transform[:3,:3] @ rest[bone][:3,3] + transform[:3,3]
        mill(panel.obj, centre + radius*basis_grid(100), collection, .0015)
    targets(articulate, rest, reference, positions, collection, .0025)
    targets({"GemDroid | original baked torso": ("R.boot | load-bearing sole",)}, rest, reference,
            [poses["pair-right_leg-lohilo"]], collection, .0030)
    keep = precision | repaired.keys()
    reduce_triangles(assembly, collection, keep, 31740)
    for obj in collection.objects:
        if obj.type == "MESH":
            obj.data.calc_loop_triangles()
    total = sum(len(o.data.loop_triangles) for o in collection.objects if o.type == "MESH" and not o.hide_render)
    print("TRIANGLES baked", total, flush=True)
    meta["clearance_finish"] = {"method":"post-reduction convex pocket machining and solid mount refit",
                                 "finished_parts": sorted(set(repaired) | set(articulate))}
    scene[ASSEMBLY_KEY] = json.dumps(meta, sort_keys=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(destination))
    destination.with_suffix(".assembly.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    source, destination = (Path(p).resolve() for p in sys.argv[sys.argv.index("--")+1:])
    if not destination.is_relative_to(ROOT / "evidence"):
        raise RuntimeError("output outside lane")
    main(source, destination)
