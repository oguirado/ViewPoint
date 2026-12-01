# SPDX-License-Identifier: AGPL-3.0-only
"""Decide plate_free from three passes of one final composite.

``review.plate_free`` compares a beauty raster with two passes of "the same
composite" and trusts that they belong together.  That assumption survives a
later pixel replacement: keep the beauty and the silhouette, swap an interior
patch for a colour-matched foreign card, and the plate-free claim still holds
because only the contributor pass can name the card.  This module removes the
assumption instead of restating it.  The beauty, the independent
visible-character coverage and the evaluated contributor ids (or the
Cryptomatte weights) must all be bound to one final frame and one raster before
a single pixel is attributed, and the three passes must then agree everywhere.

Facts protocol
--------------
``facts.mask(ordinal, role)`` returns a single-channel raster of nonnegative
integers for ``role='visible-character'`` (zero where the character is not
visible in the delivered composite) and, for the id form, for
``role='contributor-index'`` (one object id per pixel, the background id where
no object contributes).

``facts.weights(ordinal)`` supplies the Cryptomatte form instead: a mapping of
object id to a single-channel raster of coverage weights in [0, 1].  The
background id's weight is not a contributor claim and is ignored; the residual
``1 - sum(allowed weights)`` is the unattributed coverage. Non-background weights
may exceed one only by the fixed ``WEIGHT_SUM_EPSILON`` for rounding. A larger sum
yields ``unknown``. The caller's ``weight_tolerance`` applies only to uncovered
pixels and is capped at ``MAX_WEIGHT_TOLERANCE``.

Each binding for beauty, visible-character and exactly one contributor form
declares frame (one-based), stage ("final"), raster (width, height), composite
(a common explicit identifier), and sha256. Each witness also declares source.
The fixture's export provenance names the pass that produced each witness:
``visible-character`` for the coverage, ``contributor-index`` for evaluated ids,
or ``cryptomatte`` for evaluated weights. Coverage derived from a contributor
export cannot establish an independent visibility witness.

A fixture reader with ``facts.binding(ordinal, role)`` provides decoded payload
pins under distinct in-memory artifact names (``fixture:<name>``). File paths
require the adapter's pinned role-to-file selection. The witnesses must have
distinct digests and the coverage and index must also differ in decoded pixel
values. Beauty hashes RGB uint8 rows.
Single-channel rasters hash uint8 rows or uint64 little-endian rows when an ID
exceeds 255. Weights hash uint64 little-endian IDs, each followed by their
float64 little-endian weights, in ascending ID order.

With ``review.inputs.adapter.Facts``, role records are stored in the pinned
``facts[ordinal]["final_composite"]`` object. Witness sources are lane-relative
or absolute paths. The sha256 covers the PNG bytes. Configure matching paths
and declared pins in ``load_inputs(..., passes=..., fixture=True)``. Beauty still
hashes decoded RGB bytes. Both readers require cropped frames to declare
film_raster (full dimensions) and the half-open crop in all records.

Claim
-----
Every exposed pixel of the final composite -- the union of the witnessed
character coverage and the pixels the contributor pass attributes -- must trace
to an id in ``params['allowed_ids']``.  Inside the coverage a foreign
contributor fails and a character pixel without a contributor fails; outside the
coverage an allowed character id fails as well, because the two independent
passes then disagree about what the character covers.  A geometry-only composite
passes.  ``sha256`` digests are content evidence, so a replaced beauty raster or
a stale contributor pass cannot be certified by the passes it was paired with.

Evidence
--------
Every row carries exactly the six keys ``rea.review.result.v0`` gives
``$defs.evidence`` -- ``frame``, ``bbox``, ``metric``, ``value``, ``threshold``,
``image`` -- so no row carries a key the accepted contract forbids.
The inspected row states the frame and the raster area it read; the visible and
attributed rows state the counted pixels and their tight half-open box;
``final_composite_denominator_px`` states the denominator every fraction row is
taken over; the class rows state the offending-pixel count and the box around
them; and ``final_composite_first_offending_px`` states one pixel, 1 in the
smallest box that holds it.  The count, the box and the first pixel together
report the offending pixels without a key the contract forbids.

Scope
-----
Offline and fixture-only.  ``params`` that name live or captured material are
refused before any read with the literal ``LIVE_EXECUTION_PARKED``: no live
capture, capsule session, network stream or provider seat exists in this unit,
and none is claimed.  The claim is pixel attribution, not projection, so no
landmark is projected and ``facts_crosscheck`` stays empty.  The ``view`` module
is accepted for signature parity with the other review kinds and is never
consulted.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
import hashlib
from pathlib import Path
import stat
import struct

KIND = "plate_free"
CLAIM = "final_composite"
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
BEAUTY_ROLE = "beauty"
VISIBLE_ROLE = "visible-character"
INDEX_ROLE = "contributor-index"
WEIGHTS_ROLE = "contributor-weights"
WITNESS_EXPORTS = {
    VISIBLE_ROLE: "visible-character",
    INDEX_ROLE: "contributor-index",
    WEIGHTS_ROLE: "cryptomatte",
}
FINAL_STAGE = "final"
CLASSES = ("uncovered", "foreign", "outside")
DEFAULT_MAX_UNCOVERED_FRACTION = 0.0
DEFAULT_COVERAGE_MIN = 1
DEFAULT_BACKGROUND_ID = 0
DEFAULT_WEIGHT_TOLERANCE = 1e-6
WEIGHT_SUM_EPSILON = 1e-6
MAX_WEIGHT_TOLERANCE = 1e-3
MAX_FRACTION_DENOMINATOR = 1_000_000
MAX_PASS_VALUE = 2 ** 64 - 1

RESULT_KEYS = ("id", "verdict", "confidence", "evidence", "facts_crosscheck", "reason")
EVIDENCE_KEYS = ("frame", "bbox", "metric", "value", "threshold", "image")


class Refused(RuntimeError):
    """The live path is parked: this unit has no live gate to answer with."""


def require_fixture(params):
    """Refuse params that describe live or captured material instead of a fixture."""
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    if params.get("origin", "fixture") != "fixture":
        raise Refused(LIVE_PARKED)
    for name in ("media", "capture", "device", "live", "url", "stream", "session", "capsule"):
        if name in params:
            raise Refused(LIVE_PARKED)


@dataclass(frozen=True)
class _Policy:
    """Thresholds and evaluated ids resolved once from the question params."""

    allowed: frozenset | None
    uncovered: Fraction
    coverage_min: int
    background: int
    tolerance: float


@dataclass(frozen=True)
class _Frame:
    """One measured frame: verdict, evidence, and the pixels behind it."""

    ordinal: int
    verdict: str
    evidence: list
    complaint: str | None
    counts: dict
    breaches: tuple
    boxes: dict
    first: dict


def evaluate(frames, facts, view=None, params=None):
    """Return the rea.review.result.v0 record for the plate_free kind.

    ``frames`` is an ordered sequence of one-based ``(ordinal, RGB uint8 HxWx3)``
    pairs.  ``facts`` exposes ``mask(ordinal, role)``, ``weights(ordinal)`` and
    the provenance described in the module docstring, and
    ``params`` carries ``id``, ``allowed_ids`` and the optional limits.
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

    measured = [
        _evaluate_frame(ordinal, height, width, rows, facts, policy)
        for ordinal, height, width, rows in parsed
    ]
    evidence = [entry for frame in measured for entry in frame.evidence]
    complaints = [f"frame {frame.ordinal}: {frame.complaint}" for frame in measured
                  if frame.verdict == "unknown"]
    failing = [
        (fraction - limit, -frame.ordinal, -CLASSES.index(name), frame.ordinal, name,
         fraction, limit)
        for frame in measured
        if frame.verdict == "fail"
        for name, fraction, limit in frame.breaches
    ]

    if failing:
        worst = max(failing)
        _, _, _, ordinal, name, fraction, limit = worst
        frame = next(item for item in measured if item.ordinal == ordinal)
        x, y = frame.first[name]
        return _record(
            question,
            "fail",
            1.0,
            evidence,
            f"frame {ordinal} exposes {frame.counts['exposed']} final-composite pixels and "
            f"leaves {frame.counts[name]} {_PHRASES[name]} at fraction {float(fraction):.5f} "
            f"above the {float(limit):.5f} limit, first offending pixel at ({x}, {y}); "
            f"{frame.counts['uncovered']} uncovered, {frame.counts['foreign']} foreign, "
            f"{frame.counts['outside']} outside witnessed coverage",
        )
    if complaints:
        return _record(question, "unknown", 0.0, evidence, "; ".join(complaints))
    totals = {name: sum(frame.counts[name] for frame in measured) for name in
              ("visible", "attributed", "exposed", "uncovered", "foreign", "outside")}
    return _record(
        question,
        "pass",
        1.0,
        evidence,
        f"frames {_frame_span(parsed)} bind beauty, coverage and contributor evidence to one "
        f"final raster each; {totals['exposed']} exposed pixels carry {totals['uncovered']} "
        f"uncovered, {totals['foreign']} foreign and {totals['outside']} outside witnessed "
        "coverage, all within the declared limits",
    )


