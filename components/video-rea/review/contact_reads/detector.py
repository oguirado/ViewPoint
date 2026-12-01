# SPDX-License-Identifier: AGPL-3.0-only
"""Answer `contact_reads` from a declared cap displacement and the shot pixels.

The claim is "the hand visibly touches the PLAY cap at the declared frame, and the
cap really travelled".  It is decided from two independent inputs, and both must
agree:

* geometric half -- `play_cap_position_m` in the facts of `params['before_frame']`
  and of `params['contact_frame']` declares how far the cap moved, in metres.
  Each declared position is projected through *that frame's own* calibrated view,
  so camera motion is carried by the calibration and is never read as cap travel:
   the contact camera also projects the before anchor to predict the apparent
   displacement of a stationary cap.
* pixel half -- the two supplied frames are segmented by flat tag colour.  The
  hand tag and the cap tag are measured independently in the contact frame, and
  the cap tag is also measured in the before frame.  The visible hand-to-cap edge
  distance at the contact frame is the touch; the observed cap centroid
   displacement across the two frames is compared with the projected one.
   Subtracting the stationary prediction from the observed displacement measures
   scene-relative travel for the pixel floor.

`params['hand_rgb']` and `params['cap_rgb']` are the only source of the two
regions.  The lane carries no hand and no cap matte (AUSENTE), so a question that
names one is refused by literal rather than answered from an invented pass: this
unit measures the RGB the caller supplied and nothing else.

The edge distance is measured between *occupied pixels*, never between the two
tags' bounding boxes: it is the minimum distance between the pixel centres of the
hand mask and of the cap mask (their 4-boundaries, which carry the closest pair).
Two abutting lattice pixels therefore read 1.0 px -- the cited value for a touching
hand (CTX_RV_fixtures.md:116) -- with 1.5 px as the declared contact tolerance, and
a tag whose box merely abuts, surrounds or overlaps the cap's box cannot report a
0.0 gap its pixels do not have.  A tag is used only as one visible patch: below
`MIN_REGION_PX` it is unobservable and above `MAX_REGION_FRACTION` of the frame it
is a surface rather than a hand or a cap, so both refuse instead of measuring.
Overlapping tags are out of model -- the cap landmark is the visible cap patch's
centroid, so a hand that occludes part of the cap moves it -- and are reported as
they measure, never assumed clear.  Every bbox reported here is half-open and
crop-local, like the media the caller passes.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import ceil, dist, isfinite

import numpy as np

from review.contact_pixels import contact_reads as accepted
from review.pose_residuals.geometry import require_fixture

LIVE_PARKED = accepted.LIVE_PARKED
OFFLINE_SEAT = accepted.OFFLINE_SEAT
refuse_live = accepted.refuse_live
#: A tag region smaller than this cannot carry a centroid without a rasterisation bias.
MIN_REGION_PX = 16
#: A flat colour above this share of the frame is a surface, not a hand or cap patch [TARGET].
MAX_REGION_FRACTION = 0.25
#: The contract's [TARGET] thresholds, used when the question states none.
DEFAULT_CONTACT_GAP_PX = 1.5
DEFAULT_MIN_TRAVEL_M = 0.020
DEFAULT_TOLERANCE_PX = 2.0
#: Observation window kept around a measured point when a clause refuses.
ROI_MARGIN_PX = 8
#: The one fact that declares where the cap is; the lane carries no other anchor.
CAP_FACT = "play_cap_position_m"
#: Params that ask for a matte this lane does not have; the role is refused, never faked.
MATTE_KEYS = ("hand_role", "cap_role", "hand_matte", "cap_matte", "hand_mask", "cap_mask")
#: Ratio reported for a violated floor that cannot be divided, so receipts stay finite.
MAX_RATIO = 1e6

RESULT_KEYS = accepted.RESULT_KEYS
EVIDENCE_KEYS = accepted.EVIDENCE_KEYS
CROSSCHECK_KEYS = accepted.CROSSCHECK_KEYS


@dataclass(frozen=True)
class _Question:
    """A validated `contact_reads` question."""

    contact_frame: int
    hand_rgb: tuple
    cap_rgb: tuple
    contact_gap_px: float
    min_travel_m: float | None
    min_travel_px: float | None
    tolerance_px: float


@dataclass(frozen=True)
class _Mark:
    """One tagged region, measured from the supplied pixels alone."""

    count: int
    centroid: tuple
    bbox: tuple
    edge: np.ndarray


@dataclass(frozen=True)
class _Seen:
    """What one declared frame yielded: its anchor, projection, regions and refusals."""

    number: int
    shape: tuple | None
    anchor: tuple | None = None
    projected: tuple | None = None
    cap: _Mark | None = None
    hand: _Mark | None = None
    refusal: str | None = None
    hand_refusal: str | None = None
    camera: object = None


@dataclass(frozen=True)
class _Clause:
    """One decided part of the claim: pass, fail or unknown, with its own evidence."""

    verdict: str
    ratio: float
    rows: tuple
    crosses: tuple
    note: str
    required_observation_missing: bool = False


def evaluate(frames, facts, view, params):
    """Return one `rea.review.result.v0` result row for a `contact_reads` question.

    `frames` yields ordered `(one-based n, RGB uint8 HxWx3)` pairs; the two frames
    the question declares are selected by number and any other supplied frame is
    ignored.  `facts` is keyed by that same one-based `n` and carries
    `play_cap_position_m`.  `view(n, 'shot')` returns the calibrated shot view of
    frame `n`, whose `project(world_point)` answers `(pixel, depth_m, status)` or a
    record carrying `pixel` and `status`.  `params` carries `id`, `before_frame`,
    `contact_frame`, `hand_rgb`, `cap_rgb`, `gap_px`,
    `displacement_tolerance_px` and `min_travel_px`. Legacy questions may
    use `contact_gap_px`, `tolerance_px` and a floor in metres (`min_travel_m`).

    An absent observation returns `unknown` with a supplied declared ROI.
    Malformed protocol use or a lack of any declared raster raises `ValueError`.
    """
    require_fixture(params)
    question_id = _question_id(params)
    before_frame = _frame_number(params, "before_frame")
    contact_frame = _frame_number(params, "contact_frame")
    if before_frame is not None and contact_frame is not None and before_frame >= contact_frame:
        raise ValueError("params['before_frame'] must precede params['contact_frame']")

    by_number = dict(_frames(frames, {before_frame, contact_frame}))
    before_rgb = by_number.get(before_frame)
    contact_rgb = by_number.get(contact_frame)
    if before_rgb is None and contact_rgb is None:
        raise ValueError("rea.review.result.v0 requires pixel evidence from a supplied declared frame")
    witness = ((contact_frame, contact_rgb) if contact_rgb is not None
               else (before_frame, before_rgb))
    question, absence = _question(params, before_frame, contact_frame)
    if question is None:
        return _unknown_result(question_id, witness, absence)
    observed = (_observe(before_rgb, before_frame, facts, view, question, want_hand=False),
                _observe(contact_rgb, contact_frame, facts, view, question, want_hand=True))
    clauses = _clauses(observed, question)
    verdict, confidence = _verdict(clauses)
    evidence = [row for clause in clauses for row in clause.rows]
    if verdict == "unknown" and not any(row["metric"] == "roi_px" for row in evidence):
        evidence.append(_raster_roi(*witness))
    return accepted._result(question_id, verdict, confidence, evidence,
                            (cross for clause in clauses for cross in clause.crosses),
                            _reason(question, clauses, verdict))


def _unknown_result(question_id, witness, absence):
    """Return the `unknown` row for a question that was refused before any observation."""
    return accepted._result(question_id, "unknown", 0.0, (_raster_roi(*witness),), (), absence)


def _raster_roi(number, rgb):
    """Cite the full area of a supplied declared raster."""
    roi = (0, 0, rgb.shape[1], rgb.shape[0])
    return _row(number, roi, "roi_px", _area(roi), 1.0)


def _question_id(params):
    """Return the question id the result must echo, refusing a malformed one."""
    question_id = params.get("id")
    if type(question_id) is not str or not question_id:
        raise ValueError("params['id'] must be a non-empty string")
    return question_id


def _question(params, before_frame, contact_frame):
    """Return `(_Question, None)`, or `(None, absence)` for an absent input datum."""
    for key in MATTE_KEYS:
        if params.get(key) is not None:
            return None, (f"params['{key}'] asks for a hand or cap matte: the real lane carries"
                          f" neither, so the region is measured from the supplied RGB and is"
                          f" never invented")
    if contact_frame is None:
        return None, "contact_frame AUSENTE, so no frame is declared for the touch"
    if before_frame is None:
        return None, "before_frame AUSENTE, so no declared cap displacement can be measured"
    hand = _optional_rgb(params, "hand_rgb")
    cap = _optional_rgb(params, "cap_rgb")
    if hand is None or cap is None:
        return None, "hand_rgb / cap_rgb AUSENTE, so the two regions cannot be separated"
    if hand == cap:
        return None, "hand_rgb equals cap_rgb, so the two regions are ambiguous"
    travel_px = _number(params, "min_travel_px")
    travel_m = _number(params, "min_travel_m", DEFAULT_MIN_TRAVEL_M if travel_px is None else None)
    return _Question(contact_frame, hand, cap,
                     _tolerance(params, "gap_px", "contact_gap_px", DEFAULT_CONTACT_GAP_PX),
                     travel_m, travel_px,
                     _tolerance(params, "displacement_tolerance_px", "tolerance_px",
                                DEFAULT_TOLERANCE_PX)), None


def _frame_number(params, key):
    """Return a declared one-based frame number, or None when the question omits it."""
    value = params.get(key)
    if value is None:
        return None
    if type(value) is not int or value < 1:
        raise ValueError(f"params['{key}'] must be a one-based integer frame number")
    return value


def _number(params, key, default=None):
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


def _tolerance(params, key, legacy_key, default):
    """Accept both spellings when they describe the same tolerance."""
    declared = _number(params, key)
    legacy = _number(params, legacy_key, default if declared is None else None)
    if declared is None:
        return legacy
    if legacy is not None and declared != legacy:
        raise ValueError(f"params['{key}'] and params['{legacy_key}'] disagree")
    return declared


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


def _frames(frames, declared_numbers):
    """Validate all pairs and retain snapshots of the declared frames."""
    pairs = []
    seen = set()
    for item in frames:
        if isinstance(item, (str, bytes)) or not isinstance(item, Sequence) or len(item) != 2:
            raise ValueError("frames must yield (one-based frame number, RGB uint8 HxWx3) pairs")
        number, rgb = item
        if type(number) is not int or number < 1:
            raise ValueError("frame numbers are one-based integers")
        if number in seen:
            raise ValueError(f"frame {number} was supplied twice, so its pixels are ambiguous")
        seen.add(number)
        array = np.asarray(rgb)
        if array.dtype != np.uint8:
            raise ValueError("frames must be uint8: a float raster would be a different oracle")
        if array.ndim != 3 or array.shape[2] != 3 or 0 in array.shape[:2]:
            raise ValueError("frames must be HxWx3 with positive extent")
        if number in declared_numbers:
            pairs.append((number, array.copy()))
    return pairs


def _observe(rgb, number, facts, view, question, want_hand):
    """Measure one declared frame, stopping at the first absence it cannot pass."""
    if rgb is None:
        return _Seen(number, None, refusal=f"frame {number} was not supplied")
    shape = rgb.shape[:2]
    anchor = _anchor(facts, number)
    if anchor is None:
        return _Seen(number, shape,
                     refusal=f"anchor AUSENTE: the facts of frame {number} carry no {CAP_FACT}")
    camera, refusal = accepted._shot_camera(view, number)
    if refusal is not None:
        return _Seen(number, shape, anchor, refusal=refusal)
    projected, refusal = accepted._project(camera, anchor, number)
    if refusal is not None:
        return _Seen(number, shape, anchor, refusal=refusal)
    if not (0 <= projected[0] < shape[1] and 0 <= projected[1] < shape[0]):
        return _Seen(number, shape, anchor,
                     refusal=f"extent AUSENTE: projected {CAP_FACT} leaves frame {number}")
    cap, cap_refusal = _mark(rgb, question.cap_rgb, "cap", number)
    if cap is None:
        return _Seen(number, shape, anchor, projected, refusal=cap_refusal)
    hand = hand_refusal = None
    if want_hand:
        hand, hand_refusal = _mark(rgb, question.hand_rgb, "hand", number)
    return _Seen(number, shape, anchor, projected, cap, hand, hand_refusal=hand_refusal,
                 camera=camera)


def _clauses(observed, question):
    """Decide every clause the claim needs, in the order the receipt cites them."""
    before, contact = observed
    clauses = []
    for seen in observed:
        clauses.append(_frame_clause(seen, question))
    for builder in (_travel_clause, _residual_clause, _scene_travel_clause, _touch_clause):
        clause = builder(before, contact, question)
        if clause is not None:
            clauses.append(clause)
    return clauses


def _frame_clause(seen, question):
    """Decide whether the observed cap sits where that frame's calibration projects it."""
    if seen.refusal is not None:
        return _unknown_clause(seen, question, seen.refusal)
    error = dist(seen.cap.centroid, seen.projected)
    ratio = error / question.tolerance_px
    rows = (_row(seen.number, seen.cap.bbox, "cap_position_error_px", error,
                 question.tolerance_px),
            _row(seen.number, seen.cap.bbox, "cap_region_px", seen.cap.count,
                 float(MIN_REGION_PX)))
    crosses = (_cross(f"{CAP_FACT}@f{seen.number}", seen.projected, seen.cap.centroid, error,
                      question.tolerance_px),)
    note = (f"frame {seen.number} projects {CAP_FACT} to"
            f" ({seen.projected[0]:.6f}, {seen.projected[1]:.6f}) against an observed"
            f" ({seen.cap.centroid[0]:.6f}, {seen.cap.centroid[1]:.6f}), a {error:.6f} px"
            f" residual against {question.tolerance_px} px")
    return _Clause("fail" if error > question.tolerance_px else "pass", ratio, rows, crosses, note)


