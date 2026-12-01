"""Calibrate U9 from the incumbent and independently evaluated controls."""
import math
import sys

from contract import EVIDENCE, IGNITION, LANDING, LAST, MASK_FRAMES, POSE_FRAMES, REACTION, TAKE, read, sha, write

CONTROLS = ("incumbent", "frozen", "early")
RECOIL_FRAMES = range(REACTION + 1, 251)
CURIOUS_FRAMES = range(278, LAST + 1)


def load(variant):
    row = read(EVIDENCE / f"{variant}.json")
    if row["variant"] != variant or set(map(int, row["poses"])) != set(POSE_FRAMES):
        raise ValueError(f"{variant} witness is incomplete")
    return row


def diff(observation, incumbent, frame):
    left = observation["poses"][str(frame)]
    right = incumbent["poses"][str(frame)]
    origin, point, screen = right["shoulder_center_world"], left["shoulder_center_world"], right["set_world"]
    dx, dy = origin[0] - screen[0], origin[1] - screen[1]
    track = ((point[0] - origin[0]) * dx + (point[1] - origin[1]) * dy) / math.hypot(dx, dy)
    shoulder = right["shoulder_center_px"]
    screen_direction = 1 if shoulder[0] < 0 else -1
    away_pixel = (shoulder[0] - left["shoulder_center_px"][0]) * screen_direction
    return {"away_m": track, "away_px": away_pixel}


def silhouette_difference(a, b, frame):
    left, right = (bytes.fromhex(row["silhouettes"][str(frame)]) for row in (a, b))
    pairs = list(zip(left, right, strict=True))
    union = sum(bool(x or y) for x, y in pairs)
    if not union:
        raise ValueError(f"unmeasurable silhouette at frame {frame}")
    return sum(x != y for x, y in pairs) / union


def face(record):
    visible_frames = []
    max_visible_coc = 0.
    for frame in range(REACTION, LAST + 1):
        eyes = record["poses"][str(frame)]["eyes"]
        visible = [row for row in eyes.values() if row["hit"] == row["mesh"]]
        if visible:
            visible_frames.append(frame)
            max_visible_coc = max(max_visible_coc, *(row["coc_px"] for row in visible))
    return {"visible_frames": visible_frames, "peak_visible_coc_px": max_visible_coc}


def antenna(record):
    values = {}
    for side in ("Right", "Left"):
        samples = {}
        for frame in range(REACTION, LAST + 1):
            stem, star = record["poses"][str(frame)]["antenna"][side]
            if abs(stem - star) > 1e-5:
                raise ValueError(f"{side} U5 stem and star separate at {frame}")
            samples[frame] = star
        peak = max(samples, key=samples.get)
        rebound = min((frame for frame in samples if frame > peak), key=samples.get)
        values[side] = {"peak": peak, "peak_value": samples[peak],
                        "rebound": rebound, "rebound_value": samples[rebound],
                        "settled": max(abs(samples[frame]) for frame in range(282, LAST + 1))}
    return values


def motion(candidate, incumbent, limits):
    rows = {frame: diff(candidate, incumbent, frame) for frame in POSE_FRAMES}
    onset = next((frame for frame in POSE_FRAMES[:-1] if all(
        rows[t]["away_m"] >= limits["onset_m"] for t in (frame, frame + 1))), None)
    recovery = next((frame for frame in range(REACTION, LAST) if all(
        rows[t]["away_m"] <= -limits["onset_m"] for t in (frame, frame + 1))), None)
    recoil_peak = max(RECOIL_FRAMES, key=lambda frame: rows[frame]["away_px"])
    inward = min(-rows[frame]["away_px"] for frame in CURIOUS_FRAMES)
    masks = {frame: silhouette_difference(candidate, incumbent, frame) for frame in MASK_FRAMES}
    recoil_silhouette = max(masks[frame] for frame in MASK_FRAMES if frame in RECOIL_FRAMES)
    final_silhouette = min(masks[frame] for frame in MASK_FRAMES if frame in CURIOUS_FRAMES)
    failures = []
    if (onset is None or recovery is None or rows[recoil_peak]["away_px"] < limits["recoil_px"]
        or inward < limits["curiosity_px"] or min(recoil_silhouette, final_silhouette) < limits["silhouette"]):
        failures.append("missing_body_action")
    if (onset is not None and (onset <= IGNITION or onset < REACTION)) or (
            recovery is not None and (recovery <= LANDING or onset is None or recovery <= onset)):
        failures.append("reversed_cause_response")
    return {"failures": failures, "recoil_onset": onset, "recoil_peak": recoil_peak,
            "recoil_px": rows[recoil_peak]["away_px"], "recoil_world_mm": rows[recoil_peak]["away_m"] * 1000,
            "recovery_onset": recovery, "minimum_curiosity_px": inward,
            "recoil_silhouette_difference": recoil_silhouette, "end_silhouette_difference": final_silhouette,
            "silhouettes": masks, "signed_displacements": rows}


