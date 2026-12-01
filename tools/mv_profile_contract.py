#!/usr/bin/env python3
"""Slice 1 profile protocol: closed records, request bounds and reply validation.

[TARGET, unit decision] One module owns the request and reply shapes of
`profile list` and `profile select`, so the CLI in tools/mv_profile.py and the
MCP entry point in hackathon/mcp/vp_mcp/vp_mcp.py validate with the same code
instead of decoding the child's output twice with different rules. The records
are the ones in contracts/v0.2/profile.schema.json (record family vp.profile/v1)
plus the operator-provisioned eligibility record the store carries.

Validate the published request shape before store access. Selection accepts
opaque references. The store decides which references it can admit.

[TARGET, unit decision] The bounds below are transport bounds, not protocol
constraints: SDK_GAPS_AND_SLICE1.md leaves the transport limits host-configured
and the release values are ABSENT — do not invent. This host applies its bounds in
all three places (this validator, the contract, and the MCP declaration). A page
is also bounded by its serialized size, so a page that is valid here is a page
the MCP boundary can carry: the producer stops a page at MAX_PAGE_BYTES and this
validator refuses an oversized page instead of letting a transport reject a
record the protocol allowed.

[TARGET, unit decision] A Profile carries no path. The store's label rule accepts
path-shaped labels, so `public_label` publishes the empty label the schema allows
instead of one, and `check_profile` refuses a record that carries a path from any
producer.

[TARGET, unit decision] A refusal reason is always the static sentence for its
code. `checked_reply` re-derives it, so a child process cannot put caller input,
a native diagnostic or a filesystem path into a reply the MCP boundary accepts.
A successful reply carries an empty evidence list and, for `profile_select`, the
exact tuple that was requested. `retry_after` and `next_command` stay null:
QUESTIONS.md Q7 freezes both until a repeat or a remedy is qualified, and these
read-only verbs qualify neither.
"""
import json
import re

SCHEMA = "viewpoint.sdk.slice1.reply/v1"
ELIGIBILITY_SCHEMA = "profile_eligibility/v0.2"
REGISTRY_SCHEMA = "profile_operator_registry/v0.2"
KIND = "vm"

# The closed Slice 1 refusal vocabulary, in the published order.
CODES = ("HOLD", "NO_LEASE", "FORBIDDEN", "NOT_FOUND", "INVALID_GRAPH",
         "PROFILE_NOT_ADMITTED", "BUSY", "STALE_BINDING", "FOCUS_UNAVAILABLE",
         "UNSUPPORTED_CAPABILITY", "REQUEST_ID_CONFLICT", "UNCERTAIN_OUTCOME",
         "CUSTODY_UNPROVED", "EXECUTOR_FAILED")

# Codes these read-only verbs can emit. The MCP boundary refuses an executor
# failure with EXECUTOR_FAILED itself, so a child never puts it on the wire.
SURFACE_CODES = ("FORBIDDEN", "PROFILE_NOT_ADMITTED", "BUSY", "STALE_BINDING",
                 "UNSUPPORTED_CAPABILITY", "CUSTODY_UNPROVED")

REASONS = {
    "HOLD": "The requested operation is held by an operator or a stop fence.",
    "NO_LEASE": "No current lease covers the requested resource.",
    "FORBIDDEN": "No operator-provisioned eligibility establishes this actor's authority.",
    "NOT_FOUND": "No record matches the request.",
    "INVALID_GRAPH": "The workflow graph is not valid.",
    "PROFILE_NOT_ADMITTED": "No admitted profile matches the requested identifier and kind.",
    "BUSY": "The requested profile is held by another owner or session.",
    "STALE_BINDING": "The continuation no longer matches this caller, this store or this query.",
    "FOCUS_UNAVAILABLE": "The graphical focus for the requested resource is unavailable.",
    "UNSUPPORTED_CAPABILITY": "The requested slot kind is not offered by Slice 1; only vm is admitted.",
    "REQUEST_ID_CONFLICT": "The request identifier is already claimed by a different payload.",
    "UNCERTAIN_OUTCOME": "The outcome of the operation is not established.",
    "CUSTODY_UNPROVED": "Custody of the requested profile cannot be proven from its control records.",
    "EXECUTOR_FAILED": "The profile executor did not produce a validated Slice 1 reply.",
}

