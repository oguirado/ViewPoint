# SPDX-License-Identifier: AGPL-3.0-only
"""Enforce `rea.review.questions.v0` and `rea.review.result.v0` before a verdict is read.

Two entry points, one for each frozen document (REA_REVIEW_CONTRACT.md:7-27)::

    load_questions(raw_bytes)      -> the validated questions document
    check_result(doc, questions)   -> {"verdict": ..., "results": {id: verdict}}

`load_questions` parses with the component's strict wire reader
(``video_rea/expose/wire.py``: duplicate keys, ``NaN``/``Infinity``, an oversized
document and unpaired surrogates all raise, CTX_RV_reacli.md:63-71), validates
the schema, and refuses a duplicate question id or a reversed inclusive range.
Quick admission also refuses draft-only kinds before scoring.
`check_result` validates the result schema and then checks what a schema cannot:

* the ids are one bijection -- no duplicate, no extra, no unanswered question;
* every evidence frame lies inside its own question's one-based inclusive range,
  and every box has positive extent;
* every measurement is finite (a programmatically built document can carry a
  ``float('nan')`` past the JSON parser);
* every projected/observed crosscheck states the distance it observed, and a
  ``pass`` never sits outside the tolerance it declares;
* a ``pass`` on a projected-versus-observed kind carries that crosscheck at all,
  because a claim checked against facts without the numbers is exactly the
  unexplained score the contract forbids;
* the declared aggregate equals the computed one, so ``unknown`` cannot be
  counted as ``pass``: fail first, then incomplete, then pass.

Every refusal is a literal ``ContractRefused(code, reason)``; nothing is silently
downgraded, and an empty result set is refused rather than read as success.
"""
from hashlib import sha256
import math
from pathlib import Path
import re

from video_rea.expose.wire import loads

from .sample import LIVE_PARKED

HERE = Path(__file__).resolve().parent
QUESTIONS_SCHEMA = HERE / "questions.schema.json"
RESULT_SCHEMA = HERE / "result.schema.json"
QUESTIONS_SCHEMA_ID = "urn:rea.review.questions:v0"
RESULT_SCHEMA_ID = "urn:rea.review.result:v0"

#: Per-result verdicts; their aggregate order is fail before incomplete before pass.
VERDICTS = ("pass", "fail", "unknown")
DRAFT_KINDS = frozenset({"face_readable", "gaze_matches_facts", "action_reads",
                         "artefact_free", "continuity_across_cut", "custom"})
# plate_free checks pixel attribution and has no projected landmark.
PROJECTED_KINDS = frozenset({"face_centred", "eye_symmetry", "gaze_on_target", "contact_reads"})
# Full review can credit a gaze_matches_facts pass when its crosscheck is present.
FACTS_CHECKED = PROJECTED_KINDS | {"gaze_matches_facts"}
#: Relative slack when re-deriving a crosscheck distance from its own two points.
DISTANCE_TOLERANCE = 1e-6


class ContractRefused(ValueError):
    """A document is not the record its schema and its own numbers claim."""

    exit_code = 3

    def __init__(self, code, reason):
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.reason = reason


class QuickRefused(ContractRefused):
    """A valid question names an unavailable quick oracle."""

    exit_code = 5

    def __init__(self, draft_rows):
        self.refusals = [{"seat": kind, "literal": LIVE_PARKED}
                         for kind in dict.fromkeys(row["kind"] for row in draft_rows)]
        kinds = ", ".join(f"{row['id']} ({row['kind']})" for row in draft_rows)
        super().__init__("draft_kind", f"{LIVE_PARKED}: quick has no oracle for {kinds}")


def _refuse(code, reason):
    raise ContractRefused(code, reason)


_SCHEMA_KEYS = frozenset({"$schema", "$id", "$defs", "$ref", "title", "description",
                          "type", "const", "enum", "required", "properties",
                          "additionalProperties", "items", "minItems", "maxItems",
                          "uniqueItems", "minLength", "maxLength", "pattern",
                          "minimum", "maximum", "oneOf"})
