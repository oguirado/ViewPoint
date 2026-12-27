"""Calibrate and score the named surface, direction, onset, and readability checks."""
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image

from contract import (DIRECTION_FRAMES, EARLY, EARLY_FRAMES, EVIDENCE, EVENT, REACTION, ROOT, RUNTIME,
                      WITNESS_FRAMES, read, sha, write)

SURFACES = ("hand", "visor", "chest")
REASON = {"exposure": "surface", "reverse": "direction", "early": "onset"}
LUMA = np.array((.2126, .7152, .0722))
MIN_SAMPLES = 8


def rgb(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.float32)


def mask(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("L")) >= 230


def receipt_path(path):
    path = (ROOT / path).resolve()
    if ROOT not in path.parents:
        raise ValueError(f"render receipt escapes the lane: {path}")
    return path


def rows_for(control_receipt, label):
    rows = {}
    for frame, path in control_receipt["rows"][label].items():
        row = read(receipt_path(path))
        if row["frame"] != int(frame) or row["label"] != label:
            raise ValueError("render receipt identity mismatch")
        if any(sha(receipt_path(name)) != digest for name, digest in row["files"].items()):
            raise ValueError(f"render receipt asset mismatch for {label} {frame}")
        rows[int(frame)] = row
    return rows


def upper_chest(identities):
    # The body has one material ID. Use the center of the upper silhouette
    # to separate the chest from the lower body in the delivery crop.
    y, x = np.where(identities)
    if not len(y):
        return y, x
    lo, hi = np.quantile(y, (.14, .40))
    keep = (y >= lo) & (y <= hi)
    y, x = y[keep], x[keep]
    left, right = np.quantile(x, (.30, .75))
    keep = (x >= left) & (x <= right)
    return y[keep][::19], x[keep][::19]


def surface_locations(row):
    masks = {}
    for name in (*SURFACES, "room", "eye"):
        object_ids = mask(receipt_path(row["ids"][name+"-object"]))
        material_ids = mask(receipt_path(row["ids"][name+"-material"]))
        identities = object_ids & material_ids
        if name == "eye":
            y, x = np.where(identities)
        elif name == "chest" and not row["patch_samples"][name]:
            y, x = upper_chest(identities)
        else:
            samples = np.asarray([(x, y) for x, y, _, _ in row["patch_samples"][name]], dtype=np.int64)
            if not samples.size:
                masks[name] = ([], [])
                continue
            x, y = samples.T
            include = identities[y, x]
            x, y = x[include], y[include]
        masks[name] = (y, x)
    return masks


def row_stats(before, after, locations):
    delta = after - before
    metrics = {}
    for name, (y, x) in locations.items():
        if len(y) < MIN_SAMPLES:
            metrics[name] = {"samples": len(y)}
            continue
        change = delta[y, x]
        luma = change @ LUMA
        metrics[name] = {
            "samples": len(y),
            "delta_luma_codes": float(np.median(luma)),
            "delta_rgb_codes": np.median(change, axis=0).tolist(),
            "abs_delta_rgb_codes": float(np.median(np.max(np.abs(change), axis=1))),
            "before_luma_codes": float(np.median(before[y, x] @ LUMA)),
            "after_luma_codes": float(np.median(after[y, x] @ LUMA)),
            "after_clipped_fraction": float(np.mean(np.any(after[y, x] >= 253, axis=1))),
        }
    return metrics


def linear(rgb_codes):
    values = rgb_codes / 255.
    return np.where(values <= .04045, values/12.92, ((values+.055)/1.055)**2.4)


def srgb(light):
    light = np.clip(light, 0, 1)
    return 255.*np.where(light <= .0031308, 12.92*light, 1.055*light**(1/2.4)-.055)


def global_exposure(before, target_mean):
    codes = np.arange(256.)
    base = linear(codes)
    histogram = np.stack([np.bincount(channel.ravel().astype(np.uint8), minlength=256)
                          for channel in before.transpose(2, 0, 1)])
    weights = (histogram * LUMA[:, None]).sum(axis=0) / (before.shape[0]*before.shape[1])
    before_mean = float(codes @ weights)
    if target_mean <= before_mean + .001:
        return None, {"source_mean": before_mean, "target_mean": target_mean}
    lo, hi = 1., 32.
    if target_mean >= float(srgb(base*hi) @ weights):
        raise ValueError(f"whole-frame control needs a bounded brightness lift: {before_mean} -> {target_mean}")
    for _ in range(24):
        gain = (lo + hi) / 2
        if float(srgb(base*gain) @ weights) < target_mean:
            lo = gain
        else:
            hi = gain
    gain = (lo + hi) / 2
    table = srgb(base*gain)
    residual = float(table @ weights - target_mean)
    if abs(residual) > .001:
        raise ValueError(f"whole-frame control mean mismatch: {residual}")
    image = table[before.astype(np.uint8)]
    return image, {"exposure_ev": math.log2(gain), "source_mean": before_mean,
                   "target_mean": target_mean, "residual_codes": residual}


