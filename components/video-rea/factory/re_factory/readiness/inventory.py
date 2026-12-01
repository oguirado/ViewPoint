# SPDX-License-Identifier: AGPL-3.0-only
"""Verify caller-fed commands and their obligations as opaque data."""

import hashlib
import hmac
import json
import re
from pathlib import PurePosixPath


SCHEMA = "rea.readiness.command_inventory/v1"
# The reviewed synthetic manifest binds branch command prerequisites and ordered stages.
APPROVED_FIXTURE_MANIFEST_SHA256 = "4be9d9c9f90018ff41c378ead09565becf36f77ab20c06341627c4610a1bf8f3"
# The owner-approved digest of the real branch inventory is AUSENTE.
APPROVED_BRANCH_MANIFEST_SHA256 = None

_GROUPS = {
    "branch", "protected_discovery", "lv", "batch", "rule_replay", "q1", "fixture_diff",
}
_REQUIRED_ENTRIES = {
    "lv": {"LV_OBS_INGEST", "LV_ELECTRON_STATIC", "LV_UI_STATES", "LV_WORKFLOW_JOIN"},
    "rule_replay": {"RULE_REPLAY_DISCOVERY_ACCOUNTING_B6"},
    "q1": {"Q1_EXPORT_READ_FAILURE_B4", "B3U_Q1_OWNER_READBACK_B5"},
    "fixture_diff": {"DIFF_HISTORICAL_READBACK_B4"},
}
_Q1_FACES = {"binary_model/model:output", "binary_model/emit:input"}
_BUNDLE_PREREQUISITES = {"B2_BUNDLE", "B3_BUNDLE"}


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _fields(value, *keys):
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError("Unexpected fields")


def _text(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Expected nonempty text")
    return value


def _strings(value):
    if not isinstance(value, list):
        raise ValueError("Expected a list of strings")
    strings = {_text(item) for item in value}
    if len(strings) != len(value):
        raise ValueError("Duplicate list entry")
    return strings


def _path(value, *, absolute=False):
    path = PurePosixPath(_text(value))
    if (str(path) != value or ".." in path.parts or value.startswith("//")
            or (absolute and not path.is_absolute())):
        raise ValueError("Expected a canonical POSIX path")


def _argv(value):
    if not isinstance(value, list) or not value:
        raise ValueError("Expected a nonempty argv")
    _text(value[0])
    if any(not isinstance(arg, str) or "\0" in arg for arg in value[1:]):
        raise ValueError("Invalid argument")


def _entry(entry):
    _fields(entry, "id", "group", "source", "cwd", "protected_workspace", "command",
            "required_stages", "discovery_ids", "skip_policy")
    _text(entry["id"])
    group = _text(entry["group"])
    if group not in _GROUPS:
        raise ValueError("Unknown inventory group")
    _text(entry["source"])
    _path(entry["cwd"])
    workspace = entry["protected_workspace"]
    if workspace is not None:
        _path(workspace, absolute=True)

    command = entry["command"]
    if isinstance(command, dict) and "argv" in command:
        _fields(command, "argv")
        _argv(command["argv"])
    else:
        _fields(command, "shell_argv", "script")
        _argv(command["shell_argv"])
        _text(command["script"])

    stages = entry["required_stages"]
    if not isinstance(stages, list) or not stages:
        raise ValueError("Expected required stages")
    stage_ids = []
    required_environment = set()
    for stage in stages:
        _fields(stage, "id", "requires_env")
        stage_ids.append(_text(stage["id"]))
        required_environment.update(_strings(stage["requires_env"]))
    stage_ids = _strings(stage_ids)

    assigned = _strings(entry["discovery_ids"])
    skips = entry["skip_policy"]
    if not isinstance(skips, dict) or not skips.keys() <= assigned:
        raise ValueError("Skip policy contains unassigned IDs")
    for reason in skips.values():
        _text(reason)
    if group in {"protected_discovery", "rule_replay"} and (workspace is None or not assigned):
        raise ValueError("Protected discovery requires a workspace and assigned IDs")
    if group == "q1" and not _Q1_FACES <= stage_ids:
        raise ValueError("Q1 command requires both faces")
    if group == "fixture_diff" and not _BUNDLE_PREREQUISITES <= required_environment:
        raise ValueError("Fixture diff requires both custodian bundles")


def _inventory(data, scope):
    if not isinstance(data, bytes):
        raise ValueError("Expected UTF-8 JSON bytes")
    inventory = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
    _fields(inventory, "schema", "scope", "entries")
    if inventory["schema"] != SCHEMA or inventory["scope"] != scope:
        raise ValueError("Inventory schema or scope differs")
    entries = inventory["entries"]
    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected inventory entries")
    for entry in entries:
        _entry(entry)
    _strings([entry["id"] for entry in entries])
    # Serialize for comparison without changing argv, scripts or any list order.
    canonical = json.dumps(inventory, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return entries, canonical.encode("utf-8")


def _complete(entries):
    groups = {}
    for entry in entries:
        groups.setdefault(entry["group"], set()).add(entry["id"])
    return groups.keys() == _GROUPS and all(
        required <= groups[group] for group, required in _REQUIRED_ENTRIES.items()
    )


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def verify_inventory(manifest_bytes, inventory_bytes, *, scope, trusted_manifest_sha256=None):
    """Compare complete inventories after authenticating the manifest bytes.

    Commands carry literal argv or an explicit shell argv and exact script.
    The caller obtains trusted_manifest_sha256 through an independent channel.
    The caller's digest must agree with the published pin for its scope. A match
    covers inventory identity and carries no execution or promotion authority.
    """
    result = {"status": "HOLD", "promotion": False, "manifest_sha256": None}
    if scope == "live":
        return dict(result, reason="LIVE_EXECUTION_PARKED")
    if scope not in ("fixture", "branch"):
        return dict(result, reason="UNSUPPORTED_SCOPE")
    if scope == "branch" and APPROVED_BRANCH_MANIFEST_SHA256 is None:
        return dict(result, reason="OWNER_MANIFEST_PIN_ABSENT")
    if not _digest(trusted_manifest_sha256):
        return dict(result, reason="INDEPENDENT_PIN_REQUIRED")
    if scope == "fixture" and trusted_manifest_sha256 != APPROVED_FIXTURE_MANIFEST_SHA256:
        return dict(result, reason="FIXTURE_MANIFEST_PIN_MISMATCH")
    if scope == "branch" and trusted_manifest_sha256 != APPROVED_BRANCH_MANIFEST_SHA256:
        return dict(result, reason="OWNER_MANIFEST_PIN_MISMATCH")
    if not isinstance(manifest_bytes, bytes):
        return dict(result, reason="MANIFEST_INVALID")
    if not hmac.compare_digest(hashlib.sha256(manifest_bytes).hexdigest(), trusted_manifest_sha256):
        return dict(result, reason="MANIFEST_PIN_MISMATCH")
    try:
        entries, expected = _inventory(manifest_bytes, scope)
    except (ValueError, RecursionError):
        return dict(result, reason="MANIFEST_INVALID")
    if not _complete(entries):
        return dict(result, reason="MANIFEST_INCOMPLETE")
    try:
        _, actual = _inventory(inventory_bytes, scope)
    except (ValueError, RecursionError):
        return dict(result, reason="INVENTORY_INVALID")
    if actual != expected:
        return dict(result, reason="INVENTORY_MISMATCH")
    return dict(result, status="MATCH", reason="OK", manifest_sha256=trusted_manifest_sha256)
