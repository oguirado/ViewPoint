"""Re-run the retained CRT insert and U11 pose/cut/face predicates on U13R."""
import hashlib
import json
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parent
U12 = ROOT.parent/"view-u12r"
U11 = ROOT.parent/"view-u11"
sys.path.insert(0,str(U12))
from scene import GATE, INSERT, RETURN, RETURN_NAME, SCREEN, Raster, View, measure_insert, plane


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def capsule(scene, end):
    return [[m.frame,m.camera.name] for m in sorted(scene.timeline_markers,key=lambda m:m.frame)
            if m.camera and m.frame <= end]


def replay_insert(scene, authoritative):
    marker = capsule(scene,scene.frame_end)
    if marker[-2:] != [[289,"CINE F · Screen answer"],[313,RETURN_NAME]]:
        raise ValueError("the retained insert and return cuts changed")
    raster = Raster.from_scene(scene)
    level = scene.objects[SCREEN].active_material.node_tree.nodes[GATE].outputs[0]
    levels, rows = {}, {}
    for frame in range(1,scene.frame_end+1):
        scene.frame_set(frame)
        levels[str(frame)] = float(level.default_value)
        if INSERT <= frame < RETURN:
            graph = bpy.context.evaluated_depsgraph_get()
            view = View.from_object(scene.camera,graph,raster)
            point, normal = plane(scene.objects[SCREEN].evaluated_get(graph))
            row = measure_insert(scene,graph,view,point,normal)
            rows[str(frame)] = row
    if (levels != authoritative["levels"] or json.loads(json.dumps(rows)) != authoritative["insert_frames"]
            or not all(row["pass"] for row in rows.values())):
        findings = {"levels_changed":[f for f,v in levels.items() if v != authoritative["levels"][f]],
                    "insert_differences":[f for f,v in rows.items()
                                          if json.loads(json.dumps(v)) != authoritative["insert_frames"][f]]}
        (ROOT/"evidence/replay-difference.json").write_text(json.dumps(findings,indent=2)+"\n")
        raise ValueError("U12R projection or phosphor reveal changed")
    return {"markers":marker,"phosphor_levels_verified":len(levels),"insert_frames_verified":len(rows),
            "press_ignition_frames":authoritative["press_ignition_frames"],
            "minimum_outline_and_guard_rays":min(row["outline_and_guard_clear"] for row in rows.values())}


def replay_u11(scene):
    # The U2 view imports the older U1 adapter when loaded first by the insert.
    # U11's normal entry point resolves the U1B adapter before loading U2.
    for module in ("contract","rig_contract","scene_adapter","view"):
        sys.modules.pop(module,None)
    sys.path.insert(0,str(U11))
    from build_scene import inspect
    from contract import ARRIVE, FRAMES, LAST
    from metrics import score
    from witness import fingerprint, inherited_cuts, inherited_face

    for marker in list(scene.timeline_markers):
        if marker.frame > LAST:
            camera = marker.camera
            scene.timeline_markers.remove(marker)
            scene.collection.objects.unlink(camera)
    scene.frame_end = LAST
    expected = read(U11/"evidence/pose-gate.json")
    incumbent = read(U11/"evidence/candidate.json")
    baseline = read(U11/"evidence/baseline.json")["rows"]
    calibration = read(U11/"evidence/calibration.json")["policy"]
    continuity = fingerprint(scene)
    cuts = inherited_cuts(scene)
    face = inherited_face(scene)
    eyes, composition = inspect(scene,baseline)
    gaze = score(eyes,baseline,calibration)
    max_change = max(abs(eyes[str(f)]["ocular"][side]["crt_aim_deg"] -
                         incumbent["rows"][str(f)]["ocular"][side]["crt_aim_deg"])
                     for f in FRAMES for side in eyes[str(f)]["ocular"])
    comparisons = {"continuity":continuity,"cuts":cuts,"face":face,
                   "pose":gaze,"composition":composition}
    mismatches = [name for name,result in comparisons.items()
                  if json.loads(json.dumps(result)) != expected[name]]
    if mismatches or max_change != 0:
        details = {"mismatches":mismatches,"gaze_change_degrees":max_change,
                   "continuity_changes":{k:{"actual":v,"expected":expected["continuity"][k]}
                       for k,v in json.loads(json.dumps(continuity)).items()
                       if v != expected["continuity"][k]}}
        (ROOT/"evidence/replay-u11-difference.json").write_text(json.dumps(details,indent=2)+"\n")
        raise ValueError(f"U11 inherited predicates diverged: {details}")
    return {"gate_sha256":sha(U11/"evidence/pose-gate.json"),"comparisons":list(comparisons),
            "gaze_at_screen_frame":ARRIVE,"maximum_gaze_change_deg":max_change,
            "continuity_predicates":list(continuity)}


def main():
    source = Path(bpy.data.filepath)
    design = read(source.parent/"preflight.json")
    if design["stats"]["failed"] or design["candidate_scene_sha256"] != sha(source):
        raise ValueError("candidate is not tied to approved preflight geometry")
    scene = bpy.context.scene
    projection = U12/".runtime/design/projection.json"
    u12 = replay_insert(scene,read(projection))
    u11 = replay_u11(scene)
    data = {"rc":0,"scene_sha256":sha(source),"script_sha256":sha(Path(__file__)),
            "U12R":{**u12,"projection_sha256":sha(projection)},"U11":u11}
    target = ROOT/"evidence/inherited-replay.json"
    pending = target.with_suffix(".pending")
    pending.write_text(json.dumps(data,indent=2)+"\n")
    pending.replace(target)
    print("Replayed U12R insert/reveal and U11 continuity, cuts, face, gaze and composition",flush=True)


if __name__ == "__main__":
    main()
