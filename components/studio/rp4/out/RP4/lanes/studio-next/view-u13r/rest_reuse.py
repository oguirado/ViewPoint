"""Verify retained settle frames against the evaluated candidate before reuse."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent/"view-u12r"
R = ROOT/".runtime"
E = ROOT/"evidence"
FRAMES = range(344,349)
EPSILON = 1e-5


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path,row):
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(row,indent=2,allow_nan=False)+"\n")
    temp.replace(path)


def camera_and_surfaces(frames=FRAMES):
    scene = bpy.context.scene
    snapshots = {}
    for frame in frames:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        light_and_optics = {}
        matrices = {}
        surfaces = {}
        for source in scene.objects:
            obj = source.evaluated_get(graph)
            matrices[obj.name] = np.asarray(obj.matrix_world)
            if obj.type == "MESH":
                points = np.empty(3*len(obj.data.vertices),dtype=np.float32)
                obj.data.vertices.foreach_get("co",points)
                surfaces[obj.name] = points
            if obj.type == "LIGHT":
                light_and_optics[obj.name] = [obj.data.energy,*obj.data.color]
            if obj.type == "CAMERA":
                light_and_optics[obj.name] = [obj.data.lens,obj.data.shift_x,obj.data.shift_y]
        material = scene.objects["CRT Screen"].active_material.node_tree
        light_and_optics["CRT"] = [material.nodes["Principled BSDF"].inputs["Emission Strength"].default_value,
                                   material.nodes["U12R | reveal level"].outputs[0].default_value]
        snapshots[frame] = (scene.camera.name,matrices,surfaces,light_and_optics)
    return snapshots


def delta(left,right):
    if left.keys() != right.keys():
        raise ValueError("the candidate and incumbent differ in evaluated objects")
    return max(float(np.max(np.abs(np.asarray(left[k])-np.asarray(right[k]))))
               for k in left if len(left[k]))


def main():
    source = Path(bpy.data.filepath).resolve()
    design = read(R/"preflight.json")
    if design["candidate_scene_sha256"] != sha(source) or design["stats"]["failed"]:
        raise ValueError("settle reuse requires a verified candidate scene")
    candidate = camera_and_surfaces()
    original_scene = BASE/"take.blend"
    factory = read(BASE/"evidence/factory-receipt.json")
    media_path = BASE/"evidence/media.json"
    if (sha(original_scene) != factory["candidate_artifacts"]["take.blend"] or
            sha(media_path) != factory["media_evidence_sha256"]):
        raise ValueError("the U12R settle sources are no longer pinned")
    source_media = read(media_path)
    bpy.ops.wm.open_mainfile(filepath=str(original_scene),load_ui=False)
    original = camera_and_surfaces()
    proof = {}
    inherited_render = {}
    for frame in FRAMES:
        a,b = candidate[frame],original[frame]
        if a[0] != b[0]:
            raise ValueError(f"settle frame {frame} has another camera")
        differences = [delta(left,right) for left,right in zip(a[1:],b[1:],strict=True)]
        if max(differences) > EPSILON:
            raise ValueError(f"settle frame {frame} cannot reuse U12R: {differences}")
        name = f"{frame:04d}"
        png = BASE/".runtime/renders"/f"{name}.png"
        receipt = BASE/"evidence/render"/f"{name}.json"
        witnessed = read(receipt)
        if sha(receipt) != source_media["render_witnesses"][str(frame)] or sha(png) != witnessed["png_sha256"]:
            raise ValueError(f"settle source {frame} has an invalid render seal")
        proof[str(frame)] = {"camera":a[0],"world_matrix_max_abs_delta":differences[0],
                             "evaluated_vertices_max_abs_delta_m":differences[1],
                             "lights_lens_and_crt_max_abs_delta":differences[2],
                             "source_png_sha256":sha(png),"source_render_receipt_sha256":sha(receipt)}
        inherited_render[frame] = (png,witnessed)
    witness_path = E/"settle-reuse.json"
    write(witness_path,{"rc":0,"candidate_scene_sha256":sha(source),"incumbent_scene_sha256":sha(original_scene),
                        "epsilon":EPSILON,"frames":proof,"script_sha256":sha(Path(__file__))})
    for frame,(png,incumbent) in inherited_render.items():
        name = f"{frame:04d}"
        target = R/"renders"/f"{name}.png"
        seal = E/"render"/f"{name}.json"
        if target.is_file() and seal.is_file():
            continue
        temp = target.with_suffix(".reuse.png")
        shutil.copyfile(png,temp)
        temp.replace(target)
        write(seal,{"frame":frame,"camera":incumbent["camera"],"scene_sha256":sha(source),
                    "render_sha256":sha(ROOT/"render.py"),"png_sha256":sha(target),
                    "cpu_renderer":incumbent["cpu_renderer"],"origin":"U12R settled frame",
                    "reuse_proof_sha256":sha(witness_path),
                    "source_render_receipt_sha256":proof[str(frame)]["source_render_receipt_sha256"]})
    print("Verified evaluated equality and retained settled pixels for frames 344–348",flush=True)


if __name__ == "__main__":
    main()
