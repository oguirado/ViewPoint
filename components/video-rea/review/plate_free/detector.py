# SPDX-License-Identifier: AGPL-3.0-only
"""Decide plate_free from one beauty raster and two passes of the same composite.

Every exposed pixel of the final composite must trace to an evaluated
character-geometry id named by ``params['allowed_ids']``.  Where the index names
an id outside that set the pixel is foreign and fails even though the beauty
raster is byte-identical to the clean frame: only the contributor index can see a
colour-matched 2D plate that carries no allowed id.

The two passes are compared in both directions.  A pixel counts as covered only
when the visible-character pass claims it *and* the contributor index names an
evaluated id there, so ``covered_px`` can never exceed ``visible_character_px``.
An evaluated id that the visible pass does not claim is an ``outside`` pixel: the
index asserts character geometry where the delivered pass shows none, which is a
2D card certified on the index's word alone.  One uncovered, foreign or outside
pixel fails, since ``max_uncovered_fraction`` is zero for the owned hard-edged
fixtures [TARGET].

Scope
-----
Offline and fixture-only.  ``params`` that name live or captured material are
refused before any frame or pass is read, with the literal
``LIVE_EXECUTION_PARKED``: no live capture, capsule session, network stream or
provider seat exists in this unit, and none is claimed.  The claim is pixel
attribution, not projection, so no landmark is projected and ``facts_crosscheck``
stays empty.  The ``view`` module is accepted for signature parity with the other
review kinds and is never consulted.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

KIND = "plate_free"
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
LIVE_KEYS = ("media", "capture", "device", "live", "url", "stream", "session", "capsule")
VISIBLE_ROLE = "visible-character"
INDEX_ROLE = "contributor-index"
DEFAULT_MAX_UNCOVERED_FRACTION = 0.0
DEFAULT_CHANNEL_TOLERANCE = 0
DEFAULT_BACKGROUND_ID = 0
MAX_FRACTION_DENOMINATOR = 1_000_000


class Refused(RuntimeError):
    """The live path is parked: this unit has no live gate to answer with."""


def require_fixture(params):
    """Refuse params that describe live or captured material instead of a fixture."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    if params.get("origin", "fixture") != "fixture":
        raise Refused(LIVE_PARKED)
    for name in LIVE_KEYS:
        if name in params:
            raise Refused(LIVE_PARKED)


@dataclass(frozen=True)
class _Policy:
    """Thresholds and evaluated ids resolved once from the question params."""

    allowed: frozenset
    maximum: Fraction
    tolerance: int
    background: int
    reference: tuple


@dataclass(frozen=True)
class _Counts:
    """Pixel attribution measured for one frame."""

    coverage: int
    exposed: int
    covered: int
    uncovered: int
    foreign: int
    outside: int
    fraction: Fraction
    first: tuple | None = None


def evaluate(frames, facts, view=None, params=None):
    """Return the rea.review.result.v0 record for the plate_free kind.

    ``frames`` is an ordered sequence of one-based ``(ordinal, RGB uint8 HxWx3)``
    pairs, ``facts`` exposes ``mask(ordinal, role)`` for the two pinned passes of
    the same final composite, and ``params`` carries ``id`` and ``allowed_ids``.
    A question that describes live or captured material is refused before the
    first frame or pass is read.
    """
    require_fixture(params)
    question = _question(params)
    policy = _policy(params)
    parsed = _frames(frames)

    if policy.allowed is None:
        evidence = [
            _inspected(ordinal, 0, 0, width, height) for ordinal, height, width, _ in parsed
        ]
        return _record(
            question,
            "unknown",
            0.0,
            evidence,
            "params.allowed_ids must name at least one evaluated geometry id "
            f"(inspected {len(parsed)} frame(s))",
        )

    evidence = []
    verdicts = []
    complaints = []
    failing = []
    totals = [0, 0, 0, 0, 0]
    for ordinal, height, width, rows in parsed:
        verdict, entries, complaint, counts = _evaluate_frame(
            ordinal, height, width, rows, facts, policy
        )
        evidence.extend(entries)
        verdicts.append(verdict)
        if verdict == "fail":
            failing.append((ordinal, counts))
        elif verdict == "unknown":
            complaints.append(f"frame {ordinal}: {complaint}")
        if counts is not None:
            totals[0] += counts.coverage
            totals[1] += counts.exposed
            totals[2] += counts.uncovered
            totals[3] += counts.foreign
            totals[4] += counts.outside

    if failing:
        ordinal, counts = min(failing, key=lambda item: (-item[1].fraction, item[0]))
        x, y = counts.first
        return _record(
            question,
            "fail",
            1.0,
            evidence,
            f"frame {ordinal} exposes {counts.exposed} composite pixels with "
            f"{counts.uncovered} uncovered, {counts.foreign} foreign and "
            f"{counts.outside} allowed-id outside the character pass, fraction "
            f"{float(counts.fraction):.5f} above the {float(policy.maximum):g} limit, first "
            f"offending pixel at ({x}, {y})",
        )
    if complaints:
        return _record(question, "unknown", 0.0, evidence, "; ".join(complaints))
    return _record(
        question,
        "pass",
        1.0,
        evidence,
        f"frames {_frame_span(parsed)} cover {totals[0]} visible character pixels and expose "
        f"{totals[1]} composite pixels with {totals[2]} uncovered, {totals[3]} foreign and "
        f"{totals[4]} allowed-id outside the character pass",
    )


