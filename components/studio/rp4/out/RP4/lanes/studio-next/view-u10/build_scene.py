"""Calibrate camera controls, then build and re-open the ported Reaction take."""
from math import copysign
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camera import checkpoint, reverse_camera, sample_shot, solve
from contract import BASE, EVIDENCE, REACTION, REACTION_CAMERA, RUNTIME, TAKE, sha, verified_incumbent, write
from metrics import score_shot
from witness import composition, fingerprint, inherited_cuts, inherited_face, last_shot_direction, measure_shot

UNIT = "SN-VIEW-U10"


def json_frames(rows):
    return {str(frame): row for frame, row in rows.items()}


def save_scene(scene, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending.blend")
    bpy.context.preferences.filepaths.save_version = 0
    scene.frame_set(REACTION)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(pending), check_existing=False):
        raise ValueError(f"unable to save {path}")
    pending.replace(path)


def open_scene(path):
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False):
        raise ValueError(f"unable to open {path}")
    return bpy.context.scene


def run(lane, dest, witnesses):
    checkpoint()
    incumbent = verified_incumbent(lane) / "take.blend"
    if Path(bpy.data.filepath).resolve() != incumbent:
        raise ValueError(f"the supplied blend is not the pinned {lane} take")
    scene = bpy.context.scene
    geometry, raster = sample_shot(scene)
    base = json_frames(measure_shot(scene, geometry))
    exit_direction = last_shot_direction(scene, geometry)
    locked = fingerprint(scene, require_matched_rebounds=lane == BASE.name)
    camera, design, axis = solve(scene, geometry, raster)
    cross = reverse_camera(geometry, raster, camera, axis)
    cross.apply(scene.objects[REACTION_CAMERA])
    reversed_path = RUNTIME / f"{lane}-crossed.blend"
    save_scene(scene, reversed_path)
    scene = open_scene(reversed_path)
    reversed_shot = json_frames(measure_shot(scene, geometry))
    first = str(REACTION)
    policy = {
        "area_gain_median": 1.8,
        "area_gain_at_cut": 1.6,
        "axis_sign": copysign(1, base[first]["camera_crt_axis_m"]),
        "screen_sign": copysign(1, base[first]["crt_screen_direction_px"]),
        "axis_clearance_m": 0.03,
        "screen_clearance_px": 12.0,
        "matched_control_area_fraction": 0.02,
    }
    # The control is the reopened camera on the other side of the same line,
    # refocalized to the intended visor area. Test both predicates on both controls.
    if (policy["axis_sign"] * exit_direction["axis_m"] < policy["axis_clearance_m"]
            or exit_direction["projected_crt_direction_px"] is None
            or policy["screen_sign"] * exit_direction["projected_crt_direction_px"] < policy["screen_clearance_px"]):
        raise ValueError("the incumbent Reaction camera disagrees with the preceding eyeline")
    restored_result = score_shot(base, base, policy)
    reversed_result = score_shot(reversed_shot, base, policy)
    write(witnesses / "baseline.json", {"scene_sha256": sha(incumbent), "rows": base,
                                        "locked": locked, "ignition_exit_direction": exit_direction})
    write(witnesses / "crossed.json", {"scene_sha256": sha(reversed_path), "rows": reversed_shot})
    controls = {"restored_incumbent": restored_result, "crossed_eyeline": reversed_result}
    expected = {"restored_incumbent": ["shot_scale"], "crossed_eyeline": ["screen_direction"]}
    calibration = {"rc": 0, "policy": policy, "controls": controls, "expected": expected,
                   "baseline_sha256": sha(witnesses / "baseline.json"),
                   "crossed_sha256": sha(witnesses / "crossed.json"), "design_options": design}
    if {key: value["failures"] for key, value in controls.items()} != expected:
        calibration["rc"] = 2
        write(witnesses / "calibration.json", calibration)
        raise ValueError(f"controls failed to discriminate: {controls}")
    write(witnesses / "calibration.json", calibration)
    scene = open_scene(incumbent)
    camera.apply(scene.objects[REACTION_CAMERA])
    save_scene(scene, dest)
    scene = open_scene(dest)
    actual = json_frames(measure_shot(scene, geometry))
    measured = score_shot(actual, base, policy)
    framing = composition(actual, raster)
    matching = abs(reversed_result["median_visor_area_px2"] / measured["median_visor_area_px2"]-1)
    cuts = inherited_cuts(scene)
    face = inherited_face(scene)
    replayed = fingerprint(scene, require_matched_rebounds=lane == BASE.name)
    failures = measured["failures"] + framing["failures"]
    if replayed != locked:
        failures.append("camera_only")
    if matching > policy["matched_control_area_fraction"]:
        failures.append("crossed_control_scale")
    write(witnesses / "candidate.json", {"scene_sha256": sha(dest), "rows": actual})
    verdict = {"rc": int(bool(failures)), "failures": failures, "scene_sha256": sha(dest),
               "source_scene_sha256": sha(incumbent), "candidate_sha256": sha(witnesses / "candidate.json"),
               "calibration_sha256": sha(witnesses / "calibration.json"), "camera_lens_mm": camera.optics.lens_mm,
               "camera_world": list(camera.pose.translation), "pose": measured, "composition": framing,
               "control_area_difference_fraction": matching, "continuity": replayed, "cuts": cuts, "face": face}
    write(witnesses / "pose-gate.json", verdict)
    if failures:
        raise ValueError(f"candidate gate rejected {failures}")
    print(f"{UNIT} verified scene {dest}", flush=True)


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if args == ["build"]:
        run(BASE.name, TAKE, EVIDENCE)
    elif len(args) == 2 and args[0] == "port" and args[1] in ("view-u8b", "view-u6"):
        root = RUNTIME / "ports" / args[1]
        run(args[1], root / "take.blend", root / "evidence")
    else:
        raise ValueError("use build or port view-u8b|view-u6")


if __name__ == "__main__":
    main()
