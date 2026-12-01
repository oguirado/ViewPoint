# SPDX-License-Identifier: AGPL-3.0-only
"""Answer `gaze_on_target` from the caller's calibrated eye view and owned frames.

The claim is "the eye-POV ray hits the named target, and the reticle stands on
it".  It is decided from three inputs that must all agree, and every one of them
is reopened in the result:

* the eye facts of the frame -- `eyes[side].position_m` and `axis_world`;
* the calibrated eye POV from `view(n, 'eye_left'|'eye_right')`, consumed through
  the frozen input surface and nothing else: `project(world) ->
  (crop-local pixel | None, depth_m, status)` and `ray(pixel) ->
  (origin, unit direction) | None` (review/inputs/adapter.py:20-22,
  CTX_RV_inputs3d.md:195-196).  The pixel is crop-local and half-open, and only
  `in_frame` is observable;
* the owned frame itself, in which the target mark and the reticle mark are
  measured independently as single tagged components.

Geometry clause.  The optical axis of the eye POV -- the *ray pair* the adapter
returns for the panel's principal point -- must first hit the named sphere
forward, and the recomputed aim error must stay inside `params['angle_deg']`.
The first hit is the entry distance along that axis and is reported as
`ray_hit_distance_m`: zero when the eye already stands inside the named extent, a
hit at zero distance rather than a miss, and `-1.0` -- a value no hit can take --
only when there is no forward hit at all.
`eyes[side]['aim_error_deg']` is never read: it is computed against the take's
own cap, so a scene that turns the eye toward a decoy can leave it honest and
useless (CTX_RV_fixtures.md:118).  The 7 mm nodal offset is load-bearing: the ray
origin must be `position_m + 0.007 * axis_world`, which is what the cited mount
produces (CTX_RV_inputs3d.md:205-218).

Pixel clause.  The observed reticle must sit within `params['tolerance_px']` of
the observed target mark, and each mark within the same tolerance of what the
calibrated view projects for it.  Both marks and both projections are reported,
so a failure names the measured residual and both pixel witnesses.

The ray is taken at the principal point, never at the observed reticle.  A caller
that moves only the reticle therefore fails the pixel clause with the geometry
held fixed, and a caller that aims the eye elsewhere fails the geometry clause
while the marks stay aligned.  Casting the ray through the observed reticle would
collapse those two independent halves into one.

`params` carries the target -- `centre_m`, `radius_m`, `target_name`,
`eye_side`, `reticle_rgb`, `target_rgb` and the required `tolerance_px` /
`angle_deg` -- read from `params` itself or from its nested `params` block.
An absent extent or tolerance yields `unknown` (CTX_RV_fixtures.md:118,141-142).
The optional `seat` and `level` fields default to `eye_pov_pixels_and_facts`
and `quick` when omitted.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import acos, asin, ceil, degrees, isfinite, sqrt

import numpy as np

from review.inputs.adapter import POSE_TOL

#: The check this module answers, as the review contract spells it.
KIND = "gaze_on_target"
#: The three verdicts the contract admits for one result (REA_REVIEW_CONTRACT.md:18).
VERDICTS = ("pass", "fail", "unknown")
#: The six keys one `results[]` row carries (REA_REVIEW_CONTRACT.md:18-21).
RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
#: The six keys one `evidence[]` row carries (REA_REVIEW_CONTRACT.md:19).
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
#: The five keys one `facts_crosscheck[]` row carries (REA_REVIEW_CONTRACT.md:20).
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")

#: Nodal point offset along the eye axis, in metres [CITED: view-u2/view.py:16-23].
NODAL_OFFSET_M = 0.007
#: Smallest mark that can carry a centroid without a rasterisation bias dominating.
MIN_MARK_PX = 4
#: Largest accepted disagreement between the eye ray origin and the eye facts.
POSE_M = 0.001
#: The eye mount aligns the optical axis with axis_world (CTX_RV_inputs3d.md:218).
#: Applying the adapter's pose tolerance to each unit-axis component gives a
#: maximum chord of sqrt(3) * POSE_TOL. Convert that chord to an angle in degrees.
AXIS_TOLERANCE_DEG = degrees(2.0 * asin(sqrt(3.0) * POSE_TOL / 2.0))
#: Largest accepted disagreement between the adapter's `project` and its `ray`.
RAY_RESIDUAL_M = 1e-6
#: The `ray_hit_distance_m` value carried only when the axial ray has no forward hit.
NO_FORWARD_HIT_M = -1.0
#: Observation window kept around a projected point when a frame is refused.
ROI_MARGIN_PX = 8
#: The only `status` that means the point is inside the half-open delivery crop.
IN_FRAME = "in_frame"
#: Calibrated eye view name per `params['eye_side']`.
EYE_VIEWS = {"Right": "eye_right", "Left": "eye_left"}
#: The one literal a parked live path is refused with [CITED: segment/fixture_scope.py:12].
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
#: The only seat this check answers: supplied eye-POV pixels and the caller's calibration.
OFFLINE_SEAT = "eye_pov_pixels_and_facts"


@dataclass(frozen=True)
class _Question:
    """A validated `gaze_on_target` question."""

    name: str
    eye_side: str
    centre: tuple
    radius: float
    reticle_rgb: tuple
    target_rgb: tuple
    tolerance_px: float
    angle_deg: float


@dataclass(frozen=True)
class _Mark:
    """One tagged centroid, measured from the frame pixels alone."""

    count: int
    centroid: tuple
    bbox: tuple


@dataclass(frozen=True)
class _Frame:
    """What one frame yielded: its own verdict, rows, margins and clause."""

    number: int
    verdict: str
    rows: tuple
    crosses: tuple
    confidence: float
    note: str


def evaluate(frames, facts, view, params):
    """Return one `rea.review.result.v0` result row for a `gaze_on_target` question.

    `frames` yields ordered `(one-based n, RGB uint8 HxWx3)` pairs of the eye-POV
    panel. Each raster is measured before the iterator advances, so the caller
    may reuse its RGB buffer. `facts` is keyed by that same one-based `n` and
    offers `facts[n]`.
    `view(n, name)` returns the calibrated view for `name` in `{'eye_left',
    'eye_right'}` -- an object whose `project` returns the frozen 3-tuple and
    whose `ray` returns the origin/direction pair.  `params` carries the question
    as this module's docstring lists. Requests outside the offline `seat` and
    `quick` level return `unknown` with `LIVE_EXECUTION_PARKED` before any frame
    is read.

    Malformed protocol use raises `ValueError`.  An absent input datum is not a
    crash: it returns `unknown`, because a question that cannot be observed is
    never silently a pass.
    """
    question_id = _question_id(params)
    flat, nested = _sources(params)
    seat = flat.get("seat", nested.get("seat", OFFLINE_SEAT))
    level = flat.get("level", nested.get("level", "quick"))
    refusal = refuse_live(seat, level)
    if refusal is not None:
        return _absent_result(question_id, None, f"{refusal['seat']} requires {refusal['literal']}")

    question, absence = _question(params)
    observed = []
    first_frame = None
    for number, rgb in _frames(frames):
        if question is not None:
            observed.append(_frame(number, rgb, facts, view, question))
        elif first_frame is None:
            first_frame = (number, int(rgb.shape[1]), int(rgb.shape[0]))
    if question is None:
        return _absent_result(question_id, first_frame, absence)
    if not observed:
        return _absent_result(question_id, None, "no frame was supplied for observation")
    verdict = "unknown"
    if any(item.verdict == "fail" for item in observed):
        verdict = "fail"
    elif all(item.verdict == "pass" for item in observed):
        verdict = "pass"
    if verdict == "pass":
        confidence = min(item.confidence for item in observed)
    elif verdict == "fail":
        confidence = max(item.confidence for item in observed if item.verdict == "fail")
    else:
        confidence = 0.0
    return _result(question_id, verdict, confidence,
                   tuple(row for item in observed for row in item.rows),
                   tuple(cross for item in observed for cross in item.crosses),
                   _reason(question, observed, verdict))


def refuse_live(seat, level="quick"):
    """Return the `refusals[]` record for a live capture or a model seat, or None.

    `gaze_on_target` is decided from the supplied eye-POV frames and the caller's
    calibration alone.  This unit carries no live capture, capsule session,
    network read or perception seat, so a request that needs one is refused by
    literal rather than answered with a fabricated verdict.
    """
    if type(seat) is not str or not seat:
        raise ValueError("seat must be a non-empty string")
    if seat == OFFLINE_SEAT and level == "quick":
        return None
    return {"seat": seat, "literal": LIVE_PARKED}


def _question_id(params):
    """Return the question id the result must echo, refusing a malformed one."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    question_id = params.get("id")
    if type(question_id) is not str or not question_id:
        raise ValueError("params['id'] must be a non-empty string")
    return question_id


