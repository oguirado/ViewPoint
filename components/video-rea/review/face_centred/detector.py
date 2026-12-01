# SPDX-License-Identifier: AGPL-3.0-only
"""Measure the `face_centred` review question from posed facts and landmark masks."""

import math

import numpy as np

from review.pose_residuals import geometry
from review.pose_residuals.geometry import LIVE_PARKED, Refused, require_fixture

DEFAULT_PARAMS = {"sagittal_mm": 5.0, "forward_deg": 3.0, "tolerance_px": 4.0}

RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")

MIN_MASK_PX = 24
MIN_EYE_MASK_PX = 100  # [CITED] view-u1b/media.py:430
BASIS_AGREEMENT_DEG = 0.5
POSE_SETTINGS = {"rest_binding_mm": 1.0, "rest_basis_deg": 1.0, "rest_skew_deg": 1.0,
                 "pose_basis_deg": BASIS_AGREEMENT_DEG, "min_separation_mm": 1.0}

LANDMARKS = (("visor", "visor_landmark_m"), ("eye-right", "eye_right_lens_landmark_m"),
             ("eye-left", "eye_left_lens_landmark_m"))

UNITS = {
    "visor_sagittal_mm": "mm",
    "eye_midpoint_sagittal_mm": "mm",
    "visor_forward_deg": "deg",
    "visor_reprojection_px": "px",
    "eye_right_reprojection_px": "px",
    "eye_left_reprojection_px": "px",
    "visor_mask_px": "px",
    "eye_right_mask_px": "px",
    "eye_left_mask_px": "px",
    "visor_blobs": "blobs",
    "eye_right_blobs": "blobs",
    "eye_left_blobs": "blobs",
}


def evaluate(frames, facts, view, params):
    """Evaluate the posed face and both lenses in the delivered frame crop.

    Each frame supplies posed facts, a calibrated shot, and three crop-local
    masks. A frame needs all three witnesses before its measurements can
    determine a pass or fail verdict.
    """
    require_fixture(params)
    question = params.get("id")
    if not isinstance(question, str) or not question:
        raise ValueError("params['id'] must be a non-empty string")
    limits = geometry.limits(params, {**DEFAULT_PARAMS, **POSE_SETTINGS})
    evidence, crosscheck, complete, missing = [], [], [], []
    for index, rgb in _pairs(frames):
        rows, checks, reason = _measure(index, rgb, facts, view, params, limits)
        evidence.extend(rows)
        crosscheck.extend(checks)
        if reason is None:
            complete.extend(rows)
        else:
            missing.append(reason)

    breaches = [row for row in complete if row["value"] > row["threshold"]]
    if breaches:
        verdict = "fail"
        decisive = max(breaches, key=_ratio)
        confidence = round(1.0 - 1.0 / _ratio(decisive), 6)
        reason = _fail_reason(decisive, complete)
    elif missing:
        verdict, confidence, reason = "unknown", 0.0, missing[0]
    else:
        verdict = "pass"
        decisive = max(complete, key=_ratio)
        confidence = round(1.0 - _ratio(decisive), 6)
        reason = _pass_reason(decisive, complete)
    return {"id": question, "verdict": verdict, "confidence": confidence,
            "evidence": evidence, "facts_crosscheck": crosscheck, "reason": reason}


def _pairs(frames):
    try:
        items = list(frames)
    except TypeError:
        raise ValueError("frames must be an ordered sequence of (n, rgb) pairs")
    if not items:
        raise ValueError("frames must not be empty")
    seen, pairs = set(), []
    for item in items:
        try:
            index, rgb = item
        except (TypeError, ValueError):
            raise ValueError("frames must be an ordered sequence of (n, rgb) pairs")
        if isinstance(index, bool) or not isinstance(index, int) or index < 1:
            raise ValueError("frame numbers are one-based integers")
        if index in seen:
            raise ValueError("frame numbers must be unique")
        seen.add(index)
        array = np.asarray(rgb)
        if array.dtype != np.uint8:
            raise ValueError("frames must be uint8 RGB")
        if array.ndim != 3 or array.shape[2] != 3 or 0 in array.shape[:2]:
            raise ValueError("frames must be HxWx3 with a positive raster")
        pairs.append((index, array))
    return pairs


def _row(index, bbox, metric, value, threshold):
    return {"frame": index, "bbox": list(bbox), "metric": metric,
            "value": value, "threshold": threshold, "image": ""}


