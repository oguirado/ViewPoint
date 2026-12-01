# SPDX-License-Identifier: AGPL-3.0-only
"""Answer `gaze_on_target` from shot pixels and the caller's calibrated eye view.

The claim is "the eye-POV ray hits the named target".  It is decided from two
independent inputs, and both must agree:

* geometric half -- the calibrated axial ray of `facts[n]['eyes'][side]`, whose
  origin is `position_m + 0.007 * axis_world` (the cited 7 mm nodal offset) and
  whose direction is `axis_world`, must hit the named sphere forward.
* pixel half -- in `view(n, 'shot')` the target centre and the sightline at the
  target's depth are projected, and the two tagged centroids are measured
  independently from the shot RGB.

`eyes[side]['aim_error_deg']` is deliberately never read: it is computed against
the take's own cap, so a scene that rotates the eye toward a decoy can leave it
honest and useless.  The angle is recomputed from `axis_world` instead.

`params['centre_m']` and `params['radius_m']` are the only source of the target:
the per-frame facts carry no `targets` map, and inventing one would be a guess.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import acos, ceil, degrees, hypot, isfinite, sqrt

import numpy as np

#: Nodal point offset along the eye axis, in metres [CITED: view-u2/view.py:16-23].
NODAL_OFFSET_M = 0.007
#: Smallest mark that can carry a centroid without a rasterisation bias dominating.
MIN_MARK_PX = 4
#: The contract's [TARGET] fixture values, used when the question states none.
DEFAULT_TOLERANCE_PX = 2.0
DEFAULT_ANGLE_DEG = 1.0
#: Observation window kept around a projected point when no mark is measured.
ROI_MARGIN_PX = 8
#: Projection status that means the point is inside the half-open delivery crop.
IN_FRAME = "in_frame"
#: Calibrated eye view name per `params['eye_side']`.
EYE_VIEWS = {"Right": "eye_right", "Left": "eye_left"}
#: Largest accepted disagreement between the eye view pose and the eye facts.
VIEW_AXIS_TOLERANCE_M = 0.001
#: The one literal a parked live path is refused with [CITED: segment/fixture_scope.py:12].
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
#: The only seat this detector answers: supplied frames and the caller's calibration.
OFFLINE_SEAT = "shot_pixels_and_facts"

RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")


@dataclass(frozen=True)
class _Question:
    """A validated `gaze_on_target` question."""

    id: str
    eye_side: str
    target_name: str
    centre: tuple
    radius: float
    reticle_rgb: tuple
    target_rgb: tuple
    tolerance_px: float
    angle_deg: float


@dataclass(frozen=True)
class _Mark:
    """One tagged centroid, measured from the shot pixels alone."""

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

    `frames` yields at least one `(one-based n, RGB uint8 HxWx3)` pair with
    strictly increasing indices. `facts` is keyed by that same one-based `n`.
    `view(n, name)` returns the calibrated view
    for `name` in `{'shot', 'eye_right', 'eye_left'}`: an object carrying a
    `world_from_camera` pose and, for the shot view, `project(world_point)`
    returning `pixel`, `depth_m` and `status`.  `params` carries `id`,
    `eye_side`, `target_name`, `centre_m`, `radius_m`, `reticle_rgb`,
    `target_rgb` and the echoed `tolerance_px` / `angle_deg`.

    Malformed protocol use raises `ValueError`.  An absent input datum is not a
    crash: it returns `unknown`, because a question that cannot be observed is
    never silently a pass.
    """
    question_id = _question_id(params)
    pairs = _frames(frames)
    question, absence = _question(params)
    if question is None:
        return _absent_result(question_id, pairs, absence)
    observed = [_frame(number, rgb, facts, view, question) for number, rgb in pairs]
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

    `gaze_on_target` is decided from the supplied shot frames and the caller's
    calibration alone.  No live capture, capsule session, network read or
    perception seat exists in this unit, so a request that needs one is refused
    by literal rather than answered with a fabricated verdict.
    """
    if type(seat) is not str or not seat:
        raise ValueError("seat must be a non-empty string")
    if seat == OFFLINE_SEAT and level == "quick":
        return None
    return {"seat": seat, "literal": LIVE_PARKED}


def _absent_result(question_id, pairs, absence):
    """Return the `unknown` row for a question whose target data is absent."""
    number, rgb = pairs[0]
    roi = (0, 0, rgb.shape[1], rgb.shape[0])
    row = _row(number, roi, "roi_px", _area(roi), 1.0)
    return _result(question_id, "unknown", 0.0, (row,), (),
                   f"{absence}; the question was refused before any observation")


def _question_id(params):
    """Return the question id the result must echo, refusing a malformed one."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    question_id = params.get("id")
    if type(question_id) is not str or not question_id:
        raise ValueError("params['id'] must be a non-empty string")
    return question_id