def _sources(params):
    """Return the flat params and its nested question block, in lookup order."""
    nested = params.get("params")
    return params, nested if isinstance(nested, Mapping) else {}


def _value(params, key):
    """Return one parameter from the flat params, else from the nested block."""
    for source in _sources(params):
        if source.get(key) is not None:
            return source[key]
    return None


def _limit(params, key):
    """Return a finite positive tolerance from `params`, or None when absent."""
    value = _value(params, key)
    if value is None:
        return None
    if type(value) is bool or not isinstance(value, (int, float)):
        raise ValueError(f"params['{key}'] must be a number")
    number = float(value)
    if not isfinite(number) or number <= 0.0:
        raise ValueError(f"params['{key}'] must be finite and positive")
    return number


def _question(params):
    """Return `(_Question, None)`, or `(None, absence)` for an absent input datum."""
    eye_side = _value(params, "eye_side")
    if eye_side is None:
        return None, "eye_side AUSENTE, so no calibrated eye view can be selected"
    if eye_side not in EYE_VIEWS:
        raise ValueError("params['eye_side'] must be 'Right' or 'Left'")
    tolerance = _limit(params, "tolerance_px")
    angle = _limit(params, "angle_deg")
    if tolerance is None:
        return None, "tolerance_px AUSENTE, so the pixel agreement has no stated tolerance"
    if angle is None:
        return None, "angle_deg AUSENTE, so the aim check has no stated tolerance"
    name = _value(params, "target_name")
    if name is None or name == "":
        return None, "target_name AUSENTE, so no named target identifies the sphere"
    if type(name) is not str:
        raise ValueError("params['target_name'] must be a string")
    centre = _param_vector(_value(params, "centre_m"), "centre_m")
    radius = _value(params, "radius_m")
    if centre is None or radius is None:
        return None, "centre_m / radius_m AUSENTE, so the named target has no extent"
    radius = _param_positive(radius, "radius_m")
    reticle = _param_rgb(_value(params, "reticle_rgb"), "reticle_rgb")
    target = _param_rgb(_value(params, "target_rgb"), "target_rgb")
    if reticle is None or target is None:
        return None, "reticle_rgb / target_rgb AUSENTE, so the marks cannot be separated"
    if reticle == target:
        return None, "reticle_rgb equals target_rgb, so the two marks are ambiguous"
    return _Question(name, eye_side, centre, radius, reticle, target, tolerance, angle), None


