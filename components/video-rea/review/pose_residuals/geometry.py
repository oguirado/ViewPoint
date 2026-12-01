# SPDX-License-Identifier: AGPL-3.0-only
"""Posed-pose residuals shared by the `face_centred` and `eye_symmetry` kinds.

Both kinds answer the same two questions about one frame: where the head's own
midline is *in the pose this frame records*, and how far a recorded landmark
sits from where that pose says it must.  This module owns what they must agree
on -- affine decoding, the rest binding, the posed head frame, mask and
projection plumbing, and one result/reason shape -- so a reader can compare the
two answers without translating between them.

What the inputs carry, and what that forces (CTX_RV_inputs3d.md:59-131): the
per-frame record has `world_from_bone`, whose ocular entries are *scaled*
affines.  Measured on `view-u1b/facts/0089.json`, the three column norms of each
ocular linear block are 0.920000, so the recorded pose is a *similarity* --
one uniform 0.92 applied to a proper frame -- and a rigid-only test rejects
every recorded pose at 0.92.  This module therefore admits exactly that shape:
last row `(0, 0, 0, 1)`, finite entries, positive determinant, and a linear
block whose three columns share one length and are mutually perpendicular.  A
missing, collapsed, mirrored or sheared affine is `unknown`, never a guess, and
the uniform scale itself is kept: the world origin is read out of the
translation column untouched.

The head frame is the same-frame ocular pair, not a pixel observation:

* lateral  = unit(P_right - P_left), from the two ocular world origins;
* forward  = unit(`face_axis.head_forward_world`), the recorded head axis (the
  ocular bone's own +Y is the *eye* aim axis and turns away from the head once
  the eye is aimed, so it is never used as the head forward);
* up       = unit(forward x lateral), i.e. the right-handed third axis -- the
  rest `up_world` is a rest constant and is never substituted for it;
* plane    = the pose-derived eye midpoint, with that lateral normal;
* centre   = the rest head centre carried by that frame: the rest offset from
  the rest eye midpoint is expressed in the rest basis (`sagittal_normal_world`,
  `forward_world`, `up_world`) and rebuilt on the posed axes.  This is the
  landmark-to-centre measurement of `view-u1b/face_axis.py:measure_rest`
  (`direction = (face - center).normalized()`), moved into the posed frame.

The rest frame is required, not optional: `center_m`, `forward_world`,
`up_world`, `sagittal_normal_world` and `eye_front_center_m.Right/Left` must all
be present and consistent (the eye pair must reproduce the recorded sagittal
normal, the up axis must be the right-handed cross, and the eye pair must sit on
the plane through `center_m`), or no posed plane is claimed at all.

Pixels.  `view(n, 'shot')` is an `review.inputs.adapter.View`: `project(world)`
returns `(crop-local pixel or None, axial depth, status)` and `raster.window` is
the delivery crop, which must equal the extent of the raster the caller passes
in `frames`.  `facts.mask(n, role)` is a crop-local 2-D pass.  Nothing is
re-derived from pixels.

Refusal and report order, so a caller can predict both: params and limits
(`ValueError`), frame pairs (`ValueError`), then per frame -- facts record, rest
binding, posed bones, head forward, landmarks, geometry metrics, shot, raster
binding, mask extent, mask area, mask blob count, landmark projection, mask
centroid.  Geometry metrics are recorded *before* the shot is asked for, so a
proven geometric breach survives the loss of its pixel witness. The reason names
the breach and the unavailable witness and includes any area measured below its
floor.

The live path has no gate in this unit.  A params map that describes live or
captured material is refused by the literal `LIVE_EXECUTION_PARKED` before any
input is read.

Refusals are not absences.  The adapter raises `InputRefused` when the bytes a
record claims are not the bytes it found (a facts file whose frame is not `n`, a
pose bound to a different camera, a matte whose sha256 differs).  Its literal --
`code` and `reason` -- must reach the caller intact so the review can exit
`refused` with that reason (REA_REVIEW_CONTRACT.md), so every read below lets it
through and answers `None` only for ordinary absence.
"""

import math
from collections.abc import Mapping, Sequence

import numpy as np

from review.inputs.adapter import InputRefused

