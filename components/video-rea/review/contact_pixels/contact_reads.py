# SPDX-License-Identifier: AGPL-3.0-only
"""Answer `contact_reads` from the nearest occupied hand and cap pixels.

The claim is "the hand visibly touches the PLAY cap at the declared frame, and the
cap really travelled".  It has two independent halves, and both must agree:

* geometric half -- `play_cap_position_m` in the facts of `params['before_frame']`
  and of `params['contact_frame']` declares how far the cap moved, in metres.  Each
  declared position is projected through *that frame's own* calibrated view.
  The camera-only prediction projects the unchanged before anchor through the
  contact camera. The pixels must rule out that prediction to confirm travel.
* pixel half -- the two supplied frames are segmented by flat tag colour inside a
  bounded window.  The touch is the distance between the nearest **occupied** pixel
  centres of the hand tag and of the cap tag, not the distance between their
  bounding boxes, and the observed cap centroid displacement is compared with the
  projected motion under both hypotheses.

Bounding boxes do not establish contact.  A C-shaped hand whose box abuts the cap
can still be 8.06 px short, and a ring whose box contains the cap can be 7 px away;
both are measured on the masks and both refuse.  The masks are bounded: each tag is
segmented only inside `params['search_roi']` when the question declares one, and a
mask that clips at that window edge is refused rather than measured short.

Two abutting lattice pixels are 1.0 px apart, which is the cited value for a hand
that touches the cap (CTX_RV_fixtures.md:116); 1.5 px is the declared contact
tolerance.  Every bbox reported here is half-open and crop-local, and every px
quantity is a distance between pixel centres, so a coordinate and a distance never
disagree about which lattice they live on.

`params['hand_rgb']` and `params['cap_rgb']` are the only source of the two
regions.  The lane carries no hand and no cap matte (AUSENTE), so a question that
names one is refused by literal rather than answered from an invented pass: this
unit measures the RGB the caller supplied and nothing else.

Known limit, measured: the cap landmark is the centroid of the cap tag's
*visible* pixels, so a hand painted over the cap hides part of the tag and moves
that centroid away from the projection.  Covering 2 of the cap's 24 columns
leaves a 0.820896 px position error and still passes; covering 8 leaves
3.076923 px and refuses, while the touch itself still reads 1.0 px
(`test_a_hand_over_the_cap_moves_the_cap_landmark`).  The cited pair at
CTX_RV_fixtures.md:116 does not occlude, and separating an occluded tag from an
absent one would need a cap matte the lane does not carry, so the limit is
reported instead of modelled.

`evaluate` also refuses a calibration that misbehaves: a `view` callable or a
`project` that raises is an absent calibration and returns `unknown`, not a
traceback, so a broken view module can never be mistaken for a measured verdict.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import hypot, isfinite, sqrt

import numpy as np

#: The one literal a parked live path is refused with [CITED: segment/fixture_scope.py:12].
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
#: The only seat this detector answers: supplied frames and the caller's calibration.
OFFLINE_SEAT = "shot_pixels_and_facts"
#: A tag region smaller than this cannot carry a centroid without a rasterisation bias.
MIN_REGION_PX = 16
#: A tag region larger than this is a surface, not a hand or a cap patch.
MAX_REGION_PX = 250000
#: The contract's [TARGET] thresholds, used when the question states none.
DEFAULT_CONTACT_GAP_PX = 1.5
DEFAULT_MIN_TRAVEL_M = 0.020
DEFAULT_TOLERANCE_PX = 2.0
#: Observation window kept around a measured point when a clause refuses.
ROI_MARGIN_PX = 8
#: First-array pixels per broadcast chunk, which bounds the pair matrix memory.
PAIR_CHUNK = 512
#: `Projection.status` that means the point is inside the half-open delivery crop.
IN_FRAME = "in_frame"
#: The one fact that declares where the cap is; the lane carries no other anchor.
CAP_FACT = "play_cap_position_m"
#: Params that ask for a matte this lane does not have; the role is refused, never faked.
MATTE_KEYS = ("hand_role", "cap_role", "hand_matte", "cap_matte", "hand_mask", "cap_mask")
#: Ratio reported for a violated floor that cannot be divided, so receipts stay finite.
MAX_RATIO = 1e6

RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")
CROSSCHECK_KEYS = ("fact", "projected_px", "observed_px", "error_px", "tolerance_px")


@dataclass(frozen=True)
class _Question:
    """A validated `contact_reads` question."""

    id: str
    before_frame: int
    contact_frame: int
    hand_rgb: tuple
    cap_rgb: tuple
    contact_gap_px: float
    min_travel_m: float
    tolerance_px: float
    window: tuple


@dataclass(frozen=True)
class _Mark:
    """One tagged region, measured from the supplied pixels alone."""

    count: int
    centroid: tuple
    bbox: tuple
    pixels: object


@dataclass(frozen=True)
class _Seen:
    """What one declared frame yielded: its anchor, projection, regions and refusals."""

    number: int
    shape: tuple
    window: tuple
    anchor: tuple
    projected: tuple
    cap: object
    hand: object
    refusal: str
    hand_refusal: str
    camera: object = None
    cap_refusal: str = None


@dataclass(frozen=True)
class _Clause:
    """One decided part of the claim: pass, fail or unknown, with its own evidence."""

    verdict: str
    ratio: float
    rows: tuple
    crosses: tuple
    note: str
    required_mask_missing: bool = False


def nearest_pair_points(first, second):
    """Return the nearest occupied pixel-centre pair between two bounded masks.

    Both inputs are non-empty `(row, column)` integer arrays.  The returned tuple is
    `(distance_px, first_pixel, second_pixel)`; the distance is the Euclidean
    distance between pixel centres, and ties are broken on the lexicographically
    smallest `(first pixel, second pixel)` pair so a witness is reproducible.

    The search is exact and pruned: a bounding-box lower bound orders the first
    array, and the sweep stops as soon as no remaining pixel can beat the best pair.
    """
    head = _lattice(first)
    tail = _lattice(second)
    if head.shape[0] == 0 or tail.shape[0] == 0:
        raise ValueError("nearest_pair_points needs two non-empty pixel masks")
    bound = _box_bound(head, tail)
    order = np.argsort(bound, kind="stable")
    best = None
    for start in range(0, order.size, PAIR_CHUNK):
        chunk = order[start:start + PAIR_CHUNK]
        if best is not None and int(bound[chunk].min()) > best:
            break
        candidate = int(_squared(head[chunk], tail).min())
        if best is None or candidate < best:
            best = candidate
    return _nearest_witness(head, tail, bound, best)


def evaluate(frames, facts, view, params):
    """Return one `rea.review.result.v0` result row for a `contact_reads` question.

    `frames` yields ordered `(one-based n, RGB uint8 HxWx3)` pairs; the two frames
    the question declares are selected by number and any other supplied frame is
    ignored.  `facts` is keyed by that same one-based `n` and carries
    `play_cap_position_m`.  `view(n, 'shot')` returns the calibrated shot view of
    frame `n`, whose `project(world_point)` answers `(pixel, depth_m, status)` or a
    record carrying `pixel` and `status`.  `params` carries `id`, `before_frame`,
    `contact_frame`, `hand_rgb`, `cap_rgb` and optionally `contact_gap_px`,
    `min_travel_m`, `tolerance_px` and `search_roi`.

    Malformed protocol use raises `ValueError`.  An absence returns `unknown`
    when at least one declared frame supplies genuine raster evidence.  If no
    declared raster was supplied, `ValueError` signals that the result contract
    cannot represent the absence.
    """
    question_id = _question_id(params)
    before_frame = _frame_number(params, "before_frame")
    contact_frame = _frame_number(params, "contact_frame")
    if before_frame is not None and contact_frame is not None and before_frame >= contact_frame:
        raise ValueError("params['before_frame'] must precede params['contact_frame']")

    by_number = dict(_frames(frames))
    before_rgb = by_number.get(before_frame)
    contact_rgb = by_number.get(contact_frame)
    if before_rgb is None and contact_rgb is None:
        raise ValueError("rea.review.result.v0 requires pixel evidence from a supplied declared frame")

    question, absence = _question(params, before_frame, contact_frame)
    if question is None:
        number, rgb = ((contact_frame, contact_rgb) if contact_rgb is not None
                       else (before_frame, before_rgb))
        return _unknown_result(question_id, number, rgb, absence)
    observed = (_observe(before_rgb, question.before_frame, facts, view, question, want_hand=False),
                _observe(contact_rgb, question.contact_frame, facts, view, question, want_hand=True))
    clauses = _clauses(observed, question)
    verdict, confidence = _verdict(clauses)
    return _result(question_id, verdict, confidence,
                   tuple(row for clause in clauses for row in clause.rows),
                   tuple(cross for clause in clauses for cross in clause.crosses),
                   _reason(question, clauses, verdict))


def refuse_live(seat, level="quick"):
    """Return the `refusals[]` record for a live capture or a model seat, or None.

    `contact_reads` is decided from the supplied shot frames and the caller's
    calibration alone.  No live capture, capsule session, network read or perception
    seat exists in this unit, so a request that needs one is refused by literal
    rather than answered with a fabricated verdict.
    """
    if type(seat) is not str or not seat:
        raise ValueError("seat must be a non-empty string")
    if seat == OFFLINE_SEAT and level == "quick":
        return None
    return {"seat": seat, "literal": LIVE_PARKED}


def _lattice(array):
    """Return an integer `(row, column)` array in lexicographic pixel order."""
    pixels = np.asarray(array, dtype=np.int64).reshape(-1, 2)
    return pixels[np.lexsort((pixels[:, 1], pixels[:, 0]))]


def _squared(first, second):
    """Return the squared pixel-centre distances between two lattice arrays."""
    rows = first[:, 0][:, None] - second[:, 0][None, :]
    columns = first[:, 1][:, None] - second[:, 1][None, :]
    return rows * rows + columns * columns


def _box_bound(first, second):
    """Return a per-pixel lower bound on the squared distance to the second mask."""
    column0, column1 = int(second[:, 1].min()), int(second[:, 1].max())
    row0, row1 = int(second[:, 0].min()), int(second[:, 0].max())
    across = np.maximum(np.maximum(column0 - first[:, 1], first[:, 1] - column1), 0)
    down = np.maximum(np.maximum(row0 - first[:, 0], first[:, 0] - row1), 0)
    return across * across + down * down


def _nearest_witness(head, tail, bound, best):
    """Return the canonical witness pair for an exact squared minimum `best`."""
    for index in np.flatnonzero(bound <= best):
        distances = _squared(head[index:index + 1], tail)[0]
        if int(distances.min()) != best:
            continue
        second = int(np.flatnonzero(distances == best)[0])
        return sqrt(best), tuple(int(item) for item in head[index]), \
            tuple(int(item) for item in tail[second])
    raise AssertionError("the pruned nearest-pair search lost its own minimum")


def _unknown_result(question_id, number, rgb, absence):
    """Cite the supplied raster extent when the question precludes mask inspection."""
    bounds = _whole(rgb.shape[:2])
    row = _row(number, bounds, "raster_area_px", _area(bounds), 1.0)
    return _result(question_id, "unknown", 0.0, (row,), (),
                   f"{absence}. Frame {number} supplies raster extent only")


def _question_id(params):
    """Return the question id the result must echo, refusing a malformed one."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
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
    return _Question(params["id"], before_frame, contact_frame, hand, cap,
                     _number(params, "contact_gap_px", DEFAULT_CONTACT_GAP_PX),
                     _number(params, "min_travel_m", DEFAULT_MIN_TRAVEL_M),
                     _number(params, "tolerance_px", DEFAULT_TOLERANCE_PX),
                     _window_param(params)), None