def _param_vector(value, key):
    """Return a 3-vector from `params`, None when absent, ValueError when malformed."""
    if value is None:
        return None
    point = _triple(value)
    if point is None:
        raise ValueError(f"params['{key}'] must be three finite numbers")
    return point


def _param_positive(value, key):
    """Return a finite positive float for a required numeric parameter."""
    if type(value) is bool or not isinstance(value, (int, float)):
        raise ValueError(f"params['{key}'] must be a finite number")
    number = float(value)
    if not isfinite(number) or number <= 0.0:
        raise ValueError(f"params['{key}'] must be finite and positive")
    return number


def _param_rgb(value, key):
    """Return an RGB triple from `params`, None when absent, ValueError when malformed."""
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 3:
        raise ValueError(f"params['{key}'] must be three channel values")
    if any(type(item) is not int or not 0 <= item <= 255 for item in value):
        raise ValueError(f"params['{key}'] must be three integers in 0..255")
    return tuple(value)


def _frames(frames):
    """Yield validated `(n, uint8 HxWx3)` pairs in the order the caller gave them."""
    if frames is None:
        raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
    try:
        iterator = iter(frames)
    except TypeError:
        raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
    for item in iterator:
        if isinstance(item, (str, bytes)) or not isinstance(item, Sequence) or len(item) != 2:
            raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
        number, rgb = item
        if type(number) is not int or number < 1:
            raise ValueError("frame numbers are one-based integers")
        array = np.asarray(rgb)
        if array.dtype != np.uint8:
            raise ValueError("frames must be uint8: a float raster would be a different oracle")
        if array.ndim != 3 or array.shape[2] != 3 or 0 in array.shape[:2]:
            raise ValueError("frames must be HxWx3 with positive extent")
        yield number, array