def _travel_clause(before, contact, question):
    """Decide the declared cap displacement, in metres, from the two declared anchors."""
    if question.min_travel_m is None or before.anchor is None or contact.anchor is None:
        return None
    travel = dist(before.anchor, contact.anchor)
    ratio = question.min_travel_m / travel if travel > 0.0 else MAX_RATIO
    bbox = contact.cap.bbox if contact.cap is not None else _roi(contact.shape, (), 0)
    rows = (_row(contact.number, bbox, "cap_travel_m", travel, question.min_travel_m),)
    note = (f"{CAP_FACT} moves {travel:.6f} m between frames {before.number} and"
            f" {contact.number} against {question.min_travel_m} m")
    return _Clause("fail" if travel < question.min_travel_m else "pass", ratio, rows, (), note)


def _residual_clause(before, contact, question):
    """Decide the observed cap displacement against the calibrated one, per own camera."""
    if None in (before.projected, before.cap, contact.projected, contact.cap):
        return None
    observed = (contact.cap.centroid[0] - before.cap.centroid[0],
                contact.cap.centroid[1] - before.cap.centroid[1])
    projected = (contact.projected[0] - before.projected[0],
                 contact.projected[1] - before.projected[1])
    residual = dist(observed, projected)
    ratio = residual / question.tolerance_px
    rows = (_row(contact.number, contact.cap.bbox, "cap_displacement_residual_px", residual,
                 question.tolerance_px),)
    crosses = (_cross(f"cap_displacement_px@f{before.number}->f{contact.number}", projected,
                      observed, residual, question.tolerance_px),)
    note = (f"the observed cap displacement of ({observed[0]:.6f}, {observed[1]:.6f}) px"
            f" against the projected ({projected[0]:.6f}, {projected[1]:.6f}) px"
            f" leaves a {residual:.6f} px residual, against"
            f" {question.tolerance_px} px")
    return _Clause("fail" if residual > question.tolerance_px else "pass", ratio, rows, crosses,
                   note)


