# SPDX-License-Identifier: AGPL-3.0-only
"""Evaluate `eye_symmetry` in a calibrated, crop-local fixture.

The posed axes come from the same-frame ocular bones, head forward, and
bound rest landmarks. The recorded head bone anchors the plane laterally.
Each lens uses its own mask and projection through the calibrated shot.
"""

import math
import re
from collections.abc import Mapping, Sequence

import numpy as np

from review.pose_residuals import geometry

KIND = "eye_symmetry"
VERDICTS = ("pass", "fail", "unknown")
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")

#: 1 mm is `EYE_MIRROR_LIMIT_MM` [CITED: view-u1b/face_axis.py:14]; the pixel
#: figure is the contract's [TARGET] fixture value (CTX_RV_fixtures.md:112-115);
#: the mask floor is the house value [CITED: view-u1b/media.py:430].
DEFAULT_PARAMS = {"mirror_mm": 1.0, "tolerance_px": 1.0, "min_mask_px": 100.0,
                  "rest_binding_mm": 1.0, "rest_basis_deg": 1.0,
                  "rest_skew_deg": 1.0, "pose_basis_deg": 2.0, "min_separation_mm": 1.0}

#: `(mask role, side key, crosscheck name)`; the left lens is the reflected side.
LANDMARKS = (("eye-left", "Left", "eye_left_lens_landmark_m"),
             ("eye-right", "Right", "eye_right_lens_landmark_m"))

UNITS = {"eye_mirror_mm": "mm", "eye_mirror_px": "px",
         "eye_left_reprojection_px": "px", "eye_right_reprojection_px": "px",
         "eye_left_mask_px": "px", "eye_right_mask_px": "px",
         "eye_mask_reuse": "roles", "eye_lens_separation_px": "px"}

_IN_FRAME = "in_frame"
_VIEW_ERRORS = (KeyError, IndexError, TypeError, ValueError, AttributeError)
_EPSILON = 1e-12


class Refused(RuntimeError):
    """The live path is parked: no live gate exists for this question today."""