_PHRASES = {
    "uncovered": "uncovered character px",
    "foreign": "foreign contributor px",
    "outside": "allowed-id px outside the witnessed coverage",
}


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
    """Return one evidence row in exactly the six keys ``$defs.evidence`` owns."""
    return {
        "frame": ordinal,
        "bbox": [box[0], box[1], box[2], box[3]],
        "metric": metric,
        "value": value,
        "threshold": threshold,
        "image": "",
    }


def _inspected(ordinal, x0, y0, x1, y1):
    area = max(0, x1 - x0) * max(0, y1 - y0)
    return _entry(
        ordinal,
        (x0, y0, x1, y1),
        f"{CLAIM}_inspected_px",
        area,
        0,
    )


def _evaluate_frame(ordinal, height, width, rows, facts, policy):
    """Measure one frame and return its verdict, evidence and offending pixels."""
    full = (0, 0, width, height)
    bound, complaint = _bindings(facts, ordinal, height, width)
    if bound is None:
        return _unknown_frame(ordinal, full, complaint)
    records = bound["records"]
    contributor = bound["contributor"]
    visible, complaint = _coverage(facts, ordinal, height, width)
    if visible is None:
        return _unknown_frame(ordinal, full, complaint)
    complaint = _verify_witness(bound, facts, VISIBLE_ROLE, lambda: _mask_bytes(visible))
    if complaint is not None:
        return _unknown_frame(ordinal, full, complaint)
    complaint = _verify(records[BEAUTY_ROLE], BEAUTY_ROLE, lambda: b"".join(rows))
    if complaint is not None:
        return _unknown_frame(ordinal, full, complaint)

    if contributor == WEIGHTS_ROLE:
        weights, complaint = _weights(facts, ordinal, height, width, policy)
        if weights is None:
            return _unknown_frame(ordinal, full, complaint)
        complaint = _verify(records[WEIGHTS_ROLE], WEIGHTS_ROLE,
                            lambda: _weight_bytes(weights))
        if complaint is not None:
            return _unknown_frame(ordinal, full, complaint)
        tally = _attribute_weights(weights, visible, height, width, policy)
    else:
        index, complaint = _index(facts, ordinal, height, width)
        if index is None:
            return _unknown_frame(ordinal, full, complaint)
        complaint = _verify_witness(bound, facts, INDEX_ROLE, lambda: _mask_bytes(index))
        if complaint is not None:
            return _unknown_frame(ordinal, full, complaint)
        tally = _attribute_index(index, visible, height, width, policy)

    counts = tally.counts
    if counts["exposed"] == 0:
        return _unknown_frame(
            ordinal,
            full,
            "no visible character and no contributor in the final frame, so the "
            "attribution claim is empty",
            inspected_empty=True,
        )
    if records[VISIBLE_ROLE]["sha256"] == records[contributor]["sha256"]:
        return _unknown_frame(
            ordinal, full,
            "visible-character and contributor witnesses reuse the same source payload",
        )
    if contributor == INDEX_ROLE and visible == index:
        return _unknown_frame(
            ordinal, full,
            "visible-character and contributor-index witnesses decode to the same raster",
        )
    exposed = counts["exposed"]
    zero = Fraction(0)
    limits = {"uncovered": policy.uncovered if counts["attributed"] else zero,
              "foreign": zero, "outside": zero}
    fractions = {name: Fraction(counts[name], exposed) for name in CLASSES}
    breaches = tuple(
        (name, fractions[name], limits[name])
        for name in CLASSES
        if fractions[name] > limits[name]
    )
    roi = tally.boxes["exposed"] or list(full)
    entries = [
        _inspected(ordinal, *full),
        _entry(ordinal, tally.boxes["visible"] or roi, f"{CLAIM}_visible_px",
               counts["visible"], 0),
        _entry(ordinal, tally.boxes["attributed"] or roi, f"{CLAIM}_attributed_px",
               counts["attributed"], 0),
        _entry(ordinal, roi, f"{CLAIM}_exposed_px", exposed, 0),
        _entry(ordinal, roi, f"{CLAIM}_denominator_px", exposed, 0),
        _entry(ordinal, tally.boxes["offending"] or roi, f"{CLAIM}_offending_px",
               sum(counts[name] for name in CLASSES), 0),
    ]
    for name in CLASSES:
        box = tally.boxes[name] or roi
        entries.append(_entry(ordinal, box, f"{CLAIM}_{name}_px", counts[name], 0))
        entries.append(
            _entry(ordinal, box, f"{CLAIM}_{name}_fraction", float(fractions[name]),
                   float(limits[name]))
        )
    if tally.first:
        x, y = min(tally.first.values(), key=lambda pixel: (pixel[1], pixel[0]))
        entries.append(
            _entry(ordinal, (x, y, x + 1, y + 1), f"{CLAIM}_first_offending_px", 1, 0)
        )
    return _Frame(ordinal, "fail" if breaches else "pass", entries, None, counts,
                  breaches, tally.boxes, tally.first)