_SCHEMA_TYPES = {"object": (dict,), "array": (list,), "string": (str,),
                 "integer": (int,), "number": (int, float), "null": (type(None),)}


def _resolve_ref(root, ref):
    """Resolve only definitions in the owned schema."""
    prefix = root["$id"] + "#/$defs/"
    if not ref.startswith(prefix) or ref[len(prefix):] not in root["$defs"]:
        raise ValueError(f"unsupported review schema reference {ref!r}")
    return root["$defs"][ref[len(prefix):]]


def _preflight(node, root, active):
    if id(node) in active or set(node) - _SCHEMA_KEYS:
        raise ValueError("unsupported or recursive review schema")
    active = active | {id(node)}
    if "type" in node and node["type"] not in _SCHEMA_TYPES:
        raise ValueError(f"unsupported review schema type {node['type']!r}")
    if "$ref" in node:
        _preflight(_resolve_ref(root, node["$ref"]), root, active)
    if "items" in node:
        _preflight(node["items"], root, active)
    if node.get("uniqueItems") and node.get("items", {}).get("type") != "string":
        raise ValueError("unsupported uniqueItems on a non-string array")
    if "additionalProperties" in node and type(node["additionalProperties"]) is not bool:
        raise ValueError("unsupported additionalProperties in review schema")
    for key in ("properties", "$defs"):
        for child in node.get(key, {}).values():
            _preflight(child, root, active)
    for child in node.get("oneOf", []):
        _preflight(child, root, active)


def _load_schema(path, schema_id):
    schema = loads(path.read_bytes())
    if schema.get("$id") != schema_id:
        raise ValueError(f"{path.name} declares {schema.get('$id')!r}, not {schema_id!r}")
    _preflight(schema, schema, set())
    return schema


_QUESTIONS = _load_schema(QUESTIONS_SCHEMA, QUESTIONS_SCHEMA_ID)
_RESULT = _load_schema(RESULT_SCHEMA, RESULT_SCHEMA_ID)
_KNOWN_KINDS = set(_QUESTIONS["$defs"]["question"]["properties"]["kind"]["enum"])
if DRAFT_KINDS & PROJECTED_KINDS or _KNOWN_KINDS != DRAFT_KINDS | FACTS_CHECKED | {"plate_free"}:
    raise ValueError("review question kinds disagree with quick admission or facts checking")


def _schema_error(value, node, root, path):
    """Return the first violation of the stdlib subset used by the two schemas."""
    if "$ref" in node:
        error = _schema_error(value, _resolve_ref(root, node["$ref"]), root, path)
        if error:
            return error
    if "type" in node and type(value) not in _SCHEMA_TYPES[node["type"]]:
        return path, "type"
    if "const" in node and value != node["const"]:
        return path, "const"
    if "enum" in node and value not in node["enum"]:
        return path, "enum"
    if "oneOf" in node:
        matches = sum(_schema_error(value, child, root, path) is None for child in node["oneOf"])
        if matches != 1:
            return path, "oneOf"

    if isinstance(value, dict):
        for key in node.get("required", ()):
            if key not in value:
                return path, "required"
        properties = node.get("properties", {})
        for key, item in value.items():
            if key in properties:
                error = _schema_error(item, properties[key], root, (*path, key))
                if error:
                    return error
            elif node.get("additionalProperties") is False:
                return path, "additionalProperties"
    elif isinstance(value, list):
        if len(value) < node.get("minItems", 0):
            return path, "minItems"
        if len(value) > node.get("maxItems", len(value)):
            return path, "maxItems"
        if "items" in node:
            for index, item in enumerate(value):
                error = _schema_error(item, node["items"], root, (*path, index))
                if error:
                    return error
        if node.get("uniqueItems") and len(set(value)) != len(value):
            return path, "uniqueItems"
    elif isinstance(value, str):
        if len(value) < node.get("minLength", 0):
            return path, "minLength"
        if len(value) > node.get("maxLength", len(value)):
            return path, "maxLength"
        if "pattern" in node and re.search(node["pattern"], value) is None:
            return path, "pattern"
    elif type(value) in (int, float):
        if "minimum" in node and value < node["minimum"]:
            return path, "minimum"
        if "maximum" in node and value > node["maximum"]:
            return path, "maximum"
    return None