def pairwise_min(rows):
    results = []
    for out, incoming in ((221, 222), (239, 240)):
        a, b = [np.asarray(rows[str(f)]["incoming_world"]) for f in (out, incoming)]
        results.append(float(np.clip(a @ b, -1.0, 1.0)))
    return min(results)


def shots(scene_rows):
    return [scene_rows[str(f)]["camera"] for f in (EVENT, 222, REACTION)]


def first_light(signal, floor):
    for frame, watts in signal["energy_watts"].items():
        if watts > floor:
            return int(frame)
    return None


def direction_scores(signal):
    direction = signal["directions"]
    if tuple(map(int, direction)) != DIRECTION_FRAMES or len(set(shots(direction))) != 3:
        raise ValueError("U2 Contact, Ignition, and Reaction witnesses are incomplete")
    return {"minimum_cut_cosine": pairwise_min(direction),
            "minimum_crt_cosine": min(row["matches_crt"] for row in direction.values()),
            "shots": shots(direction)}


def calibration():
    controls = read(EVIDENCE / "controls.json")
    scene = read(EVIDENCE / "build.json")["evaluated"]
    baseline = rows_for(controls, "incumbent")
    early, budget = (rows_for(controls, name) for name in ("early", "budget"))
    reverse = rows_for(controls, "reverse")
    exposure_rows, brightness, early_rows, null_rows, reverse_rows = {}, {}, {}, {}, {}
    zero_lift_frames = {}
    exposure_dir = RUNTIME / "renders/exposure"
    exposure_dir.mkdir(parents=True, exist_ok=True)
    for f, row in baseline.items():
        before = rgb(receipt_path(row["beauty"]))
        budget_image = rgb(receipt_path(budget[f]["beauty"]))
        locations = surface_locations(row)
        null_rows[f] = row_stats(before, before, locations)
        if f in EARLY_FRAMES:
            early_rows[f] = row_stats(before, rgb(receipt_path(early[f]["beauty"])), locations)
        if f in reverse:
            reverse_rows[f] = row_stats(before, rgb(receipt_path(reverse[f]["beauty"])), locations)
        if f < EVENT:
            continue
        # The candidate is read only for spatially unlabelled mean brightness here.
        bright, facts = global_exposure(before, float((budget_image @ LUMA).mean()))
        if bright is None:
            zero_lift_frames[f] = facts
            continue
        path = exposure_dir / f"{f:04d}.png"
        encoded = np.round(bright).astype(np.uint8)
        Image.fromarray(encoded).save(path)
        quantized_residual = float((encoded @ LUMA).mean() - facts["target_mean"])
        if abs(quantized_residual) > .35:
            raise ValueError(f"exposure control quantization changed mean lift at frame {f}")
        brightness[f] = facts | {"image": str(path.relative_to(ROOT)), "sha256": sha(path),
                                 "saved_png_mean_residual_codes": quantized_residual}
        exposure_rows[f] = row_stats(before, bright, locations)
    room_negative = [abs(metric["room"]["delta_luma_codes"]) for metric in exposure_rows.values()
                     if "delta_luma_codes" in metric["room"]]
    if len(room_negative) < 3 or max(room_negative) <= .01:
        raise ValueError("matched exposure failed to produce a measurable room reference contrast")
    null_room = max(abs(row["room"].get("delta_luma_codes", 0.)) for row in null_rows.values())
    room_limit = null_room + min(2., max(room_negative)*.35)
    signal_witness = [early_rows[f]["hand"].get("abs_delta_rgb_codes", 0.) for f in (EARLY, EVENT-1)]
    if min(signal_witness) < 1:
        raise ValueError(f"early control did not visibly light the hand: {signal_witness}")
    opposite = direction_scores(scene["reverse"])
    reference_cosine = min(1., min(row["matches_crt"] for f, row in scene["reverse"]["directions"].items()
                                    if int(f) < REACTION))
    if opposite["minimum_cut_cosine"] >= 0 or opposite["minimum_crt_cosine"] >= 0 or reference_cosine < .99:
        raise ValueError("opposite light control failed to reverse its direction")
    if first_light(scene["early"], .001) != EARLY:
        raise ValueError("early control did not change the first light frame")
    null_surface = max(row[name].get("abs_delta_rgb_codes", 0.) for row in null_rows.values()
                       for name in SURFACES)
    # A matched global lift establishes the incidental upper baseline. Use the
    # midpoint to the timed, local hand control as the visible onset threshold.
    onset_floor = (null_surface + min(signal_witness))/2
    surface_floor = {}
    for name in SURFACES:
        values = [row[name]["delta_luma_codes"] for row in exposure_rows.values()
                  if "delta_luma_codes" in row[name]]
        if not values:
            raise ValueError(f"incumbent has no visible ID patch for {name}")
        # The room reference separates the control. A facing surface only
        # needs a visible local response above the incumbent's null witness.
        surface_floor[name] = max(2., .25 * float(np.quantile(values, .60)))
    readable, baseline_clips, exposed_clips = [], [], []
    for f, row in null_rows.items():
        if f >= REACTION and "before_luma_codes" in row["eye"] and "before_luma_codes" in row["visor"]:
            eye = row["eye"]["before_luma_codes"]
            visor = row["visor"]["before_luma_codes"]
            readable.append(eye-visor)
            baseline_clips.append(row["visor"]["after_clipped_fraction"])
            if f in exposure_rows:
                exposed_clips.append(exposure_rows[f]["visor"]["after_clipped_fraction"])
    if not readable or max(readable) < 10:
        raise ValueError(f"incumbent eye/visor readability witness is insufficient: {readable}")
    def cosine_limit(opposite_cosine):
        baseline_angle = math.acos(max(-1., min(1., reference_cosine)))
        opposite_angle = math.acos(max(-1., min(1., opposite_cosine)))
        return math.cos(baseline_angle + .10*(opposite_angle-baseline_angle))
    thresholds = {"room_abs_delta_luma_codes_max": room_limit,
                  "surface_delta_luma_codes_min": surface_floor, "first_hand_rgb_codes_min": onset_floor,
                  "min_cut_cosine": cosine_limit(opposite["minimum_cut_cosine"]),
                  "min_crt_cosine": cosine_limit(opposite["minimum_crt_cosine"]),
                  "onset_energy_watts_min": (scene["early"]["energy_watts"][str(EARLY)]*.001),
                  "visor_eye_luma_separation_codes_min": max(5., min(readable)*.75),
                  "visor_clipped_fraction_max": max(baseline_clips) + max(.01, max(exposed_clips or [0.]))}
    write(EVIDENCE / "calibration.json", {
        "rc": 0, "controls_sha256": sha(EVIDENCE / "controls.json"),
        "build_sha256": sha(EVIDENCE / "build.json"), "thresholds": thresholds,
        "exposure_mean_match": brightness, "no_measurable_whole_frame_lift": zero_lift_frames,
        "candidate_inputs": "whole-frame mean alone",
        "incumbent": null_rows, "whole_frame": exposure_rows, "early": early_rows, "reverse": reverse_rows,
        "baseline_crt_direction_cosine": reference_cosine, "opposite_direction_scores": opposite,
        "early_rgb_witnesses": signal_witness, "incumbent_eye_visor_separation_codes": readable
    })