def _question(params):
    """Return `(_Question, None)`, or `(None, absence)` for an absent input datum."""
    eye_side = params.get("eye_side")
    if eye_side is None:
        return None, "eye_side AUSENTE, so no calibrated eye view can be selected"
    if eye_side not in EYE_VIEWS:
        raise ValueError("params['eye_side'] must be 'Right' or 'Left'")
    tolerance = _number(params, "tolerance_px", DEFAULT_TOLERANCE_PX)
    angle = _number(params, "angle_deg", DEFAULT_ANGLE_DEG)
    target_name = params.get("target_name")
    if target_name is None or target_name == "":
        return None, "target_name AUSENTE, so no named sphere identifies the target"
    if type(target_name) is not str:
        raise ValueError("params['target_name'] must be a string")
    centre = _optional_vector(params, "centre_m")
    radius = params.get("radius_m")
    if centre is None or radius is None:
        return None, "centre_m / radius_m AUSENTE, so the named target has no extent"
    radius = _positive(radius, "radius_m")
    reticle = _optional_rgb(params, "reticle_rgb")
    target = _optional_rgb(params, "target_rgb")
    if reticle is None or target is None:
        return None, "reticle_rgb / target_rgb AUSENTE, so the marks cannot be separated"
    if reticle == target:
        return None, "reticle_rgb equals target_rgb, so the two marks are ambiguous"
    return _Question(params["id"], eye_side, target_name, centre, radius, reticle, target,
                     tolerance, angle), None


def _number(params, key, default):
    """Return a finite positive float from `params`, or `default` when absent."""
    value = params.get(key)
    if value is None:
        return default
    if type(value) is bool or not isinstance(value, (int, float)):
        raise ValueError(f"params['{key}'] must be a number")
    value = float(value)
    if not isfinite(value) or value <= 0:
        raise ValueError(f"params['{key}'] must be finite and positive")
    return value


def _positive(value, key):
    """Return a finite positive float for a required numeric parameter."""
    if type(value) is bool or not isinstance(value, (int, float)) or not isfinite(float(value)):
        raise ValueError(f"params['{key}'] must be a finite number")
    value = float(value)
    if value <= 0:
        raise ValueError(f"params['{key}'] must be positive")
    return value


def _optional_vector(params, key):
    """Return a 3-vector from `params`, None when absent, ValueError when malformed."""
    value = params.get(key)
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 3:
        raise ValueError(f"params['{key}'] must be three numbers")
    if any(type(item) is bool or not isinstance(item, (int, float)) for item in value):
        raise ValueError(f"params['{key}'] must be three numbers")
    vector = tuple(float(item) for item in value)
    if not all(map(isfinite, vector)):
        raise ValueError(f"params['{key}'] must be finite")
    return vector


def _optional_rgb(params, key):
    """Return an RGB triple from `params`, None when absent, ValueError when malformed."""
    value = params.get(key)
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 3:
        raise ValueError(f"params['{key}'] must be three channel values")
    if any(type(item) is not int or not 0 <= item <= 255 for item in value):
        raise ValueError(f"params['{key}'] must be three integers in 0..255")
    return tuple(value)