def _scene_travel_clause(before, contact, question):
    """Measure cap travel against the camera-only prediction for a stationary cap."""
    if before.cap is None or contact.cap is None:
        return None
    still, refusal = accepted._project(contact.camera, before.anchor, before.number)
    if refusal is not None:
        if refusal.startswith("calibration AUSENTE:"):
            refusal = "calibration AUSENTE: project() raised"
        note = (f"camera-only projection of frame {before.number}'s {CAP_FACT}"
                f" through frame {contact.number}'s shot camera: {refusal}")
        return _unknown_clause(contact, question, note, required=True)
    observed = tuple(end - start for end, start in zip(contact.cap.centroid, before.cap.centroid))
    camera_only = tuple(end - start for end, start in zip(still, before.projected))
    travel = dist(observed, camera_only)
    floor = question.min_travel_px
    rows = ()
    ratio = 0.0
    if floor is not None:
        rows = (_row(contact.number, contact.cap.bbox, "cap_travel_px", travel, floor),)
        ratio = floor / travel if travel > 0.0 else MAX_RATIO
        if travel < floor:
            return _Clause("fail", ratio, rows, (),
                           f"the cap travels {travel:.6f} px after camera compensation"
                           f" against {floor} px")
    if travel <= question.tolerance_px:
        note = (f"camera motion alone fits within {question.tolerance_px} px"
                f" (residual {travel:.6f} px)")
        roi = _unknown_clause(contact, question, note, required=False)
        return _Clause("unknown", 0.0, rows + roi.rows, (), note)
    return _Clause("pass", ratio, rows, (), "")


