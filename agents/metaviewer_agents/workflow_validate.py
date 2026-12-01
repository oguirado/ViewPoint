"""Offline vp.workflow/v1 validation for `mvctl workflow validate`.

[TARGET, unit decision] The verb is offline: it reads one workflow document,
checks it against the vendored `vp.workflow.v1` schema and the graph rules of
"Graph validation and run semantics" (ctx/sdk/SDK_GAPS_AND_SLICE1.md, lines
417-434), and prints one `viewpoint.sdk.slice1.reply/v1` record holding a
Revision or a typed Refusal. It opens no socket, starts nothing and carries no
runtime authority.

The schema keyword set is the one these five published schemas actually use
(agent, profile, slot, workflow, workflow_run): `$ref` (local), `type`,
`properties`, `required`, `additionalProperties`, `propertyNames`, `items`,
`minItems`, `maxItems`, `uniqueItems`, `contains`/`minContains`/`maxContains`,
`enum`, `const`, `pattern`, `minLength`, `minimum`, `allOf`, `anyOf`, `oneOf`,
`if`/`then`/`else`. `contentEncoding` is annotation-only in draft 2020-12 and is
not asserted. `jsonschema` is not a pinned dependency of this repository
(`deps.lock`, `agents/pyproject.toml` declare none), so the validator is
standard-library only.

Graph rule codes follow the reference checker in the pack's
`validate_examples.py::check_graph`, which QUESTIONS.md Q4 names as the design
oracle while the production validator stays absent from the corpus: dup-id,
unknown-port, type-mismatch, missing-provider, multi-provider, cycle,
unreachable, branch, impossible-join, checkpoint-start, checkpoint-slot,
input-ref, slot-source, edit-start, text-source, approval-correlation.

[TARGET, unit decision] The join rule accumulates the outcome requirement of
every mandatory input of one activation, control and data alike, in topological
order, and refuses a set that needs both outcomes of one decision or both
truth values of one Boolean source. Checking a data input against the node's
control requirements alone misses a node whose two data providers sit under
opposite outcomes.

[TARGET, unit decision] The production canonical graph digest rule is not
specified in the corpus (QUESTIONS.md Q4), so this module states its own local
rule: lowercase SHA-256 over
`b"viewpoint.sdk.slice1.workflow-revision/v1\\x00"` plus the RFC 8785
canonicalization of the validated document (sorted members, no insignificant
whitespace, UTF-8). The domain tag keeps this digest from being mistaken for a
plain document hash, and the tests pin two measured vectors derived
independently of this module so the rule cannot drift silently.

Output is canonical: members are sorted, separators are compact, and errors are
ordered by JSON pointer segments, then keyword, then detail. The same document
always prints the same bytes. Graph traversal is iterative. The reader accepts
regular files within the byte cap and a JSON nesting cap of 64 containers
[TARGET], including the root.
It refuses unpaired surrogates before canonicalization. The CLI exits with 0 for
a valid graph or help, 2 when no document verdict can be produced or delivered,
3 for an invalid graph, and 130 when the caller cancels with `SIGINT` before
delivery starts. Once the outlet accepts part of a verdict, cancellation gives
delivery a bounded grace period. A complete record keeps its verdict status.
A failed or stalled delivery reports status 2 and a closed delivery refusal
on stderr. Bytes already accepted by the outlet cannot be retracted.
"""

from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import math
import os
import re
import select
import signal
import stat
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas" / "sdk"
WORKFLOW_SCHEMA_FILE = "vp.workflow.v1.schema.json"
REPLY_SCHEMA = "viewpoint.sdk.slice1.reply/v1"
OPERATION = "workflow_validate"
DIGEST_DOMAIN = b"viewpoint.sdk.slice1.workflow-revision/v1\x00"
DEFAULT_MAX_DOCUMENT_BYTES = 1 << 20
MAX_DOCUMENT_DEPTH = 64
DIAGRAM_REASON_LIMIT = 300
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_INVALID = 3
EXIT_INTERRUPTED = 130
INTERRUPT_REASON = "validation was interrupted before a verdict"

_JSON_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "null": type(None),
}
_NUMBER_TYPES = ("integer", "number")
_JSON_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_MISSING = object()

# Every assertion keyword this validator implements. A published schema that
# starts using another one fails the coverage test instead of being accepted
# silently, so the subset cannot drift away from the artefacts it reads.
SUPPORTED_KEYWORDS = frozenset(
    {
        "$ref",
        "additionalProperties",
        "allOf",
        "anyOf",
        "const",
        "contains",
        "else",
        "enum",
        "if",
        "items",
        "maxContains",
        "maxItems",
        "maxLength",
        "maximum",
        "minContains",
        "minItems",
        "minLength",
        "minimum",
        "oneOf",
        "pattern",
        "properties",
        "propertyNames",
        "required",
        "then",
        "type",
        "uniqueItems",
    }
)

# Annotation-only keywords: they carry meaning for a reader or a tool, never an
# assertion. `contentEncoding` is annotation-only in draft 2020-12 as well.
ANNOTATION_KEYWORDS = frozenset(
    {"$comment", "$defs", "$id", "$schema", "contentEncoding", "description", "title"}
)

# Schema positions that hold another schema, so compilation can reach every
# keyword a re-vendored artefact might start asserting.
_SUBSCHEMA_SINGLE = (
    "additionalProperties",
    "contains",
    "else",
    "if",
    "items",
    "not",
    "propertyNames",
    "then",
)
_SUBSCHEMA_LIST = ("allOf", "anyOf", "oneOf", "prefixItems")
_SUBSCHEMA_MAP = ("$defs", "definitions", "dependentSchemas", "patternProperties", "properties")


def schema_keywords(schema: Any) -> set[str]:
    """Every keyword a schema uses, walking only the published schema positions.

    Member names under `properties` and the contents of `const`, `enum` and the
    other annotation keywords are instance data, not assertions, so they are
    never recorded as keywords.
    """
    found: set[str] = set()
    stack = [schema]
    while stack:
        current = stack.pop()
        if not isinstance(current, dict):
            continue
        found.update(current)
        for key in _SUBSCHEMA_SINGLE:
            if key in current:
                stack.append(current[key])
        for key in _SUBSCHEMA_LIST:
            value = current.get(key)
            if isinstance(value, list):
                stack.extend(value)
        for key in _SUBSCHEMA_MAP:
            value = current.get(key)
            if isinstance(value, dict):
                stack.extend(value.values())
    return found


class _Pointer(str):
    """An RFC 6901 pointer that also carries the type of every segment.

    `0` marks an array position and `1` a member name, so ordering never has to
    guess from text: an object member called `"12"` is not index 12, and a
    digit-only member name longer than the interpreter's integer conversion
    limit is still just a name.
    """

    __slots__ = ("segments",)

    def __new__(cls, text: str, segments: tuple) -> "_Pointer":
        pointer = str.__new__(cls, text)
        pointer.segments = segments
        return pointer


def _segment(token: Any) -> tuple[int, Any]:
    """Type one path segment: an array position or a member name."""
    if isinstance(token, int) and not isinstance(token, bool):
        return (0, token)
    return (1, token if isinstance(token, str) else str(token))


def _pointer(*parts: Any) -> _Pointer:
    """Join path segments into an RFC 6901 JSON pointer."""
    return _Pointer(
        "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in parts),
        tuple(_segment(part) for part in parts),
    )


def _child(path: str, token: Any) -> _Pointer:
    """Return the pointer of one child of `path`, keeping the segment types."""
    text = path + "/" + str(token).replace("~", "~0").replace("/", "~1")
    return _Pointer(text, _segments_of(path) + (_segment(token),))


def _segments_of(path: str) -> tuple:
    """Keep stored segment types and treat untyped pointer segments as names."""
    if isinstance(path, _Pointer):
        return path.segments
    return tuple(_segment(token.replace("~1", "/").replace("~0", "~"))
                 for token in path.split("/")[1:])


def _sort_key(error: "ValidationError") -> tuple:
    """Order errors by path segment, then keyword, then detail.

    Array positions order numerically, so `/nodes/2` precedes `/nodes/10`, and a
    prefix path precedes its own descendants.
    """
    return (_segments_of(error.path), error.keyword, error.detail)