LIVE_PARKED = "LIVE_EXECUTION_PARKED"
IN_FRAME = "in_frame"
AFFINE_TOL = 1e-9
#: How far a linear block may depart from one uniform scale on three
#: perpendicular columns.  The recorded blocks sit at 1.6e-7 relative
#: [MEASURED: view-u1b/facts/0089.json], and a 0.25 shear sits at 4e-2.
AFFINE_SIMILARITY_TOL = 1e-4
_EPSILON = 1e-12
_INPUT_ERRORS = (KeyError, IndexError, TypeError, ValueError, AttributeError)
RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")

#: The head-attached bones the lanes record in `world_from_bone` and use for the
#: eye pair (CTX_RV_inputs3d.md:59-70).
LATERAL_BONES = {"Right": "VIEW | Right ocular", "Left": "VIEW | Left ocular"}


class Refused(RuntimeError):
    """The live path is parked: no live gate exists for these questions today."""


def require_fixture(params):
    """Refuse params that describe live or captured material instead of a fixture."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    if params.get("origin", "fixture") != "fixture":
        raise Refused(LIVE_PARKED)
    for name in ("media", "capture", "device", "live", "url", "stream", "session"):
        if name in params:
            raise Refused(LIVE_PARKED)


def question_id(params):
    question = params.get("id")
    if type(question) is not str or not question:
        raise ValueError("params['id'] must be a non-empty string")
    return question


def limits(params, defaults):
    """Return every limit, defaulted and echoed, so the caller sees what was used."""
    out = {}
    for key, fallback in defaults.items():
        value = params.get(key, fallback)
        if type(value) is bool or not isinstance(value, (int, float)):
            raise ValueError(f"params['{key}'] must be a number")
        number = float(value)
        if not math.isfinite(number) or number <= 0.0:
            raise ValueError(f"params['{key}'] must be positive and finite")
        out[key] = number
    return out


def pairs(frames):
    """Return the ordered `(one-based frame number, RGB uint8 HxWx3)` pairs."""
    try:
        items = list(frames)
    except TypeError:
        raise ValueError("frames must be an ordered sequence of (n, rgb) pairs")
    seen, out = set(), []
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
        out.append((number, array))
    return out


def record(facts, number):
    """This frame's facts record, or None when the lane has none for it."""
    try:
        item = facts[number]
    except InputRefused:
        raise
    except _INPUT_ERRORS:
        return None
    return item if isinstance(item, Mapping) else None


def rest_of(facts):
    """The lane's rest frame, or None when it carries none."""
    try:
        return facts.rest
    except InputRefused:
        raise
    except _INPUT_ERRORS:
        return None


def shot(view, number):
    """The calibrated shot for this frame, or None when it is unresolved."""
    if not callable(view):
        return None
    try:
        return view(number, "shot")
    except InputRefused:
        raise
    except _INPUT_ERRORS:
        return None


def lateral_bones(name_record, params):
    """Return `(right_name, left_name, None)` or `(None, None, defect)`."""
    bones = name_record.get("world_from_bone")
    if not isinstance(bones, Mapping) or not bones:
        return None, None, ("posed_bones", 0.0, 1.0,
                            "the facts record carries no world_from_bone map, so no posed "
                            "plane is derived")
    stated = params.get("lateral_bones")
    if stated is not None:
        if (isinstance(stated, (str, bytes)) or not isinstance(stated, Sequence)
                or len(stated) != 2 or any(type(name) is not str for name in stated)):
            raise ValueError("params['lateral_bones'] must be two bone names")
        for name in stated:
            if name not in bones:
                return None, None, ("posed_bones", 0.0, 1.0,
                                    f"the facts record's world_from_bone carries no {name!r}")
        return stated[0], stated[1], None
    right, left = LATERAL_BONES["Right"], LATERAL_BONES["Left"]
    if right in bones and left in bones:
        return right, left, None
    found = {"right": [], "left": []}
    for name in bones:
        if not isinstance(name, str) or "ocular" not in name.lower():
            continue
        lowered = name.lower()
        for side in found:
            if side in lowered:
                found[side].append(name)
    if len(found["right"]) == 1 and len(found["left"]) == 1:
        return found["right"][0], found["left"][0], None
    return None, None, ("posed_bones", 0.0, 1.0,
                        "the facts record's world_from_bone does not name one right and one "
                        "left ocular bone")