def _measure(index, rgb, facts, view, params, limits):
    height, width = rgb.shape[:2]
    frame = (0, 0, width, height)
    record = geometry.record(facts, index)
    if record is None:
        return _unavailable(index, frame, "facts_record", 0.0, 1.0,
                            "no facts record describes this frame")

    basis, defect = geometry.head_frame(record, geometry.rest_of(facts), params, limits)
    if defect is not None:
        return _unavailable(index, frame, *defect)

    axis, eyes = record.get("face_axis"), record.get("eyes")
    visor = geometry.vector3(geometry.member(axis, "visor_landmark_m"))
    right = geometry.vector3(geometry.member(geometry.member(eyes, "Right"), "lens_landmark_m"))
    left = geometry.vector3(geometry.member(geometry.member(eyes, "Left"), "lens_landmark_m"))
    if visor is None:
        return _unavailable(index, frame, "visor_landmark", 0.0, 1.0,
                            "the visor landmark is absent or ambiguous")
    if right is None or left is None:
        return _unavailable(index, frame, "eye_landmarks", 0.0, 1.0,
                            "a lens landmark is absent or ambiguous")

    # The lane measures visor direction from the dome centre to the visor landmark.
    direction = geometry.unit(geometry.subtract(visor, basis["centre"]))
    if direction is None:
        return _unavailable(index, frame, "visor_forward", 0.0, 1.0,
                            "the visor landmark does not define a direction from the posed centre")
    head_forward = basis["forward"]
    angle = math.degrees(math.atan2(geometry.length(geometry.cross(direction, head_forward)),
                                    geometry.dot(direction, head_forward)))
    rows = [
        _row(index, frame, "visor_sagittal_mm", _offset_mm(visor, basis), limits["sagittal_mm"]),
        _row(index, frame, "eye_midpoint_sagittal_mm",
             _offset_mm(geometry.midpoint(right, left), basis), limits["sagittal_mm"]),
        _row(index, frame, "visor_forward_deg", angle, limits["forward_deg"]),
    ]

    shot = geometry.shot(view, index)
    if shot is None or not callable(getattr(shot, "project", None)):
        return _unavailable(index, frame, "calibrated_view", 0.0, 1.0,
                            "no calibrated view is recorded for this frame")
    if getattr(shot, "raster", None) is not None and geometry.raster_extent(shot) != (width, height):
        return _unavailable(index, frame, "calibrated_view", 0.0, 1.0,
                            "the calibrated crop extent differs from the sampled raster")

    checks = []
    for (role, fact_name), point in zip(LANDMARKS, (visor, right, left)):
        metric = role.replace("-", "_")
        pixel, _, status = geometry.projection(shot, point)
        if status != geometry.IN_FRAME:
            return _unavailable(index, frame, "in_frame", 0.0, 1.0,
                                f"the {role} projection returned {status}")
        if pixel is None or not (0.0 <= pixel[0] < width and 0.0 <= pixel[1] < height):
            return _unavailable(index, frame, "in_frame", 0.0, 1.0,
                                f"the {role} projection has no usable pixel in the sampled crop")

        mask = geometry.mask(facts, index, role)
        if mask is None or mask.shape != (height, width):
            return _unavailable(index, frame, f"{metric}_mask_available", 0.0, 1.0,
                                f"the {role} mask is absent or does not match the sampled raster")
        box = geometry.mask_box(mask)
        observed, area = geometry.centroid(mask)
        floor = MIN_MASK_PX if role == "visor" else MIN_EYE_MASK_PX
        if area < floor:
            return _unavailable(index, box, f"{metric}_mask_px", area, float(floor),
                                f"the {role} mask holds too few pixels for a stable centroid")
        blobs = geometry.blobs(mask)
        if blobs != 1:
            return _unavailable(index, box, f"{metric}_blobs", blobs, 1.0,
                                f"the {role} mask splits into {blobs} blobs, so its centroid is ambiguous")

        error = math.dist(pixel, observed)
        tolerance = limits["tolerance_px"]
        checks.append({"fact": fact_name, "projected_px": list(pixel), "observed_px": list(observed),
                       "error_px": error, "tolerance_px": tolerance})
        rows.append(_row(index, box, f"{metric}_reprojection_px", error, tolerance))
    return rows, checks, None


def _offset_mm(point, basis):
    return abs(geometry.dot(geometry.subtract(point, basis["point"]), basis["lateral"])) * 1000.0


def _unavailable(index, roi, metric, value, threshold, text):
    row = _row(index, roi, metric, value, threshold)
    reason = f"frame {index}: {text} ({_comparison(row, 'against')}) in inspected ROI {list(roi)}"
    return [row], [], reason


def _ratio(row):
    return row["value"] / row["threshold"]


def _comparison(row, relation):
    metric = row["metric"]
    unit = f" {UNITS[metric]}" if metric in UNITS else ""
    return f"{metric} {row['value']!r}{unit} {relation} {row['threshold']!r}{unit}"


def _pass_reason(decisive, complete):
    index = decisive["frame"]
    frames = {row["frame"] for row in complete}
    scope = f"frame {index}" if len(frames) == 1 else f"{len(frames)} frames (closest limit on frame {index})"
    return f"{scope}: all geometry and reprojection checks are within limits, including {_comparison(decisive, 'against')}"


def _fail_reason(decisive, complete):
    index = decisive["frame"]
    rows = [row for row in complete if row["frame"] == index]
    failed = [row for row in rows if row["value"] > row["threshold"]]
    details = ", ".join(_comparison(row, "exceeds") for row in failed)
    pixels = [row for row in rows if row["metric"].endswith("_reprojection_px")]
    if len(pixels) == len(LANDMARKS) and all(
            row["value"] <= row["threshold"] for row in pixels):
        worst = max(pixels, key=_ratio)
        details += f", and all three projected landmarks agree with their centroids ({_comparison(worst, 'against')})"
    return f"frame {index}: {details}"