def score_surfaces(rows, thresholds):
    room = {f: row["room"]["delta_luma_codes"] for f, row in rows.items()
            if "delta_luma_codes" in row["room"] and int(f) >= EVENT}
    if not room:
        raise ValueError("missing independently occluded room patch")
    peaks = {}
    for name in SURFACES:
        floor = thresholds["surface_delta_luma_codes_min"][name]
        eligible = {f: row[name]["delta_luma_codes"] for f, row in rows.items()
                    if int(f) >= EVENT and "delta_luma_codes" in row[name]}
        if not eligible:
            raise ValueError(f"missing named {name} surface")
        at = max(eligible, key=eligible.get)
        peaks[name] = {"frame": int(at), "delta_luma_codes": eligible[at], "min": floor}
    room_peak = max(abs(v) for v in room.values())
    failures = []
    if room_peak > thresholds["room_abs_delta_luma_codes_max"] or any(
            peaks[name]["delta_luma_codes"] <= peaks[name]["min"]
            for name in ("hand", "visor")):
        failures.append("surface")
    return {"peaks": peaks, "room": room, "room_peak_abs_delta_luma_codes": room_peak, "failures": failures}


def score_onset(rows, signal, thresholds):
    pixels = {f: rows[str(f)]["hand"].get("abs_delta_rgb_codes") for f in (EARLY, EVENT-1, EVENT)}
    if any(v is None for v in pixels.values()):
        raise ValueError("onset hand mask is absent")
    first = first_light(signal, thresholds["onset_energy_watts_min"])
    floor = thresholds["first_hand_rgb_codes_min"]
    visible_first = next((f for f, value in pixels.items() if value > floor), None)
    failures = ["onset"] if (first, visible_first) != (EVENT, EVENT) else []
    return {"first_light_frame": first, "first_visible_hand_frame": visible_first,
            "hand_abs_delta_rgb_codes": pixels, "failures": failures}