def affine(value):
    """A proper similarity from 16 row-major numbers or four rows, or None.

    Scale is part of the recorded representation and is preserved: the lanes
    serialize the ocular bones as one uniform 0.92 on a proper frame -- measured
    at 0.920000 on all three columns of `view-u1b/facts/0089.json` -- so a
    rigid-only test would reject every recorded pose.  What is required is the
    shape the lane actually writes: a finite linear block with one uniform scale
    on three perpendicular columns and a positive determinant.  That admits the
    recorded 0.92 and refuses a mirrored, collapsed or sheared block, none of
    which can carry a pose the lane publishes.
    """
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        return None
    if len(value) == 4 and all(isinstance(row, Sequence) and not isinstance(row, (str, bytes))
                               and len(row) == 4 for row in value):
        rows = [_numbers(row) for row in value]
    elif len(value) == 16:
        flat = _numbers(value)
        rows = None if flat is None else [flat[index * 4:index * 4 + 4] for index in range(4)]
    else:
        return None
    if rows is None or any(row is None for row in rows):
        return None
    if any(abs(rows[3][index]) > AFFINE_TOL for index in range(3)):
        return None
    if abs(rows[3][3] - 1.0) > AFFINE_TOL:
        return None
    linear = [[rows[row][column] for column in range(3)] for row in range(3)]
    if not _determinant(linear) > _EPSILON:
        return None
    if similarity(linear) is None:
        return None
    return rows


def similarity(linear):
    """The uniform scale of a linear block, or None when it is not a similarity.

    Three equal column lengths and three vanishing column dot products, each
    measured relative to the mean squared column length, so the test is scale
    free: 0.92 and 1.0 both pass, a shear of 0.25 does not.
    """
    columns = [[linear[row][column] for row in range(3)] for column in range(3)]
    squares = [dot(column, column) for column in columns]
    mean = sum(squares) / 3.0
    if not math.isfinite(mean) or mean <= _EPSILON:
        return None
    if any(not math.isfinite(value) or abs(value - mean) > AFFINE_SIMILARITY_TOL * mean
           for value in squares):
        return None
    for first in range(3):
        for second in range(first + 1, 3):
            if abs(dot(columns[first], columns[second])) > AFFINE_SIMILARITY_TOL * mean:
                return None
    return math.sqrt(mean)


def origin(matrix):
    """The translation column of a decoded affine, in metres, scale untouched."""
    return (matrix[0][3], matrix[1][3], matrix[2][3])


def _origin_of(bones, name):
    """The world origin of one recorded bone, or None when it is not a pose.

    A refused block -- absent, collapsed, mirrored or sheared -- answers None so
    the frame reports `posed_bones`; it must not reach `origin`, which would
    raise on the missing matrix instead of answering the caller.
    """
    if not isinstance(bones, Mapping):
        return None
    matrix = affine(bones.get(name))
    return None if matrix is None else origin(matrix)