def _validate(document, schema, code, where):
    error = _schema_error(document, schema, schema, ())
    if error:
        path, rule = error
        instance = ".".join(map(str, path)) or "<document>"
        _refuse(code, f"{where} rejected {instance} ({rule})")


def _decode(raw, code, where):
    """Parse strict JSON, refusing anything the wire reader will not admit."""
    try:
        return loads(bytes(raw) if isinstance(raw, bytearray) else raw)
    except (ValueError, TypeError, RecursionError) as exc:
        _refuse(code, f"{where} is not strict JSON: {exc}")


def _check_questions(document):
    """Refuse duplicate ids and reversed inclusive ranges, then return the rows."""
    seen = set()
    for question in document["questions"]:
        identifier = question["id"]
        if identifier in seen:
            _refuse("duplicate_id", f"question id {identifier!r} appears twice")
        seen.add(identifier)
        first, last = question["frames"]
        if first > last:
            _refuse("range_reversed",
                    f"question {identifier!r} has the reversed range [{first},{last}]; "
                    f"frames is [first,last], inclusive")
    return document["questions"]


def _admit_quick(rows):
    draft_rows = [row for row in rows if row["kind"] in DRAFT_KINDS]
    if draft_rows:
        raise QuickRefused(draft_rows)


def load_questions(raw_bytes):
    """Validate the question document and apply admission for quick dispatch."""
    document = _decode(raw_bytes, "questions_invalid", "questions.json")
    _validate(document, _QUESTIONS, "questions_invalid", "questions.json")
    _admit_quick(_check_questions(document))
    return document


def questions_digest(raw_bytes):
    """Return the `inputs.questions_sha256` for the exact questions bytes."""
    return sha256(raw_bytes).hexdigest()


