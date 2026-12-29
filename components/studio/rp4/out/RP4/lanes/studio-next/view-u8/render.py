"""Render CPU beauty, Cryptomatte IDs, and geometry-selected surface witnesses."""
from pathlib import Path
import math
import sys
import time

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from contract import (BASE, CALIBRATION_FRAMES, CHEST, EARLY_FRAMES, EVIDENCE, FRAMES, HAND,
                      HEIGHT, REVERSE_FRAMES, ROOM, RUNTIME, TAKE, U1B, WITNESS_FRAMES, WIDTH,
                      read, sha, write)
from incumbent_cache import FROZEN_SEAL_SHA256, frozen_incumbent
from scene import checkpoint, panel, reopen

sys.path.insert(0, str(U1B))
from render_take import software_renderer
from rig_contract import ARMATURE, EYES, HEAD, TORSO, VISOR
from view import Raster, View

OUTPUT = "U8 | patch IDs"
OBJECTS = {"hand": (HAND,), "visor": (VISOR,), "chest": (CHEST,), "room": ROOM,
           "eye": tuple(mesh for _, mesh in EYES.values())}
OUTPUT_KEYS = tuple(f"{name}-{kind}" for name in OBJECTS for kind in ("object", "material"))


def passes(scene):
    tree = scene.node_tree
    tree.nodes["VIEW | coverage output"].mute = True
    layer = scene.view_layers[0]
    layer.use_pass_cryptomatte_object = True
    layer.use_pass_cryptomatte_material = True
    layer.pass_cryptomatte_depth = 6
    output = tree.nodes.new("CompositorNodeOutputFile")
    output.name = OUTPUT
    output.format.file_format = "PNG"
    output.format.color_mode = "BW"
    output.format.color_depth = "8"
    output.file_slots.clear()
    identities = {}
    for patch, names in OBJECTS.items():
        materials = sorted({mat.name for name in names for mat in scene.objects[name].data.materials if mat})
        if not materials:
            raise ValueError(f"{patch} has no material IDs")
        identities[patch] = {"object": names, "material": materials}
        for kind, crypto in (("object", "CryptoObject"), ("material", "CryptoMaterial")):
            matte = tree.nodes.new("CompositorNodeCryptomatteV2")
            matte.name = f"U8 | {patch} {kind}"
            matte.layer_name = f"{layer.name}.{crypto}"
            matte.matte_id = ", ".join(identities[patch][kind])
            output.file_slots.new(f"{patch}-{kind}-")
            tree.links.new(matte.outputs["Matte"], output.inputs[-1])
    return output, identities


def projected_box(points, view):
    xy = [pixel.pixel for p in points if (pixel := view.project(p)).pixel is not None]
    if not xy:
        return None
    x, y = zip(*xy, strict=True)
    lo_x, hi_x = max(0, math.floor(min(x))), min(WIDTH, math.ceil(max(x)))
    lo_y, hi_y = max(0, math.floor(min(y))), min(HEIGHT, math.ceil(max(y)))
    if lo_x >= hi_x or lo_y >= hi_y:
        return None
    return lo_x, hi_x, lo_y, hi_y


def chest_volume(scene, graph):
    rig = scene.objects[ARMATURE].evaluated_get(graph)
    torso = rig.matrix_world @ rig.pose.bones[TORSO].head
    neck = rig.matrix_world @ rig.pose.bones[HEAD].head
    span = neck.z - torso.z
    if span <= .25:
        raise ValueError("the retained head and torso do not bound a chest")
    center = torso.lerp(neck, .4)
    lo_z, hi_z = torso.z + .16*span, neck.z - .23*span
    radius = .61*span
    points = [Vector((x, y, z)) for x in (center.x-radius, center.x+radius)
              for y in (center.y-radius, center.y+radius) for z in (lo_z, hi_z)]
    return points, (center, radius, lo_z, hi_z)


