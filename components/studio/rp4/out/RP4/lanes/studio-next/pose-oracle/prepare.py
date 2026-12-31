#!/usr/bin/python3
"""Freeze pose inputs from the incumbent before reopening the authored assembly."""
import argparse
import shutil
from pathlib import Path

import numpy as np

from pose_oracle import common, glb

ROOT = Path(__file__).resolve().parent
TAKE = ROOT.parent / "incumbent/frozen/takes/run-mck55gvf"
RIG = TAKE / "rig/template-rig.glb"
JOINT = ROOT.parent / "joint-prototype"
MAP = ROOT / "fixtures/joints.incumbent.json"
FIT_SELECTION = [
    "neutral", "single-left_wrist-flex-max", "single-right_wrist-flex-min",
    "single-left_ankle-pitch-max", "single-right_ankle-pitch-min",
    "pair-left_arm-hilohi", "pair-right_arm-lohihi",
    "pair-left_leg-hilolo", "pair-right_leg-lohilo", "pair-torso-lohilo",
    "random-00", "random-05",
]
HIST_SELECTION = [49, 97, 145, 153, 165, 171, 181, 185]
HIST_IDS = [f"hist-run-mck55gvf-{frame:03d}" for frame in HIST_SELECTION]


def freeze_reference():
    mapping = common.load_json(MAP)
    file = glb.Glb(RIG)
    if file.sha256 != mapping["asset"]["file_sha256"]:
        raise common.Refusal("incumbent_pin_mismatch")
    inspection = common.load_json(ROOT / "fixtures/rig.incumbent.json")
    if inspection["asset"]["file_sha256"] != file.sha256:
        raise common.Refusal("incumbent_rest_pin_mismatch")
    pivots = {name: inspection["bones"][mapping["joints"][name]["bone"]]["head"]
              for name in mapping["required_for_replay"]}
    vertices, _, indices, weights = file.skin_arrays()
    head = mapping["joints"]["head"]["bone"]
    node_names = [file.doc["nodes"][i]["name"] for i in file.doc["skins"][0]["joints"]]
    owners = indices[np.arange(len(vertices)), weights.argmax(axis=1)]
    points = vertices[owners == node_names.index(head)][:, [0, 2, 1]] * [1, -1, 1]
    mid = (points[:, 0].min() + points[:, 0].max()) / 2
    tips = {}
    for side, sign in (("left", 1), ("right", -1)):
        half = points[sign * (points[:, 0] - mid) > .015]
        cloud = half[half[:, 2] >= half[:, 2].max() - .010]
        tips[side] = {"part": "head", "points_m": np.unique(cloud, axis=0).tolist()}
    path = ROOT / "fixtures/registration.incumbent.json"
    common.dump_json(path, {
        "schema": "rp4.pose-oracle.geometry-reference.v1", "source_sha256": file.sha256,
        "pivot_tolerance_m": .00005, "tip_tolerance_m": .005,
        "tolerance_basis": "[CITED] joint-prototype/TOLERANCES.json",
        "pivots_m": pivots, "fork_tips": tips,
    })


def freeze_candidate():
    pin_path = JOINT / "evidence/CANDIDATE_PIN.json"
    pin = common.load_json(pin_path)
    if Path(pin["file"]).name != pin["file"]:
        raise common.Refusal("candidate_pin_path_invalid")
    source = JOINT / pin["file"]
    target = ROOT / "evidence" / ("candidate-" + pin["sha256"][:16] + ".blend")
    if common.sha256(source) != pin["sha256"]:
        raise common.Refusal("candidate_pin_changed", "when joint-prototype publishes a stable candidate and byte pin")
    shutil.copyfile(source, target)
    if common.sha256(target) != pin["sha256"]:
        raise common.Refusal("candidate_copy_changed")
    mapping = common.load_json(MAP)
    mapping.update({"rig": "authored native assembly", "asset": {"file_sha256": pin["sha256"]},
                    "bind_format": "native Blender bone followers"})
    common.dump_json(ROOT / "fixtures/joints.candidate.json", mapping)
    common.dump_json(ROOT / "evidence/candidate-source.json", {
        "path": str(source), "pin_path": str(pin_path), "pin_sha256": common.sha256(pin_path),
        "file": str(target.relative_to(ROOT)), "sha256": pin["sha256"]})
    return target


def registered_selection():
    quick = ROOT / "fixtures/sweep-quick"
    historical = ROOT / "fixtures/historical"
    files = {pose: quick / f"{pose}.pose.json" for pose in FIT_SELECTION}
    for pose in HIST_IDS:
        extracted = ROOT / "evidence/extracted" / f"{pose}.pose.json"
        files[pose] = extracted if extracted.is_file() else historical / f"{pose}.pose.json"
    bundle = []
    for pose, path in files.items():
        if not path.is_file():
            raise common.Refusal("registered_pose_missing:" + pose)
        data = common.load_json(path)
        if data["pose_id"] != pose:
            raise common.Refusal("registered_pose_identity_changed:" + pose)
        bundle.append({"pose_id": data["pose_id"], "path": str(path.relative_to(ROOT)),
                       "sha256": common.sha256(path), "family": data["family"]})
    common.dump_json(ROOT / "fixtures/selection.json", {"quick_samples": FIT_SELECTION,
                     "historical_requested_set_frames": HIST_SELECTION, "poses": bundle})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference-only", action="store_true")
    args = parser.parse_args()
    freeze_reference()
    registered_selection()
    if not args.reference_only:
        print(freeze_candidate())


if __name__ == "__main__":
    try:
        main()
    except (common.Refusal, OSError, ValueError, KeyError) as exc:
        import json
        refusal = exc if isinstance(exc, common.Refusal) else common.Refusal(str(exc))
        print(json.dumps(refusal.payload(["/usr/bin/python3", "-B", "prepare.py"])))
        raise SystemExit(2)
