"""Read-only projection from a caller-scoped snapshot to one SlotPage.

A trusted embedding supplies a ``SlotReader`` and its caller. MCP also
requires that caller to match the provisioned client session. The production
reader and the surface-to-slot mapping are ABSENT — do not invent. The
default CLI and MCP dispatch refuse ``slot-reader-unbound``. A provisioned
mailbox session alone leaves the tool unadvertised. Unknown and unmapped
records contribute fixed diagnostic tokens.

Core owns the graphical lease. Tools owns admission, debit and release.
This operation only projects existing records.

Cursors
-------
``next_cursor`` is an opaque handle, bound to caller, query and snapshot, and
``null`` at the end, so ``{"items": [], "next_cursor": null}`` is the ordinary
end of a scan and an empty page is never mistaken for a truncated one. The
handle is ``base64url(sha256(version, caller, op, snapshot_digest,
position)[:32])``: 43 characters, fixed, with no payload to decode and no
position or caller inside it.

The snapshot digest covers the caller, the operation, the source identity of
the snapshot and the canonical bytes of every projected Slot. A cursor is
therefore valid only for an identical snapshot: a changed record, an added or
removed record, or a different snapshot refuses it, so a continuation never
re-pages a view that moved under it. Resolution recomputes the handle for
every position of the caller's own scan and compares each pair with
``hmac.compare_digest``; the guarantee is one constant-time comparison per
position, ``len(positions)`` comparisons in total, not a constant-time scan.
There is no shared secret and none is claimed: a caller able to recompute the
formula reaches only positions of its own snapshot, which ``cursor`` omitted
already returns.

Reader contract
---------------
A reader is ``read(deadline) -> Snapshot``. Only an exact ``Snapshot`` is
projected and its three fields are read inside this boundary as soon as the read
returns: a bare record sequence, a mapping, a string, ``None`` and any subclass
all refuse as ``slot-reader-not-a-snapshot``, so no read can widen its own scope
and no subclass can defer a refusal to the moment a field is asked for. The
snapshot must carry the same caller the transport bound, and a caller is a plain
string on both sides of that comparison: a reader bound to an object with its
own comparison is not this caller's reader. The reader receives a read-only
``DeadlineView`` of the host budget and may raise ``ReadTimeout``
once it is spent; a read that overruns it is refused as
``slot-reader-timeout`` even when it returns records, so a slow read is never a
completed scan. The view carries the same monotonic instant the transport
waits on but is a copy, so a reader cannot move the expiry it is measured
against. Whatever a reader raises becomes a fixed refusal of this operation, so
a reader cannot choose the reason, the retry interval or the command a boundary
publishes.

Records
-------
Records are read only through plain types: classification inspects a record's
own keys and its ``schema`` token, and projection rebuilds the twelve contract
fields from plain text. A mapping, a key or a string subclass — anything outside
the JSON data model — refuses the read as ``slot-reader-failed`` instead of
choosing a published reason. A record that is plain data but does not fit the
contract is reported as its own diagnostic, so one unknown or invalid record
cannot withhold the valid slots it travels with.

Diagnostics
-----------
The report carries fixed outcome and reason tokens and nothing else: no slot,
surface or entry identifier, no field name, no path and no cursor content, so
no record value can reach a log through this module. Unknown records are
counted; they are never emitted, and nothing is guessed.
"""

from __future__ import annotations

import base64
import copy
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import sys
import time

__all__ = [
    "CALL_CEILING_MS",
    "CURSOR_LENGTH",
    "CURSOR_MAX_INPUT",
    "DRAFT",
    "Deadline",
    "DeadlineView",
    "LIMIT_DEFAULT",
    "LIMIT_MAX",
    "LIMIT_MIN",
    "MAX_RECORDS",
    "MAX_REPORT_ENTRIES",
    "OP",
    "PageArgumentError",
    "PageSettings",
    "PreparedCall",
    "QUERY_SCOPE",
    "REFUSAL_CODES",
    "REFUSAL_TEXT",
    "REPLY_SCHEMA",
    "ReadTimeout",
    "SCHEMA_ID",
    "SCHEMA_PATH",
    "SLOT_FIELD_ORDER",
    "SOURCES",
    "SchemaError",
    "SlotReader",
    "SlotRefusal",
    "Snapshot",
    "advertised",
    "call_deadline_ms",
    "canonical",
    "capacity_result",
    "check_cursor",
    "check_page_arguments",
    "complete_call",
    "decode_cursor",
    "encode_cursor",
    "handle_call",
    "host_settings",
    "list_slots",
    "load_schema",
    "parse_page",
    "prepare_call",
    "project_page",
    "provisioned_caller",
    "qualify",
    "refusal_reply",
    "reply",
    "run_cli",
    "snapshot_from_records",
    "timeout_result",
    "unexpected_result",
    "validate_document",
    "validate_page",
]

DRAFT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID = "https://viewpoint.local/schemas/vp.slot/v1"
SCHEMA_RELATIVE = ("schemas", "sdk", "vp.slot.v1.schema.json")
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), *SCHEMA_RELATIVE)

# The Slice 1 envelope and the row this module serves:
# `slot list` | `slot_list` | `Page` -> `SlotPage`.
REPLY_SCHEMA = "viewpoint.sdk.slice1.reply/v1"
OP = "slot_list"
QUERY_SCOPE = "slot.list"

CURSOR_PREFIX = b"vp.slot.cursor/v1"
SCAN_PREFIX = b"vp.slot.scan/v1"
CURSOR_VERSION = 1
CURSOR_BYTES = 32
CURSOR_MAX_INPUT = 1024
CURSOR_LENGTH = 43  # base64url without padding over CURSOR_BYTES bytes.

# Both rails are host configuration; the fallbacks are unit decisions, not
# release values, and the specification leaves the release values ABSENT.
LIMIT_MIN = 1
LIMIT_DEFAULT = 25
LIMIT_MAX = 256
CORE_TIMEOUT_MS = 5000
CALL_CEILING_MS = 60000
MAX_RECORDS = 4096
MAX_PAGE_BYTES = 4096
MAX_SCHEMA_BYTES = 1 << 20
MAX_REPORT_ENTRIES = 64

