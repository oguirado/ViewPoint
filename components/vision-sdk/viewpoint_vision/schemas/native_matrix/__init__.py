# SPDX-License-Identifier: AGPL-3.0-only
"""Static native operation matrix carried by the Vision SDK manifest.

``NativeOperation = {producer,native_name,availability,reason,route}`` records are
keyed by (producer, native_name) within a target. This module validates the static
transcription of the frozen contract matrix and resolves a native name to its
disposition. A denied or unavailable operation carries a literal reason and no
route. A ready operation binds a complete route: the SDK verb, one contract mode,
a typed native Pin and the schema digest. This module checks that descriptor shape
only. It never runs a native operation: a passing per-operation probe, installed
manifest reconciliation and dispatch belong to U03, U09X and U10.
"""

import json
from pathlib import Path
import re

from viewpoint_vision.wire.encoding import CanonicalJSONError, canonical_sha256, strict_loads
from viewpoint_vision.wire.outcomes import CONTRACT_VERBS

__all__ = (
    "AVAILABILITY",
    "INVENTORY_PATH",
    "MODES",
    "NativeInventoryError",
    "PIN_MEMBERS",
    "REASONS",
    "SCHEMA",
    "UNMAPPED_REASON",
    "callable_route",
    "digest",
    "findings",
    "index",
    "key_of",
    "load",
    "resolve",
    "validate",
)

SCHEMA = "vp.vision.native_operations/v1"
UNMAPPED_REASON = "unmapped_native_operation"
INVENTORY_PATH = Path(__file__).with_name("native_operations.json")

AVAILABILITY = ("ready", "unavailable", "policy_denied")

# Session modes admitted by the contract's `open` body. A ready route binds one.
MODES = ("read_only", "scratch_edit", "isolated_gui")

# Members of the contract's `Pin`. A packaged binary carries a null commit and an
# exact package identity in `version`; every other member is always present.
PIN_MEMBERS = ("name", "version", "commit", "artifact_sha256")
# A package version has a dotted numeric release and optional concrete suffixes.
_PACKAGE_VERSION = re.compile(
    r"[0-9]+(?:\.[0-9]+)+"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)

# Literal reasons named by the contract's native operation matrix.
REASONS = frozenset(
    {
        "operation_probe_missing",
        "unmapped_native_operation",
        "perception_dependency_missing",
        "pooled_route_requires_in_process_ve",
        "memory_store_unqualified",
        "memory_store_write_not_granted",
        "lifecycle_scope_not_owned",
        "observation_binding_required",
        "alternate_action_gate",
        "operator_browser_attach",
        "operator_display_attach",
        "external_launch_admission_evidence_absent",
        "external_driver_authority",
        "replay_has_effects",
        "skill_store_not_enrolled",
        "fixture_only",
        "godot_action_gate_unqualified",
        "ambient_control",
        "adapter_not_implemented",
        "camera_scene_probe_missing",
    }
)

DOCUMENT_MEMBERS = ("schema", "contract", "scope", "records", "inventory_sha256")
RECORD_MEMBERS = ("producer", "native_name", "availability", "reason", "route")
ROUTE_MEMBERS = ("verb", "mode", "capability", "suboperation", "pin", "schema_sha256")


class NativeInventoryError(ValueError):
    """A manifest fragment outside the native operation matrix contract."""

    def __init__(self, code: str, message: str, findings=()):
        super().__init__(message)
        self.code = code
        self.findings = tuple(findings)


def _finding(code, key, message, member=None):
    return {"code": code, "key": key, "member": member, "message": message}


def key_of(record: dict) -> tuple:
    """Return the (producer, native_name) key of a record."""
    return (record["producer"], record["native_name"])


def callable_route(record: dict):
    """Return the route for a ready operation with a valid record."""
    if type(record) is not dict or record.get("availability") != "ready":
        return None
    if _record_findings(record, 0):
        return None
    return record["route"]


def digest(records: list) -> str:
    """Return the canonical digest of the manifest record list."""
    return canonical_sha256(records)


def index(records) -> dict:
    """Map each record to its key, rejecting a repeated (producer, native_name)."""
    indexed = {}
    repeated = []
    for record in records:
        key = key_of(record)
        if key in indexed:
            repeated.append(key)
        else:
            indexed[key] = record
    if repeated:
        raise NativeInventoryError(
            "duplicate_native_operation",
            "A native operation key appears more than once.",
            tuple(
                _finding(
                    "duplicate_native_operation",
                    key,
                    "Duplicate (producer, native_name) key.",
                )
                for key in repeated
            ),
        )
    return indexed


