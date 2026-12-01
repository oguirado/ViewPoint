# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic `eye_symmetry` review check for the quick level of `rea review`."""

# Contract of this check (draft `rea.review.result.v0`, kind `eye_symmetry`, marked [3D]).
#
# `evaluate(frames, facts, view, params)` receives ordered `(n, rgb)` pairs, one-based, where
# `rgb` is a uint8 HxWx3 raster. Posed measurements use `facts[n]`,
# `facts.mask(n, "eye-left"|"eye-right")` and the calibrated `view(n, "shot")`.
# The check reflects both lens landmarks across the posed sagittal plane. The distance
# between a reflected lens and its opposite landmark is measured in millimetres
# (`params["mirror_mm"]`). The larger distance between a projected reflection and the
# opposite eye's observed centroid is measured in pixels (`params["tolerance_px"]`).
# The recorded `facts.rest["eye_mirror_error_mm"]` is reported as baseline evidence.
#
# Coordinate conventions: `bbox` is half-open `[x0, y0, x1, y1]` and local to the crop this
# check inspects; the crop is the union of the two eye mask boxes clipped to the frame.  The
# six-key result carries no crop origin, so those boxes stay offsets inside the inspected
# region and cannot be turned into frame coordinates from the document alone; `projected_px`
# and `observed_px` in `facts_crosscheck` use the calibrated shot's full raster. With a
# delivery crop, both projections and centroids are measured locally and translated by
# the same crop origin for reporting. `image` is empty at this level.
#
# The area of each eye mask is a measurement floor, never part of the symmetry verdict: an
# equal-area pair with one eye 12 mm off the mirror still fails, which is the negative this
# kind must reject.
#
# A mask pass counts a pixel as covered when its value is non-zero.  The lane's eye mattes are
# L-mode 8-bit 0/255 that the lane itself binarises with `> 10` [CITED: view-u1b/media.py:305],
# the fixture index pass codes 0 as background and 1..4 as geometry [CITED: CTX_RV_fixtures.md
# section 4, plate_free], and `review/inputs/adapter.py` hands the decoded pass over undecoded
# as "raw 2-D integer pass values", so truthiness is the one rule that reads every encoding a
# caller can supply: bool, uint8 0/1 and 0/255, uint16 0/255, index 0/2 and float 0/255.
#
# The posed plane ladder: an explicit `sagittal_normal_world` in `face_axis` or in the frame
# facts, or `cross(head_forward_world, head_up_world)` from the posed frame. A neutral
# rest axis cannot establish the posed plane. Absent or degenerate geometry yields
# `unknown`.
#
# The fixture gate raises `Refused("LIVE_EXECUTION_PARKED")` before reading inputs.
# Fixture validation proceeds through params and limits, frame selection, raster, frame
# facts, posed plane, lens landmarks, calibrated shot and its raster, landmark projection,
# eye mask geometry, rest baseline, then the mask floor. An `unknown` cites the inspected
# region and preserves the millimetre residual when the pixel residual is unavailable.

import math
from collections.abc import Mapping, Sequence
from numbers import Real

KIND = "eye_symmetry"
VERDICTS = ("pass", "fail", "unknown")
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
EYE_SIDES = ("eye-left", "eye-right")
RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")

# The millimetre ceiling is `EYE_MIRROR_LIMIT_MM` [CITED: view-u1b/face_axis.py:14], whose lane
# measures 4.2e-05 mm against it at rest [CITED: view-u1b/rest-frame.json:40]; the pixel figure
# is new here [TARGET]; the mask floor is the house value [CITED: view-u1b/media.py:430].
DEFAULT_MIRROR_MM = 1.0
DEFAULT_TOLERANCE_PX = 1.0
DEFAULT_MIN_EYE_AREA_PX = 100.0

_EYE_FACT_KEYS = {"eye-left": ("Left", "left"), "eye-right": ("Right", "right")}
_VIEW_ERRORS = (KeyError, IndexError, LookupError, TypeError, ValueError, AttributeError)
_PROJECT_ERRORS = _VIEW_ERRORS + (RuntimeError, ArithmeticError)
_EPSILON = 1e-12