def rest_basis(rest, settings):
    """Return `(basis, None)` or `(None, (metric, value, threshold, text))`.

    The rest landmarks are *required*: a rest frame that carries only part of the
    neutral head basis cannot bind the posed plane, and the frame is `unknown`
    instead of silently skipping the binding (REVIEW B3).
    """
    if not isinstance(rest, Mapping):
        return None, ("rest_frame", 0.0, 1.0,
                      "the rest frame is AUSENTE, so no neutral head basis binds the pose")
    right = vector3(member(rest.get("eye_front_center_m"), "Right"))
    left = vector3(member(rest.get("eye_front_center_m"), "Left"))
    if right is None or left is None:
        return None, ("rest_eye_landmarks", 0.0, 1.0,
                      "the rest frame carries no eye_front_center_m pair, so the rest lateral "
                      "axis is unbound")
    lateral = unit(subtract(right, left))
    if lateral is None:
        return None, ("rest_eye_landmarks", 0.0, 1.0,
                      "the rest eye centres coincide, so the rest lateral axis is degenerate")
    forward = unit(vector3(rest.get("forward_world")))
    if forward is None:
        return None, ("rest_forward", 0.0, 1.0,
                      "the rest frame carries no usable forward_world, so the neutral basis is "
                      "incomplete")
    stated_up = unit(vector3(rest.get("up_world")))
    if stated_up is None:
        return None, ("rest_up", 0.0, 1.0,
                      "the rest frame carries no usable up_world, so the neutral basis is "
                      "incomplete")
    stated = unit(vector3(rest.get("sagittal_normal_world")))
    if stated is None:
        return None, ("rest_sagittal_normal", 0.0, 1.0,
                      "the rest frame carries no usable sagittal_normal_world, so the recorded "
                      "plane cannot be checked against the eye pair")
    centre = vector3(rest.get("center_m"))
    if centre is None:
        return None, ("rest_centre", 0.0, 1.0,
                      "the rest frame carries no usable center_m, so the head centre cannot be "
                      "carried into the pose")
    orthogonality = abs(dot(forward, stated_up))
    if orthogonality > 0.01:
        return None, ("rest_orthogonality", round_(orthogonality), 0.01,
                      "the rest forward and up axes are not perpendicular")
    agreement = angle_deg(lateral, stated)
    limit = settings["rest_basis_deg"]
    if agreement > limit:
        return None, ("rest_basis_deg", round_(agreement), limit,
                      "the rest eye pair does not reproduce the recorded rest sagittal normal")
    skew = math.degrees(math.asin(min(1.0, abs(dot(forward, lateral)))))
    # Legacy callers supply only the rest basis agreement limit.
    skew_limit = settings.get("rest_skew_deg", limit)
    if skew > skew_limit:
        return None, ("rest_skew_deg", round_(skew), skew_limit,
                      "the rest forward and lateral axes are not perpendicular")
    up = unit(cross(forward, lateral))
    if up is None:
        return None, ("rest_skew_deg", round_(skew), skew_limit,
                      "the rest forward and lateral axes do not span a right-handed frame")
    handed = angle_deg(up, stated_up)
    if handed > limit:
        return None, ("rest_basis_deg", round_(handed), limit,
                      "the rest up axis is not the right-handed cross of the rest forward and "
                      "lateral axes")
    offset = abs(dot(subtract(midpoint(right, left), centre), lateral)) * 1000.0
    limit = settings["rest_binding_mm"]
    if offset > limit:
        return None, ("rest_binding_mm", round_(offset), limit,
                      "the rest eye pair does not sit on the recorded rest plane")
    return {"point": midpoint(right, left), "lateral": lateral, "forward": forward,
            "up": up, "centre": centre}, None


def head_frame(face_record, rest, params, settings):
    """Return `(frame, None)` or `(None, (metric, value, threshold, text))`.

    `frame` is `{"point", "lateral", "forward", "up", "centre", "separation_mm",
    "bones"}`: the posed sagittal plane and the head centre this frame's own
    ocular transforms carry.
    """
    basis, defect = rest_basis(rest, settings)
    if basis is None:
        return None, defect
    right_name, left_name, defect = lateral_bones(face_record, params)
    if defect is not None:
        return None, defect
    bones = face_record.get("world_from_bone")
    right = _origin_of(bones, right_name)
    left = _origin_of(bones, left_name)
    if right is None or left is None:
        return None, ("posed_bones", 0.0, 1.0,
                      "the recorded ocular transforms are absent, degenerate or mirrored, so no "
                      "posed plane is derived from them")
    offset = subtract(right, left)
    lateral = unit(offset)
    span = length(offset) * 1000.0
    floor = settings["min_separation_mm"]
    if lateral is None or span < floor:
        return None, ("posed_eye_separation_mm", round_(span), floor,
                      "the posed ocular origins are closer than the separation that fixes a "
                      "lateral axis")
    forward = unit(vector3(member(face_record.get("face_axis"), "head_forward_world")))
    if forward is None:
        return None, ("head_forward", 0.0, 1.0,
                      "the facts record carries no usable face_axis.head_forward_world, so the "
                      "head's forward axis is unbound")
    anomaly = abs(dot(forward, lateral))
    limit = math.sin(math.radians(settings["pose_basis_deg"]))
    if anomaly > limit:
        return None, ("pose_basis_deg",
                      round_(math.degrees(math.asin(min(1.0, anomaly)))),
                      settings["pose_basis_deg"],
                      "the recorded head forward contradicts the posed lateral axis of the same "
                      "frame")
    up = unit(cross(forward, lateral))
    if up is None:
        return None, ("pose_basis_deg", 0.0, settings["pose_basis_deg"],
                      "the recorded head forward and the posed lateral axis do not span a "
                      "right-handed frame")
    point = midpoint(right, left)
    carried = subtract(basis["centre"], basis["point"])
    along = (dot(carried, basis["lateral"]), dot(carried, basis["forward"]),
             dot(carried, basis["up"]))
    centre = tuple(point[index] + along[0] * lateral[index] + along[1] * forward[index]
                   + along[2] * up[index] for index in range(3))
    return {"point": point, "lateral": lateral, "forward": forward, "up": up,
            "centre": centre, "separation_mm": round_(span),
            "bones": (right_name, left_name)}, None