def _frames(frames):
    """Validate a nonempty sample with strictly increasing frame indices."""
    pairs = []
    for item in frames:
        if isinstance(item, (str, bytes)) or not isinstance(item, Sequence) or len(item) != 2:
            raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
        number, rgb = item
        if type(number) is not int or number < 1:
            raise ValueError("frame numbers are one-based integers")
        if pairs and number <= pairs[-1][0]:
            raise ValueError("frame numbers must be strictly increasing")
        array = np.asarray(rgb)
        if array.dtype != np.uint8:
            raise ValueError("frames must be uint8: a float raster would be a different oracle")
        if array.ndim != 3 or array.shape[2] != 3 or 0 in array.shape[:2]:
            raise ValueError("frames must be HxWx3 with positive extent")
        pairs.append((number, array))
    if not pairs:
        raise ValueError("at least one frame is required for observation")
    return pairs


def _frame(number, rgb, facts, view, question):
    """Decide one frame, returning `unknown` for every absent or ambiguous input."""
    eye = _eye_fact(facts, number, question.eye_side)
    if eye is None:
        return _refused(number, rgb, question,
                        f"calibration AUSENTE: the facts of frame {number} carry no"
                        f" eyes[{question.eye_side}].position_m/axis_world")
    position, axis = eye
    origin = tuple(position[index] + NODAL_OFFSET_M * axis[index] for index in range(3))
    direction = _unit(axis)
    camera, refusal = _eye_camera(view, number, question.eye_side)
    if refusal is not None:
        return _refused(number, rgb, question, refusal)
    if not _agrees(camera, origin, direction, question):
        return _refused(number, rgb, question,
                        f"calibration inconsistent: view({number},"
                        f" '{EYE_VIEWS[question.eye_side]}') disagrees with the eye facts of frame"
                        f" {number} beyond {question.angle_deg} deg and"
                        f" {VIEW_AXIS_TOLERANCE_M} m")
    shot, refusal = _shot_camera(view, number)
    if refusal is not None:
        return _refused(number, rgb, question, refusal)
    extent = (rgb.shape[1], rgb.shape[0])
    calibrated_extent = _shot_extent(shot)
    if calibrated_extent is not None and calibrated_extent != extent:
        return _refused(number, rgb, question,
                        f"calibration inconsistent: the shot raster {calibrated_extent} and"
                        f" delivered RGB extent {extent} differ for frame {number}")
    centre_px, depth, refusal = _project(shot, question.centre, "target centre", number, extent)
    if refusal is not None:
        return _refused(number, rgb, question, refusal)
    reticle_px, refusal = _sightline_pixel(shot, origin, direction, depth, number, extent)
    if refusal is not None:
        return _refused(number, rgb, question, refusal, (centre_px,))
    marks, refusal = _marks(rgb, question)
    if refusal is not None:
        return _refused(number, rgb, question, refusal, (centre_px, reticle_px))
    target_mark, reticle_mark = marks
    target_error = hypot(target_mark.centroid[0] - centre_px[0],
                         target_mark.centroid[1] - centre_px[1])
    reticle_error = hypot(reticle_mark.centroid[0] - reticle_px[0],
                          reticle_mark.centroid[1] - reticle_px[1])
    offset = hypot(target_mark.centroid[0] - reticle_mark.centroid[0],
                   target_mark.centroid[1] - reticle_mark.centroid[1])
    span = _ray_sphere(origin, direction, question.centre, question.radius)
    angle = _angle_deg(direction, question.centre, origin)
    if angle is None:
        return _refused(number, rgb, question,
                        f"extent AUSENTE: the eye origin of frame {number} coincides with the"
                        f" target centre, so no sightline has a direction",
                        (centre_px, reticle_px))
    tolerance = question.tolerance_px
    ratios = [angle / question.angle_deg, offset / tolerance, target_error / tolerance,
              reticle_error / tolerance]
    failures = []
    if span <= 0.0:
        failures.append(f"the axial ray misses the named sphere (first-hit distance {span:.6f} m)")
        ratios.append(2.0)
    if angle > question.angle_deg:
        failures.append(f"the recomputed aim error is {angle:.6f} deg against"
                        f" {question.angle_deg} deg")
    if offset > tolerance:
        failures.append(f"the observed reticle sits {offset:.6f} px from the observed target"
                        f" against {tolerance} px")
    if target_error > tolerance:
        failures.append(f"the projected centre is {target_error:.6f} px from the observed target"
                        f" against {tolerance} px")
    if reticle_error > tolerance:
        failures.append(f"the projected sightline is {reticle_error:.6f} px from the observed"
                        f" reticle against {tolerance} px")
    if failures:
        violations = [ratio for ratio in ratios if ratio > 1.0]
        confidence = min(1.0, min(violations) - 1.0)
    else:
        confidence = min(1.0, 1.0 - max(ratios))
    union = _union(target_mark.bbox, reticle_mark.bbox)
    rows = (
        _row(number, union, "ray_hit_distance_m", span, 0.0),
        _row(number, union, "aim_error_deg", angle, question.angle_deg),
        _row(number, target_mark.bbox, "target_mark_px", target_mark.count, float(MIN_MARK_PX)),
        _row(number, reticle_mark.bbox, "reticle_mark_px", reticle_mark.count, float(MIN_MARK_PX)),
        _row(number, union, "reticle_target_offset_px", offset, tolerance),
        _row(number, target_mark.bbox, "target_centre_error_px", target_error, tolerance),
        _row(number, reticle_mark.bbox, "reticle_centre_error_px", reticle_error, tolerance),
    )
    crosses = (
        _cross(f"target_centre_shot@f{number}", centre_px, target_mark.centroid, target_error,
               tolerance),
        _cross(f"eye_axis_{question.eye_side}@target_depth@f{number}", reticle_px,
               reticle_mark.centroid, reticle_error, tolerance),
    )
    if failures:
        note = f"frame {number} shows {_join(failures)}"
    else:
        note = (f"frame {number} reports the first hit at {span:.6f} m, a recomputed aim error of"
                f" {angle:.6f} deg and the reticle {offset:.6f} px from the target")
    return _Frame(number, "fail" if failures else "pass", rows, crosses,
                  _round(confidence), note)


