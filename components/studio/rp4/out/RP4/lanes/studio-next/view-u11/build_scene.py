"""Build and reopen the eye variants and replay the inherited shot gates."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract import EVIDENCE, FRAMES, LANES, RUNTIME, REACTION, TAKE, sha, verified_incumbent, write
from eyes import apply, preparation, solution
from metrics import EXPECTED, calibrate, score
from witness import (checkpoint, composition, fingerprint, inherited_cuts, inherited_face,
                     measure_shot)
from camera import sample_shot

sys.path.insert(0, str(LANES / "view-u3"))
from shot_geometry import eye_patch
from rig_contract import EYES
from scene_adapter import capture

MODES = ("frozen", "opposite", "candidate")


def inspect(scene, offsets=None):
    geometry, raster = sample_shot(scene)
    shot = measure_shot(scene, geometry)
    for frame in FRAMES:
        checkpoint()
        row = shot[frame]
        facts = capture(scene, frame)
        graph = bpy.context.evaluated_depsgraph_get()
        rig, head, _, cap, crt, tangent = preparation(scene, graph)
        view = geometry[frame]["old"]
        pivot = geometry[frame]["head"]
        a, b = [view.project(p).pixel for p in (pivot, pivot+head.to_3x3()@tangent*.05)]
        row["target_picture_direction"] = [y-x for x,y in zip(a,b)]
        row["ocular"] = {}
        for side, (name, mesh) in EYES.items():
            lens = facts["eyes"][side]
            position = Vector(lens["position_m"])
            axis = Vector(lens["axis_world"])
            patch = eye_patch(scene, graph, view, mesh, lens["lens_landmark_m"])
            patch.pop("exposed_samples")
            patch["play_aim_deg"] = lens["aim_error_deg"]
            from math import degrees
            patch["crt_aim_deg"] = degrees(axis.angle(crt-position))
            current = rig.pose.bones[name].location
            if offsets is None:
                patch["seated_shift_mm"] = 0.0
                patch["incumbent_location"] = list(current)
            else:
                origin = Vector(offsets[str(frame)]["ocular"][side]["incumbent_location"])
                patch["seated_shift_mm"] = 1000*(current-origin).length
            row["ocular"][side] = patch
    return {str(f): r for f, r in shot.items()}, composition(shot, raster)


def open_scene(path):
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False):
        raise ValueError(f"unable to open {path}")
    return bpy.context.scene


def save_scene(scene, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending.blend")
    bpy.context.preferences.filepaths.save_version = 0
    scene.frame_set(REACTION)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(pending), compress=True, check_existing=False):
        raise ValueError(f"unable to save {path}")
    pending.replace(path)


def run(lane, dest, witnesses):
    checkpoint()
    source = verified_incumbent(lane) / "take.blend"
    if Path(bpy.data.filepath).resolve() != source:
        raise ValueError("the supplied blend is not the pinned incumbent")
    scene = bpy.context.scene
    exact_foley = lane in ("view-u9", "view-u10")
    locked = fingerprint(scene, require_matched_rebounds=exact_foley)
    baseline, baseline_composition = inspect(scene)
    incumbent_face = inherited_face(scene)
    incumbent_cuts = inherited_cuts(scene)
    write(witnesses / "baseline.json", {"scene_sha256": sha(source), "rows": baseline,
                                       "continuity": locked, "composition": baseline_composition})
    observations = {}
    for mode in MODES:
        scene = open_scene(source)
        plan = solution(scene, mode)
        apply(scene, plan)
        variant = dest if mode == "candidate" else witnesses.parent / ".controls" / f"{mode}.blend"
        save_scene(scene, variant)
        scene = open_scene(variant)
        rows, composition_result = inspect(scene, baseline)
        preserved = fingerprint(scene, require_matched_rebounds=exact_foley)
        if preserved != locked:
            raise ValueError(f"{mode} differed from the incumbent on locked channels")
        observations[mode] = rows
        write(witnesses / f"{mode}.json", {"scene": str(variant), "scene_sha256": sha(variant),
                                          "rows": rows, "composition": composition_result,
                                          "continuity": preserved})
        print(f"Evaluated {mode} at all Reaction frames", flush=True)

    policy, controls = calibrate(baseline, observations["frozen"], observations["opposite"])
    expected = {name: result["failures"] for name, result in controls.items()}
    policy_path = witnesses / "calibration.json"
    write(policy_path, {"rc": int(expected != EXPECTED), "policy": policy, "controls": controls,
                        "expected": EXPECTED,
                        "witness_sha256": {name: sha(witnesses / f"{name}.json")
                                           for name in ("baseline", "frozen", "opposite")}})
    positive = score(observations["candidate"], baseline, policy)
    matched = abs(controls["opposite"]["net_motion_px"] / positive["net_motion_px"] - 1) if positive["net_motion_px"] else None
    candidate = read_candidate(witnesses)
    face, cuts = inherited_face(scene), inherited_cuts(scene)
    failures = positive["failures"] + candidate["composition"]["failures"]
    if expected != EXPECTED:
        failures.append("independent_controls")
    if matched is None or matched > policy["matched_travel_fraction"]:
        failures.append("matched_control_travel")
    if incumbent_face != face or incumbent_cuts != cuts:
        failures.append("inherited_scene")
    write(witnesses / "pose-gate.json", {"rc": int(bool(failures)), "failures": failures,
          "scene_sha256": sha(dest), "source_scene_sha256": sha(source),
          "candidate_sha256": sha(witnesses / "candidate.json"), "calibration_sha256": sha(policy_path),
          "pose": positive, "composition": candidate["composition"], "continuity": locked,
          "cuts": cuts, "face": face, "opposite_control_travel_difference_fraction": matched})
    if failures:
        raise ValueError(f"Reaction gate rejected {failures}")
    print(f"Verified Reaction eye animation {dest}", flush=True)


def read_candidate(witnesses):
    from contract import read
    return read(witnesses / "candidate.json")


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if args == ["build"]:
        run("view-u10", TAKE, EVIDENCE)
    elif len(args) == 2 and args[0] == "port":
        verified_incumbent(args[1])
        root = RUNTIME / "ports" / args[1]
        run(args[1], root / "take.blend", root / "evidence")
    else:
        raise ValueError("use build or port <retained-lane>")


if __name__ == "__main__":
    main()