def _frame(number, rgb, facts, view, question):
    """Decide one frame, returning `unknown` for every absent or ambiguous input."""
    height, width = int(rgb.shape[0]), int(rgb.shape[1])
    whole = (0, 0, width, height)
    side = question.eye_side
    view_name = EYE_VIEWS[side]
    eye = _eye_fact(facts, number, side)
    if eye is None:
        return _refused(number, whole,
                        f"calibration AUSENTE: the facts of frame {number} carry no"
                        f" eyes[{side}].position_m/axis_world")
    position, axis = eye
    unit_axis = _unit(axis)
    if unit_axis is None:
        return _refused(number, whole,
                        f"calibration AUSENTE: eyes[{side}].axis_world of frame {number} has"
                        f" no direction")
    expected = tuple(position[index] + NODAL_OFFSET_M * unit_axis[index] for index in range(3))
    camera, refusal = _eye_camera(view, number, view_name)
    if refusal is not None:
        return _refused(number, whole, refusal)
    refusal = _gate(camera, width, height, number, view_name)
    if refusal is not None:
        return _refused(number, whole, refusal)
    pose = _pose(camera)
    if pose is None:
        return _refused(number, whole,
                        f"calibration AUSENTE: view({number}, '{view_name}') states no"
                        f" world_from_camera pose")
    origin, forward = pose
    axis_px, refusal = _project(camera, tuple(origin[index] + forward[index]
                                              for index in range(3)),
                                "optical axis", number, view_name, question)
    if refusal is not None:
        return _refused(number, whole, refusal)
    window = _roi(width, height, (axis_px,), question.tolerance_px)
    pair = _ray(camera, axis_px, number, view_name)
    if isinstance(pair, str):
        return _refused(number, window, pair)
    ray_origin, ray_axis = pair
    gap = _distance(ray_origin, expected)
    tilt = _angle_between(ray_axis, unit_axis)
    if gap > POSE_M or tilt > AXIS_TOLERANCE_DEG:
        return _refused(number, window,
                        f"calibration inconsistent: the {view_name} ray of frame {number} starts"
                        f" {gap:.6f} m from position_m + {NODAL_OFFSET_M} m * axis_world and"
                        f" points {tilt:.6f} deg from axis_world, against {POSE_M} m and"
                        f" {AXIS_TOLERANCE_DEG:.6f} deg")
    target_px, refusal = _project(camera, question.centre, "named target centre", number,
                                  view_name, question)
    if refusal is not None:
        return _refused(number, window, refusal)
    probe = _ray(camera, target_px, number, view_name)
    if isinstance(probe, str):
        return _refused(number, window, probe)
    residual = _miss_distance(question.centre, probe)
    if residual > RAY_RESIDUAL_M:
        return _refused(number, window,
                        f"calibration inconsistent: view({number}, '{view_name}') projects the"
                        f" named target centre to ({target_px[0]:.6f}, {target_px[1]:.6f}) while"
                        f" its own ray there passes {residual:.9f} m from that centre, against"
                        f" {RAY_RESIDUAL_M} m")
    marks, refusal = _marks(rgb, question)
    if refusal is not None:
        return _refused(number, window, refusal)
    target_mark, reticle_mark = marks
    heading = _unit(_sub(question.centre, ray_origin))
    if heading is None:
        return _refused(number, window,
                        f"extent AUSENTE: the eye origin of frame {number} coincides with the"
                        f" named target centre, so no sightline has a direction")
    angle = _angle_between(ray_axis, heading)
    miss = _miss_distance(question.centre, (ray_origin, ray_axis))
    hit = _forward_hit(ray_origin, ray_axis, question.centre, question.radius)
    distance = NO_FORWARD_HIT_M if hit is None else hit
    target_error = _gap(target_mark.centroid, target_px)
    reticle_error = _gap(reticle_mark.centroid, axis_px)
    offset = _gap(target_mark.centroid, reticle_mark.centroid)
    tolerance = question.tolerance_px
    failures = []
    ratios = []
    if hit is None:
        failures.append(f"the axial ray misses the named sphere, passing {miss:.6f} m from its"
                        f" centre against the {question.radius} m extent")
    ratios.append(_fraction(miss, question.radius))
    if angle > question.angle_deg:
        failures.append(f"the recomputed aim error is {angle:.6f} deg against"
                        f" {question.angle_deg} deg")
    ratios.append(_fraction(angle, question.angle_deg))
    if offset > tolerance:
        failures.append(f"the observed reticle sits {offset:.6f} px from the observed target"
                        f" against {tolerance} px")
    ratios.append(_fraction(offset, tolerance))
    if target_error > tolerance:
        failures.append(f"the observed target sits {target_error:.6f} px from its projection"
                        f" against {tolerance} px")
    ratios.append(_fraction(target_error, tolerance))
    if reticle_error > tolerance:
        failures.append(f"the observed reticle sits {reticle_error:.6f} px from the eye axis"
                        f" against {tolerance} px")
    ratios.append(_fraction(reticle_error, tolerance))
    ratios.append(_fraction(residual, RAY_RESIDUAL_M))
    confidence = _confidence(failures, ratios)
    union = _union(target_mark.bbox, reticle_mark.bbox)
    rows = (
        _row(number, union, "ray_hit_distance_m", distance, 0.0),
        _row(number, union, "ray_miss_m", miss, question.radius),
        _row(number, union, "aim_error_deg", angle, question.angle_deg),
        _row(number, target_mark.bbox, "target_mark_px", target_mark.count,
             float(MIN_MARK_PX)),
        _row(number, reticle_mark.bbox, "reticle_mark_px", reticle_mark.count,
             float(MIN_MARK_PX)),
        _row(number, union, "reticle_target_offset_px", offset, tolerance),
        _row(number, target_mark.bbox, "target_centre_error_px", target_error, tolerance),
        _row(number, reticle_mark.bbox, "reticle_centre_error_px", reticle_error, tolerance),
        _row(number, union, "projection_ray_residual_m", residual, RAY_RESIDUAL_M),
    )
    crosses = (
        _cross(f"eye_axis_{side}@f{number}", axis_px, reticle_mark.centroid, reticle_error,
               tolerance),
        _cross(f"target_centre_{view_name}@f{number}", target_px, target_mark.centroid,
               target_error, tolerance),
    )
    if failures:
        note = (f"frame {number} shows {_join(failures)}, with the observed reticle at"
                f" ({reticle_mark.centroid[0]:.6f}, {reticle_mark.centroid[1]:.6f}) and the"
                f" observed target at ({target_mark.centroid[0]:.6f},"
                f" {target_mark.centroid[1]:.6f})")
        return _Frame(number, "fail", rows, crosses, confidence, note)
    note = (f"frame {number} first hits at {distance:.6f} m with a {angle:.6f} deg aim error and"
            f" the reticle {offset:.6f} px from the target, within {question.angle_deg} deg and"
            f" {tolerance} px")
    return _Frame(number, "pass", rows, crosses, confidence, note)