def require_fixture(params):
    """Refuse params that describe live or captured material instead of a fixture."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    if params.get("origin", "fixture") != "fixture":
        raise Refused(LIVE_PARKED)
    for name in ("media", "capture", "device", "live", "url", "stream", "session"):
        if name in params:
            raise Refused(LIVE_PARKED)


def evaluate(frames, facts, view, params):
    """Return one `rea.review.result.v0` result row for an `eye_symmetry` question.

    `frames` yields ordered `(one-based n, RGB uint8 HxWx3)` pairs whose extent is
    the delivery crop.  `facts[n]` is that frame's posed record, `facts.rest` the
    lane's rest frame and `facts.mask(n, role)` a crop-local 2-D pass for `role` in
    `{'eye-left', 'eye-right'}`.  `view(n, 'shot')` is the calibrated view: an
    object whose `project(world_point)` returns
    `(crop-local pixel or None, axial depth, status)`.

    Malformed protocol use raises `ValueError`.  An absent input datum returns
    `unknown`, because a question that cannot be observed is never a pass.
    """
    require_fixture(params)
    question = _question_id(params)
    limits = geometry.limits(params, DEFAULT_PARAMS)
    pairs = _pairs(frames)
    if not pairs:
        raise ValueError("frames must include at least one one-based frame")
    measured = [_measure(number, rgb, facts, view, params, limits)
                for number, rgb in pairs]
    breaches = [breach for item in measured for breach in item["breaches"]]
    missing = [item for item in measured if item["missing"] is not None]
    ratios = [ratio for item in measured for ratio in item["ratios"]]
    worst = max(ratios) if ratios else 0.0
    evidence = [row for item in measured for row in item["evidence"]]
    crosscheck = [row for item in measured for row in item["crosscheck"]]
    if breaches:
        verdict = "fail"
        confidence = round(1.0 - 1.0 / max(worst, _EPSILON), 6) if worst > 1.0 else 0.0
        reason = _fail_reason(measured)
    elif missing:
        verdict = "unknown"
        confidence = 0.0
        reason = ". ".join(", ".join((_unknown_reason(item["missing"]),
                                    _pixel_reason(item, len(LANDMARKS) + 1)))
                           for item in missing)
    else:
        verdict = "pass"
        confidence = round(max(0.0, 1.0 - worst), 6)
        reason = _pass_reason(measured)
    return _result(question, verdict, confidence, evidence, crosscheck, reason)


def _measure(number, rgb, facts, view, params, limits):
    """Decide one frame: mirror mm, mirror px and both own projections."""
    height, width = int(rgb.shape[0]), int(rgb.shape[1])
    state = {"evidence": [], "crosscheck": [], "ratios": [], "breaches": [],
             "missing": None}
    frame = (0, 0, width, height)
    record = _record(facts, number)
    if record is None:
        return _unavailable(state, number, frame, "facts_record", 0.0, 1.0,
                            "no facts record describes this frame")
    if record.get("in_frame") is False:
        return _unavailable(state, number, frame, "facts_in_frame", 0.0, 1.0,
                            "the facts record places this frame outside the media")
    try:
        plane, defect = geometry.head_frame(record, _rest(facts), params, limits)
        head = None if plane is None else geometry.affine(record["world_from_bone"].get("bone_5"))
    except OverflowError:
        return _unavailable(state, number, frame, "posed_bones", 0.0, 1.0,
                            "the recorded pose or rest coordinates are unusable")
    if plane is None:
        return _unavailable(state, number, frame, *defect)
    if head is None or "bone_5" in plane["bones"]:
        return _unavailable(state, number, frame, "posed_bones", 0.0, 1.0,
                            "world_from_bone lacks a distinct, usable head transform")
    # bone_5 is HEAD in view-u1b/rig_contract.py. Its origin anchors the
    # lateral plane even when an ocular origin moves. Bone scale is immaterial.
    plane_point = geometry.origin(head)
    eyes = record.get("eyes")
    eyes = eyes if isinstance(eyes, Mapping) else {}
    left = _vector3(_side(eyes, "Left").get("lens_landmark_m"))
    right = _vector3(_side(eyes, "Right").get("lens_landmark_m"))
    if left is None or right is None:
        return _unavailable(state, number, frame, "eye_landmarks", 0.0, 1.0,
                            "a lens landmark is absent or ambiguous")
    reflected = _reflect(left, plane_point, plane["lateral"])
    residual_mm = _length(_subtract(reflected, right)) * 1000.0
    _record_metric(state, number, frame, "eye_mirror_mm", residual_mm, limits["mirror_mm"])

    shot = _shot(view, number)
    if shot is None:
        return _unavailable(state, number, frame, "calibrated_view", 0.0, 1.0,
                            f"calibration AUSENTE: view({number}, 'shot') is unresolved")
    extent = _raster_extent(shot)
    if extent is None:
        return _unavailable(state, number, frame, "view_raster", 0.0, 1.0,
                            f"view({number}, 'shot') states no raster")
    if extent != (width, height):
        raise ValueError(f"frame {number} is {width}x{height} but the recorded gate is "
                         f"{extent[0]}x{extent[1]}: the media and the pose are not one crop")

    observed = {}
    masks = {}
    for role, side, fact_name in LANDMARKS:
        landmark = left if side == "Left" else right
        mask = _mask(facts, number, role)
        metric = role.replace("-", "_")
        if mask is None:
            _unavailable(state, number, frame, metric + "_mask_available", 0.0, 1.0,
                            f"the {role} mask is absent, so its centroid is unmeasured")
            continue
        if mask.shape != (height, width):
            _unavailable(state, number, frame, metric + "_mask_extent_px",
                            float(mask.size), float(height * width),
                            f"the {role} mask is {mask.shape[1]}x{mask.shape[0]} but the "
                            f"delivery crop is {width}x{height}, so it is not crop-local")
            continue
        crop = _mask_box(mask)
        centroid, area = _centroid(mask)
        if centroid is None or area < limits["min_mask_px"]:
            _unavailable(state, number, crop, metric + "_mask_px", float(area),
                            limits["min_mask_px"],
                            f"the {role} mask holds too few pixels for a stable centroid")
            continue
        blobs = _blobs(mask)
        if blobs != 1:
            _unavailable(state, number, crop, metric + "_blobs", float(blobs), 1.0,
                            f"the {role} mask splits into {blobs} blobs, so its centroid "
                            f"is ambiguous")
            continue
        state["evidence"].append(_row(number, crop, metric + "_mask_px", float(area),
                                      limits["min_mask_px"]))
        masks[side] = mask
        pixel, _, status = _projection(shot, landmark)
        if pixel is None or status != _IN_FRAME:
            _unavailable(state, number, crop, metric + "_projection", 0.0, 1.0,
                            f"the {role} landmark is {status} in view({number}, "
                            f"'shot'), so it has no observable extent")
            continue
        pixel = tuple(map(_round, pixel))
        centroid = tuple(map(_round, centroid))
        offset = math.dist(pixel, centroid)
        state["crosscheck"].append({"fact": fact_name,
                                    "projected_px": list(pixel),
                                    "observed_px": list(centroid),
                                    "error_px": _round(offset),
                                    "tolerance_px": _round(limits["tolerance_px"])})
        _record_metric(state, number, crop, metric + "_reprojection_px", offset,
                       limits["tolerance_px"])
        observed[side] = (centroid, crop)

    if len(masks) == 2 and np.array_equal(masks["Left"], masks["Right"]):
        _record_metric(state, number, _mask_box(masks["Right"]), "eye_mask_reuse", 2.0, 1.0)
    elif len(observed) == 2:
        separation = math.dist(observed["Left"][0], observed["Right"][0])
        if separation <= limits["tolerance_px"]:
            crop = _union([box for _, box in observed.values()], width, height)
            _unavailable(state, number, crop, "eye_lens_separation_px", separation,
                         limits["tolerance_px"],
                         "the two distinct eye masks resolve within the reprojection tolerance")

    if "Right" not in observed:
        return state
    mirrored_pixel, _, status = _projection(shot, reflected)
    if mirrored_pixel is None or status != _IN_FRAME:
        return _unavailable(state, number, observed["Right"][1], "eye_mirror_px", 0.0, 1.0,
                            f"the mirrored left lens of frame {number} is {status} in "
                            f"view({number}, 'shot'), so the pixel mirror has no extent")
    mirrored_pixel = tuple(map(_round, mirrored_pixel))
    right_centroid = observed["Right"][0]
    mirror_px = math.hypot(mirrored_pixel[0] - right_centroid[0],
                           mirrored_pixel[1] - right_centroid[1])
    state["crosscheck"].append({"fact": "mirrored_left_lens_landmark_m",
                                "projected_px": list(mirrored_pixel),
                                "observed_px": list(right_centroid),
                                "error_px": _round(mirror_px),
                                "tolerance_px": _round(limits["tolerance_px"])})
    crop = _union([box for _, box in observed.values()], width, height)
    _record_metric(state, number, crop, "eye_mirror_px", mirror_px, limits["tolerance_px"])
    return state


def _raster_extent(shot):
    raster = getattr(shot, "raster", None)
    window = getattr(raster, "window", None)
    if window is None:
        return None
    try:
        x0, y0, x1, y1 = (int(value) for value in window)
    except (TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return (x1 - x0, y1 - y0)


def _projection(shot, landmark):
    """Return `(pixel or None, depth, status)` from the adapter's projection tuple."""
    try:
        result = shot.project(landmark)
    except _VIEW_ERRORS:
        return None, None, "unprojectable"
    if isinstance(result, tuple):
        if len(result) != 3:
            return None, None, "unprojectable"
        pixel, depth, status = result
    else:
        pixel = getattr(result, "pixel", None)
        depth = getattr(result, "depth_m", None)
        status = getattr(result, "status", None)
    if pixel is None:
        return None, depth, status if isinstance(status, str) else "unprojectable"
    try:
        pixel = (float(pixel[0]), float(pixel[1]))
        depth = float(depth)
    except (TypeError, ValueError, IndexError):
        return None, None, "unprojectable"
    if not (math.isfinite(pixel[0]) and math.isfinite(pixel[1]) and math.isfinite(depth)):
        return None, None, "unprojectable"
    return pixel, depth, status if isinstance(status, str) else "unprojectable"