class Refused(RuntimeError):
    """The detector has no live admission gate."""


def _require_fixture(params):
    """Apply the fixture gate used by the posed review checks."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    if params.get("origin", "fixture") != "fixture":
        raise Refused(LIVE_PARKED)
    if any(key in params for key in ("media", "capture", "device", "live", "url",
                                     "stream", "session")):
        raise Refused(LIVE_PARKED)


def _vector3(value):
    """Return a finite 3-vector as floats, or None."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        return None
    if len(value) != 3:
        return None
    try:
        point = tuple(float(item) for item in value)
    except (TypeError, ValueError):
        return None
    return point if all(math.isfinite(item) for item in point) else None


def _vector2(value):
    """Return a finite 2-vector as floats, or None."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        return None
    if len(value) != 2:
        return None
    try:
        point = tuple(float(item) for item in value)
    except (TypeError, ValueError):
        return None
    return point if all(math.isfinite(item) for item in point) else None


def _first_vector3(source, *keys):
    """Return the first finite 3-vector stored under `keys` in a mapping."""
    if not isinstance(source, Mapping):
        return None
    for key in keys:
        point = _vector3(source.get(key))
        if point is not None:
            return point
    return None


def _subtract(left, right):
    return tuple(a - b for a, b in zip(left, right))


def _dot(left, right):
    return sum(a * b for a, b in zip(left, right))


def _cross(left, right):
    return (left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0])


def _unit(vector):
    """Return the unit vector, or None when the input is degenerate."""
    length = math.sqrt(_dot(vector, vector))
    if not math.isfinite(length) or length <= _EPSILON:
        return None
    return tuple(item / length for item in vector)


def _distance(left, right):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(left, right)))


def _reflect(point, origin, normal):
    """Mirror `point` across the plane through `origin` with unit `normal`."""
    offset = _dot(_subtract(point, origin), normal)
    return tuple(value - 2.0 * offset * axis for value, axis in zip(point, normal))


def _round(value):
    """Round a number for the result document, folding negative zero."""
    rounded = round(float(value), 6)
    return 0.0 if rounded == 0.0 else rounded


def _fraction(value, limit):
    """Residual over limit, with a zero limit meaning 'any residual fails'."""
    if value <= 0.0:
        return 0.0
    return math.inf if limit <= 0.0 else value / limit


def _confidence(verdict, mirror_mm, mirror_limit, px, px_limit):
    """Confidence in the verdict: headroom for a pass, excess for a fail, 0 when unknown."""
    if verdict == "unknown":
        return 0.0
    worst = max(_fraction(mirror_mm, mirror_limit), _fraction(px, px_limit))
    if worst == 0.0:
        return 1.0
    value = 1.0 - min(worst, 1.0) if verdict == "pass" else 1.0 - 1.0 / worst
    return _round(max(0.0, min(1.0, value)))


def _number(container, key, default):
    """Read a finite non-negative limit, refusing anything else."""
    value = container.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("params[%r] must be a number" % key)
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise ValueError("params[%r] must be finite and non-negative" % key)
    return number


def _limit(params, key, default):
    """Read one limit from the flat params, else from a nested question `params` block."""
    nested = params.get("params")
    for source in (params, nested if isinstance(nested, Mapping) else {}):
        if source.get(key) is not None:
            return _number(source, key, default)
    return default


def _question_id(params):
    """Return the question id as a non-empty string."""
    question = params.get("id")
    if type(question) is not str or not question:
        raise ValueError("params['id'] must be a non-empty string")
    return question


def _wanted_frame(params):
    """Return the requested frame number, or None for the first supplied pair."""
    requested = params.get("frames")
    if requested is None:
        return None
    if isinstance(requested, (str, bytes)) or not isinstance(requested, Sequence):
        raise ValueError("params['frames'] must be a sequence of frame numbers")
    if not requested:
        raise ValueError("params['frames'] is empty")
    number = requested[0]
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError("params['frames'] must hold one-based integer frame numbers")
    return number


def _pair(value):
    """Unpack one `(n, rgb)` pair, refusing a malformed stream."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 2:
        raise ValueError("frames must yield (frame number, RGB uint8 HxWx3) pairs")
    number, rgb = value
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError("frame numbers are one-based integers")
    return number, rgb


