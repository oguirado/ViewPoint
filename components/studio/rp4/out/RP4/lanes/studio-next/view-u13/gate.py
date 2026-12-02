"""Reproduce the timing preflight for the locked U11 closing hold."""
from hashlib import file_digest
import json
from math import ceil, dist
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
RP4 = ROOT.parents[4]
BASE = LANES / "view-u11"
SOURCE = BASE / "take.mp4"
SCENE = BASE / "take.blend"
U11_RECEIPT = BASE / "evidence/factory-receipt.json"
EVIDENCE = ROOT / "evidence"
PROBE = EVIDENCE / "play-probe.json"
REPLAY = EVIDENCE / "incumbent-replay.json"
STATUS = "HOLD_INSUFFICIENT_CLOSING_HOLD"
PLAY = ("PLAY Button", "PLAY triangle")
# One interval to show a held pose, one for a different withdrawn pose,
# and one more to show that the new pose settles. This is a minimum,
# with no allowance for easing or several frames of audience recognition.
MINIMUM_POST_ARRIVAL_INTERVALS = 3


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def observation():
    report = read(PROBE)
    sealed = read(U11_RECEIPT)
    require((sealed["unit"], sealed["status"], sealed["rc"]) == ("SN-VIEW-U11", "PASS_TECHNICAL", 0)
            and report["receipt_sha256"] == sha(U11_RECEIPT)
            and report["scene"] == str(SCENE)
            and report["scene_sha256"] == sealed["candidate_artifacts"]["take.blend"] == sha(SCENE)
            and sha(SOURCE) == sealed["candidate_artifacts"]["take.mp4"],
            "the incumbent geometry, media and receipt are not bound")
    require(report["schema"] == "rp4.sn-view-u13.play-probe/v1"
            and report["probe_sha256"] == sha(ROOT / "probe.py")
            and all(sha(LANES / name) == digest for name, digest in report["sources"].items()),
            "the play probe is stale")
    markers = read(LANES / "view-u4/CUTS.json")["markers"]
    cues = read(LANES / "sound/CUES.json")
    contact, contact_camera = markers[-3]
    reaction, reaction_camera = markers[-1]
    end = int(read(BASE / "evidence/media.json")["delivery"]["format"]["nb_read_frames"])
    hold = report["closing_hold"]
    require(report["markers"] == markers and report["fps"] == cues["fps"]
            and report["reaction_frames"] == [reaction, end]
            and reaction < hold[0] < hold[1] == end and report["raster"] == [1920, 1080],
            "the probe timebase or crop is inconsistent")
    rows = {int(frame): row for frame, row in report["rows"].items()}
    require(set(rows) == set(range(contact, end + 1))
            and all(rows[frame]["camera"] == reaction_camera for frame in range(reaction, end + 1))
            and rows[contact]["camera"] == contact_camera
            and rows[contact]["play_first_hit_samples"] > 0,
            "projection coverage or Contact reference is incomplete")
    return report, rows