# The operator remedy printed beside a refusal, keyed by code. It is a separate
# diagnostic line: the wire keeps next_command null (QUESTIONS.md Q7), so no
# reply grants retry authority.
REMEDIES = {
    "FORBIDDEN": "ask the operator to verify the caller, store registration and eligibility for this profile.",
    "PROFILE_NOT_ADMITTED": "list the admitted profiles and select one of the returned identifiers.",
    "BUSY": "list the admitted profiles, wait for the holder to release the profile, then select it again.",
    "STALE_BINDING": "start the listing again without a cursor and continue from the first page.",
    "UNSUPPORTED_CAPABILITY": "list the admitted profiles and select an entry whose kind is vm.",
    "CUSTODY_UNPROVED": "ask the operator to inspect the lease record for this profile before selecting it.",
    "EXECUTOR_FAILED": "check that the profile tool and its identity store environment are installed, then repeat the call.",
}
REMEDY_COMMAND = "python3 tools/mv_profile.py list"

# Transport bounds. A page carries at most MAX_LIMIT items, a request at most
# MAX_REQUEST_BYTES, and a serialized ProfilePage at most MAX_PAGE_BYTES. The
# reply bound is the page bound plus the envelope and refusal headroom, so every
# page this validator accepts fits both transports.
DEFAULT_LIMIT = 32
MAX_LIMIT = 256
MAX_REQUEST_BYTES = 65536
MAX_ID = 128
MAX_CURSOR = 128
MAX_REASON = 512
MAX_ITEMS = 256
MAX_AGENTS = 256
MAX_KINDS = 8
MAX_PROFILES = 256
MAX_PAGE_BYTES = 262144
MAX_REPLY_BYTES = 327680
MAX_UID = 4294967295
MAX_STORES = 256
MAX_FILE_ID = 2 ** 64 - 1

ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")
# The store's own profile identifier shape (store.go profileIDRE), so a selected
# identifier can name a metadata record at all.
PROFILE_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,47}\Z")
CURSOR_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
# An adapter name is an operator's word for a registered adapter, not a path.
ADAPTER_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,47}\Z")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
FILE_ID_RE = re.compile(r"0|[1-9][0-9]{0,19}")

PROFILE_KEYS = frozenset({"profile_id", "display_name", "kind", "availability"})
PAGE_KEYS = frozenset({"items", "next_cursor"})
SELECTION_KEYS = frozenset({"agent_id", "profile_id", "kind"})
REFUSAL_KEYS = frozenset({"code", "reason", "retry_after", "next_command"})
REPLY_KEYS = frozenset({"schema", "op", "request_id", "ok", "result", "error", "evidence"})
AVAILABILITY = ("available", "held", "unavailable")
# A native account label is a public field only when it is not a path.
PATH_MARKS = ("/", "\\")


class Refused(Exception):
    """A typed Slice 1 refusal; `code` is one literal of CODES."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Usage(Exception):
    """Usage or malformed input: exit 2, no reply record."""


class ReplyInvalid(Exception):
    """A reply that the boundary will not forward."""


def _checked_id(value):
    return isinstance(value, str) and ID_RE.fullmatch(value) is not None


def _checked_profile_id(value):
    return isinstance(value, str) and PROFILE_ID_RE.fullmatch(value) is not None


def _label_ok(label):
    """The store's label rule: bounded bytes, trimmed, no C0 or C1 control."""
    if not isinstance(label, str) or len(label.encode("utf-8")) > 128:
        return False
    if label != label.strip():
        return False
    return not any(ord(character) < 32 or 0x7F <= ord(character) <= 0x9F
                   for character in label)


def public_label(label):
    """The publishable form of a native account label: the label, or empty.

    The store's own rule accepts any bounded, trimmed string without control
    characters, so a valid `account_label` can be a filesystem path, absolute or
    relative, and the store would return it verbatim. A `Profile` names no raw
    profile path, and `profile_id` is a reference rather than a path, so a
    path-shaped label is not published at all: the field carries the empty
    string the published schema allows (QUESTIONS.md Q11) instead of a
    shortened, quoted or otherwise rewritten path. This is the projection rule;
    `check_profile` applies it again to whatever a producer emits.
    """
    if not _label_ok(label):
        return ""
    if (label in (".", "..") or label.startswith("~") or re.match(r"^[A-Za-z]:", label)
            or any(mark in label for mark in PATH_MARKS)):
        return ""
    return label