def _unknown_frame(ordinal, box, complaint, *, inspected_empty=False):
    evidence = [_inspected(ordinal, *box)]
    if inspected_empty:
        evidence.append(_entry(ordinal, box, f"{CLAIM}_denominator_px", 0, 0))
    return _Frame(ordinal, "unknown", evidence, complaint, {}, (), {}, {})


def _bindings(facts, ordinal, height, width):
    """Return the three bound passes, or the complaint that stops the frame."""
    resolver = getattr(facts, "binding", None)
    adapter_facts = not callable(resolver)
    if adapter_facts:
        from review.inputs.adapter import Facts

        if not isinstance(facts, Facts):
            return None, (
                "facts expose no binding(ordinal, role), so the beauty, coverage and "
                "contributor passes cannot be shown to belong to one final frame"
            )
        frame = facts[ordinal]
        declared = frame.get("final_composite") if frame is not None else None
        if not isinstance(declared, Mapping):
            return None, "final-composite provenance is absent from the pinned frame facts"
        resolver = lambda _ordinal, role: declared.get(role)
    records = {}
    for role in (BEAUTY_ROLE, VISIBLE_ROLE, INDEX_ROLE, WEIGHTS_ROLE):
        record, complaint = _binding(resolver, ordinal, role)
        if complaint is not None:
            return None, complaint
        records[role] = record
    for role in (BEAUTY_ROLE, VISIBLE_ROLE):
        if records[role] is None:
            return None, f"{role} pass is not bound to a final frame"
    forms = [role for role in (INDEX_ROLE, WEIGHTS_ROLE) if records[role] is not None]
    if not forms:
        return None, "no contributor pass is bound to the final frame"
    if len(forms) > 1:
        return None, (
            "both contributor-index and contributor-weights are bound to one frame, so "
            "the contributor form is ambiguous"
        )
    contributor = forms[0]
    gate = facts._book.shot_raster(ordinal) if adapter_facts and facts._book else None
    if adapter_facts and (gate is None or gate.extent != (width, height)):
        return None, "the adapter has no matching delivered frame raster"
    beauty = records[BEAUTY_ROLE]
    for role in (BEAUTY_ROLE, VISIBLE_ROLE, contributor):
        record = records[role]
        if record["frame"] != ordinal:
            return None, (
                f"{role} pass is bound to frame {record['frame']} rather than the "
                f"delivered frame {ordinal}, so the passes are aliased"
            )
        if record["stage"] != FINAL_STAGE:
            return None, (
                f"{role} pass is bound to stage {record['stage']!r} rather than "
                f"{FINAL_STAGE!r}, so it is pre-composite evidence"
            )
        if record["raster"] != (width, height):
            return None, (
                f"{role} pass is bound to raster {record['raster']} rather than the "
                f"delivered {(width, height)}, so the passes share no raster"
            )
        if not isinstance(record["composite"], str) or not record["composite"].strip():
            return None, f"{role} pass is missing its composite identity"
        if record["composite"] != beauty["composite"]:
            return None, f"{role} pass names a different final composite from beauty"
        if not _is_sha256(record["sha256"]):
            return None, f"{role} pass binding does not carry a lowercase sha256 digest"
        if record["crop"] != beauty["crop"] or record["film_raster"] != beauty["film_raster"]:
            return None, f"{role} pass is bound to another raster crop"
        if gate is not None and (
            record["crop"] != (tuple(gate.crop) if gate.crop is not None else None)
            or (gate.crop is not None and record["film_raster"] != (gate.width, gate.height))
        ):
            return None, f"{role} pass is bound to another raster crop"

    identities = set()
    fixture_files = {}
    for role in (VISIBLE_ROLE, contributor):
        record = records[role]
        source = record["source"]
        if not isinstance(source, str) or not source.strip() or "\0" in source:
            return None, f"{role} pass is missing its pinned source"
        export = record["export"]
        if not isinstance(export, str) or not export.strip():
            return None, (
                f"{role} pass is missing export provenance, so independent generation "
                "cannot be established"
            )
        if export != WITNESS_EXPORTS[role]:
            return None, f"{role} pass declares export {export!r}, expected {WITNESS_EXPORTS[role]!r}"
        if adapter_facts:
            path = _adapter_witness(facts, ordinal, role, source, record["sha256"])
            if path is None:
                return None, f"{role} has no matching independently pinned fixture file"
            identity = _file_identity(path)
            fixture_files[role] = (path, identity)
        elif source.startswith("fixture:") and source[len("fixture:"):].strip():
            identity = source
        else:
            return None, (
                f"{role} pass needs a fixture artifact name or a pinned adapter file "
                "(this reader has no verified role-to-file provenance)"
            )
        if identity is None:
            return None, f"{role} pass source cannot be identified"
        if identity in identities:
            return None, "visible-character and contributor witnesses reuse the same source"
        identities.add(identity)
    return {"contributor": contributor, "records": records, "files": fixture_files}, None