def _name_findings(key, member, value, code):
    if type(value) is not str or not value:
        return [_finding("invalid_native_name", key, "A name must be a nonempty string.", member)]
    if value != value.strip():
        return [_finding("invalid_native_name", key, "A name carries surrounding space.", member)]
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        return [_finding("invalid_native_name", key, "A name carries a control character.", member)]
    if "," in value:
        return [
            _finding(
                code,
                key,
                "A grouped native name must be expanded to one record per operation.",
                member,
            )
        ]
    return []


def _is_sha256(value) -> bool:
    """Return whether a value is a lowercase hexadecimal SHA-256 digest."""
    return (
        type(value) is str
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _pin_findings(key, pin):
    """Return every finding for the typed native Pin a ready route binds."""
    found = []
    for member in pin:
        if member not in PIN_MEMBERS:
            found.append(
                _finding("invalid_pin_member", key, "Unknown Pin member.", f"pin.{member}")
            )
    for member in PIN_MEMBERS:
        if member not in pin:
            found.append(
                _finding("invalid_pin_member", key, "A Pin carries every member.", f"pin.{member}")
            )
            continue
        value = pin[member]
        if member in ("name", "version"):
            if type(value) is not str or not value:
                found.append(
                    _finding(
                        "invalid_pin_member",
                        key,
                        "Expected a nonempty string.",
                        f"pin.{member}",
                    )
                )
            elif (
                member == "version"
                and pin.get("commit", "") is None
                and not _PACKAGE_VERSION.fullmatch(value)
            ):
                found.append(
                    _finding(
                        "invalid_pin_member",
                        key,
                        "A null commit requires an exact package or build version.",
                        "pin.version",
                    )
                )
        elif member == "commit":
            if value is not None and type(value) is not str:
                found.append(
                    _finding(
                        "invalid_pin_member",
                        key,
                        "A commit is a string, or null for a packaged binary.",
                        "pin.commit",
                    )
                )
        elif not _is_sha256(value):
            found.append(
                _finding(
                    "invalid_pin_member",
                    key,
                    "An artifact digest is lowercase hexadecimal SHA-256.",
                    "pin.artifact_sha256",
                )
            )
    return found


def _route_findings(key, route):
    """Return every finding for the route a ready operation binds."""
    found = []
    if type(route) is not dict:
        return [_finding("invalid_route", key, "A route must be an object.", "route")]
    for member in route:
        if member not in ROUTE_MEMBERS:
            found.append(_finding("unknown_route_member", key, "Unknown route member.", member))
    verb = route.get("verb")
    if type(verb) is not str or not verb.strip():
        found.append(_finding("missing_route_verb", key, "A route binds an SDK verb.", "verb"))
    elif verb not in CONTRACT_VERBS:
        found.append(_finding("invalid_route_member", key, "Expected a contract verb.", "verb"))
    for member in ("capability", "suboperation"):
        if member not in route:
            found.append(
                _finding("missing_route_member", key, "A ready route binds this member.", member)
            )
        elif route[member] is not None:
            value = route[member]
            if type(value) is not str or not value:
                found.append(
                    _finding("invalid_route_member", key, "Expected a nonempty string.", member)
                )
    if "mode" not in route:
        found.append(_finding("missing_route_member", key, "A ready route binds a mode.", "mode"))
    elif route["mode"] not in MODES:
        found.append(
            _finding(
                "invalid_route_member",
                key,
                "A mode is read_only, scratch_edit or isolated_gui.",
                "mode",
            )
        )
    if "pin" not in route:
        found.append(
            _finding("missing_route_member", key, "A ready route binds a native Pin.", "pin")
        )
    elif type(route["pin"]) is not dict:
        found.append(_finding("invalid_route_member", key, "A Pin is an object.", "pin"))
    else:
        found.extend(_pin_findings(key, route["pin"]))
    if "schema_sha256" not in route:
        found.append(
            _finding(
                "missing_route_member",
                key,
                "A ready route binds the digest of its schema.",
                "schema_sha256",
            )
        )
    elif not _is_sha256(route["schema_sha256"]):
        found.append(
            _finding(
                "invalid_route_member",
                key,
                "A schema digest is lowercase hexadecimal SHA-256.",
                "schema_sha256",
            )
        )
    return found


def _record_findings(record, position):
    if type(record) is not dict:
        return [_finding("invalid_record", ("#", position), "A record must be an object.")]
    missing = [member for member in RECORD_MEMBERS if member not in record]
    if missing:
        return [
            _finding("missing_record_member", ("#", position), "Missing record member.", member)
            for member in missing
        ]
    key = (record.get("producer"), record.get("native_name"))
    found = []
    for member in record:
        if member not in RECORD_MEMBERS:
            found.append(_finding("unknown_record_member", key, "Unknown record member.", member))
    for member in ("producer", "native_name"):
        found.extend(_name_findings(key, member, record[member], "grouped_native_name"))
    availability = record["availability"]
    reason = record["reason"]
    route = record["route"]
    if availability not in AVAILABILITY:
        found.append(
            _finding("unknown_availability", key, "Availability is not a contract value.", "availability")
        )
    elif availability == "ready":
        if reason is not None:
            found.append(
                _finding("reason_on_ready_operation", key, "A ready operation carries no reason.", "reason")
            )
        found.extend(_route_findings(key, route))
    else:
        if type(reason) is not str or not reason.strip():
            found.append(
                _finding("missing_reason", key, "A denied operation carries a literal reason.", "reason")
            )
        elif reason not in REASONS:
            found.append(_finding("unknown_reason", key, "Reason is not a contract literal.", "reason"))
        if route is not None:
            found.append(
                _finding(
                    "route_on_denied_operation",
                    key,
                    "A denied or unavailable operation has no callable route.",
                    "route",
                )
            )
    return found


def findings(document) -> list:
    """Return every contract finding for a manifest fragment, in document order."""
    if type(document) is not dict:
        return [_finding("invalid_document", None, "The manifest fragment must be an object.")]
    found = []
    for member in document:
        if member not in DOCUMENT_MEMBERS:
            found.append(_finding("unknown_document_member", None, "Unknown document member.", member))
    for member in DOCUMENT_MEMBERS:
        if member not in document:
            found.append(_finding("missing_document_member", None, "Missing document member.", member))
    if found:
        return found
    if document["schema"] != SCHEMA:
        found.append(_finding("unsupported_schema", None, f"Expected {SCHEMA}.", "schema"))
    records = document["records"]
    if type(records) is not list or not records:
        found.append(_finding("invalid_records", None, "Records must be a nonempty array.", "records"))
        return found
    for position, record in enumerate(records):
        found.extend(_record_findings(record, position))
    if not any(item["code"] in ("missing_record_member", "invalid_record") for item in found):
        try:
            index(records)
        except NativeInventoryError as error:
            found.extend(error.findings)
    sealed = document["inventory_sha256"]
    if type(sealed) is not str:
        found.append(
            _finding("inventory_digest_mismatch", None, "The digest must be a string.", "inventory_sha256")
        )
    elif sealed != digest(records):
        found.append(
            _finding(
                "inventory_digest_mismatch",
                None,
                "The sealed digest does not cover these records.",
                "inventory_sha256",
            )
        )
    return found


def validate(document) -> dict:
    """Return the validated manifest fragment or raise every finding at once."""
    found = findings(document)
    if found:
        raise NativeInventoryError(
            "invalid_native_inventory",
            "The manifest fragment violates the native operation matrix contract.",
            found,
        )
    index(document["records"])
    return document


def load(path=None) -> dict:
    """Read, decode and validate a manifest fragment from disk."""
    source = Path(path) if path is not None else INVENTORY_PATH
    try:
        document = strict_loads(source.read_bytes())
    except CanonicalJSONError as error:
        raise NativeInventoryError(error.code, str(error)) from error
    except OSError as error:
        raise NativeInventoryError("inventory_unreadable", str(error)) from error
    return validate(document)


def resolve(producer: str, native_name: str, inventory=None) -> dict:
    """Return the record for a native name, or the contract's unmapped record."""
    document = inventory if inventory is not None else load()
    record = index(document["records"]).get((producer, native_name))
    if record is not None:
        return json.loads(json.dumps(record))
    return {
        "producer": producer,
        "native_name": native_name,
        "availability": "unavailable",
        "reason": UNMAPPED_REASON,
        "route": None,
    }