def _record_metric(state, number, bbox, metric, raw, threshold):
    value = _round(raw)
    limit = _round(threshold)
    state["evidence"].append(_row(number, bbox, metric, value, limit))
    state["ratios"].append(value / limit if limit else 0.0)
    if value > limit:
        state["breaches"].append({"frame": number, "metric": metric, "value": value,
                                  "threshold": limit})


def _unavailable(state, number, roi, metric, value, threshold, text):
    """Record the inspected ROI and keep the first absent datum of this frame."""
    rounded = _round(value)
    limit = _round(threshold)
    state["evidence"].append(_row(number, roi, metric, rounded, limit))
    if state["missing"] is None:
        state["missing"] = {"frame": number, "metric": metric, "value": rounded,
                            "threshold": limit, "roi": list(roi), "text": text}
    return state


def _row(number, bbox, metric, value, threshold):
    return {"frame": number, "bbox": [int(value) for value in bbox], "metric": metric,
            "value": value, "threshold": threshold, "image": ""}


def _result(question, verdict, confidence, evidence, crosscheck, reason):
    return {"id": question, "verdict": verdict, "confidence": confidence,
            "evidence": list(evidence), "facts_crosscheck": list(crosscheck),
            "reason": reason}


def _pixel_reason(state, expected):
    measured = state["crosscheck"]
    areas = [f"{row['metric']} {row['value']:.0f} px"
             for row in state["evidence"] if row["metric"].endswith("_mask_px")]
    observations = []
    if measured:
        worst = max(row["error_px"] for row in measured)
        observations.append(f"largest measured pixel error {worst:.3f} px")
    if not measured:
        observations.append("pixel crosschecks unavailable")
    elif len(measured) < expected:
        observations.append("some pixel crosschecks unavailable")
    if areas:
        observations.append("measured areas " + ", ".join(areas))
    return ", ".join(observations)


