"""Verify the screen-visibility hold against the pinned incumbent."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
BASE = LANES / "view-u11"
EVIDENCE = ROOT / "evidence"
VISIBILITY = EVIDENCE / "visibility.json"
SOURCE = BASE / "take.mp4"
SCENE = BASE / "take.blend"
BASE_RECEIPT = BASE / "evidence/factory-receipt.json"
CUTS = LANES / "view-u4/CUTS.json"
CUES = LANES / "sound/CUES.json"
STRATEGY = RP4 / "w_strat_next_1202/ASTRA_NEXT_STRATEGY.md"


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def observation():
    report = read(VISIBILITY)
    receipt = read(BASE_RECEIPT)
    require((receipt["status"], receipt["rc"]) == ("PASS_TECHNICAL", 0), "incumbent technical receipt failed")
    for path in (SCENE, SOURCE):
        require(sha(path) == receipt["candidate_artifacts"][path.name], f"incumbent hash mismatch for {path.name}")
    require(report["scene"] == str(SCENE) and report["scene_sha256"] == sha(SCENE),
            "measurement belongs to a different scene")
    require(report["probe_sha256"] == sha(ROOT / "probe.py"), "visibility sampler has changed")
    cuts, cues = read(CUTS), read(CUES)
    require(report["markers"] == cuts["markers"], "camera markers drifted")
    require(report["fps"] == cues["fps"] == 24 and report["raster"] == [1920, 1080],
            "visibility witness is outside the delivery timebase or crop")
    require(report["screen"] == "CRT Screen" and report["material"] == "CRT | phosphor glass",
            "visibility witness sampled a different surface")
    events = report["events"]
    ignition, = (c["picture_event_frame"] for c in cues["cues"] if "picture_event_frame" in c)
    contact, cut, reaction = (marker[0] for marker in cuts["markers"][-3:])
    require(events == {"contact_shot": contact, "ignition": ignition,
                       "ignition_shot": cut, "reaction_shot": reaction}, "event mismatch")
    inherited_pose = read(BASE / "evidence/pose-gate.json")
    continuity = inherited_pose["continuity"]
    require(inherited_pose["rc"] == 0 and inherited_pose["scene_sha256"] == report["scene_sha256"]
            and continuity["first_crt_emission_frame"] == continuity["first_crt_spill_frame"] == ignition
            and continuity["contact"][str(ignition)]["first_feature"] == "PLAY Button",
            "incumbent contact or ignition proof failed")
    rows = {int(f): row for f, row in report["frames"].items()}
    require((report["frames_inclusive"], sorted(rows)) == ([contact, 288], list(range(contact, 289))),
            "visibility coverage is incomplete")
    for f, row in rows.items():
        name = next(name for start, name in reversed(cuts["markers"]) if f >= start)
        require(row["camera"] == name, f"active camera mismatch at frame {f}")
        require(0 <= row["triangle_samples"] <= row["front_samples"] <= row["n"]
                and row["sample_step_px"] == 5, f"invalid visibility samples at frame {f}")
    return report, rows


def insufficient(row):
    return (row["n"] > 0 and row["front_samples"] == row["triangle_samples"] == 0
            and row["camera_signed_distance_from_glass_m"] < 0
            and all(not item["direct_view"] for item in row["triangle_vertices_and_center"]))


def readable_geometry(row):
    return (row["camera_signed_distance_from_glass_m"] > 0 and row["triangle_samples"] > 0
            and all(item["status"] == "in_frame" and item["direct_view"]
                    for item in row["triangle_vertices_and_center"]))


def measure(report, rows):
    events = report["events"]
    ignition = range(events["ignition_shot"], events["reaction_shot"])
    reaction = range(events["reaction_shot"], report["frames_inclusive"][1] + 1)
    lit, later = ([rows[f] for f in span] for span in (ignition, reaction))
    return {
        "pre_cut_frames": [ignition.start, ignition.stop - 1],
        "pre_cut_seconds": len(lit) / report["fps"],
        "pre_cut_all_triangle_landmarks_visible": all(map(readable_geometry, lit)),
        "pre_cut_triangle_width_range_px": extent(
            row["triangle_visible_bounds_px"][2] - row["triangle_visible_bounds_px"][0] + 1 for row in lit),
        "pre_cut_triangle_height_range_px": extent(
            row["triangle_visible_bounds_px"][3] - row["triangle_visible_bounds_px"][1] + 1 for row in lit),
        "reaction_frames": [reaction.start, reaction.stop - 1],
        "reaction_seconds": len(later) / report["fps"],
        "reaction_screen_edge_only_frames": sum(map(insufficient, later)),
        "reaction_approximate_rim_width_range_px": extent(
            row["visible_bounds_px"][2] - row["visible_bounds_px"][0] + 1 for row in later),
        "reaction_rim_sample_area_range_px2": extent(row["approx_area_px2"] for row in later),
        "reaction_visible_flat_glass_samples": sum(row["front_samples"] for row in later),
        "reaction_visible_triangle_samples": sum(row["triangle_samples"] for row in later),
        "reaction_signed_distance_range_m": extent(row["camera_signed_distance_from_glass_m"] for row in later),
        "reaction_triangle_landmark_first_hits": sorted({
            item["first_hit"] for row in later for item in row["triangle_vertices_and_center"]
            if item["first_hit"] is not None
        }),
    }


def extent(values):
    samples = tuple(values)
    return [min(samples), max(samples)]


def check(mode):
    try:
        require(mode in ("positive", "negative"), "use positive or negative")
        report, rows = observation()
        measurements = measure(report, rows)
        require(measurements["pre_cut_all_triangle_landmarks_visible"],
                "the supposed front-view reference has clipped or hidden landmarks")
        require(measurements["reaction_screen_edge_only_frames"]
                == measurements["reaction_frames"][1] - measurements["reaction_frames"][0] + 1,
                "the edge-only blocker does not cover the full Reaction shot")
        if mode == "positive":
            result = {"rc": 0, "verdict": "HOLD_CONFIRMED", "candidate_pass": False,
                      "measurements": measurements}
        else:
            contrast = rows[report["events"]["ignition_shot"]]
            require(readable_geometry(contrast) and not insufficient(contrast),
                    "the front-view contrast did not disprove the edge-only condition")
            result = {"rc": 1, "verdict": "HOLD_CONTRAST_REJECTED", "candidate_pass": False,
                      "contrast_frame": report["events"]["ignition_shot"],
                      "reason": "flat glass and all projected triangle landmarks visible",
                      "flat_glass_samples": contrast["front_samples"]}
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        result = {"rc": 2, "verdict": "HARNESS_ERROR", "reason": str(error)}
    result["gate"] = "visibility_hold"
    result["mode"] = mode
    if VISIBILITY.is_file():
        result["visibility_sha256"] = sha(VISIBILITY)
    EVIDENCE.mkdir(exist_ok=True)
    label = mode if mode in ("positive", "negative") else "invalid"
    write(EVIDENCE / f"check-{label}.json", result)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return result["rc"]


if __name__ == "__main__":
    sys.exit(check(sys.argv[1] if len(sys.argv) == 2 else "invalid"))