def _frame_span(parsed):
    """Render the inspected ordinals as a compact span for the reason text."""
    ordinals = [item[0] for item in parsed]
    if len(ordinals) == 1:
        return f"{ordinals[0]}"
    return f"{ordinals[0]}-{ordinals[-1]} ({len(ordinals)})"


def _record(question, verdict, confidence, evidence, reason):
    return {
        "id": question,
        "verdict": verdict,
        "confidence": confidence,
        "evidence": evidence,
        "facts_crosscheck": [],
        "reason": reason,
    }


def _entry(ordinal, box, metric, value, threshold):
    return {
        "frame": ordinal,
        "bbox": [box[0], box[1], box[2], box[3]],
        "metric": metric,
        "value": value,
        "threshold": threshold,
        "image": "",
    }


def _inspected(ordinal, x0, y0, x1, y1):
    return _entry(ordinal, (x0, y0, x1, y1), "inspected_px", max(0, x1 - x0) * max(0, y1 - y0), 0)


def _evaluate_frame(ordinal, height, width, rows, facts, policy):
    """Measure one frame and return (verdict, evidence, complaint, counts)."""
    full = (0, 0, width, height)
    visible, complaint = _mask_rows(facts, ordinal, VISIBLE_ROLE, height, width)
    if visible is None:
        return "unknown", [_inspected(ordinal, *full)], complaint, None
    index, complaint = _mask_rows(facts, ordinal, INDEX_ROLE, height, width)
    if index is None:
        return "unknown", [_inspected(ordinal, *full)], complaint, None
    complaint = _pass_binding(facts, ordinal)
    if complaint is not None:
        return "unknown", [_inspected(ordinal, *full)], complaint, None

    reference = policy.reference or _dominant_background(
        index, rows, height, width, policy.background
    )
    coverage, exposed, covered, uncovered, foreign, outside, first, boxes = _attribute(
        index, visible, rows, height, width, policy, reference
    )

    roi = boxes["visible"] or boxes["exposed"] or list(full)
    if coverage == 0:
        return "unknown", [_inspected(ordinal, *roi)], "visible-character pass is empty", None
    if exposed == 0:
        return "unknown", [_inspected(ordinal, *roi)], "composite exposes no pixels", None

    fraction = Fraction(uncovered + foreign + outside, exposed)
    counts = _Counts(coverage, exposed, covered, uncovered, foreign, outside, fraction, first)
    entries = [
        _entry(ordinal, boxes["visible"], "visible_character_px", coverage, 0),
        _entry(ordinal, boxes["visible"], "covered_px", covered, 0),
        _entry(ordinal, boxes["exposed"], "exposed_px", exposed, 0),
        _entry(
            ordinal,
            _first_box(first, boxes["exposed"]),
            "uncovered_fraction",
            float(fraction),
            float(policy.maximum),
        ),
        _entry(ordinal, boxes["uncovered"] or boxes["exposed"], "uncovered_px", uncovered, 0),
        _entry(ordinal, boxes["foreign"] or boxes["exposed"], "foreign_px", foreign, 0),
        _entry(ordinal, boxes["outside"] or boxes["exposed"], "outside_px", outside, 0),
    ]
    if first is not None:
        entries.append(
            _entry(
                ordinal,
                (first[0], first[1], first[0] + 1, first[1] + 1),
                "first_offending_px",
                1,
                0,
            )
        )
    verdict = "fail" if fraction > policy.maximum else "pass"
    return verdict, entries, None, counts


