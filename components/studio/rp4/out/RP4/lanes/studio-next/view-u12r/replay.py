"""Reopen the authored scene and execute U11's inherited predicate samplers."""
import hashlib
import json
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent/"view-u11"
sys.path.insert(0,str(BASE))
from build_scene import inspect
from contract import ARRIVE, FRAMES, LAST, read, write
from metrics import score
from witness import fingerprint, inherited_cuts, inherited_face


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def main():
    source = Path(bpy.data.filepath)
    design = read(source.parent/"projection.json")
    if design["candidate_scene_sha256"] != digest(source) or design["failed"]:
        raise ValueError("the candidate scene lacks a passing projection")
    scene = bpy.context.scene
    extra = [m for m in scene.timeline_markers if m.frame > LAST]
    if [(m.frame,m.camera.name) for m in sorted(extra,key=lambda m:m.frame)] != [
            (289,"CINE F · Screen answer"),(313,"CINE G · Return to PLAY")]:
        raise ValueError("candidate appended cuts do not match the authorized pair")
    for marker in extra:
        camera = marker.camera
        scene.timeline_markers.remove(marker)
        scene.collection.objects.unlink(camera)
    scene.frame_end = LAST
    expected = read(BASE/"evidence/pose-gate.json")
    incumbent = read(BASE/"evidence/candidate.json")
    baseline = read(BASE/"evidence/baseline.json")["rows"]
    calibration = read(BASE/"evidence/calibration.json")["policy"]
    continuity = fingerprint(scene)
    cuts = inherited_cuts(scene)
    face = inherited_face(scene)
    eyes, composition = inspect(scene,baseline)
    gaze = score(eyes,baseline,calibration)
    max_change = max(abs(eyes[str(f)]["ocular"][side]["crt_aim_deg"] -
                         incumbent["rows"][str(f)]["ocular"][side]["crt_aim_deg"])
                     for f in FRAMES for side in eyes[str(f)]["ocular"])
    comparisons = {"continuity": continuity, "cuts": cuts, "face": face,
                   "pose": gaze, "composition": composition}
    mismatches = [name for name, result in comparisons.items()
                  if json.loads(json.dumps(result)) != expected[name]]
    if mismatches or max_change != 0:
        write(ROOT/"evidence/replay-difference.json",{
            "mismatches":mismatches, "gaze_change_degrees":max_change,
            "fields":{name:[key for key, value in comparisons[name].items()
                            if json.loads(json.dumps(value)) != expected[name].get(key)]
                      for name in mismatches}})
        raise ValueError(f"the append changed inherited predicates: {mismatches}, gaze {max_change}")
    write(ROOT/"evidence/inherited-replay.json",{"rc":0,"scene_sha256":digest(source),
          "replay_sha256":digest(Path(__file__)),"incumbent_gate_sha256":digest(BASE/"evidence/pose-gate.json"),
          "continuity":continuity,"cuts":cuts,"face":face,"gaze":gaze,"composition":composition,
          "gaze_at_screen_frame":ARRIVE,"maximum_gaze_change_deg":max_change})
    print("Replayed inherited cut, face, gaze, contact, spill, and Foley predicates",flush=True)


if __name__ == "__main__":
    main()