class ArgumentError(ValueError):
    """The caller's arguments do not carry the closed shape of this verb."""


class InputError(ValueError):
    """The named file is not one readable, strict, Unicode JSON object."""


@dataclass(frozen=True)
class ValidationError:
    """One deterministic defect: JSON pointer, keyword and bounded detail."""

    path: str
    keyword: str
    detail: str

    def as_json(self) -> dict:
        return {"path": self.path, "keyword": self.keyword, "detail": self.detail}


def _describe(value: Any) -> str:
    """Name a JSON value's type without echoing its content."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def _is_type(value: Any, name: str) -> bool:
    if name == "boolean":
        return isinstance(value, bool)
    if name in _NUMBER_TYPES:
        # bool is an int subclass; JSON Schema keeps the two apart.
        if isinstance(value, bool):
            return False
        if name == "integer":
            return isinstance(value, int) or (
                isinstance(value, float) and math.isfinite(value) and float(value).is_integer()
            )
        return isinstance(value, (int, float)) and not isinstance(value, bool) and (
            not isinstance(value, float) or math.isfinite(value)
        )
    expected = _JSON_TYPES.get(name)
    if expected is None:
        return False
    if expected is type(None):
        return value is None
    if expected is dict or expected is list:
        return isinstance(value, expected)
    return isinstance(value, expected)


def _jcs_text(value: Any) -> str:
    """Canonical text: members sorted by UTF-16 code unit, no whitespace.

    Traversal is iterative with an explicit stack, so canonicalizing a document
    whose nesting is deeper than the interpreter's recursion limit still costs
    one pass and returns text instead of raising `RecursionError`.
    """
    out: list[str] = []
    stack: list[tuple[bool, Any]] = [(False, value)]
    while stack:
        literal, current = stack.pop()
        if literal:
            out.append(current)
            continue
        if current is None:
            out.append("null")
        elif current is True:
            out.append("true")
        elif current is False:
            out.append("false")
        elif isinstance(current, int):
            out.append(str(current))
        elif isinstance(current, float):
            if not math.isfinite(current):
                raise ValueError("non-finite number")
            out.append(repr(current))
        elif isinstance(current, str):
            out.append(json.dumps(current, ensure_ascii=False))
        elif isinstance(current, list):
            out.append("[")
            stack.append((True, "]"))
            for index in range(len(current) - 1, -1, -1):
                stack.append((False, current[index]))
                if index:
                    stack.append((True, ","))
        elif isinstance(current, dict):
            for name in current:
                if not isinstance(name, str):
                    raise ValueError("non-string member name")
            # RFC 8785 orders member names by their UTF-16 code units.
            members = sorted(current, key=lambda text: text.encode("utf-16-be"))
            out.append("{")
            stack.append((True, "}"))
            for index in range(len(members) - 1, -1, -1):
                name = members[index]
                stack.append((False, current[name]))
                stack.append((True, ":"))
                stack.append((False, name))
                if index:
                    stack.append((True, ","))
        else:
            raise ValueError("unsupported value")
    return "".join(out)


class SchemaValidator:
    """Evaluate the JSON Schema 2020-12 subset these schemas use."""

    def __init__(self, schema: dict) -> None:
        if not isinstance(schema, dict):
            raise ValueError("schema must be an object")
        unsupported = sorted(schema_keywords(schema) - SUPPORTED_KEYWORDS - ANNOTATION_KEYWORDS)
        if unsupported:
            # Fail closed: a keyword this validator does not implement would
            # otherwise be skipped in silence, and a document that violates it
            # would be published as valid.
            raise ValueError("schema uses an unsupported keyword")
        self.root = schema

    def errors(self, instance: Any) -> list[ValidationError]:
        found: list[ValidationError] = []
        self._check(instance, self.root, "", found)
        return _ordered(found)

    def _resolve(self, reference: Any) -> dict:
        if not isinstance(reference, str) or not reference.startswith("#"):
            raise ValueError("only local references are supported")
        target: Any = self.root
        for token in reference[1:].split("/")[1:]:
            token = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or token not in target:
                raise ValueError("unresolvable schema reference")
            target = target[token]
        if not isinstance(target, dict):
            raise ValueError("schema reference is not an object")
        return target

    def _branch(self, instance: Any, schema: Any, path: str) -> list[ValidationError]:
        found: list[ValidationError] = []
        self._check(instance, schema, path, found)
        return found

    def _discriminated(self, schema: Any, instance: Any) -> bool:
        """True when the instance names this branch through a const or enum member.

        The Node union is discriminated by `kind` and the Answer union by `type`;
        a branch whose discriminator matches explains the defect, while a sibling
        can only report the members it does not accept.
        """
        if not isinstance(instance, dict):
            return False
        if isinstance(schema, dict) and "$ref" in schema:
            schema = self._resolve(schema["$ref"])
        properties = schema.get("properties") if isinstance(schema, dict) else None
        if not isinstance(properties, dict):
            return False
        for name, subschema in properties.items():
            if name not in instance or not isinstance(subschema, dict):
                continue
            if "const" in subschema and _json_equal(instance[name], subschema["const"]):
                return True
            options = subschema.get("enum")
            if isinstance(options, list) and any(
                _json_equal(instance[name], option) for option in options
            ):
                return True
        return False

    def _check(self, instance: Any, schema: Any, path: str, found: list) -> None:
        if schema is True or schema == {}:
            return
        if schema is False:
            found.append(ValidationError(path, "false", "no value is allowed here"))
            return
        if not isinstance(schema, dict):
            raise ValueError("schema is not an object")

        if "$ref" in schema:
            self._check(instance, self._resolve(schema["$ref"]), path, found)

        self._check_type(instance, schema, path, found)
        self._check_const_and_enum(instance, schema, path, found)
        self._check_string(instance, schema, path, found)
        self._check_number(instance, schema, path, found)
        self._check_object(instance, schema, path, found)
        self._check_array(instance, schema, path, found)
        self._check_combinators(instance, schema, path, found)

    def _check_type(self, instance, schema, path, found) -> None:
        declared = schema.get("type", _MISSING)
        if declared is _MISSING:
            return
        names = declared if isinstance(declared, list) else [declared]
        if any(_is_type(instance, name) for name in names if isinstance(name, str)):
            return
        wanted = " or ".join(sorted({name for name in names if isinstance(name, str)}))
        found.append(
            ValidationError(path, "type", f"expected {wanted}, got {_describe(instance)}")
        )

    def _check_const_and_enum(self, instance, schema, path, found) -> None:
        if "const" in schema and not _json_equal(instance, schema["const"]):
            found.append(ValidationError(path, "const", "value is not the required constant"))
        if "enum" in schema:
            options = schema["enum"]
            if not isinstance(options, list):
                raise ValueError("enum is not an array")
            if not any(_json_equal(instance, option) for option in options):
                found.append(ValidationError(path, "enum", "value is outside the allowed set"))

    def _check_string(self, instance, schema, path, found) -> None:
        if not isinstance(instance, str):
            return
        if "minLength" in schema and len(instance) < schema["minLength"]:
            found.append(
                ValidationError(path, "minLength", f"shorter than {schema['minLength']} characters")
            )
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            found.append(
                ValidationError(path, "maxLength", f"longer than {schema['maxLength']} characters")
            )
        if "pattern" in schema:
            if not isinstance(schema["pattern"], str):
                raise ValueError("pattern is not a string")
            if re.search(schema["pattern"], instance) is None:
                found.append(ValidationError(path, "pattern", "value does not match the pattern"))

    def _check_number(self, instance, schema, path, found) -> None:
        if isinstance(instance, bool) or not isinstance(instance, (int, float)):
            return
        if "minimum" in schema and instance < schema["minimum"]:
            found.append(ValidationError(path, "minimum", f"below the minimum {schema['minimum']}"))
        if "maximum" in schema and instance > schema["maximum"]:
            found.append(ValidationError(path, "maximum", f"above the maximum {schema['maximum']}"))

    def _check_object(self, instance, schema, path, found) -> None:
        if not isinstance(instance, dict):
            return
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            raise ValueError("properties is not an object")
        required = schema.get("required", [])
        if not isinstance(required, list):
            raise ValueError("required is not an array")
        for name in sorted(name for name in required if isinstance(name, str)):
            if name not in instance:
                found.append(
                    ValidationError(path, "required", f"missing required member {name!r}")
                )
        names = schema.get("propertyNames")
        extra = schema.get("additionalProperties", _MISSING)
        for name in sorted(instance):
            member = _child(path, name)
            if not isinstance(name, str):
                found.append(
                    ValidationError(path, "propertyNames", "member name is not a string")
                )
                continue
            if names is not None:
                name_errors = self._branch(name, names, path)
                if name_errors:
                    found.extend(
                        ValidationError(path, error.keyword, "unexpected member " + _member_name(name))
                        for error in name_errors
                    )
                    member = path
            if name in properties:
                found.extend(self._branch(instance[name], properties[name], member))
                continue
            if extra is _MISSING or extra is True:
                continue
            if extra is False:
                # Reported at the containing object, as the published examples
                # expect (`invalid/script-node-undeclared-field` names /nodes/1).
                found.append(
                    ValidationError(
                        path,
                        "additionalProperties",
                        "unexpected member " + _member_name(name),
                    )
                )
            else:
                found.extend(self._branch(instance[name], extra, member))

    def _check_array(self, instance, schema, path, found) -> None:
        if not isinstance(instance, list):
            return
        if "minItems" in schema and len(instance) < schema["minItems"]:
            found.append(
                ValidationError(path, "minItems", f"fewer than {schema['minItems']} items")
            )
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            found.append(
                ValidationError(path, "maxItems", f"more than {schema['maxItems']} items")
            )
        items = schema.get("items", _MISSING)
        before = len(found)
        if items is not _MISSING and isinstance(items, dict):
            for index, item in enumerate(instance):
                found.extend(self._branch(item, items, _child(path, index)))
        # An item the item schema already refused has made the array invalid: a
        # second verdict about how it compares with a sibling adds nothing, and
        # the comparison is the one place that must canonicalize untrusted input.
        if "uniqueItems" in schema and schema["uniqueItems"] is True and len(found) == before:
            seen: dict[str, int] = {}
            for index, item in enumerate(instance):
                key = _jcs_text(item)
                if key in seen:
                    # Reported at the array, as the published examples expect
                    # (`invalid/duplicate-capability` names /capabilities).
                    found.append(
                        ValidationError(
                            path,
                            "uniqueItems",
                            f"item {index} repeats item {seen[key]}",
                        )
                    )
                else:
                    seen[key] = index
        if "contains" in schema:
            matches = [
                index
                for index, item in enumerate(instance)
                if not self._branch(item, schema["contains"], _child(path, index))
            ]
            low = schema.get("minContains", 1)
            high = schema.get("maxContains", _MISSING)
            if len(matches) < low:
                found.append(
                    ValidationError(
                        path,
                        "contains",
                        f"{len(matches)} matching item(s), at least {low} required",
                    )
                )
            if high is not _MISSING and len(matches) > high:
                found.append(
                    ValidationError(
                        path,
                        "maxContains",
                        f"{len(matches)} matching item(s), at most {high} allowed",
                    )
                )

    def _check_combinators(self, instance, schema, path, found) -> None:
        for keyword in ("allOf",):
            if keyword in schema:
                if not isinstance(schema[keyword], list):
                    raise ValueError(f"{keyword} is not an array")
                for branch in schema[keyword]:
                    found.extend(self._branch(instance, branch, path))
        if "anyOf" in schema:
            if not isinstance(schema["anyOf"], list):
                raise ValueError("anyOf is not an array")
            failures = [self._branch(instance, branch, path) for branch in schema["anyOf"]]
            if all(failure for failure in failures):
                found.append(ValidationError(path, "anyOf", "no branch accepted the value"))
                for failure in failures:
                    found.extend(failure)
        if "oneOf" in schema:
            if not isinstance(schema["oneOf"], list):
                raise ValueError("oneOf is not an array")
            failures = [self._branch(instance, branch, path) for branch in schema["oneOf"]]
            matched = sum(1 for failure in failures if not failure)
            if matched == 0:
                found.append(ValidationError(path, "oneOf", "no branch accepted the value"))
                # Report the branch the instance identifies itself into, not the
                # rejected requirements of every sibling of the union.
                identified = [
                    failure
                    for branch, failure in zip(schema["oneOf"], failures)
                    if self._discriminated(branch, instance)
                ]
                for failure in identified if len(identified) == 1 else failures:
                    found.extend(failure)
            elif matched > 1:
                found.append(
                    ValidationError(
                        path, "oneOf", f"{matched} branches accepted the value, exactly one may"
                    )
                )
        if "if" in schema:
            condition = self._branch(instance, schema["if"], path)
            if not condition:
                if "then" in schema:
                    found.extend(self._branch(instance, schema["then"], path))
            elif "else" in schema:
                found.extend(self._branch(instance, schema["else"], path))


def _member_name(name: Any) -> str:
    """Name an unexpected member without echoing arbitrary caller bytes."""
    if isinstance(name, str) and _JSON_KEY.fullmatch(name):
        return repr(name)
    return "with a name outside the identifier alphabet"


def _json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    try:
        return _jcs_text(left) == _jcs_text(right)
    except ValueError:
        return False


def _ordered(errors: Iterable[ValidationError]) -> list[ValidationError]:
    """Sort and de-duplicate errors so output is byte-stable."""
    unique: dict[tuple, ValidationError] = {}
    for error in errors:
        unique.setdefault((error.path, error.keyword, error.detail), error)
    return sorted(unique.values(), key=_sort_key)


# Port model, verbatim from the specification's "Graph validation and run
# semantics" table: kind -> (required inputs, produced outputs), each port typed
# control, text, boolean, slot_id or checkpoint_ref. `output.accepts` supplies
# its value port type.
PORTS = {
    "trigger": ({}, {"ready": "control"}),
    "slot-open": ({"start": "control"}, {"slot": "slot_id", "ready": "control"}),
    "agent": ({"start": "control"}, {"answer": "text", "done": "control"}),
    "script": ({"start": "control"}, {"passed": "boolean", "done": "control"}),
    "condition": (
        {"start": "control", "value": "boolean"},
        {"yes": "control", "no": "control"},
    ),
    "approval": (
        {"start": "control", "slot": "slot_id", "text": "text"},
        {"approved": "control", "denied": "control"},
    ),
    "checkpoint": (
        {"start": "control", "slot": "slot_id"},
        {"checkpoint": "checkpoint_ref", "done": "control"},
    ),
    "computer-use:observe": (
        {"start": "control", "slot": "slot_id"},
        {"answer": "text", "done": "control"},
    ),
    "computer-use:verified_edit": (
        {"start": "control", "slot": "slot_id", "checkpoint": "checkpoint_ref", "text": "text"},
        {"answer": "text", "done": "control"},
    ),
    "output": ({"start": "control"}, {}),
}

EXCLUSIVE_OUTCOMES = {"condition": {"yes", "no"}, "approval": {"approved", "denied"}}


def node_ports(node: dict) -> tuple[dict, dict]:
    """Return (required inputs, produced outputs) for one validated node."""
    if node["kind"] == "output":
        return {"start": "control", "value": node["accepts"]}, {}
    if node["kind"] == "computer-use":
        return PORTS["computer-use:" + node["operation"]]
    return PORTS[node["kind"]]


def split_port(address: str) -> tuple[str, str]:
    node_id, _, port = address.rpartition(".")
    return node_id, port


def _topological_order(nodes: dict[str, dict], adjacency: dict[str, set[str]]) -> list[str]:
    """Return the node ids in dependency order; nodes inside a cycle are omitted.

    Kahn's algorithm with a heap keeps the order deterministic and iterative, so
    a long chain costs one pass instead of one recursive call per node.
    """
    pending = {node_id: 0 for node_id in nodes}
    for targets in adjacency.values():
        for target_id in targets:
            pending[target_id] += 1
    ready = [node_id for node_id, count in pending.items() if count == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        node_id = heapq.heappop(ready)
        order.append(node_id)
        for target_id in sorted(adjacency[node_id]):
            pending[target_id] -= 1
            if pending[target_id] == 0:
                heapq.heappush(ready, target_id)
    return order


def graph_errors(graph: dict) -> list[ValidationError]:
    """Return the semantic defects of a schema-valid graph, in canonical order.

    Every rule below is stated in "Graph validation and run semantics" and
    mirrored by the pack's reference checker; the codes are that checker's.
    """
    violations: list[ValidationError] = []

    nodes: dict[str, dict] = {}
    index_of: dict[str, int] = {}
    for index, node in enumerate(graph["nodes"]):
        if node["id"] in index_of:
            violations.append(
                ValidationError(
                    _pointer("nodes", index, "id"),
                    "dup-id",
                    f"node id {node['id']!r} is declared twice",
                )
            )
        else:
            index_of[node["id"]] = index
        nodes[node["id"]] = node

    def add(code: str, detail: str, *path: Any) -> None:
        violations.append(ValidationError(_pointer(*path), code, detail))

    def at(node_id: str, *rest: Any) -> tuple:
        """Address one node by array position, never by its declared id."""
        return ("nodes", index_of[node_id], *rest)

    providers: dict[tuple[str, str], list[tuple[str, str]]] = {}
    consumers: dict[tuple[str, str], list[str]] = {}
    adjacency: dict[str, set[str]] = {node_id: set() for node_id in nodes}

    for index, edge in enumerate(graph["edges"]):
        source_id, source_port = split_port(edge["from"])
        target_id, target_port = split_port(edge["to"])
        if source_id not in nodes:
            add("unknown-port", f"no node {source_id!r}", "edges", index, "from")
            continue
        if target_id not in nodes:
            add("unknown-port", f"no node {target_id!r}", "edges", index, "to")
            continue
        outputs = node_ports(nodes[source_id])[1]
        inputs = node_ports(nodes[target_id])[0]
        if source_port not in outputs:
            add(
                "unknown-port",
                f"{source_id} has no output {source_port!r}",
                "edges",
                index,
                "from",
            )
        if target_port not in inputs:
            add(
                "unknown-port",
                f"{target_id} has no input {target_port!r}",
                "edges",
                index,
                "to",
            )
        if (
            source_port in outputs
            and target_port in inputs
            and outputs[source_port] != inputs[target_port]
        ):
            add(
                "type-mismatch",
                f"{source_id}.{source_port} carries {outputs[source_port]}, "
                f"{target_id}.{target_port} wants {inputs[target_port]}",
                "edges",
                index,
            )
        providers.setdefault((target_id, target_port), []).append((source_id, source_port))
        consumers.setdefault((source_id, source_port), []).append(target_id)
        adjacency[source_id].add(target_id)

    for index, node in enumerate(graph["nodes"]):
        for port in sorted(node_ports(node)[0]):
            found = providers.get((node["id"], port), [])
            if not found:
                add("missing-provider", f"{node['id']}.{port} has no provider", "nodes", index)
            elif len(found) > 1:
                detail = ", ".join(f"{a}.{b}" for a, b in found)
                add(
                    "multi-provider",
                    f"{node['id']}.{port} is fed by {detail}",
                    "nodes",
                    index,
                )

    # Acyclic edges, walked from every unvisited node with an explicit stack: a
    # long chain must not depend on the interpreter's recursion limit, and a
    # cycle the trigger never reaches is still a cycle.
    colour = {node_id: 0 for node_id in nodes}
    triggers = [node["id"] for node in nodes.values() if node["kind"] == "trigger"]
    for root_id in sorted(nodes):
        if colour[root_id] != 0:
            continue
        colour[root_id] = 1
        path = [root_id]
        stack: list[tuple[str, Iterable[str]]] = [
            (root_id, iter(sorted(adjacency[root_id])))
        ]
        while stack:
            node_id, children = stack[-1]
            nxt = next(children, None)
            if nxt is None:
                colour[node_id] = 2
                stack.pop()
                path.pop()
                continue
            if colour[nxt] == 1:
                add("cycle", "cycle through " + " -> ".join(path + [nxt]), "edges")
            elif colour[nxt] == 0:
                colour[nxt] = 1
                path.append(nxt)
                stack.append((nxt, iter(sorted(adjacency[nxt]))))

    # Every node must be reachable from the manual trigger.
    if triggers:
        reached: set[str] = set()
        frontier = list(triggers)
        while frontier:
            current = frontier.pop()
            if current in reached:
                continue
            reached.add(current)
            frontier.extend(sorted(adjacency[current]))
        for index, node in enumerate(graph["nodes"]):
            if node["id"] not in reached:
                add(
                    "unreachable",
                    f"{node['id']} is not reachable from the trigger",
                    "nodes",
                    index,
                )

    def reachable(node_id: str, port: str) -> set[str]:
        seen: set[str] = set()
        frontier = list(consumers.get((node_id, port), []))
        while frontier:
            current = frontier.pop()
            if current in seen:
                continue
            seen.add(current)
            frontier.extend(sorted(adjacency[current]))
        return seen

    # A node on both outcomes of one condition or one approval would be
    # scheduled under two activations that cannot both hold.
    for node_id, node in nodes.items():
        exclusive = EXCLUSIVE_OUTCOMES.get(node["kind"])
        if not exclusive:
            continue
        first, second = sorted(exclusive)
        overlap = reachable(node_id, first) & reachable(node_id, second)
        if overlap:
            add(
                "branch",
                f"{sorted(overlap)} sit on both the {first} and the {second} branch of {node_id}",
                *at(node_id),
            )

    # Outcome requirements. One activation needs every provider of every
    # mandatory input, control and data alike, so the union of their outcomes is
    # what that activation must hold. Providers are read in topological order, so
    # a node's set is complete before any successor reads it. A node whose slot
    # provider sits under one outcome and whose text provider sits under the other
    # therefore needs both, and no activation can supply them.
    def provider(node_id: str, port: str):
        found = providers.get((node_id, port), [])
        return found[0] if len(found) == 1 else None

    requirements = {node_id: frozenset() for node_id in nodes}
    for node_id in _topological_order(nodes, adjacency):
        needed: set[tuple[str, str]] = set()
        for port in sorted(node_ports(nodes[node_id])[0]):
            found = providers.get((node_id, port), [])
            if len(found) != 1 or found[0][0] not in nodes:
                continue
            source_id, source_port = found[0]
            needed |= requirements[source_id]
            if source_port in EXCLUSIVE_OUTCOMES.get(nodes[source_id]["kind"], ()):
                needed.add((source_id, source_port))
        requirements[node_id] = frozenset(needed)

    def implied_values(literals) -> dict[tuple[str, str], set[bool]]:
        values: dict[tuple[str, str], set[bool]] = {}
        # Literals arrive as a `frozenset`, whose iteration order follows the
        # process hash seed: sorting first keeps the reported contradiction, and
        # every diagnostic built from it, identical across processes.
        for owner, port in sorted(literals):
            node = nodes.get(owner)
            if node is None or node["kind"] != "condition" or port not in ("yes", "no"):
                continue
            source = provider(owner, "value")
            if source is None:
                continue
            values.setdefault(source, set()).add(port == "yes")
        return {source: port_set for source, port_set in values.items() if len(port_set) > 1}

    def contradiction(literals) -> str | None:
        held: dict[str, set[str]] = {}
        for owner, port in sorted(literals):
            held.setdefault(owner, set()).add(port)
        for owner in sorted(held):
            ports = held[owner]
            outcomes = EXCLUSIVE_OUTCOMES.get(nodes.get(owner, {}).get("kind"))
            if outcomes and len(ports & outcomes) > 1:
                first, second = sorted(ports & outcomes)
                return f"{owner}.{first} and {owner}.{second}"
        for source_id, source_port in sorted(implied_values(literals)):
            return f"{source_id}.{source_port} both true and false"
        return None

    for node_id in nodes:
        clash = contradiction(requirements[node_id])
        if clash:
            add("impossible-join", f"activating {node_id} would need {clash}", *at(node_id))

    # Every checkpoint persists an approved receipt, consumed or not.
    for node_id, node in nodes.items():
        if node["kind"] != "checkpoint":
            continue
        start = provider(node_id, "start")
        if start is None:
            continue
        source = nodes.get(start[0])
        if source is None or source["kind"] != "approval" or start[1] != "approved":
            add(
                "checkpoint-start",
                f"checkpoint {node_id} starts from {start[0]}.{start[1]}, "
                "not from an approval.approved",
                *at(node_id),
            )

    # And it persists that receipt for the desk the approval was granted on.
    for node_id, node in nodes.items():
        if node["kind"] != "checkpoint":
            continue
        start = provider(node_id, "start")
        if start is None:
            continue
        source = nodes.get(start[0])
        if source is None or source["kind"] != "approval":
            continue
        approved_slot = provider(source["id"], "slot")
        checkpoint_slot = provider(node_id, "slot")
        if approved_slot != checkpoint_slot:
            shown = f"{checkpoint_slot[0]}.{checkpoint_slot[1]}" if checkpoint_slot else "no provider"
            wanted = f"{approved_slot[0]}.{approved_slot[1]}" if approved_slot else "no provider"
            add(
                "checkpoint-slot",
                f"checkpoint {node_id} is slotted from {shown}, while the approval "
                f"{source['id']} it starts from is slotted from {wanted}",
                *at(node_id),
            )

    # Declared-input references and their types.
    declared = graph["inputs"]
    for node_id, node in nodes.items():
        if node["kind"] != "slot-open":
            continue
        name = node["slot_id"]["input"]
        if name not in declared or declared[name] != "slot_id":
            add(
                "input-ref",
                f"{node_id}.slot_id references {name!r}, which is not a declared slot_id input",
                *at(node_id, "slot_id"),
            )
    for key, wanted in (("agent_id", "agent_id"), ("profile_id", "profile_id")):
        reference = graph.get("defaults", {}).get(key)
        if reference is None:
            add("input-ref", f"defaults.{key} is missing", "defaults")
        elif reference["input"] not in declared or declared[reference["input"]] != wanted:
            add(
                "input-ref",
                f"defaults.{key} references {reference['input']!r}, "
                f"which is not a declared {wanted} input",
                "defaults",
                key,
            )

    # Every slot port comes from a slot-open borrow.
    for node_id, node in nodes.items():
        if "slot" not in node_ports(node)[0]:
            continue
        found = provider(node_id, "slot")
        if found is None:
            continue
        source = nodes.get(found[0])
        if source is None or source["kind"] != "slot-open" or found[1] != "slot":
            add(
                "slot-source",
                f"{node_id}.slot is fed by {found[0]}.{found[1]}, not by a slot-open borrow",
                *at(node_id, "slot"),
            )

    # The approved edit binds one slot, one text source and one checkpoint.
    edits_per_approval: dict[str, list[str]] = {}
    for node_id, node in nodes.items():
        if node["kind"] != "computer-use" or node["operation"] != "verified_edit":
            continue
        checkpoint = provider(node_id, "checkpoint")
        if checkpoint is None:
            continue
        checkpoint_node = nodes.get(checkpoint[0])
        if (
            checkpoint_node is None
            or checkpoint_node["kind"] != "checkpoint"
            or checkpoint[1] != "checkpoint"
        ):
            add(
                "approval-correlation",
                f"{node_id}.checkpoint is fed by {checkpoint[0]}.{checkpoint[1]}, "
                "not by a checkpoint result",
                *at(node_id, "checkpoint"),
            )
            continue
        edit_start = provider(node_id, "start")
        if edit_start != (checkpoint_node["id"], "done"):
            shown = f"{edit_start[0]}.{edit_start[1]}" if edit_start else "no provider"
            add(
                "edit-start",
                f"{node_id}.start is fed by {shown}, not by {checkpoint_node['id']}.done",
                *at(node_id, "start"),
            )
        start = provider(checkpoint_node["id"], "start")
        if start is None or start[1] != "approved" or nodes.get(start[0], {}).get("kind") != "approval":
            add(
                "approval-correlation",
                f"checkpoint {checkpoint_node['id']} does not start from an approved approval",
                *at(checkpoint_node["id"]),
            )
            continue
        approval = nodes[start[0]]
        edits_per_approval.setdefault(approval["id"], []).append(node_id)
        if provider(approval["id"], "text") != provider(node_id, "text"):
            add(
                "text-source",
                f"{approval['id']}.text and {node_id}.text come from different sources",
                *at(node_id, "text"),
            )
        slot_sources = {
            provider(approval["id"], "slot"),
            provider(checkpoint_node["id"], "slot"),
            provider(node_id, "slot"),
        }
        if len(slot_sources) != 1:
            add(
                "approval-correlation",
                f"approval, checkpoint and edit of {node_id} do not share one slot source",
                *at(node_id, "slot"),
            )

    for approval_id, edits in edits_per_approval.items():
        if len(edits) != 1:
            add(
                "approval-correlation",
                f"approval {approval_id} authorizes {len(edits)} edits: {sorted(edits)}",
                *at(approval_id),
            )

    # Every approval identifies exactly one edit, including one whose edit or
    # checkpoint was removed: such a decision would be consumed for no effect.
    for node_id, node in nodes.items():
        if node["kind"] == "approval" and node_id not in edits_per_approval:
            add(
                "approval-correlation",
                f"approval {node_id} authorizes no edit",
                *at(node_id),
            )

    return _ordered(violations)


def load_schema(path: Path | None = None) -> dict:
    """Load the vendored workflow schema with strict JSON decoding.

    The file goes through the same bounded, regular-file-only reader as the
    caller's document: a FIFO or a device where the schema should be fails
    closed as `ValueError` instead of blocking the boundary or growing without
    bound.
    """
    target = SCHEMA_DIR / WORKFLOW_SCHEMA_FILE if path is None else Path(path)
    try:
        data = _read_regular_file(target, DEFAULT_MAX_DOCUMENT_BYTES)
    except _ReadRefused as refused:
        raise ValueError("workflow schema is unavailable") from None
    try:
        text = data.decode("utf-8")
        schema = json.loads(text, object_pairs_hook=_strict_pairs, parse_constant=_reject_constant)
    except (UnicodeError, ValueError, RecursionError) as err:
        raise ValueError("workflow schema is unavailable") from err
    if not isinstance(schema, dict):
        raise ValueError("workflow schema is not an object")
    return schema


def _strict_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate object key")
        obj[key] = value
    return obj


def _reject_constant(text):
    raise ValueError("non-finite constant")


def _checked_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def _has_surrogate(value: Any) -> bool:
    """True when any string, member name included, carries an unpaired surrogate.

    A JSON escape such as `\\ud800` decodes to a lone surrogate, which has no
    UTF-8 encoding: hashing it would raise and the caller would see an internal
    failure instead of a closed refusal. The scan is iterative, so a deep
    document cannot exhaust the recursion limit either.
    """
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            if any("\ud800" <= char <= "\udfff" for char in current):
                return True
        elif isinstance(current, dict):
            for key, item in current.items():
                stack.append(key)
                stack.append(item)
        elif isinstance(current, list):
            stack.extend(current)
    return False


def _check_document_depth(text: str) -> None:
    """Count open containers outside strings before invoking the JSON decoder."""
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DOCUMENT_DEPTH:
                raise InputError("input over depth cap")
        elif char in "]}":
            depth -= 1


class _ReadRefused(Exception):
    """One bounded read that stopped on a named condition.

    The vendored schema and the caller's document are read by the same routine,
    so neither can be opened through a FIFO that blocks or a device that grows
    without bound. Each caller maps the condition to its own message.
    """

    def __init__(self, condition: str) -> None:
        super().__init__(condition)
        self.condition = condition


_INPUT_READ_MESSAGES = {
    "not_regular": "input is not a regular file",
    "unreadable": "unreadable input",
    "over_cap": "input over cap",
}


def _read_regular_file(path: str | Path, cap: int) -> bytes:
    """Read bytes from one regular file within the cap, or raise `_ReadRefused`.

    The descriptor is opened non-blocking and its type is checked on the open
    handle, so a FIFO fails at the first `open` instead of parking the caller
    until a writer appears, and a device cannot be read past the cap.
    """
    try:
        with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise _ReadRefused("not_regular")
            data = handle.read(cap + 1)
    except (OSError, ValueError):
        raise _ReadRefused("unreadable") from None
    if len(data) > cap:
        raise _ReadRefused("over_cap")
    return data


def read_document(path: str | Path, cap: int = DEFAULT_MAX_DOCUMENT_BYTES) -> dict:
    """Read one strict JSON object from a regular file within the input caps."""
    try:
        data = _read_regular_file(path, cap)
    except _ReadRefused as refused:
        raise InputError(_INPUT_READ_MESSAGES[refused.condition]) from None
    try:
        text = data.decode("utf-8")
    except (ValueError, UnicodeError):
        raise InputError("input is not strict UTF-8") from None
    _check_document_depth(text)
    try:
        value = json.loads(
            text,
            object_pairs_hook=_strict_pairs,
            parse_constant=_reject_constant,
            parse_float=_checked_float,
        )
    except (ValueError, UnicodeError, RecursionError):
        raise InputError("input is not one JSON object") from None
    if not isinstance(value, dict):
        raise InputError("input is not one JSON object") from None
    if _has_surrogate(value):
        raise InputError("input carries an unpaired surrogate") from None
    return value


def canonical_digest(document: dict) -> str:
    """Return the lowercase SHA-256 canonical graph digest of one document."""
    payload = DIGEST_DOMAIN + _jcs_text(document).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_document(document: dict, schema: dict | None = None) -> tuple[list[ValidationError], str | None]:
    """Return (errors, revision_sha256); the digest is null when refused."""
    if not isinstance(document, dict):
        raise ValueError("document is not an object")
    validator = SchemaValidator(load_schema() if schema is None else schema)
    errors = validator.errors(document)
    if errors:
        return errors, None
    errors = graph_errors(document)
    if errors:
        return errors, None
    return [], canonical_digest(document)


def _reason(errors: Sequence[ValidationError]) -> str:
    """One deterministic, bounded sentence naming the first defects."""
    head = errors[:3]
    shown = "; ".join(f"{error.path or '/'} [{error.keyword}]" for error in head)
    more = "" if len(errors) <= 3 else f"; and {len(errors) - 3} more"
    text = f"document refused: {len(errors)} defect(s); first: {shown}{more}"
    return text[:DIAGRAM_REASON_LIMIT]


def reply_valid(revision: dict) -> dict:
    """Build the success Reply carrying a Revision."""
    return {
        "schema": REPLY_SCHEMA,
        "op": OPERATION,
        "request_id": None,
        "ok": True,
        "result": revision,
        "error": None,
        "evidence": [],
    }


def reply_refused(reason: str) -> dict:
    """Build the refusal Reply carrying one Refusal and no result."""
    return {
        "schema": REPLY_SCHEMA,
        "op": OPERATION,
        "request_id": None,
        "ok": False,
        "result": None,
        "error": {
            "code": "INVALID_GRAPH",
            "reason": reason,
            "retry_after": None,
            "next_command": None,
        },
        "evidence": [],
    }


class _UsageParser(argparse.ArgumentParser):
    """Parser whose diagnostics never echo caller input."""

    def error(self, message):
        raise _UsageError()

    def print_help(self, file=None):
        if not write_and_flush(sys.stdout if file is None else file, self.format_help()):
            raise _HelpDeliveryError()


class _UsageError(Exception):
    """Closed marker: the command line is unusable."""


class _HelpDeliveryError(Exception):
    """The help text could not be delivered."""


def build_parser() -> argparse.ArgumentParser:
    parser = _UsageParser(
        prog="mvctl workflow validate",
        description="Validate one vp.workflow/v1 document offline.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--json-arg",
        required=True,
        metavar="FILE",
        help="file holding exactly one vp.workflow/v1 document",
    )
    return parser


def silence_stream(stream: Any) -> bool:
    """Point a standard stream at the null device and drop what it still holds.

    A reader that closed its end makes the next flush raise, and the interpreter
    flushes the standard streams again during shutdown. Replacing the descriptor
    keeps that last flush harmless, so a closed reader costs a documented exit
    status instead of a raw `BrokenPipeError` on stderr and status 120.

    The descriptor is replaced *before* the stream is flushed, so bytes that
    were never delivered go to the null device instead of being pushed out by
    the very call that is supposed to quiet the stream. That is what makes the
    cancellation record the only record a caller receives.

    A descriptor the interpreter could not open at startup leaves no stream at
    all, which is already quiet and needs no redirection. The return value says
    whether the stream is quiet: a stream with no usable descriptor cannot be
    redirected here, and the caller decides how to retire it.

    The flush that follows cannot park on a full outlet: it runs in
    non-blocking mode and the descriptor's mode is restored afterwards. A
    redirect that failed - an exhausted descriptor table, a descriptor the
    kernel refuses - would otherwise leave a blocking flush on the very outlet
    that was already full.
    """
    if stream is None:
        return True
    try:
        descriptor = stream.fileno()
    except (OSError, ValueError, AttributeError):
        return False
    quieted = False
    try:
        null_fd = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(null_fd, descriptor)
            quieted = True
        finally:
            if null_fd != descriptor:
                os.close(null_fd)
    except OSError:
        pass
    try:
        was_blocking = os.get_blocking(descriptor)
    except (AttributeError, OSError, ValueError):
        was_blocking = None
    try:
        if was_blocking:
            os.set_blocking(descriptor, False)
        stream.flush()
    except (OSError, ValueError, AttributeError):
        pass
    finally:
        if was_blocking:
            try:
                os.set_blocking(descriptor, True)
            except (OSError, ValueError):
                pass
    return quieted


def _host_write(stream: Any, payload: str | bytes) -> bool:
    """Confirm a complete write in the representation the host stream accepts.

    A host that redirected a standard stream to its binary layer takes bytes
    where the boundary holds text, and the other way round. The mismatch is a
    representation choice, not a transport failure, so it is answered here
    instead of escaping as a raw `TypeError` past the boundary.
    """
    try:
        written = stream.write(payload)
    except TypeError:
        payload = payload.encode("utf-8") if isinstance(payload, str) else payload.decode("utf-8")
        written = stream.write(payload)
    return type(written) is int and written == len(payload)


def write_and_flush(stream: Any, payload: str | bytes, owns_streams: bool = False) -> bool:
    """Deliver output, quieting a failed stream only if the caller owns it.

    A standard stream the interpreter could not open is `None`; no verdict can
    reach the caller through it, so the caller reports the documented
    undeliverable status instead of raising from a missing attribute.
    """
    if stream is None:
        return False
    try:
        if _host_write(stream, payload):
            stream.flush()
            return True
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    if owns_streams:
        silence_stream(stream)
    return False


class _DiscardStream:
    """A standard stream that accepts and drops what a shutdown flush sends."""

    def write(self, payload: str | bytes) -> int:
        return len(payload)

    def flush(self) -> None:
        return None

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        raise OSError("the stream has no descriptor")


_DISCARD_STREAM = _DiscardStream()


def _try_shutdown_flush(stream: Any) -> bool:
    """Probe whether the executable's buffered stdout can flush at shutdown."""
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        descriptor = None
    if descriptor is None:
        try:
            stream.flush()
        except Exception:
            return False
        return True
    try:
        was_blocking = os.get_blocking(descriptor)
    except (AttributeError, OSError, ValueError):
        was_blocking = None
    try:
        if was_blocking:
            os.set_blocking(descriptor, False)
        stream.flush()
    except Exception:
        return False
    else:
        return True
    finally:
        if was_blocking:
            try:
                os.set_blocking(descriptor, True)
            except (OSError, ValueError):
                pass


