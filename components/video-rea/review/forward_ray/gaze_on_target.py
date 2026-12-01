# SPDX-License-Identifier: AGPL-3.0-only
"""Answer `gaze_on_target` on the forward part of the eye ray.

The claim is "the eye-POV ray hits the named target, and the reticle stands on
it".  The geometry half is decided as an *interval* and never as a signed
distance that doubles as its own miss sentinel::

    along = d . (centre - origin)                 d unit length, metres
    miss  = |(centre - origin) - along * d|       perpendicular distance
    half  = scaled square root of the squared radius minus squared miss
    forward interval = [max(0, along - half), along + half]

A hit is a non-empty forward interval, `along + half >= max(0, along - half)`
(CTX_RV_methods.md:84: the entry is `max(0, ...)`, "origin inside the box returns
`0`", and "equality at `tmax` is a hit").  The first hit is the clamped entry, so
an eye that stands *inside* the named extent hits at 0 m, and the emitted numbers
can never contradict the verdict they decide.

The squared length of the perpendicular vector is compared with the squared radius
using the exact values of the input floats. Equality gives a point interval. The
half-chord square is scaled before it is converted to a float, so an intermediate
square can exceed the float range while the interval remains representable.
`ray_miss_m` reports the float distance. `ray_miss_vs_radius` records the exact
comparison as -1, 0 or 1, with 0 for tangency on the line.

Why the clamp is the whole point.  The earlier draft of this check returned
`along - sqrt(radius^2 - miss^2)` with `-1.0` as its miss sentinel, which is
negative for every `radius > along`: a dead-centre ray on a 0.40 m extent with
the nodal point 0.393 m ahead reported `ray_hit_distance_m -0.007`, and the
consumer's `if hit < 0.0` read a genuine hit as a miss.  That defect is read here
from the committed sibling, `components/video-rea/review/gaze/gaze_on_target.py`
`:688` (`return along - sqrt(max(0.0, radius * radius - miss * miss))`) and
`:374` (`if hit < 0.0:`) of `b064fa1152`; `RV_EYE_RAY_PIXEL_DISAGREEMENT_BRB`
(`b064fa1152`) and `RV_GAZE_ON_TARGET_BRA` (`9b482d6dc6`) are both OPEN, and no
review verdict for either is claimed here.  Here the sentinel is gone: the
interval endpoints are reported whenever the ray meets
the sphere, `ray_hit` is an explicit 0/1 register, and `ray_hit_distance_m` exists
only when there is a distance to report.  Widening the extent can therefore only
move the first hit towards the eye, never turn a hit into a miss.

Where the numbers come from.  Everything is reopened in the result:

* the eye facts of the frame -- `eyes[side].position_m` and `axis_world`, with the
  cited 7 mm nodal mount, `origin = position_m + 0.007 * axis_world`
  (CTX_RV_inputs3d.md:209, :218);
* the calibrated eye POV from `view(n, 'eye_left'|'eye_right')`. The frame checks
  resolution through `camera.status` and `camera.reason`, raster agreement through
  `camera.raster.extent`, and the pose through `camera.world_from_camera`. It uses
  `project(world) -> (crop-local pixel | None, depth_m, status)` and
  `ray(pixel) -> (origin, unit direction) | None` (review/inputs/adapter.py:20-22).
  A pixel is crop-local and half-open, and only `in_frame` is observable;
* the owned frame itself, in which the target mark and the reticle mark are
  measured independently as single tagged components.

The ray is taken at the principal point, never at the observed reticle, so the
two halves stay independent: a caller that moves only the reticle fails the pixel
clause with the geometry held fixed, and a caller that aims the eye elsewhere
fails the geometry clause while the marks stay aligned.  Casting the ray through
the observed reticle would collapse them into one.

Verdict order.  Calibration gates come first and answer `unknown`: a missing
`eyes[side]`, an unresolved view, a pose that disagrees with the facts by more
than `POSE_M` or `POSE_TILT_DEG`, a raster gate that is not the frame the caller
supplied.  `POSE_TILT_DEG` is a calibration residual of its own and is never the
caller's `angle_deg` aim band: widening the band cannot make a stale pose agree
with the frame facts. Missing or ambiguous marks answer `unknown` before the
geometry can decide the frame. With both marks observed, an empty forward
interval answers `fail`, including for a target wholly behind the eye whose
centre cannot be projected. A hit requires both projected pixel witnesses.

The mark search scans the full raster, so `roi_px` gives the full half-open
bounds and area. Each observed mark retains its own component bounds. A second
qualifying component makes a tag ambiguous. The component floor is `MIN_MARK_PX`.

The pixel tolerance is the caller's.  `tolerance_px` has no corpus value
(CTX_RV_methods.md:95, CTX_RV_fixtures.md:115), so a question that omits it is
`unknown` with `tolerance_px AUSENTE`; this module supplies no default that would
make an absent limit look measured.  `angle_deg`, the aim band, keeps the
contract's [TARGET] 1.0 deg only when the question states none.

`params` carries the target -- `centre_m`, `radius_m`, `target_name`, `eye_side`,
`reticle_rgb`, `target_rgb` and the echoed `tolerance_px` / `angle_deg` -- read
from `params` itself or from its nested `params` block.  Per-frame facts carry no
`targets` map to fall back on (CTX_RV_fixtures.md:141), so an absent extent is
`unknown`, never a guessed sphere.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from math import acos, degrees, hypot, isfinite, ldexp, nextafter, sqrt

import numpy as np

from review.inputs.adapter import InputRefused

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

#: The convention that decides the geometry half, stated once for the receipt.
HIT_CONVENTION = (
    "hit iff the forward interval [max(0, along - half), along + half] is non-empty;"
    " the first hit is max(0, along - half), so an origin inside the extent hits at 0 m"
    " and tangency at the exit point is a hit"
)
#: Nodal point offset along the eye axis, in metres [CITED: CTX_RV_inputs3d.md:209].
NODAL_OFFSET_M = 0.007
#: Smallest mark that can carry a centroid without a rasterisation bias dominating.
MIN_MARK_PX = 4
#: The contract's [TARGET] aim band, used only when the question states none.  The
#: pixel tolerance has no such default: CTX_RV_methods.md:95 makes it the caller's.
DEFAULT_ANGLE_DEG = 1.0
#: Largest accepted disagreement between the eye ray origin and the eye facts.
POSE_M = 0.001
#: Largest accepted disagreement between the recorded eye ray direction and
#: `axis_world`, in degrees.  A calibration residual, [TARGET] with no corpus
#: precedent, and deliberately independent of the caller's `angle_deg` aim band.
POSE_TILT_DEG = 1.0
#: Largest accepted disagreement between the adapter's `project` and its `ray`.
RAY_RESIDUAL_M = 1e-6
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
class _Interval:
    """The forward part of the ray against one named sphere, in metres.

    `meets` says the sphere is on the ray's line at all; `start` and `end` are the
    clamped entry and the exit, present only when they exist; `hit` says that
    interval is non-empty; `inside` says the eye stands within the extent.
    """

    meets: bool
    start: float
    end: float
    miss: float
    inside: bool
    hit: bool
    miss_vs_radius: int | None


@dataclass(frozen=True)
class _Pixels:
    """The pixel half of one frame: both marks, both projections and the residuals.

    Both marks are always measured, so the reticle-to-target gap and the reticle
    registration are reported even on a frame whose named centre cannot be
    projected; `target_px`, `target_error` and `residual` are None then, because
    there is no projection to compare them with.
    """

    axis_px: tuple
    target_px: tuple
    target: _Mark
    reticle: _Mark
    offset: float
    target_error: float
    reticle_error: float
    residual: float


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
    panel.  `facts` is keyed by that same one-based `n` and offers `facts[n]`.
    `view(n, name)` returns the calibrated view for `name` in `{'eye_left',
    'eye_right'}` -- an object whose `project` returns the frozen 3-tuple and
    whose `ray` returns the origin/direction pair.  `params` carries the question
    as this module's docstring lists.

    Malformed protocol use raises `ValueError`.  An absent input datum is not a
    crash: it returns `unknown`, because a question that cannot be observed is
    never silently a pass.
    """
    question_id = _question_id(params)
    pairs = _frames(frames)
    question, absence = _question(params)
    if question is None:
        return _absent_result(question_id, pairs, absence)
    if not pairs:
        return _absent_result(question_id, pairs, "no frame was supplied for observation")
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