def _fail_reason(measured):
    parts = []
    for state in measured:
        if not state["breaches"] and state["missing"] is None:
            continue
        details = [f"{row['metric']} {row['value']:.3f} {UNITS[row['metric']]} exceeds "
                   f"{row['threshold']:.3f} {UNITS[row['metric']]}"
                   for row in state["breaches"]]
        if state["missing"] is not None:
            details.append(state["missing"]["text"])
        details.append(_pixel_reason(state, len(LANDMARKS) + 1))
        parts.append(f"frame {state['evidence'][0]['frame']}: " + ", ".join(details))
    return ". ".join(parts)


def _pass_reason(measured):
    parts = []
    for state in measured:
        evidence = state["evidence"]
        geometry = [f"{row['metric']} {row['value']:.3f} {UNITS[row['metric']]} within "
                    f"{row['threshold']:.3f} {UNITS[row['metric']]}"
                    for row in evidence if row["metric"] in ("eye_mirror_mm", "eye_mirror_px")]
        geometry.append(_pixel_reason(state, len(LANDMARKS) + 1))
        parts.append(f"frame {evidence[0]['frame']}: " + ", ".join(geometry))
    return ". ".join(parts)


def _unknown_reason(item):
    unit = UNITS.get(item["metric"], "")
    value = f"{item['value']:.3f}" + (f" {unit}" if unit else "")
    threshold = f"{item['threshold']:.3f}" + (f" {unit}" if unit else "")
    return (f"frame {item['frame']}: {item['text']} ({item['metric']} {value} against "
            f"{threshold}). The inspected ROI is {item['roi']}")