def _attribute(index, visible, rows, height, width, policy, reference):
    """Count coverage, exposure and offending pixels for one frame.

    ``covered`` needs both witnesses, so the visible pass and the contributor
    index cannot disagree about what the character covers: a pixel is covered
    only where the visible pass claims it and the index names an evaluated id.  An
    evaluated id the visible pass does not claim is counted as ``outside`` and
    enters the exposed set and the fraction.
    """
    coverage = 0
    covered = 0
    uncovered = 0
    foreign = 0
    outside = 0
    exposed = 0
    boxes = {
        "visible": None,
        "exposed": None,
        "uncovered": None,
        "foreign": None,
        "outside": None,
    }
    first = None
    for y in range(height):
        row = rows[y]
        index_row = index[y]
        visible_row = visible[y]
        for x in range(width):
            offset = 3 * x
            identifier = index_row[x]
            claimed = visible_row[x] != 0
            if claimed:
                coverage += 1
                boxes["visible"] = _grow(boxes["visible"], x, y)
            evaluated = identifier in policy.allowed
            is_foreign = (not evaluated) and identifier != policy.background
            is_outside = evaluated and not claimed
            if evaluated and claimed:
                covered += 1
            if reference is None:
                content = True
            else:
                content = (
                    abs(row[offset] - reference[0]) > policy.tolerance
                    or abs(row[offset + 1] - reference[1]) > policy.tolerance
                    or abs(row[offset + 2] - reference[2]) > policy.tolerance
                )
            is_uncovered = identifier == policy.background and (content or claimed)
            if content or is_foreign or is_uncovered or is_outside:
                exposed += 1
                boxes["exposed"] = _grow(boxes["exposed"], x, y)
            if is_uncovered:
                uncovered += 1
                boxes["uncovered"] = _grow(boxes["uncovered"], x, y)
            if is_foreign:
                foreign += 1
                boxes["foreign"] = _grow(boxes["foreign"], x, y)
            if is_outside:
                outside += 1
                boxes["outside"] = _grow(boxes["outside"], x, y)
            if first is None and (is_uncovered or is_foreign or is_outside):
                first = (x, y)
    return coverage, exposed, covered, uncovered, foreign, outside, first, boxes


def _first_box(first, fallback):
    """Return the half-open box of the first offending pixel, or the fallback box."""
    if first is None:
        return fallback
    return (first[0], first[1], first[0] + 1, first[1] + 1)


def _dominant_background(index, rows, height, width, background):
    """Return the modal background colour, breaking ties toward the lowest code."""
    histogram = Counter()
    for y in range(height):
        row = rows[y]
        index_row = index[y]
        for x in range(width):
            if index_row[x] == background:
                histogram[row[3 * x:3 * x + 3]] += 1
    if not histogram:
        return None
    best = min(histogram.items(), key=lambda item: (-item[1], item[0]))[0]
    return (best[0], best[1], best[2])


def _grow(box, x, y):
    if box is None:
        return [x, y, x + 1, y + 1]
    box[0] = min(box[0], x)
    box[1] = min(box[1], y)
    box[2] = max(box[2], x + 1)
    box[3] = max(box[3], y + 1)
    return box


def _mask_rows(facts, ordinal, role, height, width):
    """Return (rows, complaint); rows is None when the pass cannot be used."""
    mask = getattr(facts, "mask", None)
    if not callable(mask):
        return None, f"facts expose no mask(ordinal, role) for the {role} pass"
    try:
        supplied = mask(ordinal, role)
    except LookupError:
        supplied = None
    if supplied is None:
        return None, f"{role} pass is absent for this frame"
    try:
        return _plane_rows(supplied, height, width), None
    except ValueError as error:
        return None, f"{role} pass is unusable ({error})"