def _refused(number, bbox, reason):
    """Return an `unknown` frame that cites the region it had to observe."""
    row = _row(number, bbox, "roi_px", _area(bbox), 1.0)
    return _Frame(number, "unknown", (row,), (), 0.0, reason)


def _roi(width, height, points, tolerance):
    """Return the half-open crop-local window a frame was observed in."""
    if not points:
        return (0, 0, width, height)
    pad = ROI_MARGIN_PX + int(ceil(tolerance))
    x0 = max(0, min(int(point[0]) for point in points) - pad)
    y0 = max(0, min(int(point[1]) for point in points) - pad)
    x1 = min(width, max(int(point[0]) for point in points) + pad + 1)
    y1 = min(height, max(int(point[1]) for point in points) + pad + 1)
    return (x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))


def _absent_result(question_id, first_frame, absence):
    """Return the `unknown` row for a question refused before observation."""
    number, width, height = (0, 0, 0) if first_frame is None else first_frame
    bbox = (0, 0, width, height)
    row = _row(number, bbox, "roi_px", _area(bbox), 1.0)
    return _result(question_id, "unknown", 0.0, (row,), (),
                   f"{absence}; the question was refused before any observation")


def _eye_fact(facts, number, side):
    """Return `(position_m, axis_world)` for one eye, or None when the facts lack it."""
    if isinstance(facts, (str, bytes, bytearray)) or not hasattr(facts, "__getitem__"):
        raise ValueError("facts must be keyed by one-based frame number")
    try:
        record = facts[number]
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(record, Mapping):
        return None
    eyes = record.get("eyes")
    if not isinstance(eyes, Mapping):
        return None
    eye = eyes.get(side)
    if not isinstance(eye, Mapping):
        return None
    position = _triple(eye.get("position_m"))
    axis = _triple(eye.get("axis_world"))
    if position is None or axis is None or _unit(axis) is None:
        return None
    return position, axis


