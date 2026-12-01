# SPDX-License-Identifier: AGPL-3.0-only
"""Wire bindings for vp.vision.request/v1, vp.vision.reply/v1 and vp.vision.refusal/v1.

Offline and fixture-only. Nothing in this module opens a session, starts a process,
touches a display or grants authority: it validates bytes that another stage produced.

The wire document is closed. Only the top-level request and reply envelopes carry
``extensions``, every ``$ref`` stays local to ``urn:vp.vision.wire:v1`` and every
record ID is a ``const``. Timestamps are calendar-checked rather than only shaped, a
``pending`` reply carries the ``vp.vision.queued/v1`` resume binding that ``status``
needs, and a ``status`` replay is re-validated against the verb and outcome it claims.
The samples of an observation are ordered by the occurrence rule, so an identical
pixel and PTS sequence is admitted only with a strictly increasing ordinal per source,
stream and camera group, on the direct reply and on its replay alike. The inputs an
observation names answer to the admission rule a session already owes: a directory
manifest is sorted by path, then ordinal and camera, and repeats no member key, on the
direct reply and on its replay alike.

Every named record carries both of its identities: ``vp.vision.<name>/v1`` stays the
``const`` that travels on the wire and ``urn:vp:vision:<name>:v1`` is the addressable
schema resource, so a decoder is pinned by the ID it hashes rather than by a file. A
sequence, pixel extent, ordinal or generation is an exact integer here: a JSON number
with a zero fraction is a different value on the wire, so it is refused even where the
draft admits it as an integer. The verb and outcome tables are candidate data; the
frozen fixture is the independent record they are compared against, row by row.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
from graphlib import CycleError, TopologicalSorter
from importlib import metadata
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import jsonschema

DRAFT = "https://json-schema.org/draft/2020-12/schema"
WIRE_SCHEMA_ID = "urn:vp.vision.wire:v1"
WIRE_DEFINITION_PREFIX = f"{WIRE_SCHEMA_ID}#/$defs/"
PINNED_JSONSCHEMA = "4.10.3"
SUPPORTED_MAJOR = 1

REQUEST_ID = "vp.vision.request/v1"
REPLY_ID = "vp.vision.reply/v1"
REFUSAL_ID = "vp.vision.refusal/v1"
STATUS_REPLAY_ID = "vp.vision.status_replay/v1"
QUEUED_ID = "vp.vision.queued/v1"

WIRE_SCHEMA_PATH = Path(__file__).with_name("wire.schema.json")
OPERATIONS_PATH = Path(__file__).with_name("operations.json")

_ENVELOPE_KEYS = frozenset({"schema", "request_id", "op", "body", "extensions"})
_REPLY_KEYS = frozenset(
    {"schema", "request_id", "op", "status", "rc", "data", "refusal", "extensions"}
)
_TERMINAL_STATUSES = frozenset({"ok", "fail", "pending"})
_BLOCKING_LEG_CODES = frozenset({"POOL_TIMEOUT", "EVIDENCE_MISSING"})
_RESULT_VERDICTS = frozenset({"pass", "fail", "incomplete"})
_PINNED_ENUM_TYPES = {"op": str, "rc": int, "retry": str, "call_status": str}
_ABSENT = object()

_TIMESTAMP = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]+)?Z$"
)
_MAJOR_TAIL = re.compile(r"v([0-9]+)")

SCHEMA_ID_URN_PREFIX = "urn:vp:vision:"
SCHEMA_ID_URN_SUFFIX = ":v1"

# Members the contract types as a sequence, pixel extent, ordinal, generation, epoch,
# count or millisecond budget. The schema walker below is the authority; this set only
# documents the names a reader meets on the wire.
EXACT_INTEGER_MEMBERS = frozenset(
    {
        "ordinal",
        "pts",
        "generation",
        "epoch",
        "rc",
        "major",
        "activations",
        "kind_version",
        "upstream_rc",
        "monotonic_ms",
    }
)


class WireError(Exception):
    """Coded refusal raised before any assessment or effect."""

    def __init__(
        self,
        code: str,
        literal: str,
        *,
        status: str | None = None,
        rc: int | None = None,
        stage: str = "wire",
    ) -> None:
        self.code = code
        self.literal = literal
        self.status = status
        self.rc = rc
        self.stage = stage
        super().__init__(f"{code}: {literal}")

    def as_refusal(
        self,
        *,
        request_id: str | None = None,
        target: Mapping[str, Any] | None = None,
        origin: str = "viewpoint_vision.schemas.wire",
        retry: str = "never",
        upstream_rc: int | None = None,
    ) -> dict:
        return {
            "schema": REFUSAL_ID,
            "code": self.code,
            "literal": self.literal,
            "stage": self.stage,
            "origin": origin,
            "retry": retry,
            "request_id": request_id,
            "target": dict(target) if target is not None else None,
            "upstream_rc": upstream_rc,
        }


def _refuse(literal: str) -> WireError:
    return WireError("INPUT_INVALID", literal, status="invalid", rc=3)


def _reject(literal: str) -> WireError:
    return WireError("REQUEST_INVALID", literal, status="usage", rc=2)


def _pin(literal: str) -> WireError:
    return WireError("PIN_MISMATCH", literal, status="invalid", rc=3)


def installed_jsonschema_version() -> str:
    return metadata.version("jsonschema")


def require_pinned_jsonschema() -> str:
    version = installed_jsonschema_version()
    if version != PINNED_JSONSCHEMA:
        raise _pin(f"jsonschema {PINNED_JSONSCHEMA} is pinned, found {version}")
    return version


def is_rfc3339_instant(value: Any) -> bool:
    """Calendar and clock check behind the wire document's ``format: date-time``.

    The pattern on ``$defs/timestamp`` fixes field widths and the canonical UTC form
    but cannot reject a nonexistent calendar date, and the installed jsonschema
    registers no date-time checker of its own. This function is the registered
    checker: a four-digit year, a real month/day pair and an in-range clock.
    RFC 3339 section 5.7 admits second 60 only as a leap second at the end of a
    minute, so ``2026-06-30T23:59:60Z`` stays legal while ``2026-11-30T12:00:60Z``
    and every second above 60 are refused. No converter in the standard library
    parses a ``:60`` value, so a wider admission would publish an instant the SDK
    itself cannot read. The date part is still checked, so
    ``2026-02-31T23:59:60Z`` remains invalid.
    """
    if not isinstance(value, str):
        return True
    match = _TIMESTAMP.fullmatch(value)
    if match is None:
        return False
    year, month, day, hour, minute, second = (int(part) for part in match.groups())
    if second > 60 or (second == 60 and (hour, minute) != (23, 59)):
        return False
    try:
        datetime.datetime(year, month, day, hour, minute, min(second, 59))
    except ValueError:
        return False
    return True


def _build_format_checker() -> jsonschema.FormatChecker:
    base = jsonschema.Draft202012Validator.FORMAT_CHECKER
    checker = jsonschema.FormatChecker(base.checkers)
    checker.checkers["date-time"] = (is_rfc3339_instant, ())
    return checker


FORMAT_CHECKER = _build_format_checker()


def load_json(path: str | Path) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def load_wire(path: str | Path = WIRE_SCHEMA_PATH) -> dict:
    return load_json(path)


def load_operations(path: str | Path = OPERATIONS_PATH) -> dict:
    return load_json(path)


def canonical_rows(rows: Sequence[Mapping[str, Any]]) -> bytes:
    return json.dumps(
        list(rows), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def rows_digest(rows: Sequence[Mapping[str, Any]]) -> str:
    return hashlib.sha256(canonical_rows(rows)).hexdigest()


def check_finite(value: Any, path: str = "$") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise _refuse(f"non-finite number at {path}")
    if isinstance(value, Mapping):
        for key, item in value.items():
            check_finite(item, f"{path}/{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            check_finite(item, f"{path}/{index}")


def json_equal(left: Any, right: Any) -> bool:
    """JSON-type-aware equality: true never equals 1 and 1 never equals 1.0."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if isinstance(left, Mapping) or isinstance(right, Mapping):
        if not (isinstance(left, Mapping) and isinstance(right, Mapping)):
            return False
        if set(left) != set(right):
            return False
        return all(json_equal(left[key], right[key]) for key in left)
    if isinstance(left, list) or isinstance(right, list):
        if not (isinstance(left, list) and isinstance(right, list)):
            return False
        return len(left) == len(right) and all(
            json_equal(one, two) for one, two in zip(left, right)
        )
    if type(left) is not type(right):
        return False
    return left == right


