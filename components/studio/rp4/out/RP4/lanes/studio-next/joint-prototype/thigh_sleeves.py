"""Fit a continuous thigh housing around both spherical knee and hip clearances."""
import json
from math import cos, pi, sin, sqrt
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from assembly_revision import ASSEMBLY_KEY, outward, reduce_triangles


def sleeve(assembly, side, hip, knee):
    bone = hip["bone_child"]
    knee_centre = assembly.REST[bone].inverted() @ assembly.CENTERS[knee["bone_child"]]
    length = knee_centre.length
    axis = knee_centre.normalized()
    x, y = assembly.frame_basis(axis)
    hip_clearance = hip["ball_radius_m"] + hip["race_clearance_m"] + hip["socket_thickness_m"] + .0011
    cover = bpy.data.objects[knee["weather_crown"]]
    knee_clearance = max(v.co.length for v in cover.data.vertices) + .0011
    profile = ((.19, .0230), (.36, .0240), (.61, .0240), (.78, .0230))
    sides = 8
    vertices, faces, rings = [], [], []
    for reverse in (False, True):
        for at, outer in reversed(profile) if reverse else profile:
            z = at * length
            aperture = max(.006, sqrt(max(0., hip_clearance**2-z*z)),
                           sqrt(max(0., knee_clearance**2-(length-z)**2))) / cos(pi/sides)
            ring_radius = aperture if reverse else max(outer, aperture + .0014)
            rings.append(list(range(len(vertices), len(vertices)+sides)))
            vertices.extend(axis*z + ring_radius*(x*cos(2*pi*j/sides)+y*sin(2*pi*j/sides))
                            for j in range(sides))
    for a, b in zip(rings, rings[1:] + rings[:1]):
        assembly.join_rings(faces, a, b)
    name = f"{side}.upper leg | pressure shell"
    bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
    return assembly.mesh(name, bone, vertices, faces, assembly.PBR, smooth=True)


if __name__ == "__main__":
    trusted_source, destination = [Path(p).resolve() for p in sys.argv[sys.argv.index("--")+1:]]
    if not destination.is_relative_to(ROOT / "evidence"):
        raise RuntimeError("destination outside lane")
    import assembly
    scene = bpy.context.scene
    metadata = json.loads(scene[ASSEMBLY_KEY])
    collection = bpy.data.collections[metadata["collection"]]
    bpy.data.collections.remove(assembly.CANDIDATE)
    assembly.CANDIDATE = collection
    assembly.FOLLOWS = {int(obj.name.removeprefix("Motion | bone_")): obj
                        for obj in collection.objects if obj.name.startswith("Motion | bone_")}
    assembly.build_projectors()
    by_name = {row["name"]: row for row in metadata["joints"]}
    stable = set()
    for side in ("L", "R"):
        obj = sleeve(assembly, side, by_name[side+".hip"], by_name[side+".knee"])
        outward(obj)
        stable.add(obj.name)
    left_boot = bpy.data.objects["L.boot | armored upper"]
    next_mesh = left_boot.data.name.split(".00")[0]
    with bpy.data.libraries.load(str(trusted_source), link=False) as (source, brought):
        names = [name for name in source.meshes if name == next_mesh or name.startswith("L.boot | armored upper")]
        if not names:
            raise RuntimeError("verified left ankle pocket mesh is missing")
        brought.meshes = [names[-1]]
    left_boot.data = brought.meshes[0]
    outward(left_boot)
    stable.add(left_boot.name)
    stable |= {row[key] for row in metadata["joints"] for key in ("ball", "socket", "stem", "weather_crown")
               if key in row}
    reduce_triangles(assembly, collection, stable, 31820)
    for obj in collection.objects:
        if obj.type == "MESH":
            obj.data.calc_loop_triangles()
    total = sum(len(o.data.loop_triangles) for o in collection.objects if o.type == "MESH" and not o.hide_render)
    print("TRIANGLES baked", total, flush=True)
    metadata["thigh_sleeves"] = {"sides":["L", "R"], "method":"concentric clearanced through-bore"}
    scene[ASSEMBLY_KEY] = json.dumps(metadata, sort_keys=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(destination))
    destination.with_suffix(".assembly.json").write_text(json.dumps(metadata, indent=2, sort_keys=True)+"\n")
