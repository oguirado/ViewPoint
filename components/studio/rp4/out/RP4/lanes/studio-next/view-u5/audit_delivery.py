"""Independently compare U4 and U5 to verify which frames can reuse U4 pictures."""
from pathlib import Path
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy

import contact
from geometry_gate import distal_indices
from inputs import EVIDENCE, ROOT, U4, sha, verify_u4, write
import overlap
from scene import ANTENNA_FRAMES, ARM_FRAMES, FILM, View


def sample(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    distal = distal_indices(scene)
    obj = scene.objects[contact.HAND]
    rows = {}
    for frame in range(1, 289):
        graph = contact.seek(scene, frame)
        rig = scene.objects["Armature"].evaluated_get(graph)
        camera = View.from_object(scene.camera, graph, FILM)
        hand = obj.evaluated_get(graph)
        pad = hand.matrix_world @ hand.data.vertices[contact.PAD].co
        if not distal or not isinstance(camera, View):
            raise ValueError(f"{frame}: U2 delivery camera or distal topology unresolved")
        arms = [list(v) for n in contact.ARM for v in rig.pose.bones[n].matrix]
        tips = []
        for side in overlap.SIDES:
            star = scene.objects[overlap.object_name(side, overlap.STAR)].evaluated_get(graph)
            mesh = star.to_mesh()
            try:
                tip = overlap.average([star.matrix_world @ v.co for v in mesh.vertices])
            finally:
                star.to_mesh_clear()
            tips.append([list(tip), camera.project(tip).pixel])
        rows[frame] = {"arm": arms, "pad_px": camera.project(pad).pixel, "stars": tips}
    return rows


def main():
    verify_u4()
    source_path, take_path = U4 / "take.blend", ROOT / "take.blend"
    source, take = sample(source_path), sample(take_path)
    arm_edits, antenna_edits = [], []
    max_arm = max_antenna = 0.
    for frame, old in source.items():
        new = take[frame]
        arm = max(abs(a-b) for x,y in zip(old["arm"],new["arm"],strict=True)
                  for a,b in zip(x,y,strict=True))
        antenna = max(math.dist(a[0], b[0]) for a,b in zip(old["stars"],new["stars"],strict=True))
        if frame not in ARM_FRAMES:
            max_arm = max(max_arm, arm)
        elif old["pad_px"] is not None and new["pad_px"] is not None:
            arm_edits.append([frame, math.dist(old["pad_px"],new["pad_px"])])
        if frame not in ANTENNA_FRAMES:
            max_antenna = max(max_antenna, antenna)
        else:
            antenna_edits.append([frame, *[math.dist(a[1],b[1]) for a,b in zip(
                old["stars"],new["stars"],strict=True) if a[1] is not None and b[1] is not None]])
    if max_arm > 1e-5 or max_antenna > 1e-5:
        raise ValueError(f"pose changed outside the rendered mask: arm {max_arm}, antenna {max_antenna} m")
    write(EVIDENCE/"delivery-pose.json", {"source_sha256":sha(source_path), "take_sha256":sha(take_path),
          "max_unchanged_arm_matrix_delta":max_arm, "max_unchanged_antenna_delta_m":max_antenna,
          "arm_pad_delta_px":arm_edits, "antenna_tip_delta_px":antenna_edits, "rc":0})


if __name__ == "__main__":
    main()