def _frame_number(params, key):
    """Return a declared one-based frame number, or None when the question omits it."""
    value = params.get(key)
    if value is None:
        return None
    if type(value) is not int or value < 1:
        raise ValueError(f"params['{key}'] must be a one-based integer frame number")
    return value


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


def _window_param(params):
    """Return the declared half-open search window, or None when the raster is the bound."""
    value = params.get("search_roi")
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 4:
        raise ValueError("params['search_roi'] must be four integers [x0, y0, x1, y1]")
    if any(type(item) is not int for item in value):
        raise ValueError("params['search_roi'] must be four integers [x0, y0, x1, y1]")
    x0, y0, x1, y1 = value
    if x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0:
        raise ValueError("params['search_roi'] must be a non-degenerate half-open window")
    return (x0, y0, x1, y1)


def _frames(frames):
    """Return validated `(n, uint8 HxWx3)` pairs in the order the caller gave them."""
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
        pairs.append((number, array))
    return pairs


def _observe(rgb, number, facts, view, question, want_hand):
    """Measure one declared frame, stopping at the first absence it cannot pass."""
    if rgb is None:
        return _Seen(number, None, None, None, None, None, None,
                     f"frame {number} was not supplied, so the declared frame cannot be observed",
                     None)
    shape = rgb.shape[:2]
    window = _window(question, shape)
    anchor = _anchor(facts, number)
    if anchor is None:
        return _Seen(number, shape, window, None, None, None, None,
                     f"anchor AUSENTE: the facts of frame {number} carry no {CAP_FACT}", None)
    camera, refusal = _shot_camera(view, number)
    if refusal is not None:
        return _Seen(number, shape, window, anchor, None, None, None, refusal, None)
    projected, refusal = _project(camera, anchor, number)
    if refusal is not None:
        return _Seen(number, shape, window, anchor, None, None, None, refusal, None)
    cap, refusal = _mark(rgb, question.cap_rgb, window)
    if cap is None:
        cap_refusal = (f"cap region AUSENTE: cap_rgb {question.cap_rgb} is no bounded mark in"
                       f" frame {number} ({refusal})")
        return _Seen(number, shape, window, anchor, projected, None, None, None, None,
                     cap_refusal=cap_refusal)
    hand, hand_refusal = None, None
    if want_hand:
        hand, hand_refusal = _mark(rgb, question.hand_rgb, window)
        if hand is None:
            hand_refusal = (f"hand region AUSENTE: hand_rgb {question.hand_rgb} is no bounded"
                            f" mark in frame {number} ({hand_refusal}), so the hand is hidden or"
                            f" occluded there")
    return _Seen(number, shape, window, anchor, projected, cap, hand, None, hand_refusal,
                 camera=camera)


