"""Bind rendered return pixels to the candidate saved before isolated controls."""
import hashlib
import json
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from rest_reuse import camera_and_surfaces, delta

R = ROOT/".runtime"
E = ROOT/"evidence"
FRAMES = range(313,349)
EPSILON = 1e-5


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def main():
    before = Path(bpy.data.filepath).resolve()
    after = R/"corrected/take.blend"
    reference = camera_and_surfaces(FRAMES)
    bpy.ops.wm.open_mainfile(filepath=str(after), load_ui=False)
    final = camera_and_surfaces(FRAMES)
    changes = {}
    for frame in FRAMES:
        a,b = reference[frame],final[frame]
        if a[0] != b[0]:
            raise ValueError(f"render frame {frame} uses a different camera")
        differences = [delta(left,right) for left,right in zip(a[1:],b[1:],strict=True)]
        if max(differences) > EPSILON:
            raise ValueError(f"render frame {frame} differs materially after isolating controls: {differences}")
        changes[str(frame)] = {"camera":a[0],"world_matrix_max_abs_delta":differences[0],
                               "evaluated_vertices_max_abs_delta_m":differences[1],
                               "lights_lens_crt_max_abs_delta":differences[2]}
    old_design = read(before.parent/"preflight.json")
    new_design = read(after.parent/"preflight.json")
    old_sha = sha(before)
    new_sha = sha(after)
    if old_design["candidate_scene_sha256"] != old_sha or new_design["candidate_scene_sha256"] != new_sha:
        raise ValueError("the scene pair does not match the two accepted preflight witnesses")
    if old_design["stats"] != new_design["stats"] or sha(before.parent/"controls.json") != sha(after.parent/"controls.json"):
        raise ValueError("the saved-scene ordering changed the preflight or either negative control")
    path = E/"render-equivalence.json"
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps({"rc":0,"render_scene_sha256":old_sha,"candidate_scene_sha256":new_sha,
                               "comparison_epsilon":EPSILON,"reference_scene":str(before),
                               "frames":changes,"script_sha256":sha(Path(__file__))},indent=2)+"\n")
    temp.replace(path)
    print("Verified equivalent evaluation at all 36 return frames",flush=True)


if __name__ == "__main__":
    main()