def geometry_samples(scene):
    graph = bpy.context.evaluated_depsgraph_get()
    view = View.from_object(scene.camera, graph, Raster.from_scene(scene))
    center, _, _ = panel(scene)
    samples = {}
    for patch in ("hand", "visor", "chest", "room"):
        names = OBJECTS[patch]
        limit = None
        if patch == "room":
            box = (32, WIDTH-32, 32, HEIGHT-32)
        else:
            obj = scene.objects[names[0]].evaluated_get(graph)
            if patch == "chest":
                points, limit = chest_volume(scene, graph)
            else:
                points = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
            box = projected_box(points, view)
        rows = []
        if box:
            x0, x1, y0, y1 = box
            stride = (44 if patch == "room" else max(3, max(x1-x0, y1-y0)//44))
            for y in range(y0 + stride//2, y1, stride):
                for x in range(x0 + stride//2, x1, stride):
                    ray = view.ray((x + .5, y + .5))
                    hit, point, normal, _, obj, _ = scene.ray_cast(graph, ray.origin, ray.direction)
                    if not hit or obj.name not in names:
                        continue
                    if limit is not None:
                        center_xy, radius, lo_z, hi_z = limit
                        if not lo_z <= point.z <= hi_z or (point.xy - center_xy.xy).length > radius:
                            continue
                    offset = center - point
                    incidence = float(normal.dot(offset.normalized()))
                    if patch == "room":
                        if (offset.y <= .01 or incidence <= .02 or offset.length > 3.2) and offset.length > .25:
                            rows.append([x, y, obj.name, round(incidence, 4)])
                    elif incidence >= .18:
                        rows.append([x, y, obj.name, round(incidence, 4)])
        samples[patch] = rows
    return samples


def renderer_settings(scene):
    if (scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage,
            scene.render.engine, scene.eevee.taa_render_samples, scene.eevee.use_motion_blur) != (
            WIDTH, HEIGHT, 100, "BLENDER_EEVEE", 24, True):
        raise ValueError("incumbent CPU render configuration differs")
    scene.render.use_sequencer = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16
    settings = scene.render.image_settings
    settings.file_format = "PNG"
    settings.color_mode = "RGB"
    settings.color_depth = "8"
    settings.compression = 12


def render_set(label, path, frames, with_ids=False):
    scene = reopen(path)
    renderer_settings(scene)
    out = RUNTIME / "renders" / label
    out.mkdir(parents=True, exist_ok=True)
    scene.node_tree.nodes["VIEW | coverage output"].mute = True
    ids, identities = passes(scene) if with_ids else (None, None)
    if ids:
        ids.base_path = str(out)
    scene_hash = sha(path)
    code = {name: sha(ROOT / name) for name in ("render.py", "contract.py", "scene.py", "incumbent_cache.py")}
    result = {}
    for frame in frames:
        checkpoint()
        image = out / f"{frame:04d}.png"
        receipt = EVIDENCE / "render" / label / f"{frame:04d}.json"
        id_files = [out / f"{name}-{frame:04d}.png" for name in OUTPUT_KEYS] if ids else []
        outputs = (image, *id_files)
        if receipt.is_file() and all(p.is_file() for p in outputs):
            row = read(receipt)
            if (row["scene_sha256"] == scene_hash and row["code"] == code
                    and row["files"] == {str(p.relative_to(ROOT)): sha(p) for p in outputs}):
                result[frame] = str(receipt.relative_to(ROOT))
                continue
        scene.frame_set(frame)
        tmp = image.with_name(f"{image.stem}.pending.png")
        scene.render.filepath = str(tmp)
        started = time.monotonic()
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise ValueError(f"{label} frame {frame} did not render")
        renderer = software_renderer()
        tmp.replace(image)
        samples = geometry_samples(scene) if ids else None
        row = {"frame": frame, "label": label, "beauty": str(image.relative_to(ROOT)),
               "files": {str(p.relative_to(ROOT)): sha(p) for p in outputs},
               "ids": {name: str(p.relative_to(ROOT)) for name, p in zip(OUTPUT_KEYS, id_files)} if ids else {},
               "identities": identities, "patch_samples": samples, "camera": scene.camera.name,
               "scene_sha256": scene_hash, "code": code, "renderer": renderer,
               "elapsed_seconds": time.monotonic()-started}
        write(receipt, row)
        result[frame] = str(receipt.relative_to(ROOT))
        print(f"{label} {frame} rendered in {row['elapsed_seconds']:.2f} s", flush=True)
    return result


def main():
    phase = sys.argv[-1]
    reused = None
    if phase == "controls":
        reused = frozen_incumbent()
        rows = {
            "incumbent": reused[0] if reused else render_set("incumbent", BASE, CALIBRATION_FRAMES, with_ids=True),
            "early": render_set("early", RUNTIME / "early.blend", EARLY_FRAMES),
            "reverse": render_set("reverse", RUNTIME / "reverse.blend", REVERSE_FRAMES),
            "budget": render_set("budget", TAKE, WITNESS_FRAMES),
        }
    elif phase == "delivery":
        preflight = read(EVIDENCE / "lighting-before-delivery.json")
        if (preflight["rc"] != 0 or preflight["calibration_sha256"] != sha(EVIDENCE / "calibration.json")):
            raise ValueError("the candidate did not pass the calibrated render preflight")
        rows = {"candidate": render_set("candidate", TAKE, [f for f in FRAMES if f not in WITNESS_FRAMES])}
    else:
        raise ValueError("invalid render phase")
    write(EVIDENCE / f"{phase}.json", {
        "rc": 0, "rows": rows, "build_sha256": sha(EVIDENCE / "build.json"),
        "reused_incumbent_seal_sha256": FROZEN_SEAL_SHA256 if reused else None
    })


if __name__ == "__main__":
    main()