SLOT_FIELD_ORDER = (
    "slot_id",
    "kind",
    "creator_agent_id",
    "assignee_agent_id",
    "profile_id",
    "resource_ref",
    "desk_id",
    "grant_ref",
    "binding_generation",
    "state",
    "charge",
    "focus",
)

# Existing sources and their mapping status.
SOURCES = (
    {
        "source": "core-surface-mailbox",
        "reader": "agents/metaviewer_agents/tools.py:list_surfaces",
        "reader_state": "sessions-only",
        "mapping": "absent",
    },
    {
        "source": "catalog-registry",
        "reader": "core/src/catalog/mod.rs",
        "reader_state": "absent",
        "mapping": "absent",
    },
)

CALLER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
REASON_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
CURSOR_PATTERN = re.compile(r"[A-Za-z0-9_-]{%d}" % CURSOR_LENGTH)

# The JSON data model, by exact type. A subclass may carry behavior of its own,
# so nothing this module decides about a record is decided by ``isinstance``.
PLAIN_TYPES = frozenset((str, int, float, bool, list, dict, type(None)))

# The Slice 1 Refusal enum. A boundary that cannot name one of these codes is
# reporting malformed input, not a service refusal.
REFUSAL_CODES = frozenset((
    "HOLD",
    "NO_LEASE",
    "FORBIDDEN",
    "NOT_FOUND",
    "INVALID_GRAPH",
    "PROFILE_NOT_ADMITTED",
    "BUSY",
    "STALE_BINDING",
    "FOCUS_UNAVAILABLE",
    "UNSUPPORTED_CAPABILITY",
    "REQUEST_ID_CONFLICT",
    "UNCERTAIN_OUTCOME",
    "CUSTODY_UNPROVED",
    "EXECUTOR_FAILED",
))

REFUSAL_TEXT = {
    "HOLD": "operation is on hold",
    "NO_LEASE": "no lease is held",
    "FORBIDDEN": "caller is not authorized",
    "NOT_FOUND": "named resource is not present",
    "INVALID_GRAPH": "workflow graph is invalid",
    "PROFILE_NOT_ADMITTED": "profile is not admitted",
    "BUSY": "service is busy",
    "STALE_BINDING": "binding generation is stale",
    "FOCUS_UNAVAILABLE": "focus is unavailable",
    "UNSUPPORTED_CAPABILITY": "capability is not qualified",
    "REQUEST_ID_CONFLICT": "request identifier conflicts",
    "UNCERTAIN_OUTCOME": "outcome is uncertain",
    "CUSTODY_UNPROVED": "custody is unproved",
    "EXECUTOR_FAILED": "executor failed",
}

INPUT_TEXT = {
    "usage_error": "invalid command line",
    "input_error": "invalid page request",
}

# The shipped schema may only use keywords this engine enforces, so a schema
# edit cannot silently widen what a listed record is allowed to be.
SCHEMA_KEYWORDS = frozenset((
    "$comment", "$defs", "$id", "$ref", "$schema", "additionalProperties",
    "allOf", "anyOf", "const", "description", "else", "enum", "if", "items",
    "pattern", "properties", "required", "then", "title", "type",
))
_SCHEMA_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}


class SlotRefusal(Exception):
    """One typed refusal: the Slice 1 four-field record, nothing else."""

    def __init__(self, code, reason, *, retry_after=None, next_command=None):
        if code not in REFUSAL_CODES:
            raise ValueError("unknown refusal code")
        if not isinstance(reason, str) or REASON_PATTERN.fullmatch(reason) is None:
            raise ValueError("refusal reason must be a fixed token")
        if next_command is not None and (not isinstance(next_command, str)
                                         or not next_command):
            raise ValueError("next_command must be a non-empty string or null")
        if retry_after is not None and (type(retry_after) is not int
                                        or retry_after < 0):
            raise ValueError("retry_after must be a non-negative integer or null")
        super().__init__(code)
        self.code = code
        self.reason = reason
        self.next_command = next_command
        self.retry_after = retry_after

    @property
    def text(self):
        """Fixed diagnostic text for this code; caller input is never echoed."""
        return REFUSAL_TEXT[self.code]

    @property
    def record(self):
        """The Slice 1 ``Refusal``: four fields, all of them always present."""
        return {
            "code": self.code,
            "reason": self.reason,
            "retry_after": self.retry_after,
            "next_command": self.next_command,
        }


class SchemaError(ValueError):
    """A document does not satisfy the shipped schema subset."""


class PageArgumentError(ValueError):
    """A page argument failed its local rail; ``reason`` names the rail."""

    def __init__(self, reason):
        if not isinstance(reason, str) or REASON_PATTERN.fullmatch(reason) is None:
            raise ValueError("page argument reason must be a fixed token")
        super().__init__(reason)
        self.reason = reason


class PageSettings:
    """Host-configured page rails: default size, ceiling and core budget."""

    __slots__ = ("default_limit", "max_limit", "timeout_ms")

    def __init__(self, *, default_limit, max_limit, timeout_ms):
        if type(default_limit) is not int or type(max_limit) is not int:
            raise ValueError("page rails must be integers")
        if type(timeout_ms) is not int:
            raise ValueError("timeout must be an integer")
        if not LIMIT_MIN <= default_limit <= max_limit:
            raise ValueError("default page size is outside the host rails")
        if max_limit < LIMIT_MIN:
            raise ValueError("host page ceiling is below the minimum")
        if not 1 <= timeout_ms <= 60000:
            raise ValueError("timeout is outside the transport rails")
        self.default_limit = default_limit
        self.max_limit = max_limit
        self.timeout_ms = timeout_ms


class Snapshot:
    """One bounded, immutable read: its identity, its caller and its records."""

    __slots__ = ("source_identity", "caller", "records")

    def __init__(self, *, source_identity, caller, records):
        if not isinstance(source_identity, str) or not source_identity:
            raise ValueError("snapshot identity must be a non-empty string")
        if caller is not None and type(caller) is not str:
            # An object carrying its own comparison could claim a scope it
            # never proved, so only a plain string may name a caller.
            raise ValueError("snapshot caller must be a plain string or null")
        if not isinstance(records, (list, tuple)):
            raise ValueError("snapshot records must be a sequence")
        self.source_identity = source_identity
        self.caller = caller
        self.records = tuple(records)