def assessment(report, rows, available_intervals):
    contact, _ = report["markers"][-3]
    reaction, _ = report["markers"][-1]
    first, last = report["closing_hold"]
    fps = report["fps"]
    window = [rows[frame] for frame in range(first, last + 1)]
    visible = [row for row in window if row["cap_center"]["status"] == "in_frame"
               and row["cap_center_first_hit"] in PLAY and row["play_first_hit_samples"] > 0
               and row["crop_overlap_px2"] > 0]
    require(len(visible) == len(window), "PLAY center visibility must be established for the timing gate")
    require(all(row["right_pad"]["status"] == "outside_crop" and row["minimum_distal_y_px"] > report["raster"][1]
                for row in window), "the incumbent distal hand is not verified below the closing crop")
    steps = {frame: dist(rows[frame - 1]["right_pad_world_m"], rows[frame]["right_pad_world_m"])
             for frame in range(contact + 1, reaction)}
    peak_frame = max(steps, key=steps.get)
    fastest_step = steps[peak_frame]
    require(fastest_step > 0, "the inherited movement reference is missing")
    distance_to_play = rows[first]["right_pad_to_cap_m"]
    press_reference_distance = rows[contact]["right_pad_to_cap_m"]
    required_advance = max(0, distance_to_play - press_reference_distance)
    require(required_advance > 0, "there is no measured distance deficit against the Contact reference")
    nominal_intervals = ceil(required_advance / fastest_step)
    pad_crop_entry_intervals = ceil(rows[first]["pad_below_crop_m"] / fastest_step)
    minimum = max(nominal_intervals, pad_crop_entry_intervals) + MINIMUM_POST_ARRIVAL_INTERVALS
    return {
        "status": STATUS if available_intervals < minimum else "TIMING_HOLD_REJECTED",
        "closing_hold": [first, last], "frames_in_closing_hold": len(window),
        "closing_hold_seconds_at_playback": len(window) / fps,
        "available_motion_intervals": available_intervals,
        "minimum_intervals_at_reference_rate": minimum,
        "contact_reference_frame": contact, "contact_reference_distance_m": press_reference_distance,
        "peak_pad_step_ends_at_frame": peak_frame, "peak_pad_step_m": fastest_step,
        "peak_pad_speed_m_s": fastest_step * fps, "pad_distance_to_play_at_hold_start_m": distance_to_play,
        "pad_displacement_lower_bound_m": required_advance, "minimum_approach_intervals": nominal_intervals,
        "minimum_pad_crop_entry_intervals": pad_crop_entry_intervals,
        "minimum_post_arrival_intervals": MINIMUM_POST_ARRIVAL_INTERVALS,
        "cap_center_px": rows[first]["cap_center"]["pixel"],
        "play_projected_footprint_px": rows[first]["footprint_px"],
        "play_visible_grid_hits_per_frame": [min(row["play_first_hit_samples"] for row in visible),
                                             max(row["play_first_hit_samples"] for row in visible)],
        "play_visible_hold_frames": len(visible),
        "distal_top_y_range_px": [min(row["minimum_distal_y_px"] for row in window),
                                  max(row["minimum_distal_y_px"] for row in window)],
        "pad_y_range_px": [min(row["right_pad"]["pixel"][1] for row in window),
                           max(row["right_pad"]["pixel"][1] for row in window)],
        "pad_plane_distance_at_hold_start_m": rows[first]["pad_below_crop_m"],
        "right_arm_contact_frames_for_speed_calibration": [contact, reaction - 1],
    }


def check(mode):
    label = mode if mode in ("positive", "negative") else "invalid"
    record = {"mode": label, "rc": 2}
    if label == "invalid":
        record["reason"] = "expected positive or negative"
    else:
        try:
            report, rows = observation()
            first, last = report["closing_hold"]
            if mode == "positive":
                timing = assessment(report, rows, last - first)
                require(timing["status"] == STATUS, "the retained closing hold passed the timing lower bound")
                record.update(rc=0, measurement=timing)
            else:
                start, end = report["reaction_frames"]
                timing = assessment(report, rows, end - start)
                require(timing["status"] == "TIMING_HOLD_REJECTED",
                        "the longer-window control did not reject the timing hold")
                record.update(rc=1, measurement=timing,
                              observed_rejection="insufficient_time_predicate_false_for_longer_budget",
                              control="Reaction-length budget applied to identical closing-start geometry and speed")
            record["probe_sha256"] = sha(PROBE)
            record["gate_sha256"] = sha(Path(__file__))
        except (OSError, ValueError, KeyError, TypeError) as error:
            record["reason"] = str(error)
    EVIDENCE.mkdir(exist_ok=True)
    path = EVIDENCE / f"check-{label}.json"
    if not path.is_file() or read(path) != record:
        write(path, record)
    print(json.dumps(record, ensure_ascii=False))
    return record["rc"]


if __name__ == "__main__":
    sys.exit(check(sys.argv[1] if len(sys.argv) == 2 else "invalid"))