def _touch_clause(before, contact, question):
    """Decide the visible hand-to-cap edge distance at the declared contact frame."""
    if contact.cap is None or contact.refusal is not None:
        return None
    if contact.hand is None:
        return _unknown_clause(contact, question, contact.hand_refusal)
    gap, _, _ = accepted.nearest_pair_points(contact.hand.edge, contact.cap.edge)
    ratio = gap / question.contact_gap_px
    rows = (_row(contact.number, _union(contact.hand.bbox, contact.cap.bbox),
                 "hand_cap_gap_px", gap, question.contact_gap_px),
            _row(contact.number, contact.hand.bbox, "hand_region_px", contact.hand.count,
                 float(MIN_REGION_PX)))
    note = (f"the nearest hand pixel sits {gap:.6f} px from the nearest cap pixel at frame"
            f" {contact.number} against {question.contact_gap_px} px")
    return _Clause("fail" if gap > question.contact_gap_px else "pass", ratio, rows, (), note)


def _unknown_clause(seen, question, note, required=True):
    """Return an `unknown` clause that cites the region of interest it had to observe."""
    if seen.shape is None:
        return _Clause("unknown", 0.0, (), (), note, required)
    points = tuple(point for point in (seen.projected,
                                       seen.cap.centroid if seen.cap is not None else None,
                                       seen.hand.centroid if seen.hand is not None else None)
                   if point is not None)
    roi = _roi(seen.shape, points, question.tolerance_px)
    return _Clause("unknown", 0.0, (_row(seen.number, roi, "roi_px", _area(roi), 1.0),), (),
                   note, required)