def _question_id(params):
    question = params.get("id")
    if (type(question) is not str
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", question)):
        raise ValueError("params['id'] must be a valid review question id")
    return question


def _pairs(frames):
    try:
        items = list(frames)
    except TypeError:
        raise ValueError("frames must be an ordered sequence of (n, rgb) pairs")
    seen, pairs = set(), []
    for item in items:
        if isinstance(item, (str, bytes)) or not isinstance(item, Sequence) or len(item) != 2:
            raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
        number, rgb = item
        if type(number) is not int or number < 1:
            raise ValueError("frame numbers are one-based integers")
        if number in seen:
            raise ValueError("frame numbers must be unique")
        seen.add(number)
        array = np.asarray(rgb)
        if array.dtype != np.uint8:
            raise ValueError("frames must be uint8: a float raster would be a different oracle")
        if array.ndim != 3 or array.shape[2] != 3 or 0 in array.shape[:2]:
            raise ValueError("frames must be HxWx3 with positive extent")
        pairs.append((number, array))
    return pairs


def _record(facts, number):
    try:
        record = facts[number]
    except _VIEW_ERRORS:
        return None
    return record if isinstance(record, Mapping) else None


def _rest(facts):
    return getattr(facts, "rest", None)


def _shot(view, number):
    if not callable(view):
        return None
    try:
        return view(number, "shot")
    except _VIEW_ERRORS:
        return None


def _mask(facts, number, role):
    getter = getattr(facts, "mask", None)
    if not callable(getter):
        return None
    try:
        mask = getter(number, role)
    except _VIEW_ERRORS:
        return None
    if mask is None:
        return None
    array = np.asarray(mask)
    if array.ndim != 2 or array.size == 0:
        return None
    return array.astype(bool)


def _side(mapping, key):
    if isinstance(mapping, Mapping):
        value = mapping.get(key)
        if isinstance(value, Mapping):
            return value
    return {}


def _reflect(point, origin, normal):
    """Reflect `point` across the plane through `origin` with unit `normal`."""
    return tuple(point[i] - 2.0 * _dot(_subtract(point, origin), normal) * normal[i]
                 for i in range(3))


def _union(boxes, width, height):
    x0 = max(0, min(box[0] for box in boxes))
    y0 = max(0, min(box[1] for box in boxes))
    x1 = min(width, max(box[2] for box in boxes))
    y1 = min(height, max(box[3] for box in boxes))
    if x1 <= x0 or y1 <= y0:
        return (0, 0, width, height)
    return (x0, y0, x1, y1)


def _mask_box(mask):
    rows, columns = np.nonzero(mask)
    if rows.size == 0:
        return (0, 0, int(mask.shape[1]), int(mask.shape[0]))
    return (int(columns.min()), int(rows.min()), int(columns.max()) + 1, int(rows.max()) + 1)


def _centroid(mask):
    rows, columns = np.nonzero(mask)
    if rows.size == 0:
        return None, 0
    return (float(columns.mean()) + 0.5, float(rows.mean()) + 0.5), int(rows.size)


def _blobs(mask):
    height, width = mask.shape
    seen = np.zeros((height, width), bool)
    count = 0
    for row, column in zip(*np.nonzero(mask)):
        if seen[row, column]:
            continue
        count += 1
        stack = [(int(row), int(column))]
        seen[row, column] = True
        while stack:
            here_row, here_column = stack.pop()
            for step_row, step_column in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                near_row = here_row + step_row
                near_column = here_column + step_column
                if not (0 <= near_row < height and 0 <= near_column < width):
                    continue
                if mask[near_row, near_column] and not seen[near_row, near_column]:
                    seen[near_row, near_column] = True
                    stack.append((near_row, near_column))
    return count


def _vector3(value):
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 3:
        return None
    out = []
    for item in value:
        if type(item) is bool or not isinstance(item, (int, float)):
            return None
        number = float(item)
        if not math.isfinite(number):
            return None
        out.append(number)
    return tuple(out)


def _subtract(left, right):
    return tuple(left[i] - right[i] for i in range(3))


def _dot(left, right):
    return sum(left[i] * right[i] for i in range(3))


def _length(vector):
    return math.sqrt(_dot(vector, vector))


def _round(value):
    return 0.0 if value is None else round(float(value), 6)