def calibrate():
    incumbent, frozen, early = map(load, CONTROLS)
    controls = {variant: sha(EVIDENCE / f"{variant}.json") for variant in CONTROLS}
    noise = [abs(diff(frozen, incumbent, frame)["away_m"]) for frame in POSE_FRAMES]
    span = max(abs(diff(frozen, incumbent, frame)["away_px"]) for frame in POSE_FRAMES)
    null_silhouette = max(silhouette_difference(frozen, incumbent, frame) for frame in MASK_FRAMES)
    grid = incumbent["mask_stride_px"]
    no_early = max(abs(diff(frozen, incumbent, frame)["away_m"]) for frame in range(210, IGNITION))
    yes_early = max(diff(early, incumbent, frame)["away_m"] for frame in range(210, IGNITION))
    if yes_early <= no_early:
        raise ValueError("the early control lacks pre-ignition body displacement")
    faces = [face(row) for row in (incumbent, frozen)]
    limits = {"onset_m": max(max(noise), no_early) + (yes_early - no_early) / 8,
              "recoil_px": span + 3 * grid, "curiosity_px": span + 2 * grid,
              "silhouette": null_silhouette + .045,
              "eye_visible_frames": min(len(row["visible_frames"]) for row in faces),
              "eye_max_coc_px": max(row["peak_visible_coc_px"] for row in faces) + .55,
              "antenna_peak_scale": min(row["peak_value"] for row in antenna(incumbent).values()) * .85,
              "antenna_settled_epsilon": 1e-5}
    measured = {variant: motion(row, incumbent, limits)
                for variant, row in (("frozen", frozen), ("early", early))}
    expected = {"frozen": ["missing_body_action"], "early": ["reversed_cause_response"]}
    if any(measured[variant]["failures"] != failures for variant, failures in expected.items()):
        raise ValueError(f"controls failed to discriminate: {[(k, v['failures']) for k, v in measured.items()]}")
    frozen_local = [tuple(frozen["poses"][str(frame)]["torso_local"]) for frame in range(REACTION + 1, LAST + 1)]
    frozen_span = max(math.dist(frozen_local[0], row) for row in frozen_local)
    tips = antenna(frozen)
    if frozen_span > 1e-5 or any(row["peak_value"] < limits["antenna_peak_scale"] for row in tips.values()):
        raise ValueError("the frozen control must leave the antenna lively")
    write(EVIDENCE / "calibration.json", {"rc": 0, "inputs": controls, "limits": limits,
          "control_failures": expected, "controls": measured, "frozen_local_span": frozen_span,
          "frozen_antenna": tips, "incumbent_face": faces[0]})


def check_pose():
    incumbent, frozen, early = map(load, CONTROLS)
    candidate = load("candidate")
    calibration = read(EVIDENCE / "calibration.json")
    if calibration["rc"] != 0 or calibration["inputs"] != {
            variant: sha(EVIDENCE / f"{variant}.json") for variant in CONTROLS}:
        raise ValueError("unsealed baseline and controls")
    if candidate["scene_sha256"] != sha(TAKE):
        raise ValueError("pose witness is not from take.blend")
    limits = calibration["limits"]
    result = motion(candidate, incumbent, limits)
    failures = result["failures"]
    for key in ("camera_set_lights_sha256", "legs_sha256", "pre_reaction_rig_sha256",
                "cut_predicates", "markers", "contact_release", "feet", "ignition", "render"):
        if candidate[key] != incumbent[key]:
            failures.append(key)
    touchdown = candidate["feet"][str(LANDING)]
    previous = candidate["feet"][str(LANDING - 1)]
    if any(not (previous[side]["z_m"] > 0 >= row["z_m"]) for side, row in touchdown.items()):
        failures.append("foley_landing")
    matched_early_final = all(math.dist(candidate["poses"][str(LAST)][name], early["poses"][str(LAST)][name]) < 1e-5
                              for name in ("shoulder_center_world", "head_px", "torso_local"))
    if not matched_early_final:
        failures.append("early_control_final_pose")
    readability = face(candidate)
    if (len(readability["visible_frames"]) < limits["eye_visible_frames"] or
            readability["peak_visible_coc_px"] > limits["eye_max_coc_px"]):
        failures.append("face_readability")
    tip = antenna(candidate)
    if tip != antenna(frozen) or any(row["peak_value"] < limits["antenna_peak_scale"] or
            row["rebound"] != cue or row["settled"] > limits["antenna_settled_epsilon"] or
            row["peak"] <= result["recoil_peak"] for row, cue in zip(tip.values(), (263, 264), strict=True)):
        failures.append("antenna_overlap")
    rc = 1 if failures else 0
    write(EVIDENCE / "pose-gate.json", {"rc": rc, "scene_sha256": candidate["scene_sha256"],
          "candidate_sha256": sha(EVIDENCE / "candidate.json"), "calibration_sha256": sha(EVIDENCE / "calibration.json"),
          "motion": result, "face": readability, "antenna": tip,
          "landing_frame": LANDING, "touchdown_sole_z_m": touchdown,
          "early_final_pose_equal": matched_early_final, "failures": failures})
    return rc


if __name__ == "__main__":
    if sys.argv[1:] == ["calibrate"]:
        calibrate()
    elif sys.argv[1:] == ["check"]:
        sys.exit(check_pose())
    else:
        sys.exit(2)