def _eye_camera(view, number, view_name):
    """Return the calibrated eye view, or `(None, refusal)` when it states no pose."""
    if not callable(view):
        raise ValueError("view must be callable as view(frame_number, view_name)")
    camera = view(number, view_name)
    if camera is None:
        return None, (f"calibration AUSENTE: view({number}, '{view_name}') is unresolved"
                      f" (no calibrated view)")
    if getattr(camera, "status", None) == "unresolved":
        return None, (f"calibration AUSENTE: view({number}, '{view_name}') is unresolved"
                      f" ({getattr(camera, 'reason', 'no calibrated view')})")
    return camera, None


def _gate(camera, width, height, number, view_name):
    """Return a refusal when the recorded gate is not the raster the caller supplied."""
    raster = getattr(camera, "raster", None)
    extent = getattr(raster, "extent", None)
    if extent is None:
        return (f"calibration AUSENTE: view({number}, '{view_name}') declares no raster gate, so"
                f" its pixels cannot be bound to the {width}x{height} frame")
    try:
        declared = (int(extent[0]), int(extent[1]))
    except (TypeError, ValueError, IndexError):
        return (f"calibration AUSENTE: view({number}, '{view_name}') declares a malformed raster"
                f" gate")
    if declared != (width, height):
        return (f"calibration inconsistent: view({number}, '{view_name}') reports pixels in a"
                f" {declared[0]}x{declared[1]} gate but the frame is {width}x{height}")
    return None


def _pose(camera):
    """Return `(origin, unit forward)` from a view pose, or None when it states none."""
    rows = _rows(getattr(camera, "world_from_camera", None))
    if rows is None:
        return None
    origin = (rows[0][3], rows[1][3], rows[2][3])
    forward = _unit((-rows[0][2], -rows[1][2], -rows[2][2]))
    if forward is None or not all(map(isfinite, origin)):
        return None
    return origin, forward


def _rows(matrix):
    """Return four rows of four floats from a flat or nested row-major pose."""
    if matrix is None:
        return None
    try:
        flat = list(matrix)
    except TypeError:
        return None
    if len(flat) == 16:
        try:
            values = [float(item) for item in flat]
        except (TypeError, ValueError):
            return None
        return [tuple(values[row * 4 + column] for column in range(4)) for row in range(4)]
    if len(flat) == 4:
        rows = []
        for row in flat:
            point = _triple4(row)
            if point is None:
                return None
            rows.append(point)
        return rows
    return None


def _triple4(value):
    """Return four floats from one row of a pose."""
    if isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 4:
        return None
    try:
        return tuple(float(item) for item in items)
    except (TypeError, ValueError):
        return None


def _project(camera, world, label, number, view_name, question):
    """Return `(crop-local pixel, None)` or `(None, refusal)` from the frozen 3-tuple."""
    project = getattr(camera, "project", None)
    if not callable(project):
        return None, (f"calibration AUSENTE: view({number}, '{view_name}') offers no"
                      f" project(world) returning (pixel, depth_m, status)")
    result = project(world)
    unpacked = _projection(result)
    if unpacked is None:
        return None, (f"calibration AUSENTE: the {label} of frame {number} came back as"
                      f" {type(result).__name__}, not the frozen (pixel, depth_m, status) tuple")
    pixel, depth, status = unpacked
    if status != IN_FRAME or pixel is None:
        return None, (f"extent AUSENTE: the {label} of frame {number} is {status} in the eye POV,"
                      f" so it has no extent to observe")
    if depth is None or not isfinite(depth):
        return None, (f"extent AUSENTE: the {label} of frame {number} has a non-finite depth")
    return pixel, None


def _projection(result):
    """Return `(pixel | None, depth, status)` from the frozen projection tuple."""
    if isinstance(result, (str, bytes)) or not isinstance(result, Sequence) or len(result) != 3:
        return None
    pixel, depth, status = result
    if pixel is None:
        point = None
    else:
        point = _pair(pixel)
        if point is None:
            return None
    if depth is None:
        metre = None
    else:
        try:
            metre = float(depth)
        except (TypeError, ValueError):
            return None
    return point, metre, status