def _adapter_witness(facts, ordinal, role, source, digest):
    """Match the pinned record to the exact file selected by the frozen adapter."""
    # The public mask and pins surfaces do not expose the role-to-file mapping.
    if not facts._fixture:
        return None
    selected = facts._passes.get(role, {}).get(ordinal)
    if selected is None or selected[1] != digest:
        return None
    try:
        path = selected[0].resolve(strict=True)
        declared = (facts.lane / source).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if path == declared:
        return str(path)
    return None


def _file_identity(path):
    """Identify a regular file, including aliases made with hard links."""
    try:
        info = Path(path).stat()
    except OSError:
        return None
    return (info.st_dev, info.st_ino) if stat.S_ISREG(info.st_mode) else None


def _verify_witness(bound, facts, role, build):
    record = bound["records"][role]
    selection = bound["files"].get(role)
    if selection is None:
        return _verify(record, role, build)
    path, identity = selection
    if facts.pins.get(path) != record["sha256"] or _file_identity(path) != identity:
        return f"{role} pass was not read under its declared fixture digest and identity"
    return None


def _binding(resolver, ordinal, role):
    """Return (record, complaint); record is None when the role is unbound."""
    try:
        supplied = resolver(ordinal, role)
    except (LookupError, NotImplementedError):
        return None, None
    if supplied is None:
        return None, None
    if not isinstance(supplied, Mapping):
        return None, f"{role} pass binding is not a mapping"
    missing = [key for key in ("frame", "stage", "raster") if key not in supplied]
    if missing:
        return None, f"{role} pass binding omits {', '.join(missing)}"
    frame = _integer(supplied["frame"])
    if frame is None:
        return None, f"{role} pass binding frame is not an integer ordinal"
    stage = supplied["stage"]
    if not isinstance(stage, str) or not stage:
        return None, f"{role} pass binding stage is not a named stage"
    raster = _raster(supplied["raster"])
    if raster is None:
        return None, f"{role} pass binding raster is not a (width, height) pair"
    film = supplied.get("film_raster")
    if film is not None:
        film = _raster(film) if isinstance(film, (list, tuple)) else None
        if film is None or 0 in film:
            return None, f"{role} pass binding needs a positive full film raster"
    crop = supplied.get("crop")
    if crop is not None:
        if film is None:
            return None, f"{role} pass binding crop requires a full film raster"
        if not isinstance(crop, (list, tuple)) or len(crop) != 4:
            return None, f"{role} pass binding needs a half-open crop of four integers"
        crop = tuple(_integer(edge) for edge in crop)
        if None in crop:
            return None, f"{role} pass binding needs a half-open crop of four integers"
        x0, y0, x1, y1 = crop
        if not (0 <= x0 < x1 <= film[0] and 0 <= y0 < y1 <= film[1]):
            return None, f"{role} pass binding crop is empty or outside the full film raster"
        if (x1 - x0, y1 - y0) != raster:
            return None, f"{role} pass binding crop extent does not match its raster"
    elif film is not None and film != raster:
        return None, f"{role} pass binding full film raster differs from its uncropped raster"
    return {
        "frame": frame,
        "stage": stage,
        "raster": raster,
        "crop": crop,
        "film_raster": film,
        "composite": supplied.get("composite"),
        "source": supplied.get("source"),
        "export": supplied.get("export"),
        "sha256": supplied.get("sha256"),
    }, None