def resolve_local(doc: Mapping[str, Any], schema: Any) -> Any:
    """Follow local ``$ref`` links so one walk sees the record it points at."""
    seen: set[str] = set()
    while isinstance(schema, Mapping) and isinstance(schema.get("$ref"), str):
        reference = schema["$ref"]
        if not reference.startswith(WIRE_DEFINITION_PREFIX):
            return schema
        name = reference[len(WIRE_DEFINITION_PREFIX) :]
        if name in seen or name not in doc["$defs"]:
            return schema
        seen.add(name)
        target = dict(doc["$defs"][name])
        siblings = {key: value for key, value in schema.items() if key != "$ref"}
        schema = {**target, **siblings} if siblings else target
    return schema


def selects(condition: Any, value: Any) -> bool:
    """Read the one conditional form the wire document uses: const discrimination."""
    if not isinstance(condition, Mapping):
        return True
    for key, clause in (condition.get("properties") or {}).items():
        if not isinstance(clause, Mapping) or "const" not in clause:
            continue
        if not isinstance(value, Mapping) or key not in value:
            return False
        if not json_equal(value[key], clause["const"]):
            return False
    if condition.get("required"):
        if not isinstance(value, Mapping):
            return False
        if any(key not in value for key in condition["required"]):
            return False
    return True


def check_exact_integers(
    doc: Mapping[str, Any], schema: Any, value: Any, path: str = "$"
) -> Any:
    """Refuse a number that only looks like the integer the schema declares.

    Draft 2020-12 accepts ``2.0`` wherever it says ``integer`` because the value has
    no fractional part; the wire does not, because a sequence, pixel extent, ordinal
    or generation is written as an integer and ``true`` is never one. The walk follows
    the schema rather than a list of member names, so arrays such as ``bbox`` and
    ``time_base`` are covered too.
    """
    schema = resolve_local(doc, schema)
    if not isinstance(schema, Mapping) or value is None:
        return value
    declared = schema.get("type")
    types = [declared] if isinstance(declared, str) else list(declared or [])
    if "integer" in types:
        if type(value) is not int:
            raise _refuse(f"{path} is not an exact integer: {value!r}")
        return value
    if isinstance(value, Mapping):
        members = schema.get("properties") or {}
        for key, clause in members.items():
            if key in value:
                check_exact_integers(doc, clause, value[key], f"{path}/{key}")
        catch_all = schema.get("additionalProperties")
        if isinstance(catch_all, Mapping):
            for key in value:
                if key not in members:
                    check_exact_integers(doc, catch_all, value[key], f"{path}/{key}")
        if "if" in schema:
            branch = "then" if selects(schema["if"], value) else "else"
            if branch in schema:
                check_exact_integers(doc, schema[branch], value, path)
    elif isinstance(value, list):
        prefix = schema.get("prefixItems") or []
        for index, clause in enumerate(prefix):
            if index < len(value):
                check_exact_integers(doc, clause, value[index], f"{path}/{index}")
        extra = schema.get("items")
        if isinstance(extra, Mapping):
            for index in range(len(prefix), len(value)):
                check_exact_integers(doc, extra, value[index], f"{path}/{index}")
    for keyword in ("allOf", "anyOf", "oneOf"):
        for branch in schema.get(keyword) or ():
            check_exact_integers(doc, branch, value, path)
    return value


class _LocalResolver(jsonschema.RefResolver):
    def resolve_remote(self, uri: str) -> Any:
        raise _pin(f"unregistered schema reference: {uri}")


def validator(doc: Mapping[str, Any], defname: str) -> jsonschema.Draft202012Validator:
    require_pinned_jsonschema()
    definitions = _wire_definitions(doc)
    _check_wire_references(doc, definitions)
    resources = {
        urn: definitions[record_for_urn(urn)]
        for urn in check_schema_ids(doc).values()
    }
    if defname in resources:
        reference = defname
    elif defname in definitions:
        reference = definitions[defname].get("$id", f"{WIRE_DEFINITION_PREFIX}{defname}")
    else:
        raise _pin(f"missing schema resource: {defname}")
    # Each record has its own base URI. Shared definitions resolve against the
    # registered root even when a caller enters directly through a record URN.
    resolver = _LocalResolver(WIRE_SCHEMA_ID, doc, store=resources)
    return jsonschema.Draft202012Validator(
        {"$schema": DRAFT, "$ref": reference}, resolver=resolver, format_checker=FORMAT_CHECKER
    )