def _window(question, shape):
    """Return the bounded window the two masks are segmented in, crop-local and half-open."""
    height, width = shape
    if question.window is None:
        return (0, 0, width, height)
    x0, y0, x1, y1 = question.window
    if x1 > width or y1 > height:
        raise ValueError("params['search_roi'] must lie inside the delivered raster")
    return question.window


def _whole(shape):
    """Return the half-open window covering a raster."""
    return (0, 0, shape[1], shape[0])


def _mark(rgb, tag, window):
    """Return `(mark, None)` for one bounded tag, or `(None, reason)` when it is no mark."""
    x0, y0, x1, y1 = window
    mask = np.all(rgb[y0:y1, x0:x1] == np.asarray(tag, dtype=np.uint8), axis=2)
    count = int(mask.sum())
    if count < MIN_REGION_PX:
        return None, f"{count} px is under the {MIN_REGION_PX} px region floor"
    if count > MAX_REGION_PX:
        return None, f"{count} px is over the {MAX_REGION_PX} px bound of a mark"
    blobs = _components(mask)
    if len(blobs) != 1:
        return None, f"the tag forms {len(blobs)} components, so its nearest pixel is ambiguous"
    blob = blobs[0]
    rows = np.fromiter((row + y0 for row, _ in blob), dtype=np.int64, count=len(blob))
    columns = np.fromiter((column + x0 for _, column in blob), dtype=np.int64, count=len(blob))
    pixels = np.stack((rows, columns), axis=1)
    bbox = (int(columns.min()), int(rows.min()), int(columns.max()) + 1, int(rows.max()) + 1)
    clipped = _clipped(bbox, window, rgb.shape[:2])
    if clipped is not None:
        return None, clipped
    return _Mark(count, (float(columns.mean()) + 0.5, float(rows.mean()) + 0.5), bbox, pixels), None


