"""Verify the assembled take and the independent continuity contrasts."""
from copy import deepcopy
import json
import math
import stat
import sys

from cut_rules import FRAMING, POLICY, closure, evaluate, framing_failures
from media import (EVIDENCE, EDIT, REVIEW_COUNT, REVIEW_SIZE_LIMIT, REVIEW_START, ROOT,
                   U3, audio_signature, pcm, read, receipt_paths, review_key, sha,
                   stream_properties, write)


class Rejected(ValueError):
    """The harness ran and observed a violated assertion."""


def must(predicate, reason):
    if not predicate:
        raise Rejected(reason)


def expected(path):
    if not path.is_file():
        raise FileNotFoundError(f"AUSENTE — {path}")
    return path


def same_json(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def check_framing(contact):
    must([row["frame"] for row in contact] == list(EDIT), "Contact framing window is incomplete")
    rejected = {row["frame"]: framing_failures(row) for row in contact if framing_failures(row)}
    must(not rejected, f"independent single-shot framing failed: {rejected}")
    return {"passing_frames": len(contact),
            "minimum_hand_visible_samples": min(row["hand_visible_samples"] for row in contact),
            "minimum_cap_visible_samples": min(row["play_visible_samples"] for row in contact),
            "minimum_near_clearance_m": min(row["near_shell"]["clearance_m"] for row in contact)}


def rules_receipt(records):
    result = evaluate(records)
    must(closure(result["facts"], result["rules"]) == closure(reversed(result["facts"]), reversed(result["rules"])),
         "Datalog closure changed with fact/rule order")
    return result


def wrist_motion(rows):
    by_frame = {row["frame"]: row for row in rows}
    return by_frame[203]["reach_to_play_dx_px"] - by_frame[207]["reach_to_play_dx_px"]


def check_stream(path, dimensions, frames):
    video, audio = stream_properties(path)
    must((video["codec_name"], video["width"], video["height"], video["avg_frame_rate"],
          int(video["nb_frames"])) == ("h264", *dimensions, "24/1", frames),
         f"{path.name}: video format or frame count")
    must(float(video["duration"]) == frames / 24 and float(audio["duration"]) == frames / 24,
         f"{path.name}: audio/video time differs")
    return audio


def check_media():
    take = expected(ROOT / "take.mp4")
    review = expected(ROOT / "REVIEW_blind.mp4")
    expected(ROOT / "contact-sheet.png")
    key_path = expected(ROOT / "KEY_operator.json")
    must(stat.S_IMODE(key_path.stat().st_mode) == 0o600, "operator key permissions")
    key = review_key()
    must(key["source_frames_inclusive"] == [REVIEW_START, REVIEW_START + REVIEW_COUNT - 1],
         "blind segments use the wrong source interval")
    audio = check_stream(take, (1920, 1080), 288)
    must(audio["codec_name"] == "aac", "take audio codec changed")
    old_audio, new_audio = (audio_signature(path) for path in (U3 / "take.mp4", take))
    must(len(old_audio) == 564 and old_audio == new_audio, "AAC payload, timestamp or skip samples changed")
    review_audio = check_stream(review, (1280, 720), REVIEW_COUNT * len(key["segments"]))
    begin = REVIEW_START - 1
    sample_bytes = 2 * int(audio["channels"])
    must(review_audio["codec_name"] == "alac" and review_audio["sample_rate"] == audio["sample_rate"] == "48000"
         and review_audio["channels"] == audio["channels"], "review audio format or timing")
    original = pcm(U3 / "take.mp4")
    chunk = original[begin * 2000 * sample_bytes:(begin + REVIEW_COUNT) * 2000 * sample_bytes]
    must(len(chunk) == REVIEW_COUNT * 2000 * sample_bytes
         and pcm(review) == chunk * len(key["segments"]), "review audio is unequal between presentations")
    from PIL import Image, ImageChops, ImageStat
    with Image.open(ROOT / "contact-sheet.png") as sheet:
        must(sheet.size == (1920, 1830), "contact sheet dimensions")
        sheet.verify()
    from media import extract_image
    old = extract_image(U3 / "take.mp4", 203).resize((480, 270))
    new = extract_image(take, 203).resize((480, 270))
    pixel_change = sum(ImageStat.Stat(ImageChops.difference(old, new)).mean) / 3
    must(pixel_change >= 10, "new Contact entry is visually too close to the source")
    must(review.stat().st_size <= REVIEW_SIZE_LIMIT, "blind review exceeds 25 MiB")
    return {"frames": 288, "fps": 24, "resolution": [1920, 1080],
            "matching_aac_packets_including_timestamps": len(old_audio), "review_bytes": review.stat().st_size,
            "review_segments": len(key["segments"]), "review_frames_per_segment": REVIEW_COUNT,
            "identical_pcm_samples_per_channel_per_segment": REVIEW_COUNT * 2000,
            "contact_entry_rgb_mae_8bit": pixel_change}


def positive():
    info = read(expected(ROOT / "CUTS.json"))
    scene = expected(ROOT / "take.blend")
    must(info["scene_sha256"] == sha(scene), "cut facts are bound to a different Blender scene")
    proof = info["performance"]
    must(proof["frames"] == 288 and proof["max_bone_matrix_delta"] <= 1e-6
         and proof["max_ocular_axis_delta"] <= 1e-6 and proof["changed_unedited_poses"] == [],
         "source rig animation or unedited camera samples drifted")
    must([row[0] for row in info["markers"]] == [1, 55, 203, 222, 240], "source cut markers changed")
    baseline = read(expected(EVIDENCE / "u3-cut-observations.json"))
    current = info["cut_table"]
    verdict = rules_receipt(current)
    for field in ("facts", "rules", "derived"):
        must(same_json(verdict[field], info[field]), f"published {field} differ from replay")
    must(all(r["verdict"] == "continuous" for r in verdict["derived"].values()), "cut continuity failed")
    must(all(row["fixed_action_side_m"] < -POLICY["minimum_axis_distance_m"]
             for cut in current.values() for side in ("out", "in") for row in cut[side]),
         "U3 fixed action-axis side changed at a cut")
    for out, new in zip(baseline["notice_approach"]["out"], current["notice_approach"]["out"], strict=True):
        must(out == new, "Notice outgoing camera witness changed")
    current_pair = current["approach_contact"]
    left, right = current_pair["out"][-1], current_pair["in"][0]
    old = baseline["approach_contact"]["in"][0]
    dx = abs(right["play_px"][0] - left["play_px"][0])
    dy = abs(right["play_px"][1] - left["play_px"][1])
    target_jump, baseline_jump = math.hypot(dx, dy), math.dist(left["play_px"], old["play_px"])
    must(dx <= POLICY["maximum_control_match_dx_px"] and dy <= POLICY["maximum_control_match_dy_px"]
         and baseline_jump - target_jump >= POLICY["minimum_match_improvement_px"],
         "Contact does not preserve the position of PLAY across the cut")
    travel = wrist_motion(info["contact"]["observations"])
    must(travel >= FRAMING["minimum_wrist_travel_px"], "hand does not travel toward PLAY from screen left")
    framing = check_framing(info["contact"]["framing"])
    paths = receipt_paths()
    must(len(paths) == 288, "take source picture receipts are incomplete")
    for frame, expected_view in zip(EDIT, info["contact"]["views"], strict=True):
        render = read(expected(EVIDENCE / "render" / f"{frame:04d}.json"))
        must(render["view"] == expected_view["view"] and "llvmpipe" in render["renderer"].lower()
             and render["samples"] == 24, "render pose or CPU renderer provenance")
    return {"verdict": "PASS_TECHNICAL", "cuts": verdict["derived"], "contact_framing": framing,
            "contact_target_jump_px": target_jump, "u3_target_jump_px": baseline_jump,
            "wrist_travel_toward_play_px": travel, "media": check_media()}


def contrasts_from(cuts):
    outcomes = {}
    mutations = (
        ("missing_target", lambda row: row.pop("editorial_target")),
        ("degenerate_axis", lambda row: row.update({"axis_root": row["play_world"]})),
    )
    for name, mutate in mutations:
        contrast = deepcopy(cuts)
        mutate(contrast["approach_contact"]["in"][0])
        outcome = rules_receipt(contrast)["derived"]["approach_contact"]
        must(outcome["verdict"] == "unresolved", f"{name} did not return unresolved")
        outcomes[name] = outcome
    return outcomes


def negative():
    info = read(expected(ROOT / "CUTS.json"))
    controls = contrasts_from(info["cut_table"])
    reverse = read(expected(EVIDENCE / "reverse-angle.json"))
    framing = check_framing(reverse["framing"])
    reverse_motion = wrist_motion(reverse["contact_observations"])
    must(reverse_motion < -FRAMING["minimum_wrist_travel_px"], "reverse camera did not reverse wrist motion")
    result = rules_receipt(reverse["cuts"])
    cut = result["derived"]["approach_contact"]
    must(cut["verdict"] == "rejected" and sorted(cut["predicates"]) == ["axis_crossing", "direction_reversal"],
         f"reverse angle was rejected for the wrong reason: {cut}")
    must(result["derived"]["notice_approach"]["verdict"] == "continuous", "reverse angle corrupted unrelated cut")
    declared = deepcopy(reverse["cuts"])
    declared["approach_contact"]["axis_reset"] = {"declared": True}
    must(rules_receipt(declared)["derived"]["approach_contact"] == cut,
         "declaration without a visible rendered axis reset passed")
    return {"verdict": "EXPECTED_REJECTIONS_OBSERVED", "reverse_angle": cut,
            "unwitnessed_reset": cut, "reverse_framing": framing, "reverse_wrist_travel_px": reverse_motion,
            **controls}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"positive", "negative"}:
        print(json.dumps({"reason": "usage: check.sh positive | negative",
                          "retry_when": "valid gate mode", "next_command": ["./check.sh", "positive"]}))
        return 2
    mode = sys.argv[1]
    EVIDENCE.mkdir(exist_ok=True)
    receipt = EVIDENCE / f"check-{mode}.json"
    try:
        report = positive() if mode == "positive" else negative()
        rc = 0 if mode == "positive" else 1
    except Rejected as error:
        report = {"verdict": "REJECTED" if mode == "positive" else "HARNESS_ERROR",
                  "reason": str(error)}
        rc = 1 if mode == "positive" else 2
    except Exception as error:
        report = {"verdict": "HARNESS_ERROR", "reason": str(error),
                  "retry_when": "all required production evidence exists",
                  "next_command": ["./check.sh", mode]}
        rc = 2
    report.update(command=["./check.sh", mode], rc=rc)
    write(receipt, report)
    print(json.dumps(report, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