class ReadTimeout(Exception):
    """A reader that reached its host budget; it carries no text of its own."""


class Deadline:
    """The host budget for one read, held as a monotonic instant.

    Only the transport holds this object, and it is the transport's absolute
    expiry: the wait it bounds and the copy a reader receives name the same
    instant, so one budget covers the read and the waiting for it.
    """

    __slots__ = ("budget_ms", "expires_ns")

    def __init__(self, budget_ms):
        if type(budget_ms) is not int or not 1 <= budget_ms <= 60000:
            raise ValueError("deadline budget is outside the transport rails")
        self.budget_ms = budget_ms
        self.expires_ns = time.monotonic_ns() + budget_ms * 1_000_000

    def expired(self):
        """Return whether the budget is spent."""
        return time.monotonic_ns() >= self.expires_ns

    def remaining_ms(self):
        """Return the whole milliseconds left, never negative."""
        return max(0, (self.expires_ns - time.monotonic_ns()) // 1_000_000)

    def remaining_seconds(self):
        """Return the exact seconds left, sub-millisecond and never negative.

        A transport measures its wait with this. Whole milliseconds round a
        budget down, and a one-millisecond budget would become a zero-length
        wait, so the wait is never derived from ``remaining_ms``.
        """
        return max(0, self.expires_ns - time.monotonic_ns()) / 1_000_000_000

    def check(self):
        """Raise ``ReadTimeout`` when the budget is spent; readers call this."""
        if self.expired():
            raise ReadTimeout("host-budget-spent")

    def view(self):
        """Return the reader's copy: the same instant, with no write path."""
        return DeadlineView(budget_ms=self.budget_ms, expires_ns=self.expires_ns)


class DeadlineView:
    """The reader's view of one host budget: the same instant, read-only.

    The fields are copies, and every write refuses, so a reader can neither
    extend the expiry its read is measured against nor replace the instant the
    transport waits on. It answers the same questions as a ``Deadline``.
    """

    __slots__ = ("budget_ms", "expires_ns")

    def __init__(self, *, budget_ms, expires_ns):
        object.__setattr__(self, "budget_ms", budget_ms)
        object.__setattr__(self, "expires_ns", expires_ns)

    def __setattr__(self, name, value):
        raise AttributeError("deadline view is read-only")

    def __delattr__(self, name):
        raise AttributeError("deadline view is read-only")

    def expired(self):
        """Return whether the budget is spent."""
        return time.monotonic_ns() >= self.expires_ns

    def remaining_ms(self):
        """Return the whole milliseconds left, never negative."""
        return max(0, (self.expires_ns - time.monotonic_ns()) // 1_000_000)

    def remaining_seconds(self):
        """Return the exact seconds left, sub-millisecond and never negative."""
        return max(0, self.expires_ns - time.monotonic_ns()) / 1_000_000_000

    def check(self):
        """Raise ``ReadTimeout`` when the budget is spent."""
        if self.expired():
            raise ReadTimeout("host-budget-spent")


@dataclass(frozen=True)
class SlotReader:
    """An explicitly installed reader scoped to one authorized caller."""

    caller: str
    read: Callable[[Deadline], Snapshot]


def _host_int(value, fallback, *, minimum, maximum):
    if value is None or value == "":
        return fallback
    if not isinstance(value, str) or not value.isdecimal():
        raise SlotRefusal(
            "EXECUTOR_FAILED", "host-configuration-invalid")
    number = int(value)
    if not minimum <= number <= maximum:
        raise SlotRefusal(
            "EXECUTOR_FAILED", "host-configuration-invalid")
    return number


def host_settings(environ=None):
    """Return the host-configured page rails; never a hardcoded release value.

    ``environ`` exists so a caller can inject host configuration; the keys are
    read with literal ``os.environ.get`` calls so the environment audit sees
    exactly which keys this module may touch.
    """
    if environ is None:
        environ = {
            "MV_SLOT_PAGE_LIMIT": os.environ.get("MV_SLOT_PAGE_LIMIT"),
            "MV_SLOT_PAGE_LIMIT_MAX": os.environ.get("MV_SLOT_PAGE_LIMIT_MAX"),
            "MV_SLOT_TIMEOUT_MS": os.environ.get("MV_SLOT_TIMEOUT_MS"),
        }
    try:
        return PageSettings(
            default_limit=_host_int(environ.get("MV_SLOT_PAGE_LIMIT"),
                                    LIMIT_DEFAULT,
                                    minimum=LIMIT_MIN, maximum=LIMIT_MAX),
            max_limit=_host_int(environ.get("MV_SLOT_PAGE_LIMIT_MAX"),
                                LIMIT_MAX,
                                minimum=LIMIT_MIN, maximum=1 << 20),
            timeout_ms=_host_int(environ.get("MV_SLOT_TIMEOUT_MS"),
                                 CORE_TIMEOUT_MS,
                                 minimum=1, maximum=60000),
        )
    except ValueError:
        raise SlotRefusal(
            "EXECUTOR_FAILED", "host-configuration-invalid") from None


def call_deadline_ms(environ=None):
    """Return the budget a transport waits for one call, never shorter than it.

    An unreadable host configuration returns the transport ceiling instead of
    raising: the projection refuses that configuration itself, before it opens
    a reader, so this function never decides what a configuration means.
    """
    try:
        return host_settings(environ).timeout_ms
    except SlotRefusal:
        return CALL_CEILING_MS


# --- canonical bytes and the Slice 1 envelope ----------------------------


def canonical(value):
    """Return the one serialization both transports emit for ``value``."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def reply(result=None, *, refusal=None, request_id=None):
    """Return the closed ``viewpoint.sdk.slice1.reply/v1`` record."""
    ok = refusal is None
    return {
        "schema": REPLY_SCHEMA,
        "op": OP,
        "request_id": request_id,
        "ok": ok,
        "result": result if ok else None,
        "error": None if ok else refusal.record,
        "evidence": [],
    }


def refusal_reply(refusal, *, request_id=None):
    """Return the refusal branch of the Slice 1 envelope."""
    return reply(None, refusal=refusal, request_id=request_id)


# --- schema engine -------------------------------------------------------


_schema_cache = {}


def load_schema():
    """Return the shipped ``vp.slot/v1`` schema document, cached and pinned."""
    cached = _schema_cache.get("root")
    if cached is not None:
        return cached
    try:
        with open(SCHEMA_PATH, "rb") as handle:
            data = handle.read(MAX_SCHEMA_BYTES + 1)
    except OSError:
        raise SlotRefusal(
            "EXECUTOR_FAILED", "slot-schema-unreadable") from None
    if len(data) > MAX_SCHEMA_BYTES:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-schema-unreadable")
    try:
        root = _loads_strict(data)
    except ValueError:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-schema-unreadable") from None
    if (not isinstance(root, dict) or root.get("$schema") != DRAFT
            or root.get("$id") != SCHEMA_ID):
        raise SlotRefusal("EXECUTOR_FAILED", "slot-schema-unreadable")
    definitions = root.get("$defs")
    if (not isinstance(definitions, dict)
            or not isinstance(definitions.get("Slot"), dict)
            or not isinstance(definitions.get("SlotPage"), dict)):
        raise SlotRefusal("EXECUTOR_FAILED", "slot-schema-unreadable")
    _schema_cache["root"] = root
    return root


def _resolve(reference, root):
    if not isinstance(reference, str) or not reference.startswith("#/"):
        raise SchemaError("$: unsupported reference")
    node = root
    for token in reference[2:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or token not in node:
            raise SchemaError("$: unresolved reference")
        node = node[token]
    if not isinstance(node, dict):
        raise SchemaError("$: reference is not a schema")
    return node


def _typed_equal(left, right):
    if type(left) is type(right):
        return left == right
    numeric = (int, float)
    if isinstance(left, numeric) and isinstance(right, numeric):
        if isinstance(left, bool) or isinstance(right, bool):
            return False
        return left == right
    return False


def _type_matches(instance, name):
    expected = _SCHEMA_TYPES.get(name)
    if expected is None:
        raise SchemaError("$: unsupported type name")
    if name == "integer":
        return type(instance) is int
    if name == "number":
        return type(instance) in (int, float)
    if name == "boolean":
        return type(instance) is bool
    return isinstance(instance, expected) and not (
        name in ("object", "array", "string") and isinstance(instance, (bytes, bytearray)))


def _passes(instance, schema, root):
    try:
        _validate(instance, schema, root, "$")
    except SchemaError:
        return False
    return True


def _validate(instance, schema, root, path):
    if not isinstance(schema, dict):
        raise SchemaError(path + ": schema node is not an object")
    unsupported = set(schema) - SCHEMA_KEYWORDS
    if unsupported:
        raise SchemaError(path + ": unsupported keyword " + sorted(unsupported)[0])
    if "$ref" in schema:
        _validate(instance, _resolve(schema["$ref"], root), root, path)
    if "type" in schema:
        names = schema["type"]
        names = list(names) if isinstance(names, list) else [names]
        if not any(_type_matches(instance, name) for name in names):
            raise SchemaError(path + ": type mismatch")
    if "const" in schema and not _typed_equal(instance, schema["const"]):
        raise SchemaError(path + ": const mismatch")
    if "enum" in schema and not any(
            _typed_equal(instance, option) for option in schema["enum"]):
        raise SchemaError(path + ": value outside the closed enum")
    if isinstance(instance, str) and "pattern" in schema:
        if re.search(schema["pattern"], instance) is None:
            raise SchemaError(path + ": pattern mismatch")
    if isinstance(instance, dict):
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for name in schema.get("required", []):
            if name not in instance:
                raise SchemaError(path + ": missing required field")
        for name, value in instance.items():
            child = properties.get(name) if isinstance(properties, dict) else None
            if child is not None:
                _validate(value, child, root, path + "." + name)
            elif extra is False:
                raise SchemaError(path + ": unexpected field")
            elif isinstance(extra, dict):
                _validate(value, extra, root, path + "." + name)
    if isinstance(instance, list) and isinstance(schema.get("items"), dict):
        for index, value in enumerate(instance):
            _validate(value, schema["items"], root, "%s[%d]" % (path, index))
    for branch in schema.get("allOf", []):
        _validate(instance, branch, root, path)
    if "anyOf" in schema and not any(
            _passes(instance, branch, root) for branch in schema["anyOf"]):
        raise SchemaError(path + ": no anyOf branch matched")
    if "if" in schema:
        if _passes(instance, schema["if"], root):
            if "then" in schema:
                _validate(instance, schema["then"], root, path)
        elif "else" in schema:
            _validate(instance, schema["else"], root, path)


def validate_document(instance, reference="#/$defs/SlotPage", schema=None):
    """Raise ``SchemaError`` unless ``instance`` satisfies ``reference``.

    ``schema`` lets a test prove the keyword allowlist fails closed by offering
    a document the engine must refuse; the transports always validate against
    ``load_schema()``, so nothing at a boundary can widen the contract.
    """
    root = load_schema() if schema is None else schema
    _validate(instance, {"$ref": reference}, root, "$")
    return instance


def validate_page(page):
    """Raise ``SchemaError`` unless ``page`` is the closed ``$defs.SlotPage``."""
    return validate_document(page, "#/$defs/SlotPage")


def _project(record):
    """Return the record as a canonical Slot, or raise ``SchemaError``.

    The item is rebuilt from the twelve fields the contract names, in schema
    order, so the same record always yields the same object regardless of the
    property order the source used, and nothing the reader still owns reaches
    the page. A field outside those twelve is a schema failure of this record;
    a field that is not plain text is a reader-owned object, which the boundary
    refuses instead of guessing a representation for it.
    """
    _validate(record, {"$ref": "#/$defs/Slot"}, load_schema(), "$")
    item = {}
    for name in SLOT_FIELD_ORDER:
        value = record[name]
        if value is not None and type(value) is not str:
            raise _NotPlainData("slot field is not plain text")
        item[name] = value
    return item


# --- bounded, strict JSON ------------------------------------------------


def _reject_duplicate_key(pairs):
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError("duplicate object key")
        document[key] = value
    return document


def _reject_constant(text):
    raise ValueError("non-finite constant")


def _checked_float(text):
    value = float(text)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError("non-finite number")
    return value


def _loads_strict(raw):
    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
    except (UnicodeError, ValueError):
        raise ValueError("document is not strict UTF-8") from None
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_key,
            parse_constant=_reject_constant,
            parse_float=_checked_float,
        )
    except (ValueError, RecursionError):
        raise ValueError("document is not one strict JSON value") from None


# --- Page rails: one contract for both transports ------------------------


def _check_limit(limit, settings):
    if type(limit) is not int:
        raise PageArgumentError("limit-not-an-integer")
    if limit < LIMIT_MIN:
        raise PageArgumentError("limit-below-minimum")
    if limit > settings.max_limit:
        raise PageArgumentError("limit-above-host-ceiling")
    return limit


def check_cursor(cursor):
    """Return ``cursor`` after the local shape rail, without opening a reader.

    The shape is decided before any source read, so a malformed handle can
    never cause a mailbox or store call. Whether the handle names a position
    is decided after the snapshot is in hand.
    """
    if not isinstance(cursor, str) or not cursor:
        raise PageArgumentError("cursor-not-a-string")
    if len(cursor) > CURSOR_MAX_INPUT:
        raise PageArgumentError("cursor-above-transport-cap")
    if CURSOR_PATTERN.fullmatch(cursor) is None:
        raise PageArgumentError("cursor-not-a-handle")
    return cursor


def parse_page(document, *, settings=None):
    """Validate one specification ``Page``; return ``(cursor, limit)``.

    The specification's ``Page`` is a closed object whose two fields are both
    optional: ``cursor`` is a non-empty string when present and ``limit`` is an
    integer of at least one. An absent ``limit`` takes the host default, an
    absent ``cursor`` is the first page, and ``cursor: null`` is refused
    because the contract types it as a string. A present cursor is checked
    against the local shape rail here, before any reader is opened.
    """
    settings = settings if settings is not None else host_settings()
    if not isinstance(document, dict):
        raise PageArgumentError("page-not-an-object")
    if set(document) - {"cursor", "limit"}:
        raise PageArgumentError("page-unexpected-field")
    if "limit" in document:
        limit = _check_limit(document["limit"], settings)
    else:
        limit = settings.default_limit
    cursor = None
    if "cursor" in document:
        cursor = check_cursor(document["cursor"])
    return cursor, limit


def check_page_arguments(arguments, *, settings=None):
    """Entry to the same ``Page`` rail the CLI body uses."""
    return parse_page(arguments, settings=settings)


# --- qualification -------------------------------------------------------


def provisioned_caller(client):
    """Return the session identity a provisioned client carries, or ``None``."""
    if not callable(getattr(client, "request", None)):
        return None
    caller = getattr(client, "session_id", None)
    if (type(caller) is not str or not caller
            or CALLER_PATTERN.fullmatch(caller) is None):
        return None
    return caller


def _bound_reader(reader, caller):
    if reader is None:
        raise SlotRefusal("UNSUPPORTED_CAPABILITY", "slot-reader-unbound")
    if not isinstance(reader, SlotReader) or not callable(reader.read):
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-invalid")
    _require_caller(caller)
    # Both operands are plain strings, so neither side can supply the
    # comparison that decides scope.
    if type(reader.caller) is not str or caller != reader.caller:
        raise SlotRefusal("FORBIDDEN", "slot-reader-caller-mismatch")
    return reader.read


def qualify(client=None, *, reader=None):
    """Check the binding and client identity without opening the reader."""
    caller = provisioned_caller(client)
    record = {"caller": caller, "sources": copy.deepcopy(list(SOURCES))}
    try:
        _bound_reader(reader, caller)
    except SlotRefusal as refusal:
        record.update(status="unqualified", reason=refusal.reason)
    else:
        record.update(status="qualified", reason="slot-reader-bound")
    return record


def advertised(client=None, *, reader=None):
    """Return whether ``slot_list`` may be advertised to this transport."""
    return qualify(client, reader=reader)["status"] == "qualified"


# --- source records ------------------------------------------------------


def snapshot_from_records(records, *, caller, source_identity=None):
    """Wrap already-read records and derive an identity from their bytes."""
    if not isinstance(records, (list, tuple)):
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-not-a-record-list")
    if len(records) > MAX_RECORDS:
        raise SlotRefusal("UNCERTAIN_OUTCOME", "slot-scan-exceeds-record-cap")
    if source_identity is None:
        digest = hashlib.sha256(
            SCAN_PREFIX + b"\0" + canonical(list(records)).encode("utf-8"))
        source_identity = digest.hexdigest()
    return Snapshot(source_identity=source_identity, caller=caller,
                    records=list(records))


class _NotPlainData(ValueError):
    """A record value outside the JSON data model: the reader still owns it."""


def _classify(record):
    """Return ``(outcome, reason)`` for one source record, never guessing.

    Only the fields classification needs are read, and only as plain data: a
    record, a key or a ``schema`` value that is not plain is refused by the
    boundary, because asking it anything would run the reader's own code. What
    an unknown record *holds* is never inspected, so a record this module will
    not emit cannot decide whether the rest of the scan is published.
    """
    if type(record) is not dict:
        if type(record) in PLAIN_TYPES:
            return "unknown", "record-not-an-object"
        raise _NotPlainData("record is not plain data")
    for key in record:
        # A plain key of any type is safe to look up; a subclass or an object
        # is not, because the lookup would reach the reader's own comparison.
        if type(key) is not str and type(key) not in PLAIN_TYPES:
            raise _NotPlainData("record key is not plain data")
    if "slot_id" in record:
        return "slot", None
    if "schema" not in record:
        return "unknown", "unrecognized-record"
    schema = record["schema"]
    if type(schema) is not str:
        if type(schema) in PLAIN_TYPES:
            return "unknown", "unrecognized-record"
        raise _NotPlainData("record schema is not plain text")
    if schema == "surface/v0.2":
        return "unmapped", "slot-mapping-absent"
    if schema == "catalog_entry/v0.2":
        return "unmapped", "catalog-entry-has-no-slot-facts"
    return "unknown", "unknown-record-schema"


def _collect(reader, deadline, caller):
    """Return the reader's Snapshot, or one fixed refusal of this operation.

    The reader cannot choose the words a boundary publishes: every failure it
    raises, including its own ``SlotRefusal``, becomes ``slot-reader-failed``
    with a null retry interval and no command. Only a ``Snapshot`` is
    projected, and a read that returns after its budget is
    ``slot-reader-timeout``, so a slow read never looks like a completed scan.
    """
    if reader is None:
        raise SlotRefusal("UNSUPPORTED_CAPABILITY", "slot-reader-unbound")
    try:
        produced = reader(deadline.view())
    except ReadTimeout:
        raise SlotRefusal("UNCERTAIN_OUTCOME", "slot-reader-timeout") from None
    except SlotRefusal:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-failed") from None
    except Exception:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-failed") from None
    if type(produced) is not Snapshot:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-not-a-snapshot")
    if deadline.expired():
        raise SlotRefusal("UNCERTAIN_OUTCOME", "slot-reader-timeout")
    # Materialize the reader's own fields inside the failure boundary, and
    # require the records to be the plain tuple a Snapshot holds *before*
    # touching them: iterating an object the reader still owns is the
    # unbounded read this boundary exists to refuse, and a tuple cannot defer
    # one. A subclass could otherwise choose when its refusal is raised.
    try:
        source_identity = produced.source_identity
        snapshot_caller = produced.caller
        materialized = produced.records
    except Exception:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-failed") from None
    if type(materialized) is not tuple or type(source_identity) is not str:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-not-a-snapshot")
    if not source_identity or (snapshot_caller is not None
                               and type(snapshot_caller) is not str):
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-not-a-snapshot")
    # Scope is settled before size, so a foreign snapshot is refused for what
    # it is rather than for how many records it holds: otherwise the answer
    # would report a property of another caller's data to a caller that does
    # not own it.
    if type(snapshot_caller) is not str or snapshot_caller != caller:
        raise SlotRefusal("FORBIDDEN", "snapshot-caller-mismatch")
    if len(materialized) > MAX_RECORDS:
        raise SlotRefusal("UNCERTAIN_OUTCOME", "slot-scan-exceeds-record-cap")
    # The records are not copied here. Classification reads only the plain
    # types it needs and projection rebuilds its twelve fields from plain data,
    # so no value the reader still owns is asked anything — and a record this
    # module will never emit cannot refuse the snapshot a valid slot sits in.
    return Snapshot(source_identity=source_identity, caller=snapshot_caller,
                    records=materialized)


# --- cursor handles ------------------------------------------------------


def _scan_digest(*, caller, source_identity, items):
    material = b"\0".join((
        SCAN_PREFIX,
        str(CURSOR_VERSION).encode("ascii"),
        caller.encode("utf-8"),
        OP.encode("utf-8"),
        source_identity.encode("utf-8"),
        canonical(items).encode("utf-8"),
    ))
    return hashlib.sha256(material).hexdigest()


def _handle(position, *, caller, scan_digest):
    material = b"\0".join((
        CURSOR_PREFIX,
        str(CURSOR_VERSION).encode("ascii"),
        caller.encode("utf-8"),
        OP.encode("utf-8"),
        scan_digest.encode("ascii"),
        position.encode("utf-8"),
    ))
    digest = hashlib.sha256(material).digest()[:CURSOR_BYTES]
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def encode_cursor(position, *, caller, scan_digest):
    """Return the opaque handle that resumes this snapshot after ``position``."""
    if not isinstance(position, str) or not position:
        raise ValueError("cursor position is required")
    return _handle(position, caller=caller, scan_digest=scan_digest)


def decode_cursor(token, positions, *, caller, scan_digest):
    """Return the position a handle names in this snapshot, or refuse it."""
    check_cursor(token)
    for position in positions:
        if hmac.compare_digest(
                _handle(position, caller=caller, scan_digest=scan_digest), token):
            return position
    raise SlotRefusal("NOT_FOUND", "continuation-not-in-this-snapshot")


# --- the projection ------------------------------------------------------


def _emit_report(report, sink):
    """Report fixed diagnostics; a boundary without stderr still answers.

    Diagnostics never decide the answer, so an absent or unwritable stderr
    costs the report and nothing else.
    """
    if sink is not None:
        sink(report)
        return
    _emit(sys.stderr, canonical({"report": report}) + "\n")


def _require_caller(caller):
    # Only a plain string may name a caller: a subclass can carry its own
    # comparison, and scope is proved by plain-string equality alone.
    if (type(caller) is not str or not caller
            or CALLER_PATTERN.fullmatch(caller) is None):
        raise SlotRefusal("FORBIDDEN", "caller-identity-not-provisioned")
    return caller


def _close_page(page):
    """Return the assembled page only if the shipped contract accepts it.

    Every item was validated on its own before it reached this list, so this
    check is what proves the *assembled* page closed: the item list, the
    cursor field and the absence of any other key.
    """
    try:
        validate_page(page)
    except SchemaError:
        raise SlotRefusal("EXECUTOR_FAILED", "projection-fails-schema") from None
    return page


def _select_page(items, start, limit, *, caller, scan_digest, reply_fits):
    def candidate(end):
        cursor = None
        if end < len(items):
            cursor = encode_cursor(items[end - 1]["slot_id"], caller=caller,
                                   scan_digest=scan_digest)
        return {"items": items[start:end], "next_cursor": cursor}

    end = min(start + limit, len(items))
    page = candidate(end)
    if reply_fits is None or reply_fits(reply(page)):
        return page

    # Shorter prefixes all carry a cursor of the same encoded length. The
    # encoded reply grows with each additional row, so search for the largest
    # prefix that fits. The terminal candidate was checked above with null.
    low, high = start + 1, end - 1
    fitted = None
    while low <= high:
        middle = (low + high) // 2
        page = candidate(middle)
        if reply_fits(reply(page)):
            fitted = page
            low = middle + 1
        else:
            high = middle - 1
    if fitted is None:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-page-exceeds-frame-cap")
    return fitted


def project_page(snapshot, *, cursor=None, limit, caller, settings=None,
                 on_report=None, reply_fits=None):
    """Project one ``SlotPage`` from one complete snapshot."""
    settings = settings if settings is not None else host_settings()
    _require_caller(caller)
    limit = _check_limit(limit, settings)
    if type(snapshot) is not Snapshot:
        raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-not-a-snapshot")
    # A snapshot that names another caller, or none at all, is not this
    # caller's snapshot: scope is proved by plain-string equality, never by
    # absence and never through a caller object's own comparison.
    if type(snapshot.caller) is not str or snapshot.caller != caller:
        raise SlotRefusal("FORBIDDEN", "snapshot-caller-mismatch")
    if len(snapshot.records) > MAX_RECORDS:
        raise SlotRefusal("UNCERTAIN_OUTCOME", "slot-scan-exceeds-record-cap")
    projected = []
    entries = []
    counts = {"projected": 0, "unmapped": 0, "unknown": 0, "invalid": 0}
    for index, record in enumerate(snapshot.records):
        try:
            outcome, reason = _classify(record)
        except _NotPlainData:
            # A record or a key the reader still owns: the boundary owns this
            # answer, and the read is refused rather than half-projected.
            raise SlotRefusal("EXECUTOR_FAILED", "slot-reader-failed") from None
        if outcome == "slot":
            try:
                item = _project(record)
            except _NotPlainData:
                raise SlotRefusal("EXECUTOR_FAILED",
                                  "slot-reader-failed") from None
            except SchemaError:
                counts["invalid"] += 1
                entries.append((index, "invalid", "slot-record-fails-schema"))
                continue
            projected.append(item)
            counts["projected"] += 1
            continue
        counts[outcome] += 1
        entries.append((index, outcome, reason))
    positions = sorted(item["slot_id"] for item in projected)
    if len(set(positions)) != len(positions):
        raise SlotRefusal("UNCERTAIN_OUTCOME", "slot-source-ambiguous")
    items = sorted(projected, key=lambda item: item["slot_id"])
    scan_digest = _scan_digest(caller=caller,
                               source_identity=snapshot.source_identity,
                               items=items)
    after = None
    if cursor is not None:
        after = decode_cursor(cursor, positions, caller=caller,
                              scan_digest=scan_digest)
    start = 0 if after is None else positions.index(after) + 1
    page = _close_page(_select_page(items, start, limit, caller=caller,
                                   scan_digest=scan_digest, reply_fits=reply_fits))
    entries.sort(key=lambda entry: (entry[1], entry[2], entry[0]))
    _emit_report({
        "scanned": len(snapshot.records),
        "projected": counts["projected"],
        "unmapped": counts["unmapped"],
        "unknown": counts["unknown"],
        "invalid": counts["invalid"],
        # Fixed tokens only: no identifier, field name, path or cursor content.
        "records": [{"outcome": outcome, "reason": reason}
                    for _, outcome, reason in entries[:MAX_REPORT_ENTRIES]],
    }, on_report)
    return page


def list_slots(*, cursor, limit, caller, reader, settings=None, on_report=None,
               reply_fits=None, deadline=None):
    """Project one page from an injected source after validating its request."""
    settings = settings if settings is not None else host_settings()
    # Refuse before touching the source: a caller that cannot be named, a page
    # size outside the host rails and a handle outside the cursor contract are
    # all decided without a read.
    _require_caller(caller)
    _check_limit(limit, settings)
    if cursor is not None:
        check_cursor(cursor)
    deadline = Deadline(settings.timeout_ms) if deadline is None else deadline
    if not isinstance(deadline, Deadline):
        raise SlotRefusal("EXECUTOR_FAILED", "slot-budget-invalid")
    # A budget already spent is a timeout this call can name without reading:
    # opening the source would only produce the same answer later, and on a
    # transport it would keep an abandoned read alive for nothing.
    if deadline.expired():
        raise SlotRefusal("UNCERTAIN_OUTCOME", "slot-reader-timeout")
    snapshot = _collect(reader, deadline, caller)
    return project_page(snapshot, cursor=cursor, limit=limit, caller=caller,
                        settings=settings, on_report=on_report, reply_fits=reply_fits)


# --- MCP boundary --------------------------------------------------------


class CallResult:
    """One boundary answer: the bytes, the structured record and its branch."""

    __slots__ = ("text", "structured", "is_error")

    def __init__(self, text, structured, is_error):
        self.text = text
        self.structured = structured
        self.is_error = is_error


def _fault(code, reason):
    """Argument and install faults carry the same four fields as a refusal."""
    return {
        "code": code,
        "reason": reason,
        "retry_after": None,
        "next_command": None,
    }


def _envelope(refusal=None, result=None):
    envelope = reply(result, refusal=refusal)
    return CallResult(canonical(envelope), envelope, refusal is not None)


def timeout_result():
    """Return the fixed answer for a call that spent its host budget.

    A transport that stops waiting for a read uses this, so a budget overrun
    answers with the same bytes whether the read reported it or was abandoned.
    """
    return _envelope(SlotRefusal("UNCERTAIN_OUTCOME", "slot-reader-timeout"))


def capacity_result():
    """Return the fixed answer for a read refused at the admission bound.

    A transport already holding every read it admits answers this instead of
    queueing behind them, so a source that never returns refuses plainly rather
    than turning the next request into a timeout. No remedy is verified here,
    so the interval and the command stay null.
    """
    return _envelope(SlotRefusal("BUSY", "slot-read-capacity-exhausted"))


def unexpected_result():
    """Return the fixed answer for a failure this boundary did not classify."""
    return _envelope(SlotRefusal("EXECUTOR_FAILED", "projection-failed"))


@dataclass(frozen=True)
class PreparedCall:
    """One qualified call: its rails, its bound reader and its host deadline.

    A transport builds this on its own loop, where every step is local and
    cheap, and only then hands the read to a worker. Argument rails and reader
    qualification are settled before any work leaves the loop, and one
    ``Deadline`` covers both the read and the transport's wait for it, so a
    call is never given a second budget after the first was spent.
    """

    settings: PageSettings
    cursor: object
    limit: int
    caller: str
    reader: Callable
    deadline: Deadline


def prepare_call(arguments, client=None, *, reader=None, environ=None):
    """Return a ``PreparedCall``, or the boundary answer that settles the call.

    Every deterministic refusal lives here: the host configuration, the
    ``Page`` rail, the provisioned caller and the reader binding. A request
    that fails one of them is answered before a worker is opened, so an
    occupied or stuck read can never turn a malformed request into a timeout.
    """
    try:
        settings = host_settings(environ)
        cursor, limit = parse_page(arguments, settings=settings)
        caller = provisioned_caller(client)
        source = _bound_reader(reader, caller)
        return PreparedCall(settings=settings, cursor=cursor, limit=limit,
                            caller=caller, reader=source,
                            deadline=Deadline(settings.timeout_ms))
    except PageArgumentError as error:
        return CallResult(INPUT_TEXT["input_error"],
                          _fault("invalid_arguments", error.reason), True)
    except SlotRefusal as refusal:
        return _envelope(refusal)
    except Exception:
        return unexpected_result()


def complete_call(prepared, *, reply_fits=None):
    """Project the prepared page; the only step that touches the source."""
    try:
        page = list_slots(cursor=prepared.cursor, limit=prepared.limit,
                          caller=prepared.caller, reader=prepared.reader,
                          settings=prepared.settings, deadline=prepared.deadline,
                          reply_fits=reply_fits)
    except PageArgumentError as error:
        return CallResult(INPUT_TEXT["input_error"],
                          _fault("invalid_arguments", error.reason), True)
    except SlotRefusal as refusal:
        return _envelope(refusal)
    except Exception:
        return unexpected_result()
    return _envelope(result=page)


def handle_call(arguments, client=None, *, reader=None, environ=None,
                reply_fits=None):
    """Serve one MCP ``slot_list`` call and return its closed boundary answer.

    Every answer is one of three fixed shapes: a success envelope, a typed
    Slice 1 refusal envelope, or a four-field argument/install record. Nothing
    else crosses this boundary, and no caller input is echoed.
    """
    prepared = prepare_call(arguments, client, reader=reader, environ=environ)
    if isinstance(prepared, CallResult):
        return prepared
    return complete_call(prepared, reply_fits=reply_fits)


# --- CLI ----------------------------------------------------------------


def _parse_slot_argv(argv):
    """Parse ``--json-arg PATH`` without echoing caller input."""
    page_path = None
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--json-arg":
            if page_path is not None or index + 1 >= len(argv):
                raise PageArgumentError("json-arg-not-once")
            page_path = argv[index + 1]
            index += 2
            continue
        raise PageArgumentError("unknown-argument")
    if page_path is None:
        raise PageArgumentError("json-arg-required")
    return page_path


def _read_page_request(page_path):
    try:
        with open(page_path, "rb") as handle:
            data = handle.read(MAX_PAGE_BYTES + 1)
    except OSError:
        raise PageArgumentError("page-unreadable") from None
    if len(data) > MAX_PAGE_BYTES:
        raise PageArgumentError("page-above-cap")
    try:
        return _loads_strict(data)
    except ValueError:
        raise PageArgumentError("page-not-json") from None


def _emit(stream, text):
    """Write ``text`` and settle the sink here, never at interpreter shutdown.

    The file-descriptor path is deliberately unbuffered: a failed flush at
    shutdown would surface as exit 120 with a raw ``OSError`` on stderr, so
    nothing this module writes is ever left in a buffer to fail later. A sink
    that cannot be written at all is unwritable, not an exception: CPython
    binds ``None`` to a standard stream whose descriptor was closed before the
    process started, and a settled exit code must survive that.
    """
    if stream is None:
        return False
    data = text.encode("utf-8")
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, TypeError, ValueError):
        descriptor = None
    if type(descriptor) is int and descriptor >= 0:
        written = 0
        try:
            while written < len(data):
                written += os.write(descriptor, data[written:])
        except OSError:
            return False
        return True
    try:
        stream.write(text)
        stream.flush()
    except (AttributeError, OSError, TypeError, ValueError):
        return False
    return True


def _write_input_refusal(err, code, reason):
    """Write one fixed input record to stderr; stdout stays empty."""
    record = {
        "verdict": "refuse",
        "code": code,
        "reason": reason,
        "retry_after": None,
        "next_command": None,
        "error": INPUT_TEXT[code],
    }
    _emit(err, canonical(record) + "\n")
    return 2


def _settle(err, out, result):
    """Emit one boundary answer; a failed sink becomes a settled exit code."""
    if _emit(out, result.text + "\n"):
        return 3 if result.is_error else 0
    return _write_input_refusal(err, "input_error", "output-unwritable")


def run_cli(argv=None, *, reader=None, out=None, err=None, environ=None):
    """Run ``mvctl slot list``; 0 with the page, 3 with a refusal, 2 on input.

    A trusted embedding supplies the reader. The executable starts unbound.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        page_path = _parse_slot_argv(argv)
    except PageArgumentError as error:
        return _write_input_refusal(err, "usage_error", error.reason)
    try:
        settings = host_settings(environ)
        cursor, limit = parse_page(_read_page_request(page_path),
                                   settings=settings)
        caller = reader.caller if isinstance(reader, SlotReader) else None
        page = list_slots(cursor=cursor, limit=limit, caller=caller,
                          reader=_bound_reader(reader, caller), settings=settings)
        result = _envelope(result=page)
    except PageArgumentError as error:
        return _write_input_refusal(err, "input_error", error.reason)
    except SlotRefusal as refusal:
        return _settle(err, out, _envelope(refusal))
    except SystemExit:
        # A reader is untrusted code. A process-control exception it raises is
        # answered like any other read failure: an exit code it chose would
        # report a page the caller never received. KeyboardInterrupt still
        # propagates, because a real interrupt must interrupt.
        return _settle(err, out,
                       _envelope(SlotRefusal("EXECUTOR_FAILED",
                                             "projection-failed")))
    except Exception:
        return _settle(err, out,
                       _envelope(SlotRefusal("EXECUTOR_FAILED",
                                             "projection-failed")))
    return _settle(err, out, result)