def _clipped(bbox, window, shape):
    """Return the refusal for a mark that clips at a declared window edge, or None."""
    x0, y0, x1, y1 = window
    width, height = shape[1], shape[0]
    edges = ((bbox[0] <= x0 and x0 > 0) or (bbox[2] >= x1 and x1 < width)
             or (bbox[1] <= y0 and y0 > 0) or (bbox[3] >= y1 and y1 < height))
    if not edges:
        return None
    return (f"the mark reaches the declared search window [{x0},{y0},{x1},{y1}), so the window"
            f" clips it and its nearest pixel cannot be measured inside the bound")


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


def _clauses(observed, question):
    """Decide every clause the claim needs, in the order the receipt cites them."""
    before, contact = observed
    clauses = []
    for seen in observed:
        clauses.append(_frame_clause(seen, question))
    for builder in (_travel_clause, _residual_clause, _touch_clause):
        clause = builder(before, contact, question)
        if clause is not None:
            clauses.append(clause)
    return clauses


def _frame_clause(seen, question):
    """Decide whether the observed cap sits where that frame's calibration projects it."""
    if seen.refusal is not None:
        return _unknown_clause(seen, seen.refusal)
    if seen.cap_refusal is not None:
        return _unknown_clause(seen, seen.cap_refusal, required_mask_missing=True)
    error = hypot(seen.cap.centroid[0] - seen.projected[0],
                  seen.cap.centroid[1] - seen.projected[1])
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
    return _Clause("fail" if ratio > 1.0 else "pass", ratio, rows, crosses, note)