def _pass_binding(facts, ordinal):
    """Return a complaint when one pinned file stands in for two pinned passes.

    The comparison engages only when the facts adapter names the file behind each
    role through ``mask_path(ordinal, role)``; it then fails closed on a role that
    names no file, on a file that ``pins`` does not carry, and on two roles that
    share a path or a digest.  ``review.inputs.adapter.Facts`` exposes no such
    resolver, so through the real adapter the guard never engages and the pinning
    duty stays in ``review/inputs``.
    """
    resolver = getattr(facts, "mask_path", None)
    if not callable(resolver):
        return None
    pins = getattr(facts, "pins", None)
    found = {}
    for role in (VISIBLE_ROLE, INDEX_ROLE):
        path = resolver(ordinal, role)
        if path is None:
            return f"{role} pass names no file, so the two passes are not separately pinned"
        digest = pins.get(str(path)) if isinstance(pins, Mapping) else None
        if not isinstance(digest, str) or not digest:
            return f"{role} pass {path} is not pinned by facts.pins"
        found[role] = (str(path), digest)
    if found[VISIBLE_ROLE][0] == found[INDEX_ROLE][0]:
        return "both roles resolve to one pinned pass instead of two passes of one composite"
    if found[VISIBLE_ROLE][1] == found[INDEX_ROLE][1]:
        return "both roles share one digest, so the index is not a separate pass"
    return None


def _policy(params):
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    background = _background_id(params)
    return _Policy(
        allowed=_allowed_ids(params, background),
        maximum=_fraction_limit(params),
        tolerance=_channel_tolerance(params),
        background=background,
        reference=_background_rgb(params),
    )


def _question(params):
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    question = params.get("id")
    if not isinstance(question, str) or not question:
        raise ValueError("params['id'] must be a nonempty string")
    return question


def _fraction_limit(params):
    value = params.get("max_uncovered_fraction", DEFAULT_MAX_UNCOVERED_FRACTION)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("params['max_uncovered_fraction'] must be a number from 0 to 1")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ValueError("params['max_uncovered_fraction'] must be a number from 0 to 1")
    return Fraction(number).limit_denominator(MAX_FRACTION_DENOMINATOR)


def _channel_tolerance(params):
    value = params.get("channel_tolerance", DEFAULT_CHANNEL_TOLERANCE)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
        raise ValueError("params['channel_tolerance'] must be an integer from 0 to 255")
    return value


def _background_id(params):
    value = params.get("background_id", DEFAULT_BACKGROUND_ID)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("params['background_id'] must be a nonnegative integer")
    return value


def _background_rgb(params):
    value = params.get("background_rgb")
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 3:
        raise ValueError("params['background_rgb'] must be three channel codes")
    codes = []
    for channel in value:
        if isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 255:
            raise ValueError("params['background_rgb'] must be three channel codes")
        codes.append(channel)
    return (codes[0], codes[1], codes[2])


def _allowed_ids(params, background):
    value = params.get("allowed_ids")
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ValueError("params['allowed_ids'] must be an iterable of object ids")
    allowed = set()
    for identifier in value:
        if isinstance(identifier, bool) or not isinstance(identifier, int) or identifier < 0:
            raise ValueError("params['allowed_ids'] must hold nonnegative integer ids")
        if identifier == background:
            raise ValueError("params['allowed_ids'] must not name the background id")
        allowed.add(identifier)
    return frozenset(allowed) or None


def _frames(frames):
    if frames is None:
        raise ValueError("frames must be an ordered sequence of (ordinal, RGB) pairs")
    parsed = []
    previous = 0
    for item in frames:
        try:
            ordinal, raster = item
        except (TypeError, ValueError):
            raise ValueError("every frame must be an (ordinal, RGB) pair") from None
        if isinstance(ordinal, bool) or not isinstance(ordinal, int) or ordinal < 1:
            raise ValueError("frame ordinals must be one-based integers")
        if ordinal <= previous:
            raise ValueError("frame ordinals must increase")
        previous = ordinal
        height, width, rows = _rgb_rows(raster, ordinal)
        parsed.append((ordinal, height, width, rows))
    if not parsed:
        raise ValueError("frames must contain at least one (ordinal, RGB) pair")
    return parsed