def _verdict(clauses):
    """Require the declared observations before deciding the contact claim."""
    if any(clause.required_observation_missing for clause in clauses):
        return "unknown", 0.0
    failed = [clause for clause in clauses if clause.verdict == "fail"]
    if failed:
        return "fail", accepted._round(min(1.0, min(clause.ratio for clause in failed) - 1.0))
    if any(clause.verdict == "unknown" for clause in clauses):
        return "unknown", 0.0
    return "pass", accepted._round(min(1.0, 1.0 - max(clause.ratio for clause in clauses)))


def _reason(question, clauses, verdict):
    """Return one sentence naming the decisive numbers, with no unexplained score."""
    frame = question.contact_frame
    if verdict == "fail":
        decisive = max((clause for clause in clauses if clause.verdict == "fail"),
                       key=lambda clause: clause.ratio)
        return f"the contact does not read at frame {frame}: {decisive.note}"
    if verdict == "pass":
        travel = []
        if question.min_travel_m is not None:
            travel.append(f"a {_reported(clauses, 'cap_travel_m'):.6f} m declared cap displacement"
                          f" against {question.min_travel_m} m")
        if question.min_travel_px is not None:
            travel.append(f"a {_reported(clauses, 'cap_travel_px'):.6f} px camera-compensated cap"
                          f" displacement against {question.min_travel_px} px")
        return (f"the contact reads at frame {frame}: a"
                f" {_reported(clauses, 'hand_cap_gap_px'):.6f} px hand-to-cap gap against"
                f" {question.contact_gap_px} px, {', '.join(travel)} and a"
                f" {_reported(clauses, 'cap_displacement_residual_px'):.6f} px displacement"
                f" residual against {question.tolerance_px} px")
    notes = [clause.note for clause in clauses if clause.verdict == "unknown"]
    notes.extend(f"measured failure: {clause.note}" for clause in clauses
                 if clause.verdict == "fail")
    return f"whether the contact reads at frame {frame} is unknown: {'. '.join(notes)}"