def _describe(error: jsonschema.ValidationError) -> str:
    where = "/".join(str(part) for part in error.absolute_path)
    return f"{error.message} at /{where}"


def _errors(doc: Mapping[str, Any], defname: str, value: Any) -> list:
    try:
        return sorted(
            validator(doc, defname).iter_errors(value), key=lambda err: list(err.absolute_path)
        )
    except jsonschema.exceptions.RefResolutionError as error:
        raise _pin(f"{defname}: {error}") from error


def validate(doc: Mapping[str, Any], defname: str, value: Any) -> Any:
    check_finite(value)
    errors = _errors(doc, defname, value)
    if errors:
        raise _refuse(f"{defname}: {_describe(errors[0])}")
    name = record_for_urn(defname) if defname.startswith(SCHEMA_ID_URN_PREFIX) else defname
    check_exact_integers(doc, doc["$defs"][name], value, name)
    return value


def parse_wire_id(schema_id: Any) -> tuple[str, int]:
    if not isinstance(schema_id, str):
        raise _reject(f"malformed wire ID: {schema_id!r}")
    head, separator, tail = schema_id.rpartition("/")
    if not separator or not head:
        raise _reject(f"malformed wire ID: {schema_id!r}")
    match = _MAJOR_TAIL.fullmatch(tail)
    if match is None:
        raise _reject(f"malformed wire ID: {schema_id!r}")
    digits = match.group(1)
    if len(digits) > 1 and digits[0] == "0":
        raise _reject(f"noncanonical wire ID: {schema_id!r}")
    return head, int(digits)


def wire_major(schema_id: Any) -> int | None:
    try:
        return parse_wire_id(schema_id)[1]
    except WireError:
        return None


def urn_for_record(name: str) -> str:
    """Return the addressable schema resource of one named wire record."""
    return f"{SCHEMA_ID_URN_PREFIX}{name}{SCHEMA_ID_URN_SUFFIX}"


def record_for_urn(urn: Any) -> str:
    """Return the record name a schema resource addresses."""
    if not isinstance(urn, str):
        raise _pin(f"schema resource is not a string: {urn!r}")
    if not urn.startswith(SCHEMA_ID_URN_PREFIX) or not urn.endswith(SCHEMA_ID_URN_SUFFIX):
        raise _pin(f"schema resource is not urn:vp:vision:<name>:v1: {urn}")
    name = urn[len(SCHEMA_ID_URN_PREFIX) : -len(SCHEMA_ID_URN_SUFFIX)]
    if not name or "/" in name or ":" in name or "#" in name:
        raise _pin(f"schema resource names no single record: {urn}")
    return name