def checked_page(value):
    """Validate a Slice 1 Page; both request fields are optional.

    `cursor` is a string when supplied (the published Page types it that way, so
    an explicit null is malformed) and must satisfy the published cursor
    alphabet, so an out-of-alphabet value is usage rather than a stale binding.
    A missing `limit` takes the transport default instead of making the caller
    name one.
    """
    if not isinstance(value, dict) or set(value) - {"cursor", "limit"}:
        raise Usage()
    limit = value.get("limit", DEFAULT_LIMIT)
    if type(limit) is not int or not 1 <= limit <= MAX_LIMIT:
        raise Usage()
    request = {"limit": limit}
    if "cursor" in value:
        cursor = value["cursor"]
        if not isinstance(cursor, str) or not CURSOR_RE.fullmatch(cursor):
            raise Usage()
        request["cursor"] = cursor
    # Only the fields the caller supplied: an explicit null cursor is malformed
    # here and must not become one on the way to the executor either.
    return request


def checked_selection(value):
    """Validate the closed Slice 1 Selection request."""
    if not isinstance(value, dict) or set(value) != SELECTION_KEYS:
        raise Usage()
    if not _checked_id(value["agent_id"]) or not _checked_id(value["profile_id"]):
        raise Usage()
    if not isinstance(value["kind"], str) or value["kind"] != KIND:
        raise Usage()
    return {"agent_id": value["agent_id"], "profile_id": value["profile_id"],
            "kind": value["kind"]}


def check_profile(entry):
    """Validate one emitted Profile record."""
    if not isinstance(entry, dict) or set(entry) != PROFILE_KEYS:
        raise ReplyInvalid("profile: not a closed record")
    if not _checked_profile_id(entry["profile_id"]):
        raise ReplyInvalid("profile: profile_id is not an identifier")
    if not _label_ok(entry["display_name"]):
        raise ReplyInvalid("profile: display_name")
    if entry["display_name"] != public_label(entry["display_name"]):
        raise ReplyInvalid("profile: display_name is not publishable")
    if entry["kind"] != KIND:
        raise ReplyInvalid("profile: kind")
    if entry["availability"] not in AVAILABILITY:
        raise ReplyInvalid("profile: availability")
    return entry


def check_page(value):
    """Validate one emitted ProfilePage record, including its serialized size."""
    if not isinstance(value, dict) or set(value) != PAGE_KEYS:
        raise ReplyInvalid("page: not a closed record")
    items = value["items"]
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise ReplyInvalid("page: items")
    for entry in items:
        check_profile(entry)
    cursor = value["next_cursor"]
    if cursor is not None and (not isinstance(cursor, str)
                               or not CURSOR_RE.fullmatch(cursor)):
        raise ReplyInvalid("page: next_cursor")
    if page_bytes(value) > MAX_PAGE_BYTES:
        raise ReplyInvalid("page: serialized size exceeds the page budget")
    return value


def page_bytes(value):
    """Serialized size of one record, measured exactly as a transport sends it."""
    return len(dump(value).encode("ascii"))


def check_selection(value):
    """Validate one emitted Selection record."""
    if not isinstance(value, dict) or set(value) != SELECTION_KEYS:
        raise ReplyInvalid("selection: not a closed record")
    if not _checked_id(value["agent_id"]) or not _checked_id(value["profile_id"]):
        raise ReplyInvalid("selection: agent_id or profile_id")
    if value["kind"] != KIND:
        raise ReplyInvalid("selection: kind")
    return value


def selection_code(agents, adapters, profiles, selection, uid):
    """The actor/kind/profile decision: None admits the tuple, else its code.

    One rule for both transports. `profile select` revalidates the tuple at
    admission from these three maps, and the MCP surface answers a direct call
    for a tuple the verified snapshot does not grant with the same code, so the
    CLI and MCP cannot disagree about what a given request is called. Capability
    is decided last: a tuple bound to an unqualified adapter is a capability
    refusal, while a profile the record does not bind at all is not admitted.
    """
    row = agents.get(selection["agent_id"])
    if row is None or row["uid"] != uid:
        return "FORBIDDEN"
    if selection["kind"] not in row["kinds"]:
        return "UNSUPPORTED_CAPABILITY"
    binding = profiles.get(selection["profile_id"])
    if binding is None or selection["profile_id"] not in row["profiles"]:
        return "PROFILE_NOT_ADMITTED"
    if binding["kind"] != selection["kind"]:
        return "UNSUPPORTED_CAPABILITY"
    adapter = adapters.get(binding["adapter"])
    if (adapter is None or adapter["kind"] != selection["kind"]
            or adapter["qualified"] is not True):
        return "UNSUPPORTED_CAPABILITY"
    return None