def _integer(value):
    """Return value as an int when it is an integer scalar, else None."""
    if isinstance(value, bool):
        return None
    index = getattr(value, "__index__", None)
    if index is None:
        return None
    return index()


def _raster(value):
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        return None
    pair = list(value)
    if len(pair) != 2:
        return None
    size = []
    for extent in pair:
        number = _integer(extent)
        if number is None or number < 0:
            return None
        size.append(number)
    return (size[0], size[1])


def _verify(record, role, build):
    """Compare the admitted digest with the decoded payload."""
    declared = record["sha256"]
    if hashlib.sha256(build()).hexdigest() != declared:
        return (
            f"{role} pass payload does not match the digest its final-frame binding "
            "declares, so the passes were not rendered from one frame"
        )
    return None


def _is_sha256(value):
    return (isinstance(value, str) and len(value) == 64
            and all(character in "0123456789abcdef" for character in value))


def _coverage(facts, ordinal, height, width):
    return _pass_rows(facts, ordinal, height, width, VISIBLE_ROLE, "mask")


def _index(facts, ordinal, height, width):
    return _pass_rows(facts, ordinal, height, width, INDEX_ROLE, "mask")


def _pass_rows(facts, ordinal, height, width, role, method):
    """Return (rows, complaint); rows is None when the pass cannot be used."""
    read = getattr(facts, method, None)
    if not callable(read):
        return None, f"facts expose no {method}(ordinal, role) for the {role} pass"
    try:
        supplied = read(ordinal, role)
    except (LookupError, NotImplementedError):
        supplied = None
    if supplied is None:
        return None, f"{role} pass is absent for this frame"
    try:
        return _mask_rows(supplied, height, width), None
    except ValueError as error:
        return None, f"{role} pass is unusable ({error})"