def forward_interval(origin, direction, centre, radius):
    """Return the forward interval where one unit ray meets one named sphere.

    This is `HIT_CONVENTION` in code and the only place the geometry half is
    decided.  `origin` and `centre` are world points in metres, `direction` is a
    unit world direction and `radius` is the stated extent.  The returned
    `_Interval` carries the clamped entry, the exit, the perpendicular miss and
    the three registers a caller must not have to guess: `meets`, `hit` and
    `inside`.

    A non-finite origin, direction or centre answers a miss, as the corpus encodes
    it (CTX_RV_methods.md:84); a malformed vector, a direction with no direction, a
    non-positive extent, an unrepresentable separation or an unrepresentable
    forward endpoint raises `ValueError`.
    """
    start_point = _numbers(origin)
    axis = _numbers(direction)
    centre_point = _numbers(centre)
    if start_point is None or axis is None or centre_point is None:
        raise ValueError("origin, direction and centre must be three numbers each")
    if type(radius) is bool or not isinstance(radius, (int, float)):
        raise ValueError("radius must be a finite positive number")
    extent = float(radius)
    if not isfinite(extent) or extent <= 0.0:
        raise ValueError("radius must be a finite positive number")
    if any(not isfinite(item) for item in start_point + axis + centre_point):
        return _Interval(False, None, None, float("nan"), False, False, None)
    if _unit(axis) is None:
        raise ValueError("direction must have a direction")

    # Work with the supplied direction at its exact scale. Normalizing first
    # would round its components before the tangency comparison.
    exact_axis = tuple(map(Fraction, axis))
    offset = tuple(Fraction(c) - Fraction(o) for c, o in zip(centre_point, start_point))
    dot = _dot(offset, exact_axis)
    projection = dot / _dot(exact_axis, exact_axis)
    perpendicular = tuple(component - projection * direction
                          for component, direction in zip(offset, exact_axis))
    margin_sq = Fraction(extent)**2 - _dot(perpendicular, perpendicular)
    miss_vs_radius = (margin_sq < 0) - (margin_sq > 0)
    try:
        along = _scaled_sqrt(dot * projection)
        miss = hypot(*map(float, perpendicular))
    except OverflowError as error:
        raise ValueError("origin and centre are too far apart to measure") from error
    if not isfinite(along) or not isfinite(miss):
        raise ValueError("origin and centre are too far apart to measure")
    if miss_vs_radius > 0:
        return _Interval(False, None, None, miss, False, False, miss_vs_radius)

    if dot < 0:
        along = -along
    half = _scaled_sqrt(margin_sq)
    entry = along - half
    exit_ = along + half
    start = max(0.0, entry)
    if not isfinite(start) or not isfinite(exit_):
        raise ValueError("forward interval endpoints are too far apart to represent")
    hit = exit_ >= start
    return _Interval(True, start, exit_, miss, entry <= 0.0 <= exit_, hit, miss_vs_radius)