def _finite(value, path="$"):
    """Refuse any non-finite number anywhere in a programmatically built document."""
    if isinstance(value, float):
        if not math.isfinite(value):
            _refuse("measurement_not_finite", f"{path} is {value}")
    elif isinstance(value, dict):
        for key, item in value.items():
            _finite(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _finite(item, f"{path}[{index}]")


def _check_image(row, identifier, index):
    """Refuse an evidence image path that leaves the review directory."""
    image = row["image"]
    if image == "":
        return
    if image.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", image):
        _refuse("evidence_image_escapes",
                f"result {identifier!r} evidence[{index}].image {image!r} is absolute")
    parts = image.split("/")
    if any(part in ("", ".", "..") for part in parts):
        _refuse("evidence_image_escapes",
                f"result {identifier!r} evidence[{index}].image {image!r} is not a "
                f"normalised relative path")


def _check_evidence(result, question, identifier):
    first, last = question["frames"]
    for index, row in enumerate(result["evidence"]):
        frame = row["frame"]
        if not first <= frame <= last:
            _refuse("evidence_frame_outside_range",
                    f"result {identifier!r} evidence[{index}] frame {frame} leaves the "
                    f"inclusive range [{first},{last}]")
        x0, y0, x1, y1 = row["bbox"]
        if x0 >= x1 or y0 >= y1:
            _refuse("bbox_degenerate",
                    f"result {identifier!r} evidence[{index}] bbox [{x0},{y0},{x1},{y1}] "
                    f"has no positive extent")
        _check_image(row, identifier, index)


def _check_crosschecks(result, identifier):
    """Re-derive every projected/observed distance and read the declared tolerance."""
    rows = result.get("facts_crosscheck", [])
    passing = result["verdict"] == "pass"
    for index, row in enumerate(rows):
        projected, observed = row["projected_px"], row["observed_px"]
        try:
            distance = math.hypot(observed[0] - projected[0], observed[1] - projected[1])
        except OverflowError:
            distance = math.inf
        if not math.isfinite(distance):
            _refuse("measurement_not_finite",
                    f"result {identifier!r} facts_crosscheck[{index}] distance is not finite")
        error, tolerance = row["error_px"], row["tolerance_px"]
        slack = DISTANCE_TOLERANCE * max(1.0, distance)
        if abs(error - distance) > slack:
            _refuse("crosscheck_error_mismatch",
                    f"result {identifier!r} facts_crosscheck[{index}] states error_px "
                    f"{error} but its own points are {distance} apart")
        if passing and max(error, distance) > tolerance:
            _refuse("crosscheck_outside_tolerance",
                    f"result {identifier!r} passes with facts_crosscheck[{index}] "
                    f"error_px {error} or observed distance {distance} outside tolerance_px {tolerance}")
    return rows


def aggregate(verdicts):
    """Return the aggregate verdict: fail before incomplete before pass."""
    observed = list(verdicts)
    if not observed:
        _refuse("results_empty", "an empty result set is not a pass")
    for verdict in observed:
        if verdict not in VERDICTS:
            raise ValueError(f"{verdict!r} is not one of {VERDICTS}")
    if "fail" in observed:
        return "fail"
    if "unknown" in observed:
        return "incomplete"
    return "pass"


def check_result(doc, questions):
    """Validate `rea.review.result.v0` against its questions and return the aggregate.

    `doc` and `questions` may be parsed documents or the raw bytes they were read
    from.  The returned mapping is ``{"verdict": aggregate, "results": {id: verdict}}``.
    A declared or computed pass with a refused seat raises `ContractRefused`.
    """
    if isinstance(questions, (bytes, bytearray, str)):
        questions = _decode(questions, "questions_invalid", "questions.json")
    _validate(questions, _QUESTIONS, "questions_invalid", "questions")
    rows = _check_questions(questions)
    if isinstance(doc, (bytes, bytearray, str)):
        doc = _decode(doc, "result_invalid", "review.json")
    _validate(doc, _RESULT, "result_invalid", "review.json")
    _finite(doc)
    if doc["level"] == "quick":
        _admit_quick(rows)

    expected = {question["id"]: question for question in rows}
    seen = {}
    for result in doc["results"]:
        identifier = result["id"]
        if identifier in seen:
            _refuse("duplicate_id", f"result id {identifier!r} appears twice")
        if identifier not in expected:
            _refuse("id_mismatch",
                    f"result id {identifier!r} answers no question in this set")
        seen[identifier] = result["verdict"]
    missing = sorted(set(expected) - set(seen))
    if missing:
        _refuse("id_mismatch",
                f"questions {missing} have no result; every question needs its own row")

    for result in doc["results"]:
        identifier = result["id"]
        _check_evidence(result, expected[identifier], identifier)
        crosschecks = _check_crosschecks(result, identifier)
        if result["verdict"] == "pass" and expected[identifier]["kind"] in FACTS_CHECKED:
            if not crosschecks:
                _refuse("crosscheck_missing",
                        f"result {identifier!r} passes a projected-versus-observed claim "
                        f"with no facts_crosscheck row")

    total = aggregate(seen.values())
    refusals = doc.get("refusals")
    if refusals and "pass" in (total, doc["verdict"]):
        reasons = ", ".join(f"{row['seat']!r} ({row['literal']})" for row in refusals)
        _refuse("refusal_credited", f"a pass credits refused seats {reasons}")
    if doc["verdict"] != total:
        _refuse("verdict_aggregate",
                f"declared verdict {doc['verdict']!r} is not the aggregate {total!r} of "
                f"{sorted(seen.values())}")
    first, last, step = doc["inputs"]["frames"]
    if first > last or step < 1:
        _refuse("frames_reversed",
                f"inputs.frames [{first},{last},{step}] is not a sampled range")
    return {"verdict": total, "results": dict(seen)}