def retire_unusable_stdout(owns_streams: bool = False) -> None:
    """Let the executable shut down quietly if its stdout cannot be flushed."""
    if not owns_streams:
        return
    stream = sys.stdout
    if stream is None or stream is _DISCARD_STREAM:
        return
    if _try_shutdown_flush(stream):
        return
    try:
        quieted = silence_stream(stream)
    except Exception:
        # This runs from a `finally`; a retirement that raised would replace the
        # status the caller was about to receive with a traceback.
        quieted = False
    if not quieted:
        sys.stdout = _DISCARD_STREAM


def _line(record: dict) -> str:
    """One compact JSON line, the only shape either entry point publishes."""
    return (
        json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
        + "\n"
    )


def _emit(stream: Any, record: dict, owns_streams: bool) -> bool:
    """Write one compact JSON line."""
    return write_and_flush(stream, _line(record), owns_streams)


def _usage_refusal(code: str, reason: str, owns_streams: bool) -> None:
    """Write one typed CLI refusal to stderr; stdout stays empty."""
    _emit(
        sys.stderr,
        {
            "verdict": "refuse",
            "code": code,
            "reason": reason,
            "retry_after": None,
            "next_command": None,
        },
        owns_streams,
    )


@dataclass
class _Cancellation:
    delivering: bool = False
    requested: bool = False

    def pending(self) -> bool:
        return self.requested or _signal_pending()


