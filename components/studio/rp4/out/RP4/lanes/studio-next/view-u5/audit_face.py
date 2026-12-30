"""Reapply the U1B visor-clearance contract over the edited right-arm window."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy

from contact import END, START, seek
from inputs import EVIDENCE, ROOT, U1B, sha, write

sys.path.insert(0, str(U1B))
from face_axis import ArmWitness


def main():
    scene = bpy.context.scene
    witness = ArmWitness(scene)
    armature = scene.objects["Armature"]
    result = {}
    for step in range(START*4, END*4+1):
        t = step/4
        graph = seek(scene, t)
        rig = armature.evaluated_get(graph)
        for side, row in witness.sample(graph, rig).items():
            if side not in result or row["lower_bound_mm"] < result[side]["lower_bound_mm"]:
                result[side] = {"frame": t, **row}
    if not all(row["lower_bound_mm"] > 50 for row in result.values()):
        raise ValueError(f"U1B visor-arm clearance: {result}")
    write(EVIDENCE/"face-clearance.json", {"sides": result, "samples": (END-START)*4+1,
          "source_contract_sha256": sha(U1B/"face_axis.py"), "checkpoint_sha256": sha(ROOT/"take.blend"),
          "rc": 0})


if __name__ == "__main__":
    main()