def refuse_live(seat, level="quick"):
    """Return the `refusals[]` record for a live capture or a model seat, or None.

    This unit is decided from the supplied eye-POV frames and the caller's
    calibration alone.  It carries no live capture, capsule session, network read
    or perception seat, so a request that needs one is refused by literal rather
    than answered with a fabricated verdict.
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


def _limit(params, key, default):
    """Return a finite positive tolerance from `params`, or `default` when absent."""
    value = _value(params, key)
    if value is None:
        return default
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
    tolerance = _value(params, "tolerance_px")
    if tolerance is None:
        return None, ("tolerance_px AUSENTE, so no limit bounds the pixel agreement; the"
                      " tolerance is the caller's and has no corpus value"
                      " (CTX_RV_methods.md:95)")
    tolerance = _param_positive(tolerance, "tolerance_px")
    angle = _limit(params, "angle_deg", DEFAULT_ANGLE_DEG)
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
    """Return validated `(n, uint8 HxWx3)` pairs in the order the caller gave them."""
    if frames is None:
        raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
    try:
        iterator = iter(frames)
    except TypeError:
        raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
    pairs = []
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
        pairs.append((number, array))
    return pairs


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
                                "optical axis", number, view_name)
    if refusal is not None:
        return _refused(number, whole, refusal)
    pair = _ray(camera, axis_px, number, view_name)
    if isinstance(pair, str):
        return _refused(number, whole, pair)
    ray_origin, ray_axis = pair
    gap = _distance(ray_origin, expected)
    tilt = _angle_between(ray_axis, unit_axis)
    if gap > POSE_M or tilt > POSE_TILT_DEG:
        return _refused(number, whole,
                        f"calibration inconsistent: the {view_name} ray of frame {number} starts"
                        f" {gap:.6f} m from position_m + {NODAL_OFFSET_M} m * axis_world and"
                        f" points {tilt:.6f} deg from axis_world, against {POSE_M} m and"
                        f" {POSE_TILT_DEG} deg")
    heading = _unit(_sub(question.centre, ray_origin))
    if heading is None:
        return _refused(number, whole,
                        f"extent AUSENTE: the eye origin of frame {number} and the named target"
                        f" centre give no sightline direction (they coincide, or their"
                        f" separation is not representable), so neither the aim error nor the"
                        f" forward interval can be stated")
    pixels, absence = _observed(camera, rgb, number, view_name, question, axis_px)
    if pixels is None:
        return _refused(number, whole, absence)
    interval = forward_interval(ray_origin, ray_axis, question.centre, question.radius)
    if interval.hit and absence is not None:
        return _refused(number, whole, absence)
    angle = _angle_between(ray_axis, heading)
    failures = []
    ratios = []
    if not interval.hit:
        failures.append(_geometry_clause(interval, question))
    ratios.append(_geometry_ratio(interval, question))
    if angle > question.angle_deg:
        failures.append(f"the recomputed aim error is {angle:.6f} deg against"
                        f" {question.angle_deg} deg")
    ratios.append(_fraction(angle, question.angle_deg))
    tolerance = question.tolerance_px
    if pixels.offset > tolerance:
        failures.append(f"the observed reticle sits {pixels.offset:.6f} px from the observed"
                        f" target against {tolerance} px")
    ratios.append(_fraction(pixels.offset, tolerance))
    if pixels.target_error is not None:
        if pixels.target_error > tolerance:
            failures.append(f"the observed target sits {pixels.target_error:.6f} px from its"
                            f" projection against {tolerance} px")
        ratios.append(_fraction(pixels.target_error, tolerance))
    if pixels.reticle_error > tolerance:
        failures.append(f"the observed reticle sits {pixels.reticle_error:.6f} px from the eye"
                        f" axis against {tolerance} px")
    ratios.append(_fraction(pixels.reticle_error, tolerance))
    if pixels.residual is not None:
        ratios.append(_fraction(pixels.residual, RAY_RESIDUAL_M))
    confidence = _confidence(failures, ratios)
    rows = _rows(number, whole, interval, pixels, question, angle)
    crosses = _crosses(number, view_name, side, pixels, question)
    if failures:
        return _Frame(number, "fail", rows, crosses, confidence,
                      _fail_note(number, failures, pixels))
    return _Frame(number, "pass", rows, crosses, confidence,
                  _pass_note(number, interval, pixels, question, angle))


def _observed(camera, rgb, number, view_name, question, axis_px):
    """Return both observed marks and any reason the pixel witness is incomplete."""
    marks, mark_absence = _marks(rgb, question)
    if mark_absence is not None:
        return None, mark_absence
    target_mark, reticle_mark = marks
    gap = _gap(target_mark.centroid, reticle_mark.centroid)
    reticle_error = _gap(reticle_mark.centroid, axis_px)
    target_px, absence = _project(camera, question.centre, "named target centre", number,
                                  view_name)
    if absence is not None:
        return _Pixels(axis_px, None, target_mark, reticle_mark, gap, None,
                       reticle_error, None), absence
    target_error = _gap(target_mark.centroid, target_px)
    probe = _ray(camera, target_px, number, view_name)
    if isinstance(probe, str):
        return _Pixels(axis_px, target_px, target_mark, reticle_mark, gap,
                       target_error, reticle_error, None), probe
    residual = _miss_distance(question.centre, probe)
    if not isfinite(residual) or residual > RAY_RESIDUAL_M:
        absence = (f"calibration inconsistent: view({number}, '{view_name}')"
                   f" projects the named target centre to"
                   f" ({target_px[0]:.6f}, {target_px[1]:.6f}) while its own ray"
                   f" there passes {residual:.9f} m from that centre, against"
                   f" {RAY_RESIDUAL_M} m")
        residual = None
    return _Pixels(axis_px, target_px, target_mark, reticle_mark, gap,
                   target_error, reticle_error, residual), absence


def _rows(number, window, interval, pixels, question, angle):
    """Return the evidence rows of one decided frame, interval first."""
    rows = [
        _row(number, window, "roi_px", _area(window), 1.0),
        _row(number, window, "ray_hit", 1.0 if interval.hit else 0.0, 1.0),
    ]
    if interval.meets:
        rows.append(_row(number, window, "forward_interval_start_m", interval.start, 0.0))
        rows.append(_row(number, window, "forward_interval_end_m", interval.end, 0.0))
        rows.append(_row(number, window, "eye_inside_target",
                         1.0 if interval.inside else 0.0, 1.0))
    if interval.hit:
        rows.append(_row(number, window, "ray_hit_distance_m", interval.start, 0.0))
    rows.append(_row(number, window, "ray_miss_m", interval.miss, question.radius))
    rows.append(_row(number, window, "ray_miss_vs_radius", interval.miss_vs_radius, 0.0))
    rows.append(_row(number, window, "aim_error_deg", angle, question.angle_deg))
    tolerance = question.tolerance_px
    rows.extend((
        _row(number, pixels.target.bbox, "target_mark_px", pixels.target.count,
             float(MIN_MARK_PX)),
        _row(number, pixels.reticle.bbox, "reticle_mark_px", pixels.reticle.count,
             float(MIN_MARK_PX)),
        _row(number, window, "reticle_target_offset_px", pixels.offset, tolerance),
        _row(number, pixels.reticle.bbox, "reticle_centre_error_px", pixels.reticle_error,
             tolerance),
    ))
    if pixels.target_error is not None:
        rows.append(_row(number, pixels.target.bbox, "target_centre_error_px",
                         pixels.target_error, tolerance))
    if pixels.residual is not None:
        rows.append(_row(number, window, "projection_ray_residual_m", pixels.residual,
                         RAY_RESIDUAL_M))
    return tuple(rows)


def _crosses(number, view_name, side, pixels, question):
    """Return the projected-versus-observed witness rows of one decided frame."""
    tolerance = question.tolerance_px
    crosses = [_cross(f"eye_axis_{side}@f{number}", pixels.axis_px, pixels.reticle.centroid,
                      pixels.reticle_error, tolerance)]
    if pixels.target_px is not None:
        crosses.append(_cross(f"target_centre_{view_name}@f{number}", pixels.target_px,
                              pixels.target.centroid, pixels.target_error, tolerance))
    return tuple(crosses)


def _geometry_clause(interval, question):
    """Return the one sentence naming why the forward interval decided a miss.

    Significant digits keep very small and very large misses readable in prose.
    """
    if not interval.meets:
        if interval.miss <= question.radius:
            return ("the axial ray misses the named sphere: the exact perpendicular distance"
                    f" exceeds the {question.radius} m extent before rounding")
        return (f"the axial ray misses the named sphere, passing {interval.miss:.6g} m from its"
                f" centre against the {question.radius} m extent, so no forward interval exists")
    return (f"the named sphere lies wholly behind the eye: its forward interval would end at"
            f" {interval.end:.6g} m, before the forward part of the ray starts at 0 m")


def _geometry_ratio(interval, question):
    """Return the geometry margin as a fraction of the stated extent."""
    ratio = _fraction(interval.miss, question.radius)
    if not interval.meets:
        # A miss that rounds to the radius has minimal confidence headroom.
        return max(ratio, nextafter(1.0, float("inf")))
    if interval.end is not None and interval.end < 0.0:
        ratio = max(ratio, _fraction(-interval.end, question.radius))
    return ratio


def _pass_note(number, interval, pixels, question, angle):
    """Return the one sentence a passing frame states, interval included."""
    if interval.inside:
        opening = (f"frame {number} stands inside the named extent, so its forward interval"
                   f" begins at {interval.start:.6f} m and leaves the extent at"
                   f" {interval.end:.6f} m")
    else:
        opening = (f"frame {number} first hits at {interval.start:.6f} m on the forward interval"
                   f" [{interval.start:.6f}, {interval.end:.6f}] m")
    return (f"{opening}, with the reticle {pixels.offset:.6f} px from the target and a"
            f" {angle:.6f} deg aim error, inside {question.tolerance_px} px and"
            f" {question.angle_deg} deg")


def _fail_note(number, failures, pixels):
    """Return the one sentence a failing frame states, with both pixel witnesses."""
    return (f"frame {number} shows {_join(failures)}, with the observed reticle at"
            f" ({pixels.reticle.centroid[0]:.6f}, {pixels.reticle.centroid[1]:.6f}) and the"
            f" observed target at ({pixels.target.centroid[0]:.6f},"
            f" {pixels.target.centroid[1]:.6f})")


def _refused(number, bbox, reason):
    """Return an `unknown` frame that cites the region it had to observe."""
    row = _row(number, bbox, "roi_px", _area(bbox), 1.0)
    return _Frame(number, "unknown", (row,), (), 0.0, reason)


def _absent_result(question_id, pairs, absence):
    """Return the `unknown` row for a question whose target data is absent."""
    if pairs:
        number, rgb = pairs[0]
        bbox = (0, 0, int(rgb.shape[1]), int(rgb.shape[0]))
    else:
        number, bbox = 0, (0, 0, 0, 0)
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
    rows = _rows_of(getattr(camera, "world_from_camera", None))
    if rows is None:
        return None
    origin = (rows[0][3], rows[1][3], rows[2][3])
    forward = _unit((-rows[0][2], -rows[1][2], -rows[2][2]))
    if forward is None or not all(map(isfinite, origin)):
        return None
    return origin, forward


def _rows_of(matrix):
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


def _project(camera, world, label, number, view_name):
    """Return `(crop-local pixel, None)` or `(None, refusal)` from the frozen 3-tuple."""
    project = getattr(camera, "project", None)
    if not callable(project):
        return None, (f"calibration AUSENTE: view({number}, '{view_name}') offers no"
                      f" project(world) returning (pixel, depth_m, status)")
    try:
        result = project(world)
    except InputRefused as refusal:
        if refusal.code != "projection_invalid":
            raise
        return None, f"extent AUSENTE: the {label} of frame {number} has {refusal}"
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
    """Return the two tagged marks or the reason they could not be observed."""
    target, target_count = _mark(rgb, question.target_rgb)
    reticle, reticle_count = _mark(rgb, question.reticle_rgb)
    if target is None:
        return None, _no_mark("target_rgb", question.target_rgb, target_count)
    if reticle is None:
        return None, _no_mark("reticle_rgb", question.reticle_rgb, reticle_count)
    return (target, reticle), None


def _no_mark(key, tag, count):
    """Return the refusal naming how many qualifying components the tag has."""
    if count == 0:
        return (f"marks AUSENTE: {key} {tag} tags no component of at least {MIN_MARK_PX} px")
    return (f"marks ambiguous: {key} {tag} tags {count} components of at least {MIN_MARK_PX} px,"
            f" so the mark is not a single tagged component")


def _mark(rgb, tag):
    """Return the unique qualifying mark and the number of qualifying components.

    The `MIN_MARK_PX` floor is applied per component, not to the tag's total count: a
    stray speck of the tag colour that is too small to carry a centroid is ignored
    rather than allowed to silence a mark that does.
    """
    mask = np.all(rgb == np.asarray(tag, dtype=np.uint8), axis=2)
    blobs = [blob for blob in _components(mask) if len(blob) >= MIN_MARK_PX]
    if len(blobs) != 1:
        return None, len(blobs)
    blob = blobs[0]
    rows = [row for row, _ in blob]
    columns = [column for _, column in blob]
    return _Mark(len(blob), (sum(columns) / len(blob) + 0.5, sum(rows) / len(blob) + 0.5),
                  _box(blob)), 1


def _box(blob):
    """Return the half-open bbox of one connected component."""
    rows = [row for row, _ in blob]
    columns = [column for _, column in blob]
    return (min(columns), min(rows), max(columns) + 1, max(rows) + 1)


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


def _miss_distance(centre, ray):
    """Return the perpendicular distance from a world point to a ray.

    The perpendicular is built as a vector -- `offset - along * direction` -- and
    measured.  The algebraically equal `|offset|^2 - along^2` is not used: it
    subtracts two nearly equal squares, which cancels exactly the small offsets this
    check must resolve, so a centre 1e-9 m off a 0.393 m ray reported a miss of
    exactly 0.0 m.  A component that overflows stays `inf`/`nan` instead of being
    folded to zero by a `max`, so an unmeasurable separation is refused by the
    caller rather than reported as a point exactly on the ray.
    """
    origin, direction = ray
    offset = _sub(centre, origin)
    along = _dot(offset, direction)
    if not isfinite(along):
        return float("nan")
    perpendicular = tuple(offset[index] - along * direction[index] for index in range(3))
    return _length(perpendicular)


def _unit(vector):
    """Return the unit vector, or None when the input cannot be normalised."""
    if vector is None or not all(map(isfinite, vector)):
        return None
    length = _length(vector)
    if not isfinite(length) or length <= 1e-12:
        return None
    return tuple(item / length for item in vector)


def _numbers(value):
    """Return three floats from untrusted data, or None when it is not three numbers."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    try:
        return tuple(float(item) for item in items)
    except (TypeError, ValueError):
        return None