def _travel_clause(before, contact, question):
    """Decide the declared cap displacement, in metres, from the two declared anchors."""
    if before.anchor is None or contact.anchor is None:
        return None
    travel = _distance(before.anchor, contact.anchor)
    ratio = question.min_travel_m / travel if travel > 0.0 else MAX_RATIO
    rows = (_row(contact.number, _span(before, contact), "cap_travel_m", travel,
                 question.min_travel_m),)
    note = (f"{CAP_FACT} moves {travel:.6f} m between frames {before.number} and"
            f" {contact.number} against {question.min_travel_m} m")
    return _Clause("fail" if ratio > 1.0 else "pass", ratio, rows, (), note)


def _residual_clause(before, contact, question):
    """Compare the observed displacement with the moving and stationary cap predictions."""
    if None in (before.projected, before.cap, contact.projected, contact.cap):
        return None
    observed = (contact.cap.centroid[0] - before.cap.centroid[0],
                contact.cap.centroid[1] - before.cap.centroid[1])
    projected = (contact.projected[0] - before.projected[0],
                 contact.projected[1] - before.projected[1])
    residual = hypot(observed[0] - projected[0], observed[1] - projected[1])
    ratio = residual / question.tolerance_px
    rows = (_row(contact.number, _span(before, contact), "cap_displacement_residual_px", residual,
                 question.tolerance_px),)
    crosses = (_cross(f"cap_displacement_px@f{before.number}->f{contact.number}", projected,
                      observed, residual, question.tolerance_px),)
    note = (f"the observed cap displacement of ({observed[0]:.6f}, {observed[1]:.6f}) px"
            f" against the projected ({projected[0]:.6f}, {projected[1]:.6f}) px"
            f" leaves a {residual:.6f} px residual, against"
            f" {question.tolerance_px} px")
    if ratio > 1.0:
        return _Clause("fail", ratio, rows, crosses, note)

    still, refusal = _project(contact.camera, before.anchor, contact.number)
    if refusal is not None:
        return _Clause("unknown", ratio, rows, crosses,
                       f"the camera-only prediction is unavailable ({refusal})")
    camera_only = (still[0] - before.projected[0], still[1] - before.projected[1])
    camera_error = hypot(observed[0] - camera_only[0], observed[1] - camera_only[1])
    if camera_error <= question.tolerance_px:
        return _Clause("unknown", ratio, rows, crosses,
                       f"{note}. Camera motion alone fits within {question.tolerance_px} px"
                       f" (residual {camera_error:.6f} px)")
    return _Clause("pass", ratio, rows, crosses, note)


def _touch_clause(before, contact, question):
    """Decide the nearest occupied hand-to-cap pixel distance at the declared frame."""
    if contact.cap is None or contact.refusal is not None:
        return None
    if contact.hand is None:
        return _unknown_clause(contact, contact.hand_refusal, required_mask_missing=True)
    distance, hand_pixel, cap_pixel = nearest_pair_points(contact.hand.pixels,
                                                          contact.cap.pixels)
    refused = distance > question.contact_gap_px
    ratio = distance / question.contact_gap_px
    rows = (_row(contact.number, _union(contact.hand.bbox, contact.cap.bbox),
                 "hand_cap_gap_px", distance, question.contact_gap_px),
            _row(contact.number, contact.hand.bbox, "hand_region_px", contact.hand.count,
                 float(MIN_REGION_PX)),
            _row(contact.number, _pixel_box(hand_pixel), "hand_witness_px", 1.0, 1.0),
            _row(contact.number, _pixel_box(cap_pixel), "cap_witness_px", 1.0, 1.0),
            _row(contact.number, contact.window, "hand_cap_window_px", _area(contact.window), 1.0))
    note = (f"the nearest occupied hand pixel {_pixel(hand_pixel)} is {distance:.6f} px from"
            f" the nearest cap pixel {_pixel(cap_pixel)} at frame {contact.number} against"
            f" {question.contact_gap_px} px")
    return _Clause("fail" if refused else "pass", ratio, rows, (), note)