def raster_extent(shot):
    """The delivery crop the shot reports pixels in, as `(width, height)`."""
    window = getattr(getattr(shot, "raster", None), "window", None)
    if window is None:
        return None
    try:
        x0, y0, x1, y1 = (int(value) for value in window)
    except (TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return (x1 - x0, y1 - y0)


def projection(shot, point):
    """Return `(pixel or None, depth_m, status)` from the adapter's tuple."""
    try:
        answer = shot.project(point)
    except InputRefused:
        raise
    except _INPUT_ERRORS:
        return None, None, "unprojectable"
    if isinstance(answer, tuple):
        if len(answer) != 3:
            return None, None, "unprojectable"
        pixel, depth, status = answer
    else:
        pixel = getattr(answer, "pixel", None)
        depth = getattr(answer, "depth_m", None)
        status = getattr(answer, "status", None)
    status = status if isinstance(status, str) else "unprojectable"
    if pixel is None:
        return None, depth, status
    try:
        pixel = (float(pixel[0]), float(pixel[1]))
        depth = float(depth)
    except (TypeError, ValueError, IndexError):
        return None, None, "unprojectable"
    if not (math.isfinite(pixel[0]) and math.isfinite(pixel[1]) and math.isfinite(depth)):
        return None, None, "unprojectable"
    return pixel, depth, status


def mask(facts, number, role):
    """A crop-local boolean pass for `role`, or None when this lane has none."""
    getter = getattr(facts, "mask", None)
    if not callable(getter):
        return None
    try:
        picture = getter(number, role)
    except InputRefused:
        raise
    except _INPUT_ERRORS:
        return None
    if picture is None:
        return None
    array = np.asarray(picture)
    if array.ndim != 2 or array.size == 0:
        return None
    return array.astype(bool)


def mask_box(picture):
    """The half-open box a pass occupies, or the whole raster when it is empty."""
    rows, columns = np.nonzero(picture)
    if rows.size == 0:
        return (0, 0, int(picture.shape[1]), int(picture.shape[0]))
    return (int(columns.min()), int(rows.min()), int(columns.max()) + 1, int(rows.max()) + 1)


def centroid(picture):
    """The pixel-centre centroid of a pass and its area."""
    rows, columns = np.nonzero(picture)
    if rows.size == 0:
        return None, 0
    return (float(columns.mean()) + 0.5, float(rows.mean()) + 0.5), int(rows.size)


def blobs(picture):
    """The number of four-connected components, so a split centroid is refused."""
    height, width = picture.shape
    seen = np.zeros((height, width), bool)
    count = 0
    for row, column in zip(*np.nonzero(picture)):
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
                if picture[near_row, near_column] and not seen[near_row, near_column]:
                    seen[near_row, near_column] = True
                    stack.append((near_row, near_column))
    return count


class Frame:
    """What one frame measured: rows, breaches, the first absent datum, witnesses."""

    __slots__ = ("number", "roi", "evidence", "crosscheck", "residuals", "breaches",
                 "missing", "pixels", "masks")

    def __init__(self, number, roi):
        self.number = number
        self.roi = tuple(int(value) for value in roi)
        self.evidence = []
        self.crosscheck = []
        self.residuals = {}
        self.breaches = []
        self.missing = None
        #: `(metric, value, threshold)` for every measured pixel term
        self.pixels = []
        #: `(role, area)` for every measured mask
        self.masks = []

    def metric(self, name, raw, threshold, roi=None):
        """Record a residual against its limit and, when it is over, the breach."""
        value = round_(raw)
        limit = round_(threshold)
        box = self.roi if roi is None else tuple(int(item) for item in roi)
        self.evidence.append(evidence_row(self.number, box, name, value, limit))
        self.residuals[name] = (value, limit)
        if value > limit:
            self.breaches.append({"frame": self.number, "metric": name, "value": value,
                                  "threshold": limit})
        return value

    def pixel(self, name, raw, threshold, roi=None):
        """A measured pixel term: it is a limit row *and* a pixel witness."""
        box = self.roi if roi is None else tuple(int(item) for item in roi)
        value = self.metric(name, raw, threshold, box)
        self.pixels.append((name, value, round_(threshold)))
        return value

    def area(self, role, raw, floor, roi=None):
        """A measured mask area against its floor.

        An area floor is not a limit a pass can breach: a pass below it is refused
        by the caller as an unmeasurable centroid, so the area never enters the
        margin that sets the confidence.
        """
        box = self.roi if roi is None else tuple(int(item) for item in roi)
        value = round_(raw)
        self.evidence.append(evidence_row(self.number, box, role + "_mask_px", value,
                                          round_(floor)))
        self.masks.append((role, int(raw)))
        return value

    def cross(self, fact, projected, observed, error, tolerance):
        self.crosscheck.append({"fact": fact,
                                "projected_px": [round_(projected[0]), round_(projected[1])],
                                "observed_px": [round_(observed[0]), round_(observed[1])],
                                "error_px": round_(error),
                                "tolerance_px": round_(tolerance)})

    def miss(self, name, raw, threshold, roi=None, text=""):
        """Record the inspected ROI and keep this frame's first absent datum."""
        box = self.roi if roi is None else tuple(int(item) for item in roi)
        value = round_(raw)
        limit = round_(threshold)
        self.evidence.append(evidence_row(self.number, box, name, value, limit))
        if self.missing is None:
            self.missing = {"frame": self.number, "metric": name, "value": value,
                            "threshold": limit, "roi": list(box), "text": text}
        return self

    def check_eye_masks(self, left, right):
        """Mark the frame incomplete when both eye roles share one raster."""
        if np.array_equal(left, right):
            self.miss("distinct_eye_masks", 1.0, 2.0, mask_box(left),
                      text="the eye-left and eye-right masks have identical pixels, "
                           "so the frame has only one distinct eye-mask raster")
        return self


def evidence_row(number, bbox, metric, value, threshold):
    return {"frame": int(number), "bbox": [int(item) for item in bbox], "metric": metric,
            "value": value, "threshold": threshold, "image": ""}


def result_row(question, verdict, confidence, evidence, crosscheck, reason):
    return {"id": question, "verdict": verdict, "confidence": confidence,
            "evidence": list(evidence), "facts_crosscheck": list(crosscheck),
            "reason": reason}


def empty_result(question):
    """No frame was supplied: nothing was observed, so nothing is scored."""
    row = evidence_row(0, (0, 0, 0, 0), "frame_selection", 0.0, 1.0)
    return result_row(question, "unknown", 0.0, [row], [],
                      "frame 0: no frame was supplied for observation, so no residual is "
                      "scored; the inspected ROI is [0, 0, 0, 0]")


def decisive(measured):
    """Return the largest residual-to-limit ratio and its frame."""
    ranked = ((value / limit if limit else 0.0, frame)
              for frame in measured for value, limit in frame.residuals.values())
    return max(ranked, key=lambda item: item[0], default=(0.0, None))


def assemble(question, measured, units, pass_reason):
    """One `rea.review.result.v0` row from the per-frame measurements."""
    evidence = [row for frame in measured for row in frame.evidence]
    crosscheck = [row for frame in measured for row in frame.crosscheck]
    breaches = [item for frame in measured for item in frame.breaches]
    absent = [frame.missing for frame in measured if frame.missing is not None]
    worst, frame = decisive(measured)
    if breaches:
        verdict = "fail"
        confidence = round(1.0 - 1.0 / max(worst, _EPSILON), 6) if worst > 1.0 else 0.0
        reason = fail_reason(measured, units)
    elif absent:
        verdict = "unknown"
        confidence = 0.0
        reason = unknown_reason(absent[0], units)
    else:
        verdict = "pass"
        confidence = round(max(0.0, 1.0 - worst), 6)
        span = (f"frame {frame.number}" if len(measured) == 1
                else f"frames {', '.join(str(item.number) for item in measured)} "
                     f"(worst frame {frame.number})")
        reason = pass_reason(frame, span)
    return result_row(question, verdict, confidence, evidence, crosscheck, reason)


def _segment(item, units):
    unit = units.get(item["metric"], "")
    tail = f" {unit}" if unit else ""
    return (f"{item['metric']} {item['value']:.3f}{tail} exceeds "
            f"{item['threshold']:.3f}{tail}")


def fail_reason(measured, units):
    """Name every breach at its own frame, then only the witnesses that exist."""
    breaching = [frame for frame in measured if frame.breaches]
    parts = [f"frame {frame.number}: {_segment(item, units)}"
             for frame in breaching for item in frame.breaches]
    text = "posed residuals breach their limits - " + "; ".join(parts)
    notes = []
    for frame in breaching:
        missing = frame.missing
        if missing is not None:
            if missing["metric"].endswith("_mask_px"):
                notes.append(f"frame {frame.number} measured {missing['metric']} "
                             f"{missing['value']:g} px below its {missing['threshold']:g} px "
                             f"floor, so its centroid and reprojection are unavailable")
            elif frame.masks or frame.pixels:
                notes.append(f"frame {frame.number}'s pixel witness stopped at "
                             f"{missing['text']}; only the pixel rows listed for that frame "
                             f"were measured and nothing beyond them is claimed")
            else:
                notes.append(f"the pixel witness of frame {frame.number} is unavailable "
                             f"({missing['text']}), so no reprojection error and no mask area "
                             f"are reported for that frame")
        else:
            over = [item for item in frame.breaches if item["metric"].endswith("_px")]
            quiet = [item for item in frame.pixels
                     if item[0] not in {entry["metric"] for entry in over}]
            if quiet and not over:
                worst = max(quiet, key=lambda item: item[1])
                notes.append(f"frame {frame.number}'s projected landmarks still match their "
                             f"observed centroids within {worst[1]:.3f} px against "
                             f"{worst[2]:.3f} px")
            if frame.masks:
                areas = ", ".join(f"{role} {area} px" for role, area in frame.masks)
                notes.append(f"frame {frame.number}'s measured mask areas are {areas}")
    if notes:
        text = text + "; " + "; ".join(notes)
    return text


def unknown_reason(item, units):
    unit = units.get(item["metric"], "")
    tail = f" {unit}" if unit else ""
    value = f"{item['value']:.3f}{tail}"
    threshold = f"{item['threshold']:.3f}{tail}"
    return (f"frame {item['frame']}: {item['text']} ({item['metric']} {value} against "
            f"{threshold}); the inspected ROI is {item['roi']}")


def vector3(value):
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


def _numbers(value):
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or not value:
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


def member(mapping, key):
    """One raw member of a mapping, or None -- never a stand-in value."""
    return mapping.get(key) if isinstance(mapping, Mapping) else None


def _determinant(matrix):
    return (matrix[0][0] * (matrix[1][1] * matrix[2][2] - matrix[1][2] * matrix[2][1])
            - matrix[0][1] * (matrix[1][0] * matrix[2][2] - matrix[1][2] * matrix[2][0])
            + matrix[0][2] * (matrix[1][0] * matrix[2][1] - matrix[1][1] * matrix[2][0]))


def subtract(left, right):
    return tuple(left[index] - right[index] for index in range(3))


def midpoint(left, right):
    return tuple((left[index] + right[index]) / 2.0 for index in range(3))


def dot(left, right):
    return sum(left[index] * right[index] for index in range(3))


def cross(left, right):
    return (left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0])


def length(vector):
    return math.sqrt(dot(vector, vector))


def unit(vector):
    if vector is None:
        return None
    size = length(vector)
    if not math.isfinite(size) or size < _EPSILON:
        return None
    return tuple(component / size for component in vector)


def angle_deg(left, right):
    """The unsigned angle between two unit vectors, in degrees, or None."""
    if left is None or right is None:
        return None
    cosine = max(-1.0, min(1.0, dot(left, right)))
    return math.degrees(math.acos(cosine))


def reflect(point, plane_point, normal):
    """Mirror `point` across the plane through `plane_point` with unit `normal`."""
    offset = dot(subtract(point, plane_point), normal)
    return tuple(point[index] - 2.0 * offset * normal[index] for index in range(3))


def round_(value):
    return round(float(value), 6)