def _weights(facts, ordinal, height, width, policy):
    """Return (weight rows by ascending id, complaint) for the Cryptomatte form."""
    read = getattr(facts, "weights", None)
    if not callable(read):
        return None, "facts expose no weights(ordinal) for the contributor-weights pass"
    try:
        supplied = read(ordinal)
    except (LookupError, NotImplementedError):
        supplied = None
    if supplied is None:
        return None, "contributor-weights pass is absent for this frame"
    if not isinstance(supplied, Mapping):
        return None, "contributor-weights pass is not a mapping of ids to rasters"
    rows_by_id = []
    for identifier, raster in supplied.items():
        if (isinstance(identifier, bool) or not isinstance(identifier, int)
                or not 0 <= identifier <= MAX_PASS_VALUE):
            return None, "contributor-weights pass holds an invalid uint64 object id"
        try:
            rows = _weight_rows(raster, height, width)
        except ValueError as error:
            return None, f"contributor-weights pass is unusable ({error})"
        rows_by_id.append((identifier, rows))
    if not rows_by_id:
        return None, "contributor-weights pass holds no object id at all"
    rows_by_id.sort(key=lambda item: item[0])
    contributors = [(identifier, rows) for identifier, rows in rows_by_id
                    if identifier != policy.background]
    heaviest = _weight_sum(contributors, height, width)
    if heaviest is not None and heaviest[2] > 1.0 + WEIGHT_SUM_EPSILON:
        return None, (
            f"contributor weights sum to {heaviest[2]:.6f} at ({heaviest[0]}, {heaviest[1]}), "
            "so the pass is not a normalised Cryptomatte read"
        )
    return rows_by_id, None


class _Tally:
    """Per-pixel accounting of coverage, attribution and offending pixels."""

    __slots__ = ("counts", "boxes", "first")

    def __init__(self):
        self.counts = {
            "visible": 0,
            "attributed": 0,
            "exposed": 0,
            "uncovered": 0,
            "foreign": 0,
            "outside": 0,
        }
        self.boxes = {
            "visible": None,
            "attributed": None,
            "exposed": None,
            "uncovered": None,
            "foreign": None,
            "outside": None,
            "offending": None,
        }
        self.first = {}

    def pixel(self, x, y, claimed, attributed, offending):
        if claimed:
            self.counts["visible"] += 1
            _grow(self.boxes, "visible", x, y)
        if attributed:
            self.counts["attributed"] += 1
            _grow(self.boxes, "attributed", x, y)
        if claimed or attributed:
            self.counts["exposed"] += 1
            _grow(self.boxes, "exposed", x, y)
        if offending is None:
            return
        self.counts[offending] += 1
        _grow(self.boxes, "offending", x, y)
        _grow(self.boxes, offending, x, y)
        self.first.setdefault(offending, (x, y))