def _triple(value):
    """Return a finite 3-vector from untrusted data, or None."""
    point = _numbers(value)
    return point if point is not None and all(map(isfinite, point)) else None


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
    return hypot(*vector)


def _scaled_sqrt(square):
    """Take the root of a non-negative Fraction without converting its full square."""
    if square == 0:
        return 0.0
    # Remove an even power of two to keep the radicand near unity in binary64.
    exponent = (square.numerator.bit_length() - square.denominator.bit_length()) // 2
    scaled = square * Fraction(2)**(-2 * exponent)
    return ldexp(sqrt(float(scaled)), exponent)


def _distance(left, right):
    """Return the Euclidean distance between two world points, in metres."""
    return _length(tuple(left[index] - right[index] for index in range(3)))


def _gap(left, right):
    """Return the Euclidean distance between two crop-local pixels, in pixels."""
    return hypot(left[0] - right[0], left[1] - right[1])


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
        return max(0.0, min(1.0, worst - 1.0))
    return max(0.0, min(1.0, 1.0 - max(ratios)))


def _area(bbox):
    """Return the pixel area of a half-open bbox."""
    return float(max(0, bbox[2] - bbox[0]) * max(0, bbox[3] - bbox[1]))


def _join(clauses):
    """Join failure clauses into one English list."""
    if len(clauses) == 1:
        return clauses[0]
    return ", ".join(clauses[:-1]) + " and " + clauses[-1]