def _reported(clauses, metric):
    """Read a required measured metric from a passing clause set."""
    for clause in clauses:
        for row in clause.rows:
            if row["metric"] == metric:
                return row["value"]
    raise RuntimeError(f"passing contact is missing evidence for {metric}")


def _anchor(facts, number):
    """Return `play_cap_position_m` for one frame, or None when the facts lack it."""
    record = _record(facts, number)
    if not isinstance(record, Mapping):
        return None
    return _vector(record.get(CAP_FACT))


def _record(facts, number):
    """Return the facts record of one frame from a mapping, a sequence or any indexable."""
    if facts is None or isinstance(facts, (str, bytes)) or not hasattr(facts, "__getitem__"):
        raise ValueError("facts must be keyed by one-based frame number")
    try:
        return facts[number]
    except (KeyError, IndexError, TypeError):
        return None


def _vector(value):
    """Return a finite 3-vector from untrusted facts, or None."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 3:
        return None
    if any(type(item) is bool or not isinstance(item, (int, float)) for item in value):
        return None
    vector = tuple(float(item) for item in value)
    return vector if all(map(isfinite, vector)) else None


def _mark(rgb, tag, role, number):
    """Return `(mark, None)`, or `(None, refusal)` when the tag is not one visible patch.

    Only the tag's own pixels are measured: the count, the pixel-centre centroid, the
    half-open bbox and the pixel centres of the region's 4-boundary, which carry the
    exact nearest-pixel distance to the other tag.  A tag is refused when it is too
    small to carry a centroid, when it is not one component, when it is a flat surface
    covering more than `MAX_REGION_FRACTION` of the frame, or when it spans the frame.
    The refusal names the role, the tag it was given and the frame it was looked for in.
    """
    mask = np.all(rgb == np.asarray(tag, dtype=np.uint8), axis=2)
    height, width = mask.shape
    count = int(mask.sum())
    ceiling = int(MAX_REGION_FRACTION * mask.size)
    if count < MIN_REGION_PX:
        return None, _absent(role, tag,
                             f"tags no single component of at least {MIN_REGION_PX} px", number)
    if count > ceiling:
        return None, _absent(role, tag,
                             f"tags {count} px of the {mask.size} px frame, over the"
                             f" {ceiling} px patch ceiling, so it is a surface rather than a"
                             f" patch", number)
    blobs = _components(mask)
    if len(blobs) != 1:
        return None, _absent(role, tag,
                             f"tags no single component of at least {MIN_REGION_PX} px", number)
    rows = [row for row, _ in blobs[0]]
    columns = [column for _, column in blobs[0]]
    bbox = (min(columns), min(rows), max(columns) + 1, max(rows) + 1)
    if bbox == (0, 0, width, height):
        return None, _absent(role, tag, f"spans the whole {width}x{height} frame, so it is a"
                                        f" surface rather than a patch", number)
    return _Mark(count, (sum(columns) / len(columns) + 0.5, sum(rows) / len(rows) + 0.5),
                 bbox, _edge(mask)), None


def _absent(role, tag, absence, number):
    """Return the literal that refuses one tag, naming its role, its colour and its frame."""
    hidden = (", so the hand is hidden or occluded there"
              if role == "hand" and absence.startswith("tags no single component") else "")
    return f"{role} region AUSENTE: {role}_rgb {tag} {absence} in frame {number}{hidden}"


def _edge(mask):
    """Return the mask's occupied 4-boundary as integer (row, column) pairs.

    The closest pair between two disjoint pixel sets is always attained on both sets'
    4-boundaries: a pixel with all four neighbours occupied has a neighbour one step
    towards the other set that is strictly closer.  This set therefore carries the
    exact nearest-pixel distance without scanning either region's interior.
    """
    core = mask.copy()
    core[1:, :] &= mask[:-1, :]
    core[:-1, :] &= mask[1:, :]
    core[:, 1:] &= mask[:, :-1]
    core[:, :-1] &= mask[:, 1:]
    core[[0, -1], :] = False
    core[:, [0, -1]] = False
    return np.argwhere(mask & ~core)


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


def _roi(shape, points, tolerance):
    """Return the half-open crop-local window a frame was observed in."""
    height, width = shape
    if not points:
        return (0, 0, width, height)
    pad = ROI_MARGIN_PX + int(ceil(tolerance))
    x0 = max(0, min(int(point[0]) for point in points) - pad)
    y0 = max(0, min(int(point[1]) for point in points) - pad)
    x1 = min(width, max(int(point[0]) for point in points) + pad + 1)
    y1 = min(height, max(int(point[1]) for point in points) + pad + 1)
    return (x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))


def _union(left, right):
    """Return the half-open bbox covering both inputs."""
    return (min(left[0], right[0]), min(left[1], right[1]), max(left[2], right[2]),
            max(left[3], right[3]))


def _area(bbox):
    """Return the pixel area of a half-open bbox."""
    return float(max(0, bbox[2] - bbox[0]) * max(0, bbox[3] - bbox[1]))


def _row(frame, bbox, metric, value, threshold):
    """Keep both sides of the comparison exact in the shared evidence shape."""
    row = accepted._row(frame, bbox, metric, value, threshold)
    row["value"] = value
    row["threshold"] = threshold
    return row


def _cross(fact, projected, observed, error, tolerance):
    """Keep the crosscheck coordinates and tolerance at their measured precision."""
    return {"fact": fact, "projected_px": list(projected), "observed_px": list(observed),
            "error_px": error, "tolerance_px": tolerance}