def _unknown_clause(seen, note, required_mask_missing=False):
    """Cite the region of interest when the declared raster was supplied."""
    if seen.window is None:
        return _Clause("unknown", 0.0, (), (), note)
    boxes = tuple(box for box in (seen.cap.bbox if seen.cap is not None else None,
                                  seen.hand.bbox if seen.hand is not None else None)
                  if box is not None)
    roi = _roi(boxes, seen.projected, seen.window)
    return _Clause("unknown", 0.0, (_row(seen.number, roi, "roi_px", _area(roi), 1.0),), (),
                   note, required_mask_missing)


def _verdict(clauses):
    """A missing required mask leaves the combined claim unknown."""
    if any(clause.verdict == "unknown" and clause.required_mask_missing for clause in clauses):
        return "unknown", 0.0
    failed = [clause for clause in clauses if clause.verdict == "fail"]
    if failed:
        return "fail", _round(min(1.0, min(clause.ratio for clause in failed) - 1.0))
    if any(clause.verdict == "unknown" for clause in clauses):
        return "unknown", 0.0
    return "pass", _round(min(1.0, 1.0 - max(clause.ratio for clause in clauses)))


def _reason(question, clauses, verdict):
    """Return one sentence naming the decisive numbers, with no unexplained score."""
    frame = question.contact_frame
    if verdict == "fail":
        decisive = max((clause for clause in clauses if clause.verdict == "fail"),
                       key=lambda clause: clause.ratio)
        return f"the contact does not read at frame {frame}: {decisive.note}"
    if verdict == "pass":
        return (f"the contact reads at frame {frame}: a"
                f" {_reported(clauses, 'hand_cap_gap_px'):.6f} px hand-to-cap gap between hand"
                f" pixel {_witness_coordinate(clauses, 'hand_witness_px')} and cap pixel"
                f" {_witness_coordinate(clauses, 'cap_witness_px')} against"
                f" {question.contact_gap_px} px, a"
                f" {_reported(clauses, 'cap_travel_m'):.6f} m declared cap displacement against"
                f" {question.min_travel_m} m and a"
                f" {_reported(clauses, 'cap_displacement_residual_px'):.6f} px displacement"
                f" residual against {question.tolerance_px} px")
    skipped = [clause for clause in clauses if clause.verdict == "unknown"]
    absences = [clause.note for clause in skipped if clause.required_mask_missing]
    notes = absences or [skipped[0].note]
    notes.extend(f"Measured failure: {clause.note}" for clause in clauses
                 if clause.verdict == "fail")
    return f"whether the contact reads at frame {frame} is unknown: {'. '.join(notes)}"


def _reported(clauses, metric):
    """Return the value the receipt reports for one metric, or 0.0 when it reports none."""
    values = [row["value"] for clause in clauses for row in clause.rows
              if row["metric"] == metric]
    return values[-1] if values else 0.0


def _witness_coordinate(clauses, metric):
    """Return the pixel coordinate one witness row carries, as `(x, y)`."""
    boxes = [row["bbox"] for clause in clauses for row in clause.rows
             if row["metric"] == metric]
    if not boxes:
        return (0, 0)
    x0, y0, _, _ = boxes[-1]
    return (x0, y0)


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


def _shot_camera(view, number):
    """Return the calibrated shot view, or `(None, refusal)` when it cannot project.

    A `view` callable that raises is an unreadable calibration, not a crash: the
    caller's view module is theirs, and a `KeyError` from it must not escape as
    anything other than the `unknown` this function reports.
    """
    if not callable(view):
        raise ValueError("view must be callable as view(frame_number, view_name)")
    try:
        camera = view(number, "shot")
    except Exception:
        return None, (f"calibration AUSENTE: view({number}, 'shot') raised, so the shot"
                      f" view cannot be read")
    if camera is None:
        return None, (f"calibration AUSENTE: view({number}, 'shot') resolved to no calibrated"
                      f" view")
    if str(getattr(camera, "status", "")).strip().lower() == "unresolved":
        reason = str(getattr(camera, "reason", "no calibrated view"))
        return None, f"calibration AUSENTE: view({number}, 'shot') is unresolved ({reason})"
    if not callable(getattr(camera, "project", None)):
        return None, (f"calibration AUSENTE: view({number}, 'shot') states no project(); the"
                      f" declared anchor cannot be projected")
    return camera, None