def _attribute_index(index, visible, height, width, policy):
    """Attribute the id form: one object id per pixel of the final frame."""
    tally = _Tally()
    background = policy.background
    allowed = policy.allowed
    coverage_min = policy.coverage_min
    for y in range(height):
        index_row = index[y]
        visible_row = visible[y]
        for x in range(width):
            identifier = index_row[x]
            claimed = visible_row[x] >= coverage_min
            attributed = identifier != background
            offending = None
            if claimed:
                if identifier == background:
                    offending = "uncovered"
                elif identifier not in allowed:
                    offending = "foreign"
            elif attributed:
                offending = "outside" if identifier in allowed else "foreign"
            tally.pixel(x, y, claimed, attributed, offending)
    return tally


def _attribute_weights(weights, visible, height, width, policy):
    """Attribute the Cryptomatte form: coverage weights per id and pixel."""
    tally = _Tally()
    tolerance = policy.tolerance
    allowed = policy.allowed
    coverage_min = policy.coverage_min
    contributors = [(identifier, rows) for identifier, rows in weights
                    if identifier != policy.background]
    for y in range(height):
        visible_row = visible[y]
        for x in range(width):
            claimed = visible_row[x] >= coverage_min
            allowed_weight = 0.0
            foreign = False
            for identifier, rows in contributors:
                weight = rows[y][x]
                if identifier in allowed:
                    allowed_weight += weight
                elif weight > 0:
                    foreign = True
            attributed = foreign or allowed_weight > 0
            offending = None
            if claimed:
                if foreign:
                    offending = "foreign"
                elif allowed_weight == 0 or allowed_weight < 1.0 - tolerance:
                    offending = "uncovered"
            elif foreign:
                offending = "foreign"
            elif allowed_weight > 0:
                offending = "outside"
            tally.pixel(x, y, claimed, attributed, offending)
    return tally


def _grow(boxes, name, x, y):
    box = boxes[name]
    if box is None:
        boxes[name] = [x, y, x + 1, y + 1]
        return
    box[0] = min(box[0], x)
    box[1] = min(box[1], y)
    box[2] = max(box[2], x + 1)
    box[3] = max(box[3], y + 1)


def _mask_bytes(rows):
    """Return the canonical digest payload of a single-channel pass."""
    flat = [value for row in rows for value in row]
    if not flat:
        return b""
    if max(flat) <= 255:
        return bytes(flat)
    return b"".join(struct.pack("<Q", value) for value in flat)


def _weight_bytes(weights):
    """Return the canonical digest payload of a weights pass, ids ascending."""
    payload = bytearray()
    for identifier, rows in weights:
        payload += struct.pack("<Q", identifier)
        for row in rows:
            for weight in row:
                payload += struct.pack("<d", weight)
    return bytes(payload)


def _mask_rows(mask, height, width):
    """Return per-pixel integer rows for a pass, refusing shapes that miss the frame."""
    shape = getattr(mask, "shape", None)
    if shape is not None:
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
        rows = []
        for offset in range(height):
            row = source[offset]
            if singleton:
                row = [pixel[0] for pixel in row]
            rows.append(_value_row(row, width))
        return rows
    try:
        rows = list(mask)
    except TypeError:
        raise ValueError("pass must be a single-channel raster") from None
    if len(rows) != height:
        raise ValueError("pass height does not match the frame")
    return [_value_row(row, width) for row in rows]


def _value_row(row, width):
    if len(row) != width:
        raise ValueError("pass rows must hold one value per pixel")
    values = []
    for value in row:
        index = getattr(value, "__index__", None)
        if index is None:
            raise ValueError("pass values must be integers")
        identifier = index()
        if identifier < 0 or identifier > MAX_PASS_VALUE:
            raise ValueError("pass values must be nonnegative integers below 2**64")
        values.append(identifier)
    return values


def _weight_rows(raster, height, width):
    source = raster.tolist() if hasattr(raster, "tolist") else raster
    rows = list(source)
    if len(rows) != height:
        raise ValueError("weight pass height does not match the frame")
    measured = []
    for row in rows:
        if len(row) != width:
            raise ValueError("weight pass rows must hold one value per pixel")
        values = []
        for value in row:
            if isinstance(value, bool):
                raise ValueError("weights must be numbers from 0 to 1")
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError("weights must be numbers from 0 to 1") from None
            if not 0.0 <= number <= 1.0:
                raise ValueError("weights must be numbers from 0 to 1")
            values.append(number)
        measured.append(values)
    return measured


def _weight_sum(weights, height, width):
    """Return (x, y, total) of the heaviest pixel, or None without contributors."""
    worst = None
    for y in range(height):
        for x in range(width):
            total = 0.0
            for _, rows in weights:
                total += rows[y][x]
            if worst is None or total > worst[2]:
                worst = (x, y, total)
    return worst