def _select(frames, wanted):
    """Return the requested pair, or `(wanted, None)` when the stream lacks it."""
    if frames is None:
        raise ValueError("frames must yield (frame number, RGB uint8 HxWx3) pairs")
    try:
        iterator = iter(frames)
    except TypeError:
        raise ValueError("frames must yield (frame number, RGB uint8 HxWx3) pairs")
    seen = 0
    for value in iterator:
        number, rgb = _pair(value)
        seen += 1
        if wanted is None or number == wanted:
            return number, rgb
    if wanted is not None:
        return wanted, None
    if not seen:
        raise ValueError("frames is empty")
    return wanted, None


def _raster(rgb):
    """Return `(height, width)` for a uint8 HxWx3 raster, refusing anything else."""
    dtype = getattr(rgb, "dtype", None)
    if dtype is not None:
        shape = getattr(rgb, "shape", ())
        if len(shape) != 3 or shape[2] != 3:
            raise ValueError("the frame must be a uint8 HxWx3 raster")
        if str(dtype) != "uint8":
            raise ValueError("the frame must be uint8, not %s" % dtype)
        height, width, _ = shape
        if height < 1 or width < 1:
            raise ValueError("the frame raster is empty")
        return height, width
    try:
        height = len(rgb)
        width = len(rgb[0]) if height else 0
    except (TypeError, IndexError, KeyError):
        raise ValueError("the frame must be a uint8 HxWx3 raster")
    if height < 1 or width < 1:
        raise ValueError("the frame raster is empty")
    for row in rgb:
        if not isinstance(row, Sequence) or len(row) != width:
            raise ValueError("the frame raster has ragged rows")
        for pixel in row:
            if not isinstance(pixel, Sequence) or len(pixel) != 3:
                raise ValueError("the frame must be a uint8 HxWx3 raster")
            if any(isinstance(value, bool) or not isinstance(value, int)
                   or not 0 <= value <= 255 for value in pixel):
                raise ValueError("the frame must hold uint8 channel values")
    return height, width


def _frame_facts(facts, number):
    """Return the facts mapping for one frame, or None."""
    try:
        value = facts[number]
    except _VIEW_ERRORS:
        return None
    return value if isinstance(value, Mapping) else None


def _nonnegative_real(value):
    """Return a finite non-negative real as a float, or None."""
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) and number >= 0.0 else None


def _rest_mirror_mm(facts):
    """Read the recorded rest-pose residual in millimetres."""
    try:
        rest = facts.rest
    except _VIEW_ERRORS:
        return None
    if not isinstance(rest, Mapping):
        return None
    return _nonnegative_real(rest.get("eye_mirror_error_mm"))


def _sagittal_plane(frame_facts):
    """Return `(origin, unit normal, None)` for the posed plane or a refusal literal."""
    face_axis = frame_facts.get("face_axis")
    face_axis = face_axis if isinstance(face_axis, Mapping) else {}
    for source in (face_axis, frame_facts):
        declared = _first_vector3(source, "sagittal_normal_world")
        if declared is None:
            continue
        normal = _unit(declared)
        if normal is None:
            continue
        origin = _first_vector3(source, "sagittal_point_m", "visor_landmark_m",
                                "visor_center_m", "center_m")
        if origin is not None:
            return origin, normal, None
    up = (_first_vector3(face_axis, "head_up_world")
          or _first_vector3(frame_facts, "head_up_world"))
    forward = (_first_vector3(face_axis, "head_forward_world")
               or _first_vector3(frame_facts, "head_forward_world"))
    origin = (_first_vector3(face_axis, "visor_landmark_m")
              or _first_vector3(face_axis, "sagittal_point_m"))
    if up is None or forward is None or origin is None:
        return None, None, "the posed sagittal plane is absent from the frame facts"
    normal = _unit(_cross(forward, up))
    if normal is None:
        return None, None, ("the posed sagittal plane is degenerate: the head forward axis "
                            "is parallel to the up axis")
    return origin, normal, None