def _row(frame, bbox, metric, value, threshold):
    """Return one `rea.review.result.v0` evidence row."""
    if not all(map(isfinite, (value, threshold))):
        raise ValueError(f"non-finite evidence for {metric}")
    return {"frame": frame, "bbox": [int(item) for item in bbox], "metric": metric,
            "value": value, "threshold": threshold, "image": ""}


def _cross(fact, projected, observed, error, tolerance):
    """Return one `rea.review.result.v0` facts crosscheck row."""
    if not all(map(isfinite, (*projected, *observed, error, tolerance))):
        raise ValueError(f"non-finite pixel crosscheck for {fact}")
    return {"fact": fact, "projected_px": list(projected), "observed_px": list(observed),
            "error_px": error, "tolerance_px": tolerance}


def _result(question_id, verdict, confidence, evidence, crosscheck, reason):
    """Return the exact six-key result row the review contract requires."""
    return {"id": question_id, "verdict": verdict, "confidence": confidence,
            "evidence": list(evidence), "facts_crosscheck": list(crosscheck),
            "reason": reason}


def _reason(question, observed, verdict):
    """Return one sentence naming the decisive numbers, with no unexplained score."""
    side = question.eye_side
    name = question.name
    if verdict == "fail":
        decisive = max((item for item in observed if item.verdict == "fail"),
                       key=lambda item: item.confidence)
        return f"the {side} eye axis does not stand on {name}: {decisive.note}"
    if verdict == "pass":
        binding = min(observed, key=lambda item: item.confidence)
        return f"the {side} eye axis stands on {name}: {binding.note}"
    skipped = [item for item in observed if item.verdict == "unknown"]
    note = skipped[0].note if skipped else "no frame was supplied for observation"
    return f"no frame decided whether the {side} eye axis stands on {name}: {note}"