def record_ids(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Map every $defs entry that carries a wire ID const to that const."""
    found: dict[str, Any] = {}
    for name, definition in doc["$defs"].items():
        declared = definition.get("properties", {}).get("schema")
        if isinstance(declared, Mapping) and "const" in declared:
            found[name] = declared["const"]
    return found


def check_schema_ids(doc: Mapping[str, Any]) -> dict[str, str]:
    """Bind every wire ID to its urn resource, one resource per record.

    The wire ID stays the value a decoder reads; the resource is the name it pins.
    A record with one and not the other, or a resource that drifts from, reuses or
    borrows another name, leaves the mapping ambiguous and is refused.
    """
    ids = record_ids(doc)
    mapping: dict[str, str] = {}
    for name, schema_id in ids.items():
        expected = urn_for_record(name)
        urn = doc["$defs"][name].get("$id")
        if urn is None:
            raise _pin(f"$defs/{name} carries {schema_id} without a schema resource")
        if urn == WIRE_SCHEMA_ID:
            raise _pin(f"$defs/{name} claims the wire document resource")
        record_for_urn(urn)
        if urn != expected:
            raise _pin(f"$defs/{name} maps {schema_id} to {urn}, not {expected}")
        mapping[schema_id] = urn
    if not mapping:
        raise _pin("wire document declares no schema resources")
    for name, definition in doc["$defs"].items():
        urn = definition.get("$id")
        if urn is not None and name not in ids:
            raise _pin(f"$defs/{name} carries the resource {urn} without a wire ID const")
    return mapping


def check_major(schema_id: Any, expected_head: str) -> int:
    head, major = parse_wire_id(schema_id)
    if head != expected_head:
        raise _reject(f"unknown envelope verb: {schema_id!r}")
    if major != SUPPORTED_MAJOR:
        raise _reject(f"unsupported major: {major}")
    return major


def negotiate_major(accept_major: Iterable[int], installed: int = SUPPORTED_MAJOR) -> int:
    offered = list(accept_major)
    if installed not in offered:
        raise WireError(
            "UNSUPPORTED_CAPABILITY",
            f"unsupported major: installed {installed}, accepted {offered}",
            status="refused",
            rc=5,
            stage="negotiation",
        )
    return installed


def verbs(operations: Mapping[str, Any]) -> list[dict]:
    return list(operations["verbs"])


def row_for(operations: Mapping[str, Any], op: Any) -> dict:
    for row in operations["verbs"]:
        if row["op"] == op:
            return row
    raise _reject(f"unknown envelope verb: {op!r}")


def outcome_for(operations: Mapping[str, Any], code: Any) -> dict:
    for row in operations["outcomes"]:
        if row["code"] == code:
            return row
    raise _refuse(f"unknown domain code: {code}")


def check_extensions(
    doc: Mapping[str, Any],
    operations: Mapping[str, Any],
    extensions: Any,
    *,
    profile: str = "default",
) -> dict:
    if extensions is _ABSENT:
        return {}
    validate(doc, "extensions", extensions)
    profiles = operations["extensions"]["profiles"]
    if profile not in profiles:
        raise _refuse(f"unnegotiated extension profile: {profile}")
    allowlist = profiles[profile]
    for key in sorted(extensions):
        if key not in allowlist:
            raise _refuse(f"unnegotiated extension: {key}")
        validate(doc, allowlist[key], extensions[key])
    return dict(extensions)


def check_question_ids(doc: Mapping[str, Any], question_list: Any, where: str) -> list[str]:
    if not isinstance(question_list, list):
        raise _refuse(f"{where} is not an array")
    seen: set[str] = set()
    ids: list[str] = []
    for question in question_list:
        validate(doc, "question", question)
        question_id = question["id"]
        if question_id in seen:
            raise _refuse(f"duplicate question ID: {question_id}")
        seen.add(question_id)
        ids.append(question_id)
    return ids


def check_questions(doc: Mapping[str, Any], record: Any) -> list[str]:
    validate(doc, "questions", record)
    return check_question_ids(doc, record["questions"], "questions")


def check_occurrences(doc: Mapping[str, Any], occurrences: Any) -> list[dict]:
    if not isinstance(occurrences, list):
        raise _refuse("occurrences is not an array")
    seen: dict[tuple, int] = {}
    for occurrence in occurrences:
        validate(doc, "occurrence", occurrence)
        group = (occurrence["source_sha256"], occurrence["stream"], occurrence["camera_id"])
        ordinal = occurrence["ordinal"]
        if group in seen:
            if ordinal == seen[group]:
                raise _refuse(f"duplicate ordinal: {ordinal}")
            if ordinal < seen[group]:
                raise _refuse(f"ordinal regression: {ordinal} after {seen[group]}")
        seen[group] = ordinal
    return list(occurrences)


def check_samples(doc: Mapping[str, Any], samples: Any) -> list[dict]:
    """Order the sample occurrences of one observation under the occurrence rule.

    Repetition is legal: one raster read three times keeps its frame label, PTS and
    source reference while its ordinal still advances, and two cameras, streams or
    sources number their own occurrences independently. What ``check_occurrences``
    refuses is the collapsed or regressing ordinal inside one such group, and every
    observation owes that rule whether it arrives as a direct reply or as a replay.
    """
    if not isinstance(samples, list):
        raise _refuse("samples is not an array")
    return check_occurrences(doc, [sample["occurrence"] for sample in samples])


def check_inputs(doc: Mapping[str, Any], inputs: Any) -> list[dict]:
    if not isinstance(inputs, list):
        raise _refuse("inputs is not an array")
    for entry in inputs:
        validate(doc, "input", entry)
        ref = entry["ref"]
        if "members" in ref:
            keys: list[tuple] = []
            for member in ref["members"]:
                validate(doc, "input_manifest_member", member)
                keys.append(
                    (
                        member["ref"]["path"],
                        member.get("ordinal"),
                        member.get("camera_id"),
                    )
                )
            if keys != sorted(keys, key=lambda key: (key[0], -1 if key[1] is None else key[1], key[2] or "")):
                raise _refuse("input manifest is not sorted by path, ordinal and camera")
            member_keys = [(member["ref"]["path"], member["role"], member.get("ordinal"), member.get("camera_id")) for member in ref["members"]]
            if len(set(member_keys)) != len(member_keys):
                raise _refuse("duplicate input manifest member")
    return list(inputs)


def outcome_tuples(rows: Sequence[Mapping[str, Any]]) -> list[dict]:
    """The contract triple of each outcome row: code, status and rc."""
    return [{key: row[key] for key in ("code", "status", "rc")} for row in rows]


def check_frozen_outcomes(operations: Mapping[str, Any], frozen: Mapping[str, Any]) -> int:
    """Compare the candidate outcome table against the independently frozen triples.

    The fixture is transcribed from the contract, so it is the authority for a
    code/status/rc pairing: a row the candidate dropped, added or re-paired leaves
    the two records disagreeing and the comparison refuses by code.
    """
    expected = frozen.get("outcomes")
    if not isinstance(expected, list) or not expected:
        raise _pin("frozen fixture carries no outcome triples")
    if rows_digest(expected) != frozen.get("outcomes_sha256"):
        raise _pin("frozen outcome digest mismatch")
    actual = outcome_tuples(operations["outcomes"])
    keyed = {(row["code"], row["status"]): row for row in actual}
    if len(keyed) != len(actual):
        raise _pin("candidate repeats an outcome row")
    for row in expected:
        key = (row["code"], row["status"])
        if key not in keyed:
            raise _pin(f"frozen outcome missing: {row['code']}/{row['status']}")
        if not json_equal(keyed[key], row):
            raise _pin(
                f"frozen outcome {row['code']}/{row['status']} requires "
                f"rc {row['rc']}, candidate has rc {keyed[key]['rc']}"
            )
    frozen_keys = {(row["code"], row["status"]) for row in expected}
    for row in actual:
        if (row["code"], row["status"]) not in frozen_keys:
            raise _pin(f"outcome not frozen: {row['code']}/{row['status']}")
    return len(expected)


def check_outcome(operations: Mapping[str, Any], code: Any, status: Any, rc: Any) -> dict:
    rows = operations["outcomes"]
    for row in rows:
        if (row["code"], row["status"], row["rc"]) == (code, status, rc):
            return row
    if code is None:
        raise _refuse(f"illegal null/{status}/{rc} pairing")
    if code not in {row["code"] for row in rows if row["code"] is not None}:
        raise _refuse(f"unknown domain code: {code}")
    raise _refuse(f"illegal {code}/{status}/{rc} pairing")


def check_refusal(
    doc: Mapping[str, Any], operations: Mapping[str, Any], refusal: Any
) -> dict:
    validate(doc, "refusal", refusal)
    known = {row["code"] for row in operations["outcomes"] if row["code"] is not None}
    if refusal["code"] not in known:
        raise _refuse(f"unknown domain code: {refusal['code']}")
    return refusal


def check_queued(doc: Mapping[str, Any], queued: Any, op: str) -> dict:
    """Validate the resume binding a pending reply owes the next status request."""
    if queued is None:
        raise _refuse(f"pending {op} reply carries no {QUEUED_ID} resume binding")
    return validate(doc, "queued", queued)


def _verification_fold(data: Mapping[str, Any]) -> tuple[str, Mapping[str, Any] | None]:
    """Fold a schema-validated result whose leg refusals are in frozen order."""
    seen: set[str] = set()
    verdicts: set[str] = set()
    incomplete = not data["results"]
    for finding in data["results"]:
        finding_id = finding["id"]
        if finding_id in seen:
            raise _refuse(f"duplicate finding ID: {finding_id}")
        seen.add(finding_id)
        verdicts.add(finding["verdict"])
        coverage = finding["coverage"]
        if not coverage["required"] or not coverage["examined"] or coverage["missing"]:
            incomplete = True
    blocking_leg = next(
        (leg for leg in data["refusals"] if leg["code"] in _BLOCKING_LEG_CODES), None
    )
    if "fail" in verdicts:
        return "fail", blocking_leg
    if "unknown" in verdicts or incomplete or blocking_leg is not None:
        return "incomplete", blocking_leg
    return "pass", None


def _reported_verdict(data: Mapping[str, Any]) -> str:
    verdict = data.get("verdict")
    if not isinstance(verdict, str) or verdict not in _RESULT_VERDICTS:
        raise _refuse(f"invalid or missing verification verdict: {verdict!r}")
    return verdict


def _check_reported_verdict(verdict: str, fold: str) -> None:
    if verdict != fold:
        raise _refuse(f"verification reports verdict {verdict} over a {fold} fold")


def check_terminal_verdict(
    operations: Mapping[str, Any], status: str, data: Mapping[str, Any]
) -> None:
    verdict = _reported_verdict(data)
    fold, blocking_leg = _verification_fold(data)
    if fold == "incomplete":
        code = blocking_leg["code"] if blocking_leg is not None else "EVIDENCE_MISSING"
        outcome = outcome_for(operations, code)
        raise WireError(
            code,
            f"{status} reply reports a completed verification over an incomplete fold",
            status=outcome["status"],
            rc=outcome["rc"],
            stage="verdict",
        )
    expected = "pass" if status == "ok" else "fail"
    if fold != expected:
        raise _refuse(f"{status} reply folds to {fold}, expected {expected}")
    _check_reported_verdict(verdict, fold)


def check_success(
    doc: Mapping[str, Any],
    operations: Mapping[str, Any],
    row: Mapping[str, Any] | None,
    status: str,
    rc: int,
    data: Any,
) -> None:
    """One success record per outcome: a queued binding or the named verb's own payload.

    A completed operation and a witnessed semantic failure are each bound to the verb
    whose typed success record they carry, so ``ok``/``fail`` without a verb has no
    subject to report and is refused rather than read as a payload-less pass.
    """
    check_outcome(operations, None, status, rc)
    if status == "pending":
        if row is None:
            raise _refuse("pending reply without op carries no job identity")
        if row["op"] == "status":
            if data is not None:
                raise _refuse("queued status reply carries a success record")
            return
        check_queued(doc, data, row["op"])
        return
    if row is None:
        raise _refuse(f"{status} reply names no verb and carries no typed success record")
    if data is None:
        raise _refuse(f"{status} reply for {row['op']} carries no success record")
    validate(doc, row["data"], data)
    if isinstance(data, Mapping) and "schema" in data and data["schema"] != row["data_schema_id"]:
        raise _refuse(f"{row['op']} data does not carry {row['data_schema_id']}")
    if row["data"] == "result":
        check_terminal_verdict(operations, status, data)
    elif row["data"] == "observation":
        # A direct observation and the status replay that returns it publish the same
        # sample sequence and the same admitted inputs, so both rules are enforced
        # once, here, for both entrances.
        check_samples(doc, data["samples"])
        check_inputs(doc, data["source"])


def check_replay_record(
    doc: Mapping[str, Any],
    operations: Mapping[str, Any],
    record: Any,
    status: str,
    rc: int,
) -> None:
    """Validate a status replay against the verb, outcome and payload it claims."""
    validate(doc, "status_replay", record)
    if (record["status"], record["rc"]) != (status, rc):
        raise _refuse(f"status replay status/rc mismatch: {record['status']}/{record['rc']} against {status}/{rc}")
    if record["data"] is not None and record["refusal"] is not None:
        raise _refuse("status replay carries both data and refusal")
    row = row_for(operations, record["op"])
    if record["refusal"] is not None:
        check_refusal(doc, operations, record["refusal"])
        check_outcome(operations, record["refusal"]["code"], record["status"], record["rc"])
        return
    if row["op"] == "status" and isinstance(record["data"], Mapping) and (
        record["data"].get("schema") == STATUS_REPLAY_ID
    ):
        # Status of a status reply: the nested record states an outcome of its own,
        # so it is re-validated against the status and rc this level claims instead
        # of being schema-accepted as an opaque success record.
        check_replay_record(doc, operations, record["data"], record["status"], record["rc"])
        return
    check_success(doc, operations, row, record["status"], record["rc"], record["data"])


def check_request(
    doc: Mapping[str, Any],
    operations: Mapping[str, Any],
    request: Any,
    *,
    profile: str = "default",
) -> dict:
    if not isinstance(request, Mapping):
        raise _reject("envelope is not an object")
    check_finite(request)
    check_major(request.get("schema"), "vp.vision.request")
    unknown = sorted(set(request) - _ENVELOPE_KEYS)
    if unknown:
        raise _reject(f"unknown envelope key: {unknown[0]}")
    request_id = request.get("request_id")
    if not isinstance(request_id, str) or not request_id:
        raise _reject("envelope request_id is not a nonempty string")
    op = row_for(operations, request.get("op"))
    body = request.get("body")
    if not isinstance(body, Mapping):
        raise _reject("envelope body is not an object")
    errors = _errors(doc, "request", request)
    envelope = [err for err in errors if not err.absolute_path or err.absolute_path[0] != "body"]
    if envelope:
        raise _reject(_describe(envelope[0]))
    inner = [err for err in errors if err.absolute_path and err.absolute_path[0] == "body"]
    if inner:
        raise _refuse(f"{op['body']}: {_describe(inner[0])}")
    check_exact_integers(doc, doc["$defs"]["request"], request)
    check_extensions(
        doc,
        operations,
        request["extensions"] if "extensions" in request else _ABSENT,
        profile=profile,
    )
    if op["op"] == "verify":
        check_questions(doc, body["questions"])
    if op["op"] == "act":
        check_question_ids(doc, body["expect"], "expect")
    if op["op"] == "open":
        check_inputs(doc, body["inputs"])
    return {"op": op["op"], "body": dict(body), "request_id": request_id}


def check_reply(
    doc: Mapping[str, Any],
    operations: Mapping[str, Any],
    reply: Any,
    *,
    profile: str = "default",
) -> dict:
    if not isinstance(reply, Mapping):
        raise _refuse("reply is not an object")
    check_finite(reply)
    check_major(reply.get("schema"), "vp.vision.reply")
    unknown = sorted(set(reply) - _REPLY_KEYS)
    if unknown:
        raise _refuse(f"unknown reply key: {unknown[0]}")
    status_rc = operations["status_rc"]
    status = reply.get("status")
    if not isinstance(status, str) or status not in status_rc:
        # An array or object here is unhashable, so the membership test alone would
        # raise TypeError and leave the dispatcher without a primary outcome.
        raise _refuse(f"unknown status: {status!r}")
    rc = reply.get("rc")
    if isinstance(rc, bool) or not isinstance(rc, int) or rc != status_rc[status]:
        raise _refuse(f"illegal status/rc pairing: {status}/{rc!r}")
    refusal = reply.get("refusal")
    if refusal is not None:
        # Report the refusal member before the union that wraps it, so a foreign
        # domain code keeps its own literal instead of an anyOf summary.
        check_refusal(doc, operations, refusal)
    errors = _errors(doc, "reply", reply)
    if errors:
        raise _refuse(_describe(errors[0]))
    check_exact_integers(doc, doc["$defs"]["reply"], reply)
    data = reply.get("data")
    op = reply.get("op")
    row = row_for(operations, op) if op is not None else None
    replay = (
        row is not None
        and row["op"] == "status"
        and isinstance(data, Mapping)
        and data.get("schema") == STATUS_REPLAY_ID
    )
    if replay:
        # The record already carries the original refusal under the original
        # status/rc, so an envelope refusal would state a second, unchecked outcome.
        if refusal is not None:
            raise _refuse("status replay carries both a replay record and a refusal")
        check_replay_record(doc, operations, data, status, rc)
    elif refusal is not None:
        check_refusal(doc, operations, refusal)
        check_outcome(operations, refusal["code"], status, rc)
        if data is not None:
            raise _refuse("reply carries both data and refusal")
    else:
        if status not in _TERMINAL_STATUSES:
            raise _refuse(f"{status} reply requires a refusal record")
        check_success(doc, operations, row, status, rc, data)
    check_extensions(
        doc,
        operations,
        reply["extensions"] if "extensions" in reply else _ABSENT,
        profile=profile,
    )
    return dict(reply)


def status_replay(original: Mapping[str, Any], replay: Mapping[str, Any]) -> dict:
    """Return the retained original reply when the status replay reproduces it exactly."""
    if not isinstance(original, Mapping):
        raise _refuse("original reply is not an object")
    record = replay.get("data") if isinstance(replay, Mapping) else None
    if not isinstance(record, Mapping):
        raise _refuse("status reply does not carry a status_replay record")
    if record.get("schema") != STATUS_REPLAY_ID:
        raise _refuse("status reply does not carry vp.vision.status_replay/v1")
    for member in ("op", "status", "rc", "data", "refusal"):
        if member not in record:
            raise _refuse(f"status replay has no {member}")
        if member not in original:
            raise _refuse(f"original reply has no {member}")
        if not json_equal(record[member], original[member]):
            raise _refuse(f"status replay changes {member}")
    if not json_equal(replay.get("status"), original["status"]) or not json_equal(
        replay.get("rc"), original["rc"]
    ):
        raise _refuse("status replay does not return the original terminal rc")
    if replay.get("op") != "status":
        raise _refuse("status replay is not the status verb")
    return dict(original)


def _flag(record: Mapping[str, Any], name: str) -> bool:
    value = record.get(name)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise _refuse(f"failure record {name} is not a boolean")
    return value


def primary_code(record: Mapping[str, Any]) -> str | None:
    """Decide the single primary code of the contract from the observed condition."""
    # Admission and validation stop before assessment: a malformed envelope, an
    # unsupported verb or invalid flags never reach the body, and a recognized verb
    # with an invalid body or supplied data stops before any effect.
    if _flag(record, "envelope_unparsed") or _flag(record, "unknown_verb") or _flag(record, "flags_invalid"):
        return "REQUEST_INVALID"
    if _flag(record, "body_invalid"):
        return "INPUT_INVALID"
    declared = record.get("declared_sha256")
    computed = record.get("computed_sha256")
    if declared is not None or computed is not None:
        for value in (declared, computed):
            if not isinstance(value, str) or not value:
                raise _refuse("failure record digest is not a nonempty string")
        if declared != computed:
            return "PIN_MISMATCH"
    if _flag(record, "capability_absent"):
        return "UNSUPPORTED_CAPABILITY"
    if _flag(record, "policy_denied"):
        return "POLICY_DENIED"
    if _flag(record, "frame_superseded"):
        return "STALE_OBSERVATION"
    # An unresolved at-most-once send is fenced, not retried, so it outranks an
    # incomplete lease or a missing witness on the same leg.
    if record.get("sent") is True and record.get("acknowledged") is False:
        return "UNCERTAIN_OUTCOME"
    if _flag(record, "provider_exception"):
        return "INTERNAL_ERROR"
    if _flag(record, "lease_expired"):
        return "POOL_TIMEOUT"
    if _flag(record, "witness_expired"):
        return "EVIDENCE_MISSING"
    return None


def classify_failure(
    operations: Mapping[str, Any], record: Any, *, doc: Mapping[str, Any] | None = None
) -> dict:
    """Classify an adapter observation and validate the resulting reply.

    ``record`` is an adapter-side observation, never a pre-decided code: the code is
    derived from the condition the adapter reports. The outcome table provides
    the status, SDK rc and retry discipline.
    """
    if not isinstance(record, Mapping):
        raise _refuse("failure record is not an object")
    check_finite(record)
    literal = record.get("literal")
    if not isinstance(literal, str) or not literal:
        raise _refuse("failure record has no literal")
    stage = record.get("stage", "dispatch")
    if not isinstance(stage, str) or not stage:
        raise _refuse("failure record has no stage")
    upstream_rc = record.get("upstream_rc")
    if upstream_rc is not None and (isinstance(upstream_rc, bool) or not isinstance(upstream_rc, int)):
        raise _refuse("failure record upstream_rc is not an integer or null")
    request_id = record.get("request_id")
    op = record.get("op")
    row = row_for(operations, op) if op is not None else None
    doc = load_wire() if doc is None else doc
    status_rc = operations["status_rc"]
    code = primary_code(record)
    status = None
    data = None
    refusal = None
    blocking_leg = None
    job = record.get("queued_job")
    payload = record.get("success_data")
    if row is not None and job is None and (
        code is None or (row["data"] == "result" and code in _BLOCKING_LEG_CODES)
    ):
        semantic_fail = _flag(record, "semantic_fail")
        completed = semantic_fail or _flag(record, "completed")
        verification = row["data"] == "result"
        if completed or (verification and payload is not None):
            status = "fail" if semantic_fail else "ok"
            if not isinstance(payload, Mapping):
                raise _refuse(f"{status} {op} outcome carries no typed success record")
            if verification:
                validate(doc, "result", payload)
                verdict = _reported_verdict(payload)
                fold, blocking_leg = _verification_fold(payload)
                _check_reported_verdict(verdict, fold)
                if fold == "incomplete":
                    code = blocking_leg["code"] if blocking_leg is not None else "EVIDENCE_MISSING"
                else:
                    status, code = ("fail" if fold == "fail" else "ok"), None
            if code is None:
                data = payload

    if code is not None:
        outcome = outcome_for(operations, code)
        status = outcome["status"]
        if blocking_leg is not None:
            refusal = dict(blocking_leg, retry=outcome["retry"])
        else:
            refusal = WireError(code, literal, stage=stage).as_refusal(
                request_id=request_id,
                target=record.get("target"),
                retry=outcome["retry"],
                upstream_rc=upstream_rc,
            )
    elif row is not None and job is not None:
        status, data = "pending", job
    if status is None:
        raise _refuse("failure record describes no legal outcome")
    answer = {
        "schema": REPLY_ID,
        "request_id": request_id,
        "op": op,
        "status": status,
        "rc": status_rc[status],
        "data": data,
        "refusal": refusal,
    }
    check_reply(doc, operations, answer)
    return answer


def _walk(node: Any, path: tuple[str, ...] = ()) -> Iterable[tuple[tuple[str, ...], Any]]:
    if isinstance(node, Mapping):
        items = node.items()
    elif isinstance(node, list):
        items = enumerate(node)
    else:
        return
    for key, value in items:
        child = (*path, str(key))
        yield child, value
        yield from _walk(value, child)


def _wire_definitions(doc: Mapping[str, Any]) -> Mapping[str, Any]:
    definitions = doc.get("$defs") if isinstance(doc, Mapping) else None
    if not isinstance(definitions, Mapping) or not definitions:
        raise _pin("wire document has no $defs")
    return definitions


def _check_wire_references(doc: Mapping[str, Any], definitions: Mapping[str, Any]) -> int:
    refs = 0
    dependencies: dict[str, list[str]] = {}
    for path, node in _walk(doc):
        keyword = path[-1]
        if keyword == "$schema":
            if node != DRAFT:
                raise _pin(f"unsupported schema draft at {'/'.join(path)}: {node}")
            continue
        if isinstance(node, str) and ("https://" in node or "http://" in node):
            raise _pin(f"remote reference at {'/'.join(path)}")
        if keyword == "$dynamicRef":
            raise _pin(f"unsupported $dynamicRef at {'/'.join(path)}")
        if keyword == "$ref":
            refs += 1
            if not isinstance(node, str) or not node.startswith(WIRE_DEFINITION_PREFIX):
                raise _pin(f"non-local $ref at {'/'.join(path)}: {node}")
            name = node[len(WIRE_DEFINITION_PREFIX) :]
            if name not in definitions:
                raise _pin(f"dangling local $ref at {'/'.join(path)}: {node}")
            if len(path) >= 3 and path[0] == "$defs":
                dependencies.setdefault(path[1], []).append(name)
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as error:
        cycle = " -> ".join(f"$defs/{name}" for name in error.args[1])
        raise _pin(f"local $ref cycle: {cycle}") from error
    return refs


def check_wire_document(doc: Mapping[str, Any]) -> dict:
    definitions = _wire_definitions(doc)
    if doc.get("$schema") != DRAFT:
        raise _pin(f"wire document does not declare {DRAFT}")
    if doc.get("$id") != WIRE_SCHEMA_ID:
        raise _pin(f"wire document does not declare {WIRE_SCHEMA_ID}")
    if doc.get("supported_major") != SUPPORTED_MAJOR:
        raise _pin(f"wire document does not declare major {SUPPORTED_MAJOR}")
    refs = _check_wire_references(doc, definitions)
    require_pinned_jsonschema()
    try:
        jsonschema.Draft202012Validator.check_schema(doc)
    except jsonschema.SchemaError as error:
        raise _pin(f"invalid Draft 2020-12 wire schema: {_describe(error)}") from error

    for name in ("request", "reply", "refusal", "finding", "question", "status_replay",
                 "queued", "closed", "result", "timestamp", *_PINNED_ENUM_TYPES):
        if name not in definitions:
            raise _pin(f"missing $defs/{name}")
    for name, definition in definitions.items():
        if not isinstance(definition, Mapping):
            raise _pin(f"$defs/{name} is not a schema object")
        properties = definition.get("properties", {})
        if "schema" in properties:
            declared = properties["schema"]
            if "const" not in declared:
                raise _pin(f"wire ID is not const at $defs/{name}/properties/schema")
            if declared["const"] != f"vp.vision.{name}/v1":
                raise _pin(f"wire ID {declared['const']} does not match $defs/{name}")
    for closed in ("request", "reply", "refusal", "finding", "question", "status_replay", "queued", "closed"):
        target = definitions[closed]
        if target.get("additionalProperties") is not False:
            raise _pin(f"$defs/{closed} is not a closed boundary")
    if definitions["reply"]["properties"]["data"].get("type") != ["object", "null"]:
        raise _pin("reply data is not a nullable record")
    if definitions["timestamp"].get("format") != "date-time":
        raise _pin("$defs/timestamp does not declare the date-time format")

    for name, kind in _PINNED_ENUM_TYPES.items():
        enum = definitions[name].get("enum")
        if not isinstance(enum, list) or any(type(value) is not kind for value in enum):
            raise _pin(f"missing or malformed $defs/{name}/enum")
    refusal_code = definitions["refusal"].get("properties", {}).get("code")
    codes = refusal_code.get("enum") if isinstance(refusal_code, Mapping) else None
    if not isinstance(codes, list) or any(not isinstance(code, str) for code in codes):
        raise _pin("missing or malformed $defs/refusal/properties/code/enum")
    result = definitions["result"]
    if "verdict" not in result.get("required", ()):
        raise _pin("$defs/result must require verdict")
    verdict = result.get("properties", {}).get("verdict")
    enum = verdict.get("enum") if isinstance(verdict, Mapping) else None
    if (
        not isinstance(enum, list)
        or len(enum) != len(_RESULT_VERDICTS)
        or any(not isinstance(value, str) for value in enum)
        or set(enum) != _RESULT_VERDICTS
    ):
        raise _pin("$defs/result verdict enum must contain exactly pass, fail and incomplete")
    schema_ids = check_schema_ids(doc)
    return {
        "defs": len(definitions),
        "refs": refs,
        "consts": len(schema_ids),
        "schema_ids": len(schema_ids),
    }


def _dispatch_rows(doc: Mapping[str, Any]) -> list[tuple[Any, Any]]:
    found: list[tuple[Any, Any]] = []
    for clause in doc["$defs"]["request"].get("allOf", []):
        condition = clause.get("if", {}).get("properties", {}).get("op", {})
        target = clause.get("then", {}).get("properties", {}).get("body", {}).get("$ref")
        if "const" in condition or target is not None:
            found.append((condition.get("const"), target))
    return found


def check_bindings(
    doc: Mapping[str, Any], operations: Mapping[str, Any], frozen: Mapping[str, Any]
) -> dict:
    check_wire_document(doc)
    if frozen.get("schema") != "vp.vision.operation_ids/v1":
        raise _pin("frozen fixture is not vp.vision.operation_ids/v1")
    if frozen.get("frozen") is not True:
        raise _pin("frozen fixture is not marked frozen")
    rows = frozen["verbs"]
    if rows_digest(rows) != frozen.get("rows_sha256"):
        raise _pin("frozen fixture digest mismatch")

    wire_ids = [REQUEST_ID, REPLY_ID, REFUSAL_ID]
    if list(frozen["wire_schema_ids"]) != wire_ids:
        raise _pin("frozen wire schema IDs are not the three vp.vision envelopes")
    consts = [
        doc["$defs"]["request"]["properties"]["schema"]["const"],
        doc["$defs"]["reply"]["properties"]["schema"]["const"],
        doc["$defs"]["refusal"]["properties"]["schema"]["const"],
    ]
    if consts != wire_ids:
        raise _pin(f"wire consts {consts} do not match {wire_ids}")
    wire_block = operations["wire"]
    declared = [wire_block["request"], wire_block["reply"], wire_block["refusal"]]
    if declared != wire_ids:
        raise _pin(f"operations wire IDs {declared} do not match {wire_ids}")
    if wire_block["schema_id"] != WIRE_SCHEMA_ID or wire_block["major"] != doc["supported_major"]:
        raise _pin("operations wire binding disagrees with the wire document")
    if frozen.get("pending_schema_id") != QUEUED_ID:
        raise _pin(f"frozen pending schema ID {frozen.get('pending_schema_id')!r} is not {QUEUED_ID}")
    if wire_block.get("pending") != frozen["pending_schema_id"]:
        raise _pin(f"operations pending binding {wire_block.get('pending')!r} is not {QUEUED_ID}")
    if doc["$defs"]["queued"]["properties"]["schema"]["const"] != wire_block["pending"]:
        raise _pin("queued resume binding disagrees with the wire document")
    if operations["extensions"]["major"] != SUPPORTED_MAJOR:
        raise _pin("extension allowlist major disagrees with the wire document")

    def names(source: Iterable[Mapping[str, Any]]) -> list[str]:
        return [row["op"] for row in source]

    frozen_ops = names(rows)
    product_ops = names(operations["verbs"])
    wire_ops = list(doc["$defs"]["op"]["enum"])
    dispatch = _dispatch_rows(doc)
    dispatch_ops = [op for op, _ in dispatch]
    for label, found in (
        ("operations.json", product_ops),
        ("op enum", wire_ops),
        ("request dispatch", dispatch_ops),
    ):
        missing = [op for op in frozen_ops if op not in found]
        extra = [op for op in found if op not in frozen_ops]
        if missing or extra:
            raise _pin(f"verb table mismatch in {label}: missing {missing} extra {extra}")
        if len(found) != len(frozen_ops):
            raise _pin(f"verb table mismatch in {label}: duplicate verbs")

    expected_dispatch = {row["op"]: f"{WIRE_DEFINITION_PREFIX}{row['body']}" for row in rows}
    found_dispatch: dict[Any, Any] = {}
    for op, body_ref in dispatch:
        if op in found_dispatch:
            raise _pin(f"verb table mismatch in request dispatch: duplicate {op}")
        found_dispatch[op] = body_ref
    for op, expected_ref in expected_dispatch.items():
        if found_dispatch.get(op) != expected_ref:
            raise _pin(
                f"request dispatch binds {op} to {found_dispatch.get(op)}, frozen row requires {expected_ref}"
            )

    bodies = [row["body"] for row in operations["verbs"]]
    data = [row["data"] for row in operations["verbs"]]
    if len(set(bodies)) != len(bodies):
        raise _pin("verb triples are not independent on the body side")
    if len(set(data)) != len(data):
        raise _pin("verb triples are not independent on the data side")

    for expected, actual in zip(rows, operations["verbs"]):
        if dict(expected) != dict(actual):
            raise _pin(f"verb triple mismatch for {expected['op']}")
        for key in ("body", "body_schema_id", "data", "data_schema_id"):
            if not expected.get(key):
                raise _pin(f"incomplete verb triple for {expected['op']}: {key}")
        for name, schema_id in (
            (expected["body"], expected["body_schema_id"]),
            (expected["data"], expected["data_schema_id"]),
        ):
            if name not in doc["$defs"]:
                raise _pin(f"missing $defs/{name}")
            const = doc["$defs"][name]["properties"]["schema"]["const"]
            if const != schema_id:
                raise _pin(f"$defs/{name} declares {const}, table declares {schema_id}")

    frozen_outcomes = check_frozen_outcomes(operations, frozen)
    status_rc = operations["status_rc"]
    if sorted(status_rc) != sorted(doc["$defs"]["call_status"]["enum"]):
        raise _pin("status table does not match the call_status enum")
    for status, rc in status_rc.items():
        if rc not in doc["$defs"]["rc"]["enum"]:
            raise _pin(f"status {status} maps outside the rc enum: {rc}")
    codes = [row["code"] for row in operations["outcomes"] if row["code"] is not None]
    if sorted(codes) != sorted(doc["$defs"]["refusal"]["properties"]["code"]["enum"]):
        raise _pin("outcome table does not match the refusal code enum")
    retries = doc["$defs"]["retry"]["enum"]
    for row in operations["outcomes"]:
        if status_rc.get(row["status"]) != row["rc"]:
            raise _pin(f"outcome {row['code']}/{row['status']} disagrees with status_rc")
        if row.get("retry") not in retries:
            raise _pin(f"outcome {row['code']} retry {row.get('retry')!r} is outside the retry enum")
        check_outcome(operations, row["code"], row["status"], row["rc"])
    for profile, allowlist in operations["extensions"]["profiles"].items():
        for key, defname in allowlist.items():
            if defname not in doc["$defs"]:
                raise _pin(f"extension {key} in profile {profile} has no {defname}")
    return {
        "verbs": len(frozen_ops),
        "bodies": len(set(bodies)),
        "data": len(set(data)),
        "dispatch": len(dispatch),
        "outcomes": len(operations["outcomes"]),
        "frozen_outcomes": frozen_outcomes,
        "statuses": len(status_rc),
        "extensions": sum(len(allow) for allow in operations["extensions"]["profiles"].values()),
        "rows_sha256": frozen["rows_sha256"],
    }