def _project(camera, point, number):
    """Project one declared anchor and refuse when it leaves the half-open delivery crop.

    Any exception out of `project` is the same absence: a projection that cannot be
    evaluated has no extent to observe, and it is never a measured verdict.
    """
    try:
        result = camera.project(point)
    except Exception:
        return None, f"calibration AUSENTE: view({number}, 'shot') cannot project {CAP_FACT}"
    pixel, status = _projection(result)
    if status != IN_FRAME or pixel is None:
        return None, (f"extent AUSENTE: {CAP_FACT} of frame {number} is {status} in the shot"
                      f" view, so it has no extent to observe")
    return pixel, None


def _projection(result):
    """Return `(pixel, status)` from a `(pixel, depth, status)` triple or a record."""
    if isinstance(result, Mapping):
        pixel, status = result.get("pixel"), result.get("status")
    elif isinstance(result, Sequence) and not isinstance(result, (str, bytes, bytearray)):
        values = tuple(result)
        pixel = values[0] if values else None
        status = values[2] if len(values) > 2 else None
    else:
        pixel, status = getattr(result, "pixel", None), getattr(result, "status", None)
    status = "no_status" if status is None else str(status).strip().lower()
    if pixel is None:
        return None, status
    try:
        values = tuple(pixel)
    except TypeError:
        return None, status
    if len(values) != 2 or any(type(item) is bool or not isinstance(item, (int, float))
                               for item in values):
        return None, status
    pair = (float(values[0]), float(values[1]))
    return (pair if all(map(isfinite, pair)) else None), status


def _span(before, contact):
    """Return the half-open bbox covering both frames' observed cap regions."""
    boxes = [seen.cap.bbox for seen in (before, contact) if seen.cap is not None]
    if not boxes:
        return _whole(contact.shape)
    return (min(box[0] for box in boxes), min(box[1] for box in boxes),
            max(box[2] for box in boxes), max(box[3] for box in boxes))


def _roi(boxes, point, window):
    """Return the tight window a frame was observed in, clipped to its bounded window."""
    columns = [box[0] for box in boxes] + [box[2] for box in boxes]
    rows = [box[1] for box in boxes] + [box[3] for box in boxes]
    if point is not None:
        columns.append(int(point[0]))
        rows.append(int(point[1]))
    if not columns:
        return window
    x0 = max(window[0], min(columns) - ROI_MARGIN_PX)
    y0 = max(window[1], min(rows) - ROI_MARGIN_PX)
    x1 = min(window[2], max(columns) + ROI_MARGIN_PX)
    y1 = min(window[3], max(rows) + ROI_MARGIN_PX)
    if x1 <= x0 or y1 <= y0:
        return window
    return (x0, y0, x1, y1)


def _pixel_box(pixel):
    """Return the half-open 1 px bbox of a `(row, column)` witness pixel."""
    row, column = int(pixel[0]), int(pixel[1])
    return (column, row, column + 1, row + 1)


def _pixel(pixel):
    """Return a witness pixel as `(x, y)` for a sentence."""
    return f"({int(pixel[1])}, {int(pixel[0])})"


def _union(left, right):
    """Return the half-open bbox covering both inputs."""
    return (min(left[0], right[0]), min(left[1], right[1]), max(left[2], right[2]),
            max(left[3], right[3]))


def _area(bbox):
    """Return the pixel area of a half-open bbox."""
    return float(max(0, bbox[2] - bbox[0]) * max(0, bbox[3] - bbox[1]))


def _distance(left, right):
    """Return the Euclidean distance between two finite 3-vectors, in metres."""
    return sqrt(sum((right[index] - left[index]) ** 2 for index in range(3)))


def _round(value):
    """Round a reported quantity, normalising negative zero for a stable receipt."""
    rounded = round(float(value), 6)
    return rounded if rounded else 0.0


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
    return {"id": question_id, "verdict": verdict, "confidence": confidence,
            "evidence": list(evidence), "facts_crosscheck": list(crosscheck), "reason": reason}