def _ray(camera, pixel, number, view_name):
    """Return `(origin, unit direction)` or the refusal literal for the ray pair."""
    ray = getattr(camera, "ray", None)
    if not callable(ray):
        return (f"calibration AUSENTE: view({number}, '{view_name}') offers no ray(pixel)"
                f" returning (origin, direction)")
    result = ray(pixel)
    if isinstance(result, (str, bytes)) or not isinstance(result, Sequence) or len(result) != 2:
        return (f"calibration AUSENTE: view({number}, '{view_name}') returned no ray pair at"
                f" ({pixel[0]:.6f}, {pixel[1]:.6f})")
    origin = _triple(result[0])
    direction = _triple(result[1])
    if origin is None:
        return (f"calibration AUSENTE: the {view_name} ray origin of frame {number} is not three"
                f" finite numbers")
    unit = _unit(direction) if direction is not None else None
    if unit is None:
        return (f"calibration AUSENTE: the {view_name} ray direction of frame {number} has no"
                f" direction")
    return origin, unit


def _marks(rgb, question):
    """Return `(target_mark, reticle_mark)`, refusing any ambiguous tag."""
    target = _mark(rgb, question.target_rgb)
    if target is None:
        return None, (f"marks AUSENTE: target_rgb {question.target_rgb} tags no single component"
                      f" of at least {MIN_MARK_PX} px")
    reticle = _mark(rgb, question.reticle_rgb)
    if reticle is None:
        return None, (f"marks AUSENTE: reticle_rgb {question.reticle_rgb} tags no single"
                      f" component of at least {MIN_MARK_PX} px")
    return (target, reticle), None


def _mark(rgb, tag):
    """Measure one tag: its pixel count, pixel-centre centroid and half-open bbox."""
    mask = np.all(rgb == np.asarray(tag, dtype=np.uint8), axis=2)
    if int(mask.sum()) < MIN_MARK_PX:
        return None
    blobs = _components(mask)
    if len(blobs) != 1:
        return None
    blob = blobs[0]
    rows = [row for row, _ in blob]
    columns = [column for _, column in blob]
    return _Mark(len(blob), (sum(columns) / len(blob) + 0.5, sum(rows) / len(blob) + 0.5),
                 (min(columns), min(rows), max(columns) + 1, max(rows) + 1))


def _components(mask):
    """Return the 8-connected components of a boolean mask as coordinate lists."""
    rows, columns = np.nonzero(mask)
    remaining = set(zip(rows.tolist(), columns.tolist()))
    blobs = []
    while remaining:
        seed = remaining.pop()
        stack = [seed]
        blob = [seed]
        while stack:
            row, column = stack.pop()
            for d_row in (-1, 0, 1):
                for d_column in (-1, 0, 1):
                    if not d_row and not d_column:
                        continue
                    neighbour = (row + d_row, column + d_column)
                    if neighbour in remaining:
                        remaining.discard(neighbour)
                        stack.append(neighbour)
                        blob.append(neighbour)
        blobs.append(blob)
    return blobs


def _forward_hit(origin, direction, centre, radius):
    """Return the entry distance along the ray, or None when there is no forward hit.

    A miss is `None`, never a signed number.  A ray whose origin already lies
    inside the extent enters it at zero distance, so a negative entry distance
    would be indistinguishable from a `-1.0` sentinel and any `distance < 0` test
    would report a geometrically certain hit as a miss.
    """
    offset = _sub(centre, origin)
    along = _dot(offset, direction)
    miss = _miss_distance(centre, (origin, direction))
    if along < 0.0 or miss > radius:
        return None
    entry = along - sqrt(max(0.0, radius * radius - miss * miss))
    return entry if entry > 0.0 else 0.0


def _miss_distance(centre, ray):
    """Return the perpendicular distance from a world point to a ray."""
    origin, direction = ray
    offset = _sub(centre, origin)
    along = _dot(offset, direction)
    squared = _dot(offset, offset) - along * along
    return sqrt(max(0.0, squared))


def _unit(vector):
    """Return the unit vector, or None when the input cannot be normalised."""
    if vector is None or not all(map(isfinite, vector)):
        return None
    length = _length(vector)
    if length <= 1e-12:
        return None
    return tuple(item / length for item in vector)