def _policy(params):
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    background = _background_id(params)
    # Legacy limits cannot authorize foreign or outside-witness geometry.
    _fraction_limit(params, "max_foreign_fraction", 0.0)
    _fraction_limit(params, "max_outside_fraction", 0.0)
    return _Policy(
        allowed=_allowed_ids(params, background),
        uncovered=_fraction_limit(params, "max_uncovered_fraction",
                                  DEFAULT_MAX_UNCOVERED_FRACTION),
        coverage_min=_coverage_min(params),
        background=background,
        tolerance=_weight_tolerance(params),
    )


def _question(params):
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping")
    question = params.get("id")
    if not isinstance(question, str) or not question:
        raise ValueError("params['id'] must be a nonempty string")
    return question


def _fraction_limit(params, name, default):
    value = params.get(name, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"params['{name}'] must be a number from 0 to 1")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ValueError(f"params['{name}'] must be a number from 0 to 1")
    return Fraction(number).limit_denominator(MAX_FRACTION_DENOMINATOR)


def _coverage_min(params):
    value = params.get("coverage_min", DEFAULT_COVERAGE_MIN)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("params['coverage_min'] must be a positive integer")
    return value


def _background_id(params):
    value = params.get("background_id", DEFAULT_BACKGROUND_ID)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("params['background_id'] must be a nonnegative integer")
    return value


def _weight_tolerance(params):
    value = params.get("weight_tolerance", DEFAULT_WEIGHT_TOLERANCE)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("params['weight_tolerance'] must be a number from 0 to 1")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ValueError("params['weight_tolerance'] must be a number from 0 to 1")
    return min(number, MAX_WEIGHT_TOLERANCE)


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
        raise ValueError("frames must be a sequence of (ordinal, RGB) pairs")
    try:
        supplied = list(frames)
    except TypeError:
        raise ValueError("frames must be a sequence of (ordinal, RGB) pairs") from None
    parsed = []
    previous = None
    for item in supplied:
        if isinstance(item, (str, bytes)) or not hasattr(item, "__len__") or len(item) != 2:
            raise ValueError("frames must hold (ordinal, RGB) pairs")
        ordinal, raster = item
        ordinal = _ordinal(ordinal)
        if previous is not None and ordinal <= previous:
            raise ValueError("frames must be ordered by strictly increasing ordinal")
        previous = ordinal
        height, width, rows = _rgb_rows(raster, ordinal)
        parsed.append((ordinal, height, width, rows))
    if not parsed:
        raise ValueError("frames must hold at least one (ordinal, RGB) pair")
    return parsed


def _ordinal(value):
    index = getattr(value, "__index__", None)
    if index is None:
        raise ValueError("frame ordinals must be integers")
    number = index()
    if number <= 0:
        raise ValueError("frame ordinals are one-based")
    return number


def _rgb_rows(raster, ordinal):
    """Return (height, width, rows) with one bytes row per scanline."""
    if raster is None or isinstance(raster, (str, bytes)):
        raise ValueError(f"frame {ordinal} must be an HxWx3 RGB raster")
    shape = getattr(raster, "shape", None)
    if shape is not None:
        dimensions = tuple(int(dimension) for dimension in shape)
        if len(dimensions) != 3 or dimensions[2] != 3:
            raise ValueError(f"frame {ordinal} must be an HxWx3 RGB raster")
        height, width = dimensions[0], dimensions[1]
        if height <= 0 or width <= 0:
            raise ValueError(f"frame {ordinal} must have a positive extent")
        payload = _uint8_payload(raster, height, width, 3)
        if payload is not None:
            return height, width, [
                payload[offset * 3 * width:(offset + 1) * 3 * width] for offset in range(height)
            ]
        source = raster.tolist()
        return height, width, _rgb_payload_rows(source, ordinal, height, width)
    try:
        source = list(raster)
    except TypeError:
        raise ValueError(f"frame {ordinal} must be an HxWx3 RGB raster") from None
    height = len(source)
    width = len(source[0]) if height else 0
    if height <= 0 or width <= 0:
        raise ValueError(f"frame {ordinal} must have a positive extent")
    return height, width, _rgb_payload_rows(source, ordinal, height, width)


def _rgb_payload_rows(source, ordinal, height, width):
    rows = []
    for offset in range(height):
        row = source[offset]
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
    return rows


def _is_triplet(pixel):
    if isinstance(pixel, (str, bytes)) or not hasattr(pixel, "__len__"):
        return False
    return len(pixel) == 3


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
