"""Preserve a separately identified copy of the pre-existing clean delivery evidence."""
import json
from pathlib import Path
import shutil

import numpy as np

from check import camera_join
from common import DELIVERY, DIMENSIONS, ROOT, SCENE, SOURCE, VIEW
from common import digest, read_json, write_json
from measure import coords, geometry, raster_mask

COVERAGE = ("head", "visor", "eye-right", "eye-left", "dome-aov")


def samples(path):
    with path.open() as source:
        return {row["frame"]: row for row in map(json.loads, source) if row["frame"] in DELIVERY}


def confirmed(path, expected):
    actual = digest(path)
    if actual != expected:
        raise ValueError(f"source digest mismatch: {path}")
    return actual


def retain(path, pin, target, refs):
    confirmed(path, pin)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, target)
    confirmed(target, pin)
    refs[target.relative_to(ROOT).as_posix()] = {"source": str(path), "sha256": pin}


def main():
    base = ROOT / "retained-positive"
    u1b = read_json(SOURCE / "MANIFEST.json")
    u2 = read_json(VIEW.parent / "MANIFEST.json")
    render_ledger = SOURCE / "evidence" / "render-frames.jsonl"
    calibration = VIEW.parent / "snapshots.jsonl"
    scene = digest(SCENE)
    confirmed(render_ledger, u1b["files"]["evidence/render-frames.jsonl"])
    confirmed(calibration, u2["files"]["snapshots.jsonl"]["sha256"])
    confirmed(VIEW, u2["files"]["view.py"]["sha256"])
    rest_path = SOURCE / "rest-frame.json"
    confirmed(rest_path, u1b["files"]["rest-frame.json"])
    rest = read_json(rest_path)
    neutral = geometry(rest["center_m"], rest["visor_center_m"], rest["forward_world"],
                       rest["up_world"], rest["sagittal_normal_world"], rest["eye_front_center_m"])
    exports = {}
    rows = {}
    renders, snapshots = samples(render_ledger), samples(calibration)
    for key in DELIVERY:
        label = f"{key:04d}"
        native = renders[key]
        if native["scene_sha256"] != scene:
            raise ValueError(f"wrong retained scene parent at {label}")
        facts_path = SOURCE / "facts" / f"{label}.json"
        retain(facts_path, u1b["files"][f"facts/{label}.json"], base / "facts" / f"{label}.json", exports)
        facts = read_json(facts_path)
        name = facts["camera"]["object"]
        if native["camera"] != name:
            raise ValueError(f"wrong retained camera at {label}")
        camera = snapshots[key]["views"][name]
        camera.update(camera_id=name, frame=key, sample_key=key, schema="rp4.sn-view-neg.camera/v1")
        camera["raster"]["crop"] = [0, 0, *DIMENSIONS]
        matrix = np.array(camera["projection_matrix"]).reshape(4, 4)
        w, h = DIMENSIONS
        camera["intrinsics"] = {"scale_xy": [matrix[0, 0] * w / 2, matrix[1, 1] * h / 2],
                                "principal_px": [(1 - matrix[0, 2]) * w / 2, (1 + matrix[1, 2]) * h / 2],
                                "scale_unit": "pixels"}
        occurrence = {"camera_id": name, "frame": key}
        camera_join(camera, facts, occurrence, key)
        write_json(base / "camera" / f"{label}.json", camera)
        relative = f".runtime/beauty/{label}.png"
        retain(SOURCE / relative, native["files"][relative], base / "frames" / f"{label}.png", exports)
        eyes = {}
        for group in COVERAGE:
            filename = f"{group}-{label}.png"
            relative = f"evidence/coverage/{filename}"
            path = base / "coverage" / filename
            retain(SOURCE / relative, native["files"][relative], path, exports)
            if group.startswith("eye-"):
                observed = coords(raster_mask(path) >= 32768)
                side = group.removeprefix("eye-").capitalize()
                xy = np.asarray(facts["eyes"][side]["lens_center_image_xy"]) * DIMENSIONS
                eyes[side] = {"projected_px": xy.tolist(), "observed": observed,
                              "residual_px": float(np.linalg.norm(xy - observed["centroid_px"]))
                              if observed else None}
        rows[label] = {"camera_id": name, "eye_witnesses": eyes}
    write_json(base / "receipt.json", {
        "status": "RETAINED_CLEAN_DELIVERY_ONLY", "scene_parent_sha256": scene,
        "inputs": {str(path): digest(path) for path in (render_ledger, calibration, VIEW, rest_path)},
        "neutral_measurements": neutral, "samples": rows, "copies": exports,
        "same_pose_orthographic": None,
    })
    print(json.dumps({"status": "RETAINED_CLEAN_DELIVERY_ONLY", "samples": list(rows),
                      "neutral_measurements": neutral}, sort_keys=True))


if __name__ == "__main__":
    main()