def check_refusal(value, exact_reason=True):
    """Validate one emitted Refusal; the reason is the static sentence for its code."""
    if not isinstance(value, dict) or set(value) != REFUSAL_KEYS:
        raise ReplyInvalid("refusal: not a closed record")
    code = value["code"]
    if code not in CODES:
        raise ReplyInvalid("refusal: code outside the closed vocabulary")
    reason = value["reason"]
    if not isinstance(reason, str) or not 1 <= len(reason) <= MAX_REASON:
        raise ReplyInvalid("refusal: reason")
    if exact_reason and reason != REASONS[code]:
        raise ReplyInvalid("refusal: reason is not the static sentence for its code")
    if value["retry_after"] is not None:
        raise ReplyInvalid("refusal: retry_after is frozen at null")
    if value["next_command"] is not None:
        raise ReplyInvalid("refusal: next_command is frozen at null")
    return value


def result_reply(op, result):
    """One successful Slice 1 reply."""
    return {"schema": SCHEMA, "op": op, "request_id": None, "ok": True,
            "result": result, "error": None, "evidence": []}


def refusal_reply(op, code):
    """One typed Slice 1 refusal; the reason is static and never echoes input."""
    if code not in CODES:
        raise ValueError("refusal code outside the closed Slice 1 vocabulary")
    return {"schema": SCHEMA, "op": op, "request_id": None, "ok": False, "result": None,
            "error": {"code": code, "reason": REASONS[code], "retry_after": None,
                      "next_command": None},
            "evidence": []}


def checked_reply(op, value, code, request=None):
    """Validate one child reply for `op` and its exit status, or raise ReplyInvalid.

    This is the shared seam: the operation name must equal the tool name, the
    envelope is closed, the outcome must agree with the exit status, the result
    must validate against the record the operation returns, evidence must be
    empty while no evidence is qualified, and a successful selection must be the
    tuple that was requested.
    """
    if not isinstance(value, dict) or set(value) != REPLY_KEYS:
        raise ReplyInvalid("reply: not a closed envelope")
    if value["schema"] != SCHEMA or value["op"] != op or value["request_id"] is not None:
        raise ReplyInvalid("reply: schema, op or request_id")
    if value["evidence"] != []:
        raise ReplyInvalid("reply: evidence must be empty")
    ok = value["ok"]
    if ok is True:
        if code != 0 or value["error"] is not None:
            raise ReplyInvalid("reply: a result must exit 0 with a null error")
        result = value["result"]
        if op == "profile_list":
            check_page(result)
        elif op == "profile_select":
            check_selection(result)
            if request is not None and result != request:
                raise ReplyInvalid("reply: the selection is not the requested tuple")
        else:
            raise ReplyInvalid("reply: unknown operation")
        return value
    if ok is False:
        if code != 3 or value["result"] is not None:
            raise ReplyInvalid("reply: a refusal must exit 3 with a null result")
        error = check_refusal(value["error"])
        if error["code"] not in SURFACE_CODES:
            raise ReplyInvalid("reply: refusal code outside this surface")
        return value
    raise ReplyInvalid("reply: ok must be a boolean")


def checked_call(op, value):
    """Validate one request for `op` without touching the store."""
    if op == "profile_list":
        return checked_page(value)
    if op == "profile_select":
        return checked_selection(value)
    raise Usage()