def _rgb_rows(raster, ordinal):
    """Return (height, width, rows) with three channel codes per pixel."""
    if raster is None:
        raise ValueError(f"frame {ordinal} has no raster")
    shape = getattr(raster, "shape", None)
    if shape is not None:
        dimensions = tuple(int(dimension) for dimension in shape)
        if len(dimensions) != 3 or dimensions[2] != 3:
            raise ValueError(f"frame {ordinal} must be an RGB raster shaped (height, width, 3)")
        height, width = dimensions[0], dimensions[1]
        payload = _uint8_payload(raster, height, width, 3)
        if payload is not None:
            stride = 3 * width
            return height, width, [
                payload[offset:offset + stride] for offset in range(0, height * stride, stride)
            ]
        source = raster.tolist() if hasattr(raster, "tolist") else raster
    else:
        source = raster
    height = len(source)
    width = len(source[0]) if height else 0
    if height <= 0 or width <= 0:
        raise ValueError(f"frame {ordinal} must have a positive extent")
    rows = []
    for index in range(height):
        row = source[index]
        if len(row) != width:
            raise ValueError(f"frame {ordinal} rows must hold one pixel per column")
        buffer = bytearray(3 * width)
        for column in range(width):
            pixel = row[column]
            if not _is_triplet(pixel):
                raise ValueError(f"frame {ordinal} pixels must hold three channels")
            buffer[3 * column] = _channel_code(pixel[0])
            buffer[3 * column + 1] = _channel_code(pixel[1])
            buffer[3 * column + 2] = _channel_code(pixel[2])
        rows.append(bytes(buffer))
    return height, width, rows


def _is_triplet(pixel):
    if isinstance(pixel, (str, bytes)) or not hasattr(pixel, "__len__"):
        return False
    return len(pixel) == 3


def _plane_rows(mask, height, width):
    """Return per-pixel integer rows for a pass, refusing shapes that miss the frame."""
    shape = getattr(mask, "shape", None)
    if shape is None:
        rows = list(mask)
        if len(rows) != height:
            raise ValueError("pass height does not match the frame")
        return [_mask_row(row, width) for row in rows]
    dimensions = tuple(int(dimension) for dimension in shape)
    singleton = len(dimensions) == 3 and dimensions[2] == 1
    if singleton:
        dimensions = dimensions[:2]
    if len(dimensions) != 2:
        raise ValueError("pass must be a single-channel raster")
    if dimensions != (height, width):
        raise ValueError("pass shape does not match the frame")
    payload = _uint8_payload(mask, height, width, 1)
    if payload is not None:
        return [payload[offset * width:(offset + 1) * width] for offset in range(height)]
    source = mask.tolist() if hasattr(mask, "tolist") else mask
    if len(source) != height:
        raise ValueError("pass height does not match the frame")
    rows = []
    for index in range(height):
        row = source[index]
        if singleton:
            row = [pixel[0] for pixel in row]
        rows.append(_mask_row(row, width))
    return rows


def _mask_row(row, width):
    if len(row) != width:
        raise ValueError("pass rows must hold one value per pixel")
    values = []
    for value in row:
        index = getattr(value, "__index__", None)
        if index is None:
            raise ValueError("pass values must be integers")
        identifier = index()
        if identifier < 0:
            raise ValueError("pass values must be nonnegative")
        values.append(identifier)
    return values


def _channel_code(value):
    index = getattr(value, "__index__", None)
    if index is None:
        raise ValueError("RGB samples must be integers from 0 to 255")
    code = index()
    if not 0 <= code <= 255:
        raise ValueError("RGB samples must be integers from 0 to 255")
    return code


def _uint8_payload(raster, height, width, channels):
    """Return a contiguous uint8 payload when the raster already carries one."""
    dtype = getattr(raster, "dtype", None)
    if dtype is None:
        return None
    if getattr(dtype, "itemsize", None) != 1 or getattr(dtype, "kind", None) != "u":
        return None
    tobytes = getattr(raster, "tobytes", None)
    if not callable(tobytes):
        return None
    payload = tobytes()
    if len(payload) != height * width * channels:
        return None
    return payload