def _refused(number, rgb, question, reason, projected=None):
    """Return an `unknown` frame that cites the region of interest it had to observe."""
    roi = _roi(rgb.shape[1], rgb.shape[0], tuple(projected or ()), question.tolerance_px)
    return _Frame(number, "unknown", (_row(number, roi, "roi_px", _area(roi), 1.0),), (), 0.0,
                  reason)


def _roi(width, height, points, tolerance):
    """Pad validated crop-local pixels, or cite the full delivered frame."""
    if not points:
        return (0, 0, width, height)
    pad = ROI_MARGIN_PX + int(ceil(tolerance))
    x0 = max(0, min(int(point[0]) for point in points) - pad)
    y0 = max(0, min(int(point[1]) for point in points) - pad)
    x1 = min(width, max(int(point[0]) for point in points) + pad + 1)
    y1 = min(height, max(int(point[1]) for point in points) + pad + 1)
    return (x0, y0, x1, y1)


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
    position = _vector(eye.get("position_m"))
    axis = _vector(eye.get("axis_world"))
    if position is None or axis is None or _length(axis) <= 1e-9:
        return None
    return position, axis


def _vector(value):
    """Return a finite 3-vector from untrusted facts, or None."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 3:
        return None
    if any(type(item) is bool or not isinstance(item, (int, float)) for item in value):
        return None
    vector = tuple(float(item) for item in value)
    return vector if all(map(isfinite, vector)) else None


def _eye_camera(view, number, side):
    """Return the calibrated eye view, or `(None, refusal)` when it states no pose."""
    name = EYE_VIEWS[side]
    camera, reason = _resolve(view, number, name)
    if camera is None:
        return None, f"calibration AUSENTE: view({number}, '{name}') is unresolved ({reason})"
    if _pose(camera) is None:
        return None, (f"calibration AUSENTE: view({number}, '{name}') states no"
                      f" world_from_camera pose")
    return camera, None


def _shot_camera(view, number):
    """Return the calibrated shot view, or `(None, refusal)` when it cannot project."""
    camera, reason = _resolve(view, number, "shot")
    if camera is None or not callable(getattr(camera, "project", None)):
        return None, f"calibration AUSENTE: view({number}, 'shot') is unresolved ({reason})"
    return camera, None


def _shot_extent(shot):
    """Read the declared size of a recorded raster, view-u2 raster or fixture."""
    raster = getattr(shot, "raster", None)
    if raster is None:
        return getattr(shot, "size", None)
    extent = getattr(raster, "extent", None)
    return extent if extent is not None else getattr(raster, "size", None)


def _resolve(view, number, name):
    """Resolve `view(n, name)` and separate an unresolved view from a resolved one."""
    if not callable(view):
        raise ValueError("view must be callable as view(frame_number, view_name)")
    camera = view(number, name)
    if camera is None:
        return None, "no calibrated view"
    if getattr(camera, "status", None) == "unresolved":
        return None, str(getattr(camera, "reason", "no calibrated view"))
    return camera, None


def _pose(camera):
    """Return `(origin, unit_axis)` from a view pose, or None when the view states none."""
    rows = _rows(getattr(camera, "world_from_camera", None))
    if rows is not None:
        axis = _unit((-rows[0][2], -rows[1][2], -rows[2][2]))
        origin = (rows[0][3], rows[1][3], rows[2][3])
        if axis is not None and all(map(isfinite, origin)):
            return origin, axis
    origin = _vector(getattr(camera, "origin_m", None))
    axis = _vector(getattr(camera, "axis_world", None))
    if origin is not None and axis is not None:
        unit = _unit(axis)
        if unit is not None:
            return origin, unit
    return None


def _rows(matrix):
    """Return four rows of four floats from a flat or nested row-major pose."""
    if matrix is None:
        return None
    try:
        flat = list(matrix)
    except TypeError:
        return None
    if len(flat) == 16 and all(_is_number(item) for item in flat):
        return [tuple(float(flat[row * 4 + column]) for column in range(4)) for row in range(4)]
    if len(flat) == 4:
        rows = []
        for row in flat:
            try:
                values = list(row)
            except TypeError:
                return None
            if len(values) != 4 or not all(_is_number(item) for item in values):
                return None
            rows.append(tuple(float(item) for item in values))
        return rows
    return None


def _is_number(value):
    """Return whether a value is a real number rather than a bool or a sequence."""
    return type(value) is not bool and isinstance(value, (int, float))


def _agrees(camera, origin, direction, question):
    """Require the calibrated eye pose to agree with the eye facts it is checked against."""
    pose = _pose(camera)
    if pose is None:
        return False
    camera_origin, camera_axis = pose
    angle = _angle_between(direction, camera_axis)
    if angle is None or angle > question.angle_deg:
        return False
    return _length(tuple(camera_origin[index] - origin[index] for index in range(3))) \
        <= VIEW_AXIS_TOLERANCE_M


def _project(shot, point, label, number, extent):
    """Project a world point and verify that the delivered frame contains the pixel."""
    try:
        projection = shot.project(point)
    except TypeError:
        return None, None, (f"calibration AUSENTE: view({number}, 'shot') cannot project the"
                            f" {label}")
    pixel, depth, status = projection
    if status != IN_FRAME or pixel is None or len(tuple(pixel)) != 2:
        return None, None, (f"extent AUSENTE: the {label} of frame {number} is {status} in the"
                            f" shot view, so it has no extent to observe")
    pixel = (float(pixel[0]), float(pixel[1]))
    if not all(map(isfinite, pixel)) or depth is None or not isfinite(float(depth)):
        return None, None, (f"extent AUSENTE: the {label} of frame {number} has a non-finite"
                            f" projection")
    width, height = extent
    if not (0 <= pixel[0] < width and 0 <= pixel[1] < height):
        return None, None, (f"extent AUSENTE: the {label} of frame {number} projects outside"
                            f" the delivered RGB extent {extent}")
    return pixel, float(depth), None


def _sightline_pixel(shot, origin, direction, depth, number, extent):
    """Project the forward ray's intersection with the shot's target-depth plane."""
    base, refusal = _depth(shot, origin, "eye origin", number)
    if refusal is not None:
        return None, refusal
    probe = tuple(origin[index] + direction[index] for index in range(3))
    ahead, refusal = _depth(shot, probe, "eye sightline direction", number)
    if refusal is not None:
        return None, refusal
    rate = ahead - base
    if abs(rate) < 1e-9:
        return None, (f"extent AUSENTE: the eye sightline of frame {number} runs parallel to the"
                      f" shot image plane, so it has no unique target depth")
    distance = (depth - base) / rate
    if not isfinite(distance) or distance < 0.0:
        return None, (f"extent AUSENTE: the target-depth plane of frame {number} has no forward"
                      f" intersection with the eye ray")
    point = tuple(origin[index] + distance * direction[index] for index in range(3))
    pixel, _, refusal = _project(shot, point, "eye sightline at target depth", number, extent)
    if refusal is not None:
        return None, refusal
    return pixel, None


def _depth(shot, point, label, number):
    """Return the axial shot depth of a world point, whatever its crop status."""
    try:
        projection = shot.project(point)
    except TypeError:
        return None, f"calibration AUSENTE: view({number}, 'shot') cannot project the {label}"
    _, depth, _ = projection
    if depth is None or not isfinite(float(depth)):
        return None, f"extent AUSENTE: the {label} of frame {number} has no finite shot depth"
    return float(depth), None


def _marks(rgb, question):
    """Return `(target_mark, reticle_mark)`, refusing any ambiguous tag."""
    target = _mark(rgb, question.target_rgb)
    if target is None:
        return None, (f"marks AUSENTE: target_rgb {question.target_rgb} tags no single"
                      f" component of at least {MIN_MARK_PX} px")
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


def _ray_sphere(origin, direction, centre, radius):
    """Return the nearest strictly positive sphere intersection, or -1.0."""
    if not isfinite(radius) or not all(map(isfinite, origin + direction + tuple(centre))):
        return -1.0
    offset = tuple(centre[index] - origin[index] for index in range(3))
    b = sum(offset[index] * direction[index] for index in range(3))
    discriminant = b * b - (sum(item * item for item in offset) - radius * radius)
    if discriminant < 0.0:
        return -1.0
    root = sqrt(discriminant)
    entry_distance, exit_distance = b - root, b + root
    if entry_distance > 0.0:
        return entry_distance
    return exit_distance if exit_distance > 0.0 else -1.0


def _angle_deg(direction, centre, origin):
    """Return the recomputed aim error between the eye axis and the named centre, in degrees."""
    offset = tuple(centre[index] - origin[index] for index in range(3))
    length = _length(offset)
    if length <= 1e-12:
        return None
    return _angle_between(direction, tuple(item / length for item in offset))


def _angle_between(left, right):
    """Return the angle between two finite non-zero vectors, in degrees."""
    cosine = sum(left[index] * right[index] for index in range(3)) / (_length(left)
                                                                     * _length(right))
    return degrees(acos(max(-1.0, min(1.0, cosine))))


def _unit(vector):
    """Return the unit vector, or None when the input cannot be normalised."""
    if vector is None or not all(map(isfinite, vector)):
        return None
    length = _length(vector)
    if length <= 1e-12:
        return None
    return tuple(item / length for item in vector)


def _length(vector):
    """Return the Euclidean length of a 3-vector."""
    return sqrt(sum(item * item for item in vector))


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
    """Return the exact seven-key result row the review contract requires."""
    return {"id": question_id, "verdict": verdict, "confidence": confidence,
            "evidence": list(evidence), "facts_crosscheck": list(crosscheck), "reason": reason}


def _reason(question, observed, verdict):
    """Return one sentence naming the decisive numbers, with no unexplained score."""
    side = question.eye_side
    name = question.target_name
    if verdict == "fail":
        decisive = max((item for item in observed if item.verdict == "fail"),
                       key=lambda item: item.confidence)
        return f"the {side} axial ray does not stand on {name}: {decisive.note}"
    if verdict == "pass":
        binding = min(observed, key=lambda item: item.confidence)
        return (f"the {side} axial ray stands on {name}: {binding.note}, within"
                f" {question.angle_deg} deg and {question.tolerance_px} px")
    note = next(item.note for item in observed if item.verdict == "unknown")
    return f"no frame decided whether the {side} axial ray stands on {name}: {note}"