def registry_pins(value):
    """Validate the host registry and index its pins by store identity."""
    if (not isinstance(value, dict) or set(value) != {"schema", "stores"}
            or value["schema"] != REGISTRY_SCHEMA):
        raise Usage()
    rows = value["stores"]
    if not isinstance(rows, list) or len(rows) > MAX_STORES:
        raise Usage()
    pins = {}
    paths = set()
    for row in rows:
        if (not isinstance(row, dict)
                or set(row) != {"path_sha256", "device", "inode", "eligibility_sha256"}):
            raise Usage()
        path, digest = row["path_sha256"], row["eligibility_sha256"]
        if any(not isinstance(item, str) or not SHA256_RE.fullmatch(item) for item in (path, digest)):
            raise Usage()
        device, inode = row["device"], row["inode"]
        if any(not isinstance(item, str) or not FILE_ID_RE.fullmatch(item) or int(item) > MAX_FILE_ID
               for item in (device, inode)) or inode == "0" or path in paths:
            raise Usage()
        paths.add(path)
        pins[path, device, inode] = digest
    return pins


def eligibility_shape(value):
    """Validate an operator-provisioned eligibility record.

    Returns ({agent_id: row}, {adapter: row}, {profile_id: row}). The record is
    closed at every level and cross-referenced: an agent names only declared
    profiles, a profile names a declared adapter, and an adapter names its kind,
    so the adapter qualification an agent relies on is the one bound to the
    profile. A malformed or incomplete record raises Usage, and the caller then
    holds no authority instead of a partial one.
    """
    if not isinstance(value, dict) or set(value) != {"schema", "agents", "adapters",
                                                     "profiles"}:
        raise Usage()
    if value["schema"] != ELIGIBILITY_SCHEMA:
        raise Usage()
    adapters = {}
    rows = value["adapters"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_KINDS:
        raise Usage()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"adapter", "kind", "qualified"}:
            raise Usage()
        adapter, kind, flag = row["adapter"], row["kind"], row["qualified"]
        if not isinstance(adapter, str) or not ADAPTER_RE.fullmatch(adapter):
            raise Usage()
        if adapter in adapters or kind != KIND or type(flag) is not bool:
            raise Usage()
        adapters[adapter] = {"kind": kind, "qualified": flag}
    profiles = {}
    rows = value["profiles"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PROFILES:
        raise Usage()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"profile_id", "kind", "adapter"}:
            raise Usage()
        profile_id, kind, adapter = row["profile_id"], row["kind"], row["adapter"]
        if not _checked_profile_id(profile_id) or profile_id in profiles:
            raise Usage()
        if kind != KIND or not isinstance(adapter, str) or adapter not in adapters:
            raise Usage()
        if adapters[adapter]["kind"] != kind:
            raise Usage()
        profiles[profile_id] = {"kind": kind, "adapter": adapter}
    agents = {}
    rows = value["agents"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_AGENTS:
        raise Usage()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"agent_id", "uid", "kinds", "profiles"}:
            raise Usage()
        agent_id, uid = row["agent_id"], row["uid"]
        if not _checked_id(agent_id) or agent_id in agents:
            raise Usage()
        if type(uid) is not int or not 0 <= uid <= MAX_UID:
            raise Usage()
        kinds, allowed = row["kinds"], row["profiles"]
        if not isinstance(kinds, list) or not 1 <= len(kinds) <= MAX_KINDS:
            raise Usage()
        if any(kind != KIND for kind in kinds) or len(set(kinds)) != len(kinds):
            raise Usage()
        if not isinstance(allowed, list) or len(allowed) > MAX_PROFILES:
            raise Usage()
        if any(not _checked_profile_id(profile) or profile not in profiles
               for profile in allowed) or len(set(allowed)) != len(allowed):
            raise Usage()
        agents[agent_id] = {"uid": uid, "kinds": tuple(kinds), "profiles": tuple(allowed)}
    return agents, adapters, profiles


def strict_loads(text, what="document"):
    """Strict JSON: one value, no duplicate keys, no non-finite number, no float."""
    def pairs(entries):
        result = {}
        for key, value in entries:
            if key in result:
                raise ValueError(what + ": duplicate JSON key")
            result[key] = value
        return result

    def constant(name):
        raise ValueError(what + ": invalid JSON constant")

    def float_number(raw):
        raise ValueError(what + ": invalid JSON number")

    if not isinstance(text, str):
        raise ValueError(what + ": not text")
    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant,
                          parse_float=float_number)
    except (ValueError, RecursionError) as exc:
        raise ValueError(what + ": not strict JSON") from exc


def dump(value):
    """One compact ASCII JSON record, never a non-finite number."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