def _install_cancel_handler(cancellation: _Cancellation) -> None:
    """Honour one `SIGINT` and ignore every later one.

    The handler ignores the signal *before* it raises, so the cancellation it
    reports cannot be followed by a second one landing while the refusal is
    written, while the handler is entered, or while the interpreter tears the
    process down. Those windows used to turn a repeated cancel into a raw
    traceback and a signal death instead of the documented status. A boundary
    run off the main thread cannot set a disposition and keeps the default one.

    During delivery, record the request without throwing across a write.
    A signal delivered to another host thread can run this Python handler
    even while the main thread has blocked SIGINT.
    """

    def cancel(signum, frame):
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if cancellation.delivering:
            cancellation.requested = True
            return
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGINT, cancel)
    except (OSError, ValueError):
        pass


def _restore_cancel_handler(previous: Any, quiet_teardown: bool = False) -> None:
    """Keep the executable's teardown quiet and restore an importing host."""
    if quiet_teardown:
        try:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        except (OSError, ValueError, TypeError):
            pass
        return
    if previous is None:
        return
    try:
        signal.signal(signal.SIGINT, previous)
    except (OSError, ValueError, TypeError):
        pass


def run(argv: Sequence[str] | None = None, owns_streams: bool = False) -> int:
    """Validate one document and return 0, 2, 3 or 130.

    `KeyboardInterrupt` is not an `Exception`, so the handlers around the reader
    and the validator never see it: a `SIGINT` during a long document used to
    escape as an interpreter traceback with the signal's own status and no
    record at all. It is caught here, at the one boundary both phases run under,
    and reported as the closed cancellation refusal of `_interrupted`.

    `delivered` carries the status of a verdict that already reached stdout, so
    a cancellation cannot publish a second, contradictory outcome beside it.
    The handler is installed inside the guarded region, so a `SIGINT` delivered
    while the disposition is being set is answered like any other instead of
    escaping as a traceback. The caller's disposition is restored on every
    returning path, so a host that imports this module keeps the handler it
    installed, while a cancelled process leaves `SIGINT` ignored.

    `owns_streams` is set only by the executable launcher: it lets the shutdown
    retirement of `retire_unusable_stdout`, and the cancellation refusal that
    drops this process's own pending bytes, touch a standard stream the process
    owns, so a full outlet cannot park teardown and a half record cannot be
    published by it. An imported call leaves the caller's streams and their
    buffered output exactly where it found them.
    """
    delivered: list[int] = []
    cancellation = _Cancellation()
    quiet_teardown = False
    previous: Any = None
    try:
        previous = signal.getsignal(signal.SIGINT)
        _install_cancel_handler(cancellation)
        return _run_offline(
            list(sys.argv[1:] if argv is None else argv),
            delivered, owns_streams, cancellation,
        )
    except KeyboardInterrupt:
        quiet_teardown = True
        return _interrupted(delivered, owns_streams)
    finally:
        _restore_cancel_handler(
            previous, owns_streams and (quiet_teardown or cancellation.requested)
        )
        retire_unusable_stdout(owns_streams)


