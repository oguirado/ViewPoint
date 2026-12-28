"""Build and measure the controls separately from the review candidate."""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acting import antenna, torso_and_head
from contract import BASE, EVIDENCE, RUNTIME, TAKE, read, sha, write
from witness import checkpoint, gather


def save(path):
    pending = path.with_suffix(".pending.blend")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.scene.frame_set(240)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(pending), check_existing=False):
        raise ValueError(f"scene save failed: {path}")
    pending.replace(path)


def run(variant):
    checkpoint()
    incumbent = BASE / "take.blend"
    bpy.ops.wm.open_mainfile(filepath=str(incumbent), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    path = incumbent
    if variant != "incumbent":
        torso_and_head(scene, bpy, variant)
        antenna(scene)
        path = TAKE if variant == "candidate" else RUNTIME / f"{variant}.blend"
        save(path)
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        scene = bpy.context.scene
    print(f"Measuring {variant}", flush=True)
    receipt = gather(scene, variant)
    receipt["scene_sha256"] = sha(path)
    receipt["source_scene_sha256"] = sha(incumbent)
    write(EVIDENCE / f"{variant}.json", receipt)


def main():
    mode = sys.argv[-1]
    if mode == "controls":
        for variant in ("incumbent", "frozen", "early"):
            run(variant)
    elif mode == "build":
        if read(EVIDENCE / "calibration.json")["rc"] != 0:
            raise ValueError("the candidate requires sealed incumbent and control thresholds")
        run("candidate")
    else:
        raise ValueError("invalid Blender build mode")


if __name__ == "__main__":
    main()