def _lens_landmark(frame_facts, side):
    """Return the lens landmark of one eye in world metres, or None."""
    eyes = frame_facts.get("eyes")
    if not isinstance(eyes, Mapping):
        return None
    for key in _EYE_FACT_KEYS[side]:
        entry = eyes.get(key)
        if isinstance(entry, Mapping):
            point = _first_vector3(entry, "lens_landmark_m")
            if point is not None:
                return point
    return None


def _shot(view, number):
    """Return the calibrated shot for one frame, or None.

    A shot is usable when it is a mapping of camera parameters, a callable that projects a
    world point, or, as `review/inputs/adapter.py` returns it from `view(n, "shot")`, an
    object exposing `project(world) -> (pixel, depth_m, status)`.
    """
    if not callable(view):
        return None
    try:
        shot = view(number, "shot")
    except _VIEW_ERRORS:
        return None
    if isinstance(shot, Mapping) or callable(shot):
        return shot
    if callable(getattr(shot, "project", None)):
        return shot
    return None


def _pixel_pair(value):
    """Return a finite 2-vector as floats from a pair, tuple, list or array row, or None."""
    if isinstance(value, (str, bytes, Mapping)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2 or any(isinstance(item, bool) or not isinstance(item, Real)
                               for item in items):
        return None
    try:
        point = (float(items[0]), float(items[1]))
    except (TypeError, ValueError, OverflowError):
        return None
    return point if all(math.isfinite(item) for item in point) else None


def _projection_fields(result):
    """Return `(status, pixel, has_status)` for the caller's projection result.

    Mappings and both sequence shapes, `(x, y[, status])` and
    `(pixel, depth_m[, status])`, can carry a status slot.
    """
    if isinstance(result, Mapping):
        status = result.get("status")
        has_status = "status" in result
        for key in ("px", "pixel", "pixels", "point", "xy"):
            value = result.get(key)
            if value is not None:
                return status, value, has_status
        return status, None, has_status
    if isinstance(result, (str, bytes)):
        return None, None, False
    try:
        values = list(result)
    except (TypeError, ValueError):
        return None, None, False
    if not values:
        return None, None, False
    has_status = len(values) >= 3
    status = values[2] if has_status else None
    if _pixel_pair(values[0]) is not None or values[0] is None:
        return status, values[0], has_status
    if len(values) in (2, 3):
        return status, values[:2], has_status
    return None, None, False


def _delegated(project, world, width, height):
    """Project through the caller's calibrated view module."""
    try:
        result = project(list(world))
    except _PROJECT_ERRORS:
        return None, "the caller's projection rejected the world point"
    try:
        status, pixel, has_status = _projection_fields(result)
    except _PROJECT_ERRORS:
        return None, "the caller's projection returned no pixel"
    if has_status and (not isinstance(status, str) or status != "in_frame"):
        return None, "non_in_frame: the caller's projection reports %r" % (status,)
    if pixel is None:
        return None, "the caller's projection returned no pixel"
    pair = _pixel_pair(pixel)
    if pair is None:
        return None, "the caller's projection returned a pixel other than a finite numeric pair"
    return _inside(*pair, width, height)


def _inside(x, y, width, height):
    """Return `((x, y), None)` for a pixel inside the half-open raster, or a refusal."""
    if not (math.isfinite(x) and math.isfinite(y)):
        return None, "non_in_frame: the projected pixel is not finite"
    if not (0.0 <= x < width and 0.0 <= y < height):
        return None, ("non_in_frame: the projected pixel (%.3f, %.3f) is outside the "
                      "%dx%d raster" % (x, y, width, height))
    return (x, y), None


def _matrix4(value):
    """Return a 4x4 float matrix from a flat 16-vector or nested rows, or None."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        return None
    rows = list(value)
    if len(rows) == 16:
        rows = [rows[index:index + 4] for index in range(0, 16, 4)]
    if len(rows) != 4:
        return None
    matrix = []
    for row in rows:
        if isinstance(row, (str, bytes)) or not isinstance(row, Sequence) or len(row) != 4:
            return None
        try:
            matrix.append([float(item) for item in row])
        except (TypeError, ValueError):
            return None
    return matrix if all(math.isfinite(item) for row in matrix for item in row) else None


def _inverse4(matrix):
    """Return the inverse of a 4x4 matrix by Gauss-Jordan with partial pivoting."""
    augmented = [[float(item) for item in row]
                 + [1.0 if index == column else 0.0 for column in range(4)]
                 for index, row in enumerate(matrix)]
    for column in range(4):
        pivot = max(range(column, 4), key=lambda index: abs(augmented[index][column]))
        if abs(augmented[pivot][column]) <= _EPSILON:
            return None
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        scale = augmented[column][column]
        augmented[column] = [item / scale for item in augmented[column]]
        for other in range(4):
            if other == column:
                continue
            factor = augmented[other][column]
            if factor == 0.0:
                continue
            augmented[other] = [left - factor * right
                                for left, right in zip(augmented[other], augmented[column])]
    return [row[4:] for row in augmented]


def _shot_raster(shot, width, height):
    """Return the shot window and a refusal if its extent disagrees with the frame."""
    try:
        if isinstance(shot, Mapping):
            gate_width, gate_height = shot.get("width"), shot.get("height")
            crop = shot.get("crop")
            if gate_width is None and gate_height is None and crop is None:
                return (0, 0, width, height), None
            gate_width, gate_height = int(gate_width), int(gate_height)
            window = (0, 0, gate_width, gate_height) if crop is None else tuple(crop)
            if (len(window) != 4 or any(type(edge) is not int for edge in window)
                    or not (0 <= window[0] < window[2] <= gate_width
                            and 0 <= window[1] < window[3] <= gate_height)):
                return None, "the view shot declares a malformed raster"
        elif hasattr(shot, "raster"):
            window = tuple(shot.raster.window)
        else:
            # Legacy delegated shots report directly in the frame and have no raster record.
            return (0, 0, width, height), None
        x0, y0, x1, y1 = window
        if any(type(edge) is not int for edge in window) or not (0 <= x0 < x1 and 0 <= y0 < y1):
            return None, "the view shot declares a malformed raster"
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None, "the view shot declares a malformed raster"
    extent = (x1 - x0, y1 - y0)
    if extent != (width, height):
        return None, ("the view shot raster %dx%d does not match the %dx%d frame"
                      % (*extent, width, height))
    return window, None


def _project(shot, world, window):
    """Return `((x, y), None)` in frame pixels or `(None, refusal literal)`."""
    x0, y0, x1, y1 = window
    width, height = x1 - x0, y1 - y0
    if callable(shot):
        return _delegated(shot, world, width, height)
    project = shot.get("project") if isinstance(shot, Mapping) else getattr(shot, "project", None)
    if callable(project):
        return _delegated(project, world, width, height)
    if not isinstance(shot, Mapping):
        return None, "the view shot offers neither a project nor a camera to project with"
    shift = _vector2(shot.get("shift_xy") or (0.0, 0.0))
    if shift is None:
        return None, "the view shot declares a malformed lens shift"
    if abs(shift[0]) > _EPSILON or abs(shift[1]) > _EPSILON:
        return None, ("the view shot uses a lens shift %r, which this check does not "
                      "project" % (list(shift),))
    aspect = shot.get("pixel_aspect", 1.0)
    if isinstance(aspect, bool) or not isinstance(aspect, (int, float)) or aspect != 1.0:
        return None, "the view shot declares a pixel aspect other than 1"
    matrix = _matrix4(shot.get("world_from_camera"))
    if matrix is None:
        return None, "the view shot carries neither world_from_camera nor project"
    inverse = _inverse4(matrix)
    if inverse is None:
        return None, "the view shot's world_from_camera is singular"
    lens = shot.get("lens_mm")
    sensor = _vector2(shot.get("sensor_mm"))
    if isinstance(lens, bool) or not isinstance(lens, (int, float)) or lens <= 0.0:
        return None, "the view shot has no positive lens_mm"
    if sensor is None or min(sensor) <= 0.0:
        return None, "the view shot has no positive sensor_mm"
    gate_width = int(shot.get("width") or width)
    gate_height = int(shot.get("height") or height)
    fit = str(shot.get("sensor_fit") or "AUTO").upper()
    if fit == "AUTO":
        horizontal = gate_width >= gate_height
    elif fit == "HORIZONTAL":
        horizontal = True
    elif fit == "VERTICAL":
        horizontal = False
    else:
        return None, "the view shot declares an unknown sensor fit %r" % (shot.get("sensor_fit"),)
    scale = float(lens) * (gate_width / sensor[0] if horizontal else gate_height / sensor[1])
    camera = [sum(inverse[row][column] * (world + (1.0,))[column] for column in range(4))
              for row in range(4)]
    depth = -camera[2]
    if depth <= _EPSILON:
        return None, "non_in_frame: the world point is behind the camera"
    # Older mapping shots can omit either clip plane.
    near = _nonnegative_real(shot["near"]) if "near" in shot else 0.0
    far = _nonnegative_real(shot["far"]) if "far" in shot else math.inf
    if near is None or far is None or near >= far:
        return None, "the view shot declares a malformed depth clip interval"
    if not near <= depth <= far:
        return None, "non_in_frame: clipped_depth at %.3f m" % depth
    return _inside(0.5 * gate_width + scale * camera[0] / depth - x0,
                   0.5 * gate_height - scale * camera[1] / depth - y0, width, height)


def _mask_value(facts, number, side):
    """Return the raw mask for one eye, or None."""
    accessor = getattr(facts, "mask", None)
    if not callable(accessor):
        return None
    try:
        return accessor(number, side)
    except _VIEW_ERRORS:
        return None


def _mask_grid(raw, height, width):
    """Return `(rows, x0, y0, None)` or `(None, 0, 0, predicate)` for an unusable mask."""
    if raw is None:
        return None, 0, 0, "is absent"
    origin_x = origin_y = 0
    if isinstance(raw, Mapping):
        grid = raw.get("mask")
        try:
            origin_x = int(raw.get("x0") or 0)
            origin_y = int(raw.get("y0") or 0)
        except (TypeError, ValueError):
            return None, 0, 0, "has a malformed crop origin"
    else:
        grid = raw
    if hasattr(grid, "tolist") and not isinstance(grid, (list, tuple)):
        grid = grid.tolist()
    if isinstance(grid, (str, bytes)) or not isinstance(grid, (list, tuple)):
        return None, 0, 0, "is not a mask grid"
    if not grid:
        return None, 0, 0, "is empty"
    if origin_x < 0 or origin_y < 0:
        return None, 0, 0, "has a negative crop origin"
    if len(grid) + origin_y > height:
        return None, 0, 0, "does not fit the frame raster"
    scalar_types = (int, float, Real)
    for row in grid:
        if (not isinstance(row, (list, tuple)) or len(row) != len(grid[0])
                or any(not isinstance(flag, scalar_types) for flag in row)):
            return None, 0, 0, "is not a mask grid"
        if len(row) + origin_x > width:
            return None, 0, 0, "does not fit the frame raster"
    return grid, origin_x, origin_y, None


def _mask_summary(rows, origin_x, origin_y):
    """Count the mask, average its pixel centres and bound it half-open.

    A pass value counts as coverage when it is non-zero, so a uint8 or uint16 0/255 matte, a
    0/1 flag, an index pass coding the eye as code 3 or 4 [CITED: CTX_RV_fixtures.md section 4]
    and a float 0/255 pass all measure the same area; only a row with no covered pixel at all is
    skipped.  A pass of zeros is an empty mask, which the caller refuses rather than reading as
    a symmetric pair.
    """
    area = 0
    sum_x = 0.0
    sum_y = 0.0
    box = None
    for row_index, row in enumerate(rows):
        if not any(row):
            continue
        y = origin_y + row_index
        for column_index, flag in enumerate(row):
            if not flag:
                continue
            x = origin_x + column_index
            area += 1
            sum_x += x + 0.5
            sum_y += y + 0.5
            if box is None:
                box = [x, y, x + 1, y + 1]
            else:
                box[0] = min(box[0], x)
                box[1] = min(box[1], y)
                box[2] = max(box[2], x + 1)
                box[3] = max(box[3], y + 1)
    return {"area": area,
            "centroid": (sum_x / area, sum_y / area) if area else None,
            "box": box}


def _union(boxes, width, height):
    """Return the clipped union of half-open boxes, or None."""
    if not boxes:
        return None
    box = [min(item[0] for item in boxes), min(item[1] for item in boxes),
           max(item[2] for item in boxes), max(item[3] for item in boxes)]
    box = [max(0, box[0]), max(0, box[1]), min(width, box[2]), min(height, box[3])]
    if box[2] <= box[0] or box[3] <= box[1]:
        return None
    return box


def _local(box, crop):
    """Translate a frame box into the inspected crop's coordinates."""
    return [box[0] - crop[0], box[1] - crop[1], box[2] - crop[0], box[3] - crop[1]]


def _area(box):
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def _entry(frame, box, metric, value, threshold):
    """Build one evidence record."""
    return {"frame": frame, "bbox": [int(item) for item in box], "metric": metric,
            "value": value, "threshold": threshold, "image": ""}


def _crosscheck(fact, projected, observed, tolerance_px, window):
    """Build one projected-versus-observed record."""
    x0, y0 = window[:2]
    return {"fact": fact,
            "projected_px": [_round(projected[0] + x0), _round(projected[1] + y0)],
            "observed_px": [_round(observed[0] + x0), _round(observed[1] + y0)],
            "error_px": _round(_distance(projected, observed)),
            "tolerance_px": _round(tolerance_px)}


def _result(question_id, verdict, confidence, evidence, crosscheck, reason):
    """Assemble the six-key result the review contract expects."""
    return {"id": question_id, "verdict": verdict, "confidence": _round(confidence),
            "evidence": evidence, "facts_crosscheck": crosscheck, "reason": reason}


def _unknown(question_id, frame, crop, literal, evidence=()):
    """Refuse with `unknown`, citing the inspected region and any opened residual."""
    rows = [_entry(frame, [0, 0, crop[2] - crop[0], crop[3] - crop[1]], "inspected_roi_px",
                   float(_area(crop)), 0.0)]
    rows.extend(evidence)
    return _result(question_id, "unknown", 0.0, rows, [], "unknown: " + literal)


def _area_entry(frame, box, crop, area, floor):
    """Evidence for one eye mask, measured inside the inspected crop."""
    return _entry(frame, _local(box, crop), "eye_mask_area_px", float(area), float(floor))


def evaluate(frames, facts, view, params):
    """Return the `eye_symmetry` review result for one question."""
    _require_fixture(params)
    question_id = _question_id(params)
    mirror_limit = _limit(params, "mirror_mm", DEFAULT_MIRROR_MM)
    px_limit = _limit(params, "tolerance_px", DEFAULT_TOLERANCE_PX)
    floor = _limit(params, "min_eye_area_px", DEFAULT_MIN_EYE_AREA_PX)
    number, rgb = _select(frames, _wanted_frame(params))
    if rgb is None:
        return _unknown(question_id, number, (0, 0, 0, 0),
                        "frame %d is absent from the supplied frames" % number)
    height, width = _raster(rgb)
    whole = (0, 0, width, height)
    frame_facts = _frame_facts(facts, number)
    if frame_facts is None:
        return _unknown(question_id, number, whole,
                        "the facts carry no record for frame %d" % number)
    origin, normal, refusal = _sagittal_plane(frame_facts)
    if refusal is not None:
        return _unknown(question_id, number, whole, refusal)
    left = _lens_landmark(frame_facts, "eye-left")
    right = _lens_landmark(frame_facts, "eye-right")
    for side, landmark in (("eye-left", left), ("eye-right", right)):
        if landmark is None:
            return _unknown(question_id, number, whole,
                            "the facts for frame %d hold no %s lens_landmark_m"
                            % (number, side))
    shot = _shot(view, number)
    if shot is None:
        return _unknown(question_id, number, whole,
                        "view(%d, 'shot') returned no calibrated shot" % number)
    window, refusal = _shot_raster(shot, width, height)
    if refusal is not None:
        return _unknown(question_id, number, whole, refusal)
    mirrored_left = _reflect(left, origin, normal)
    mirrored_right = _reflect(right, origin, normal)
    projected = {}
    for label, point in (("left lens landmark", left),
                         ("right lens landmark", right),
                         ("mirrored left lens landmark", mirrored_left),
                         ("mirrored right lens landmark", mirrored_right)):
        pixel, refusal = _project(shot, point, window)
        if refusal is not None:
            # A shot-level refusal is already a sentence about the shot; a point-level one
            # names the projection that failed.
            if refusal.startswith("non_in_frame: "):
                refusal = "the %s is %s" % (label, refusal)
            return _unknown(question_id, number, whole, refusal)
        projected[label] = pixel
    mirror_mm = 1000.0 * _distance(mirrored_left, right)
    summaries = {}
    for side in EYE_SIDES:
        grid, origin_x, origin_y, refusal = _mask_grid(_mask_value(facts, number, side),
                                                       height, width)
        if refusal is None:
            summaries[side] = _mask_summary(grid, origin_x, origin_y)
        else:
            summaries[side] = {"area": 0, "centroid": None, "box": None, "refusal": refusal}
    boxes = [summary["box"] for summary in summaries.values() if summary["box"] is not None]
    crop = _union(boxes, width, height)
    inspected = crop if crop is not None else [0, 0, width, height]
    evidence_box = _local(inspected, inspected)
    evidence = [_area_entry(number, summaries[side]["box"], inspected,
                            summaries[side]["area"], floor)
                for side in EYE_SIDES if summaries[side]["box"] is not None]
    evidence.append(_entry(number, evidence_box, "eye_mirror_mm",
                           _round(mirror_mm), _round(mirror_limit)))
    rest_mm = _rest_mirror_mm(facts)
    if rest_mm is None:
        return _unknown(question_id, number, inspected,
                        "the rest facts carry no finite non-negative eye_mirror_error_mm",
                        evidence=evidence)
    evidence.append(_entry(number, evidence_box, "eye_mirror_rest_mm",
                           rest_mm, _round(mirror_limit)))
    for side in EYE_SIDES:
        summary = summaries[side]
        if summary["box"] is None:
            detail = summary.get("refusal") or "is empty"
            return _unknown(question_id, number, inspected,
                            "the %s mask %s" % (side, detail),
                            evidence=evidence)
        if summary["area"] < floor:
            return _unknown(question_id, number, inspected,
                            "the %s mask covers %d px, below the %g px floor"
                            % (side, summary["area"], floor),
                            evidence=evidence)
    pairs = (("lens_centroid_mirror_px", projected["mirrored left lens landmark"],
              summaries["eye-right"]["centroid"]),
             ("lens_centroid_mirror_px_reverse", projected["mirrored right lens landmark"],
              summaries["eye-left"]["centroid"]))
    mirror_px = max(_distance(pixel, centroid) for _, pixel, centroid in pairs)
    crosscheck = [_crosscheck(fact, pixel, centroid, px_limit, window)
                  for fact, pixel, centroid in pairs]
    passed = mirror_mm <= mirror_limit and mirror_px <= px_limit
    verdict = "pass" if passed else "fail"
    evidence.append(_entry(number, evidence_box, "eye_mirror_px",
                           _round(mirror_px), _round(px_limit)))
    head = ("the left and right lens landmarks mirror across the posed sagittal plane"
            if passed else
            "the left and right lens landmarks do not mirror across the posed sagittal plane")
    if passed:
        reason = ("%s: %.3f mm and %.3f px are within the %.3f mm and %.3f px limits"
                  % (head, mirror_mm, mirror_px, mirror_limit, px_limit))
    else:
        reason = ("%s: %.3f mm against the %.3f mm limit and %.3f px against the %.3f px limit"
                  % (head, mirror_mm, mirror_limit, mirror_px, px_limit))
    return _result(question_id, verdict,
                   _confidence(verdict, mirror_mm, mirror_limit, mirror_px, px_limit),
                   evidence, crosscheck, reason)