def _interrupted(
    delivered: Sequence[int] = (), owns_streams: bool = False
) -> int:
    """Publish the cancellation refusal, or keep a verdict already delivered.

    Keep the status of an already settled delivery. Before the verdict starts,
    send the closed cancellation refusal and retire any executable-owned stdout
    that could block shutdown.

    `owns_streams` says the pending bytes are this process's own, which is true
    only for the executable launcher. The shutdown flush discards what the
    process still buffers. Bytes already accepted by the outlet cannot be
    retracted. An imported call publishes the refusal and leaves the caller's
    stream, its descriptor and any caller-owned buffered output in place.

    The signal that got here already ignored itself in
    `_install_cancel_handler`, so nothing done below can be interrupted again:
    this handler holds no window of its own.
    """
    if delivered:
        return delivered[0]
    _usage_refusal("cancelled", INTERRUPT_REASON, owns_streams)
    if owns_streams:
        silence_stream(sys.stdout)
    return EXIT_INTERRUPTED


def _defer_sigint() -> set[int] | None:
    """Keep SIGINT pending during delivery so it can be checked between writes."""
    block = getattr(signal, "pthread_sigmask", None)
    if block is None:
        return None
    try:
        return block(signal.SIG_BLOCK, {signal.SIGINT})
    except (OSError, ValueError):
        return None