def _triple(value):
    """Return a finite 3-vector from untrusted data, or None."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    try:
        point = tuple(float(item) for item in items)
    except (TypeError, ValueError):
        return None
    return point if all(map(isfinite, point)) else None


def _pair(value):
    """Return a finite 2-vector from untrusted data, or None."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    try:
        point = tuple(float(item) for item in items)
    except (TypeError, ValueError):
        return None
    return point if all(map(isfinite, point)) else None


def _sub(left, right):
    """Return `left - right` for two 3-vectors."""
    return tuple(left[index] - right[index] for index in range(3))


def _dot(left, right):
    """Return the dot product of two 3-vectors."""
    return sum(left[index] * right[index] for index in range(3))


def _length(vector):
    """Return the Euclidean length of a 3-vector."""
    return sqrt(sum(item * item for item in vector))


def _distance(left, right):
    """Return the Euclidean distance between two world points, in metres."""
    return _length(tuple(left[index] - right[index] for index in range(3)))


def _gap(left, right):
    """Return the Euclidean distance between two crop-local pixels, in pixels."""
    return sqrt((left[0] - right[0]) ** 2 + (left[1] - right[1]) ** 2)


def _angle_between(left, right):
    """Return the angle between two finite non-zero vectors, in degrees."""
    cosine = _dot(left, right) / (_length(left) * _length(right))
    return degrees(acos(max(-1.0, min(1.0, cosine))))


def _fraction(value, limit):
    """Return the residual over its limit, with no positive headroom at a zero limit."""
    if value <= 0.0:
        return 0.0
    return float("inf") if limit <= 0.0 else value / limit


def _confidence(failures, ratios):
    """Confidence in the verdict: headroom for a pass, excess for a fail."""
    violations = [ratio for ratio in ratios if ratio > 1.0]
    if failures:
        worst = min(violations) if violations else 2.0
        return _round(max(0.0, min(1.0, worst - 1.0)))
    return _round(max(0.0, min(1.0, 1.0 - max(ratios))))


def _union(left, right):
    """Return the half-open bbox covering both inputs."""
    return (min(left[0], right[0]), min(left[1], right[1]), max(left[2], right[2]),
            max(left[3], right[3]))


def _area(bbox):
    """Return the pixel area of a half-open bbox."""
    return float(max(0, bbox[2] - bbox[0]) * max(0, bbox[3] - bbox[1]))


def _round(value):
    """Round a reported quantity, normalising negative zero for a stable receipt."""
    rounded = round(float(value), 6)
    return rounded if rounded else 0.0


def _join(clauses):
    """Join failure clauses into one English list."""
    if len(clauses) == 1:
        return clauses[0]
    return ", ".join(clauses[:-1]) + " and " + clauses[-1]


def _row(frame, bbox, metric, value, threshold):
    """Return one `rea.review.result.v0` evidence row."""
    return {"frame": frame, "bbox": [int(item) for item in bbox], "metric": metric,
            "value": _round(value), "threshold": _round(threshold), "image": ""}


def _cross(fact, projected, observed, error, tolerance):
    """Return one `rea.review.result.v0` facts crosscheck row."""
    return {"fact": fact, "projected_px": [_round(projected[0]), _round(projected[1])],
            "observed_px": [_round(observed[0]), _round(observed[1])],
            "error_px": _round(error), "tolerance_px": _round(tolerance)}


def _result(question_id, verdict, confidence, evidence, crosscheck, reason):
    """Return the exact six-key result row the review contract requires."""
    return {"id": question_id, "verdict": verdict, "confidence": _round(confidence),
            "evidence": list(evidence), "facts_crosscheck": list(crosscheck), "reason": reason}


def _reason(question, observed, verdict):
    """Return one sentence naming the decisive numbers, with no unexplained score."""
    side = question.eye_side
    name = question.name
    if verdict == "fail":
        decisive = max((item for item in observed if item.verdict == "fail"),
                       key=lambda item: item.confidence)
        return f"the {side} eye gaze check for {name} failed: {decisive.note}"
    if verdict == "pass":
        binding = min(observed, key=lambda item: item.confidence)
        return f"the {side} eye axis stands on {name}: {binding.note}"
    skipped = [item for item in observed if item.verdict == "unknown"]
    note = skipped[0].note if skipped else "no frame was supplied for observation"
    return f"no frame decided whether the {side} eye axis stands on {name}: {note}"