def score_direction(signal, thresholds):
    results = direction_scores(signal)
    fails = (results["minimum_cut_cosine"] <= thresholds["min_cut_cosine"]
             or results["minimum_crt_cosine"] <= thresholds["min_crt_cosine"])
    return results | {"failures": ["direction"] if fails else []}


def score_readability(rows, thresholds):
    margins, visor_clipping = {}, {}
    for frame, row in rows.items():
        if int(frame) >= REACTION and "after_luma_codes" in row["eye"] and "after_luma_codes" in row["visor"]:
            margins[frame] = row["eye"]["after_luma_codes"] - row["visor"]["after_luma_codes"]
            visor_clipping[frame] = row["visor"]["after_clipped_fraction"]
    if not margins:
        raise ValueError("missing Reaction eye and visor coverage")
    visible_visor = [f for f, row in rows.items() if int(f) >= REACTION
                     and row["visor"].get("delta_luma_codes", -math.inf)
                         > thresholds["surface_delta_luma_codes_min"]["visor"]]
    bad = (min(margins.values()) < thresholds["visor_eye_luma_separation_codes_min"]
           or max(visor_clipping.values()) > thresholds["visor_clipped_fraction_max"]
           or len(visible_visor) < 2)
    return {"eye_visor_luma_separation_codes": margins, "visor_clipped_fraction": visor_clipping,
            "lit_reaction_visor_witness_frames": [int(f) for f in visible_visor],
            "failures": ["readability"] if bad else []}


def compare_delivery(incumbent, candidate, name="lighting"):
    controls = read(EVIDENCE / "controls.json")
    baseline = rows_for(controls, "incumbent")
    calibration_data = read(EVIDENCE / "calibration.json")
    thresholds = calibration_data["thresholds"]
    scene = read(EVIDENCE / "build.json")["evaluated"]
    output = {}
    for f, row in baseline.items():
        output[str(f)] = row_stats(rgb(incumbent[f]), rgb(candidate[f]), surface_locations(row))
    surface = score_surfaces(output, thresholds)
    direction = score_direction(scene["candidate"], thresholds)
    onset = score_onset(output, scene["candidate"], thresholds)
    readable = score_readability(output, thresholds)
    rejects = {
        "exposure": score_surfaces(calibration_data["whole_frame"], thresholds),
        "reverse": score_direction(scene["reverse"], thresholds),
        "early": score_onset(calibration_data["early"], scene["early"], thresholds),
    }
    candidate_violations = [name for row in (surface, direction, onset, readable) for name in row["failures"]]
    negative_violations = {name: row["failures"] for name, row in rejects.items()}
    rc = 0 if not candidate_violations and negative_violations == {k: [v] for k, v in REASON.items()} else 1
    write(EVIDENCE / f"{name}.json", {
        "rc": rc, "calibration_sha256": sha(EVIDENCE / "calibration.json"),
        "picture_domain": "delivery_decode" if name == "lighting" else "raw_factory_render",
        "frame_stats": output, "surfaces": surface, "onset": onset, "direction": direction,
        "readability": readable, "negative_controls": rejects,
        "candidate_violations": candidate_violations, "negative_violations": negative_violations,
        "chest_patch": "upper central body object/material ID intersection when no facing ray lands"
    })
    return rc


def preflight():
    raw = read(EVIDENCE / "controls.json")
    incumbent, candidate = [rows_for(raw, tag) for tag in ("incumbent", "budget")]
    images = [{frame: receipt_path(row["beauty"]) for frame, row in group.items()}
              for group in (incumbent, candidate)]
    rc = compare_delivery(*images, name="lighting-before-delivery")
    if rc:
        report = read(EVIDENCE / "lighting-before-delivery.json")
        print(f"lighting preflight: {report['candidate_violations']}, {report['negative_violations']}", file=sys.stderr)
    return 0 if rc == 0 else 2


if __name__ == "__main__":
    if sys.argv[1:] == ["calibrate"]:
        calibration()
        sys.exit(preflight())
    elif sys.argv[1:] == ["preflight"]:
        sys.exit(preflight())
    else:
        sys.exit(2)