def _resume_sigint(previous: set[int] | None) -> None:
    """Release the hold of `_defer_sigint`; a pending signal is handled now."""
    if previous is None:
        return
    try:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)
    except (OSError, ValueError):
        pass


# The cancellation poll interval for a blocked descriptor. Short enough that a
# cancel lands well inside the subprocess bound, long enough that an idle run
# costs nothing measurable.
_CANCEL_POLL_SECONDS = 0.02
_FINISH_GRACE_SECONDS = 0.25


def _wait_descriptor(descriptor: int, reading: bool, seconds: float) -> bool | None:
    """Wait for one descriptor; None when the readiness call itself failed.

    `select.select` refuses a descriptor at or above `FD_SETSIZE`, and a caller
    reaches that with a valid standard stream whenever it raised its own
    descriptor limit. `select.poll` has no such bound, so it is used when the
    platform has one and `select.select` is kept as the fallback. A descriptor
    the kernel reports invalid is a failure of the wait and never an end of
    input, so the caller decides which documented status it answers: an EOF is
    a session that ended, an invalid descriptor is a transport that failed.
    """
    poll = getattr(select, "poll", None)
    if poll is not None:
        try:
            register = poll()
            register.register(
                descriptor, select.POLLIN if reading else select.POLLOUT
            )
            ready = register.poll(max(0, int(seconds * 1000)))
        except (OSError, ValueError):
            return None
        if not ready:
            return False
        broken = any(mask & select.POLLNVAL for _, mask in ready)
        return None if broken else True
    try:
        if reading:
            ready, _, _ = select.select([descriptor], [], [], seconds)
        else:
            _, ready, _ = select.select([], [descriptor], [], seconds)
    except (OSError, ValueError):
        return None
    return bool(ready)


def wait_readable(descriptor: int, seconds: float) -> bool | None:
    """True when `descriptor` has bytes or EOF waiting, False on a quiet interval."""
    return _wait_descriptor(descriptor, True, seconds)


def wait_writable(descriptor: int, seconds: float) -> bool | None:
    """True when `descriptor` can take bytes, False on a quiet interval."""
    return _wait_descriptor(descriptor, False, seconds)


def _signal_pending() -> bool:
    """True when a blocked `SIGINT` is waiting for its mask to be released."""
    pending = getattr(signal, "sigpending", None)
    if pending is None:
        return False
    try:
        return signal.SIGINT in pending()
    except (OSError, ValueError):
        return False


def _await_writable(
    stream: Any,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    """Wait until `stream` is ready or the caller ends the wait.

    A stream with no descriptor is written directly: the caller owns its
    blocking behaviour, and the delivered status is still recorded only after
    the write returns.
    """
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return True
    while True:
        if cancelled is not None and cancelled():
            return False
        state = wait_writable(descriptor, _CANCEL_POLL_SECONDS)
        if state is None:
            # The descriptor cannot be polled at all; the push reports why.
            return True
        if state:
            return True


class _PendingWrite:
    """Send one record, tracking the bytes accepted by its descriptor."""

    def __init__(
        self, stream: Any, line: str, owns_streams: bool = False
    ) -> None:
        self.stream = stream
        self.owns_streams = owns_streams
        try:
            self.descriptor = stream.fileno()
        except (AttributeError, OSError, ValueError):
            self.descriptor = None
        self.payload = line if self.descriptor is None else line.encode("utf-8")
        self.offset = 0
        self.prepared = False

    def _check_cancellation(self, cancelled: Callable[[], bool]) -> None:
        if not self.offset and cancelled():
            raise KeyboardInterrupt

    def push(self, cancelled: Callable[[], bool]) -> bool | None:
        """True when every byte is out, False when full, None when it failed."""
        descriptor = self.descriptor
        try:
            was_blocking = descriptor is not None and os.get_blocking(descriptor)
        except (AttributeError, OSError, ValueError):
            was_blocking = None
        try:
            if was_blocking:
                os.set_blocking(descriptor, False)
            self._check_cancellation(cancelled)
            if not self.prepared:
                try:
                    self.stream.flush()
                except Exception:
                    if descriptor is None:
                        raise
                    return None
                self.prepared = True
                self._check_cancellation(cancelled)
            if descriptor is None:
                complete = write_and_flush(self.stream, self.payload, self.owns_streams)
                return True if complete else None
            payload = memoryview(self.payload)
            while self.offset < len(payload):
                try:
                    written = os.write(descriptor, payload[self.offset:])
                except BlockingIOError:
                    return False
                if not written:
                    return None
                self.offset += written
            return True
        except (OSError, ValueError, AttributeError):
            if self.owns_streams:
                silence_stream(self.stream)
            return None
        finally:
            if was_blocking:
                try:
                    os.set_blocking(descriptor, True)
                except (OSError, ValueError):
                    pass


def _deliver(
    record: dict, status: int, delivered: list[int], owns_streams: bool,
    cancellation: _Cancellation,
) -> int | None:
    """Allow cancellation until delivery starts, then settle the whole record.

    Commit a descriptor-backed verdict only when the descriptor has accepted
    every byte. A host stream without a descriptor must confirm the complete
    write and flush. After cancellation on a partial descriptor write, every
    accepted byte restarts the stall deadline.

    `None` means the transport failed. The refusal is published by the caller,
    after this hold is released, because that write can block and no signal may
    be masked across it.
    """
    pending = _PendingWrite(sys.stdout, _line(record), owns_streams)
    finish_deadline = None

    def delivery_expired() -> bool:
        nonlocal finish_deadline
        if not cancellation.pending():
            return False
        now = time.monotonic()
        if finish_deadline is None:
            finish_deadline = now + _FINISH_GRACE_SECONDS
        return now >= finish_deadline

    cancellation.delivering = True
    deferred = _defer_sigint()
    try:
        while True:
            if pending.offset:
                if not _await_writable(pending.stream, delivery_expired):
                    return None
            elif not _await_writable(pending.stream, cancellation.pending):
                raise KeyboardInterrupt
            offset = pending.offset
            try:
                state = pending.push(cancellation.pending)
            except Exception:
                if not pending.offset:
                    raise
                state = None
            if state is None:
                # Preserve the transport failure even if SIGINT is also pending.
                return None
            if state:
                delivered.append(status)
                return status
            if pending.offset > offset:
                finish_deadline = None
    finally:
        try:
            _resume_sigint(deferred)
        finally:
            cancellation.delivering = False


def _undeliverable(owns_streams: bool) -> int:
    """Report a failed verdict transport as a closed refusal.

    A bare status would leave both streams empty, which a caller cannot tell
    apart from a silent crash. The record is the same closed local shape as
    every other failure, so the reason, the status and the frozen recovery
    fields always agree.
    """
    _usage_refusal("internal_error", "the verdict could not be delivered", owns_streams)
    return EXIT_USAGE


def _run_offline(
    tokens: Sequence[str],
    delivered: list[int],
    owns_streams: bool,
    cancellation: _Cancellation,
) -> int:
    """Dispatch the offline verb and return one published exit status.

    `tokens` holds the arguments after `workflow`, so the verb literal is
    checked here and an unlisted one is a usage refusal rather than a dispatch.
    A reader that closed its end, and a standard stream the interpreter could
    not open because its descriptor was closed before startup, leave no record
    to deliver, so both outcomes are 2 with the `internal_error` record on
    stderr: the caller never received a verdict, and it always learns why. An
    unexpected failure inside the reader, the validator, or the delivery of the
    verdict is the same `internal_error` refusal with the same status: no
    exception family the boundary did not anticipate escapes as a traceback.

    `owns_streams` reaches delivery, where a failed write decides whether the
    outlet is this process's to retire.
    """
    if tokens[:1] != ["validate"]:
        _usage_refusal("usage_error", "invalid command line", owns_streams)
        return EXIT_USAGE
    try:
        args = build_parser().parse_args(tokens[1:])
    except _UsageError:
        _usage_refusal("usage_error", "invalid command line", owns_streams)
        return EXIT_USAGE
    except _HelpDeliveryError:
        return _undeliverable(owns_streams)
    except SystemExit as done:
        # argparse handles a successfully delivered help response.
        return done.code if isinstance(done.code, int) else EXIT_USAGE
    try:
        document = read_document(args.json_arg)
    except InputError:
        _usage_refusal("input_error", "invalid input file", owns_streams)
        return EXIT_USAGE
    except Exception:
        # A reader failure outside the anticipated families is still a closed
        # refusal: the boundary publishes `internal_error`, never a trace.
        _usage_refusal("internal_error", "validation could not complete", owns_streams)
        return EXIT_USAGE
    try:
        errors, digest = validate_document(document)
    except Exception:
        # Same closed local shape for every unexpected validation failure, so a
        # defect inside the validator cannot escape as a traceback or exit 1.
        _usage_refusal("internal_error", "validation could not complete", owns_streams)
        return EXIT_USAGE
    try:
        # Verdict construction and delivery are inside the same guard as the
        # reader and the validator: an exception family this boundary does not
        # anticipate must still leave one closed record, never a traceback.
        if errors:
            record, status = reply_refused(_reason(errors)), EXIT_INVALID
        else:
            revision = {
                "workflow_id": document["workflow_id"],
                "revision_sha256": digest,
            }
            record, status = reply_valid(revision), EXIT_OK
        settled = _deliver(record, status, delivered, owns_streams, cancellation)
        if settled is None:
            # Published after the delivery hold is released: this refusal is a
            # blocking write, and no signal may be masked across it.
            return _undeliverable(owns_streams)
        return settled
    except Exception:
        # The stream that failed while delivering the verdict is retired by the
        # returning boundary, so the interpreter's shutdown flush cannot raise
        # over the record the caller is about to receive.
        _usage_refusal("internal_error", "validation could not complete", owns_streams)
        return EXIT_USAGE


def main(argv: Sequence[str] | None = None, owns_streams: bool = False) -> int:
    """Entry point returning the process exit code."""
    return run(argv, owns_streams)


def validate_mcp_arguments(arguments: Any) -> dict:
    """Validate the closed MCP arguments for the offline verb."""
    if not isinstance(arguments, dict) or set(arguments) != {"json_arg"}:
        raise ArgumentError("arguments must carry exactly the closed keys")
    path = arguments["json_arg"]
    if not isinstance(path, str) or not path:
        raise ArgumentError("json_arg must be a non-empty string")
    return {"json_arg": path}


def call_mcp_tool(arguments: Any) -> dict:
    """Run the offline verb for an MCP caller and return a Reply record.

    A document that was read gets a Reply for both outcomes; the caller
    distinguishes them by `ok`, so a refusal keeps its typed code, reason and
    null retry interval. A call whose arguments are closed but whose file cannot
    be read as one strict JSON object raises `InputError`: the published Refusal
    enum names no input code, and the transport reports the call's own defect
    instead of publishing a verdict about a document that was never read.
    """
    validated = validate_mcp_arguments(arguments)
    document = read_document(validated["json_arg"])
    errors, digest = validate_document(document)
    if errors:
        return reply_refused(_reason(errors))
    return reply_valid(
        {"workflow_id": document["workflow_id"], "revision_sha256": digest}
    )
