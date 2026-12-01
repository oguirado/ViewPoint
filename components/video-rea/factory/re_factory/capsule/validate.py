# SPDX-License-Identifier: AGPL-3.0-only
"""Validate Profile S records and compare them with caller-supplied authority."""

import re
from functools import lru_cache
from pathlib import Path

from ..kernel import (
    MAX_JSON_BYTES,
    KernelError,
    canonical_s,
    load_json,
    sha256_strict,
    validate_strict,
)
from ..kernel.profiles import pointer

SCHEMA_DIR = Path(__file__).with_name("schemas")
CHECKPOINT = "re.checkpoint/v1"
RESTORE = "re.checkpoint_restore/v1"
BINDING = "re.capsule_session/v1"
HOSTILE_DECISION = "re.hostile_decision/v1"
FRAME_INDEX = "re.frame_index/v1"
SCHEMAS = {
    name: name.replace("/", "_") + ".schema.json"
    for name in (CHECKPOINT, RESTORE, BINDING, HOSTILE_DECISION, FRAME_INDEX)
}
FENCE_FIELDS = ("capsule_session", "generation", "epoch")
ACTOR_OPERATIONS = frozenset({"inject", "checkpoint", "restore", "fork", "stop"})
EXTRA_ASSERTIONS = frozenset({"minimum", "minLength", "pattern"})


def _kernel_schema(schema, *, in_choice=False):
    """Project the checked-in Draft schemas onto K1's closed keyword subset."""
    result = {}
    for key, value in schema.items():
        if key == "$comment":
            continue
        if key in EXTRA_ASSERTIONS:
            if in_choice:
                raise KernelError("unsupported_choice_assertion", "$schema/" + key)
        elif key in ("properties", "$defs"):
            result[key] = {
                name: _kernel_schema(child, in_choice=in_choice)
                for name, child in value.items()
            }
        elif key == "items":
            result[key] = _kernel_schema(value, in_choice=in_choice)
        elif key == "oneOf":
            result[key] = [_kernel_schema(child, in_choice=True) for child in value]
        elif key == "$ref":
            if in_choice or not re.fullmatch(r"#/\$defs/[a-z0-9_]+", value):
                raise KernelError("unsupported_capsule_schema_ref", "$schema/$ref")
            result[key] = value
        elif key == "additionalProperties" and type(value) is not bool:
            raise KernelError("unsupported_capsule_schema_assertion", "$schema/" + key)
        else:
            result[key] = value
    return result


@lru_cache(maxsize=len(SCHEMAS))
def _schema(name):
    source = load_json(SCHEMA_DIR / SCHEMAS[name], profile="S")
    return source, _kernel_schema(source)


def _validate_assertions(value, schema, definitions, path="$"):
    # These constraints live in the common record shape. K1 handles the choices.
    if "$ref" in schema:
        name = schema["$ref"].removeprefix("#/$defs/")
        _validate_assertions(value, definitions[name], definitions, path)
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise KernelError("schema_mismatch", path)
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise KernelError("schema_mismatch", path)
    elif type(value) is int:
        if "minimum" in schema and value < schema["minimum"]:
            raise KernelError("schema_mismatch", path)
    elif isinstance(value, dict):
        for key, child in schema.get("properties", {}).items():
            if key in value:
                _validate_assertions(value[key], child, definitions, pointer(path, key))
    elif isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _validate_assertions(item, schema["items"], definitions, pointer(path, index))


def validate_record(record):
    """Check the record's shape and invariants that require only this record."""
    name = record.get("schema") if type(record) is dict else None
    if type(name) is not str or name not in SCHEMAS:
        raise KernelError("unknown_capsule_schema", "$/schema")
    source, strict = _schema(name)
    validate_strict(record, strict)
    _validate_assertions(record, source, source["$defs"])
    if name == CHECKPOINT:
        body = {key: value for key, value in record.items() if key != "checkpoint_id"}
        if sha256_strict(body).sha256 != record["checkpoint_id"]:
            raise KernelError("checkpoint_digest_mismatch", "$/checkpoint_id", rc=4)
    elif name == RESTORE:
        after = record["generation_after"]
        if after != record["generation_before"] + 1:
            raise KernelError("invalid_restore_generation", "$/generation_after")
        if record["session"]["generation"] != after:
            raise KernelError("invalid_restore_generation", "$/session/generation")
    elif name == FRAME_INDEX and record["gap"] is not None:
        gap = record["gap"]
        if not gap["from_seq"] <= gap["to_seq"] == record["seq"] - 1:
            raise KernelError("invalid_frame_gap", "$/gap")


def load_record(path):
    """Bound the file read with K1 and validate one capsule record."""
    record = load_json(path, profile="S")
    validate_record(record)
    return record


def canonical_record(record):
    """Return bounded K1 canonical bytes for a structurally valid record."""
    validate_record(record)
    raw = canonical_s(record)
    if len(raw) > MAX_JSON_BYTES:
        raise KernelError("json_size_limit")
    return raw


def record_digest(record):
    """Return a profile-tagged K1 digest of the full record."""
    canonical_record(record)
    return sha256_strict(record)


def _expect(record, name):
    validate_record(record)
    if record["schema"] != name:
        raise KernelError("unexpected_capsule_schema", "$/schema")


def validate_fence(presented, current, *, operation):
    """Compare a presented tuple with Core's current binding for this caller."""
    _expect(current, BINDING)
    if type(operation) is not str or (operation != "read" and operation not in ACTOR_OPERATIONS):
        raise KernelError("unknown_capsule_operation")
    if type(presented) is not dict or set(presented) != set(FENCE_FIELDS):
        raise KernelError("invalid_fence")
    for key in FENCE_FIELDS:
        if type(presented[key]) is not type(current[key]):
            raise KernelError("invalid_fence", pointer("$", key))
    if presented["epoch"] < 0:
        raise KernelError("invalid_fence", "$/epoch")
    if presented["capsule_session"] != current["capsule_session"]:
        raise KernelError("session_mismatch", "$/capsule_session")
    if presented["generation"] != current["generation"]:
        raise KernelError("stale_generation", "$/generation")
    if current["role"] == "reader":
        if operation != "read":
            raise KernelError("actor_required", "$/role")
    elif presented["epoch"] != current["epoch"]:
        raise KernelError("stale_epoch", "$/epoch")


def validate_restore(restore, checkpoint, current):
    """Verify post-restore evidence against the checkpoint and post-restore binding."""
    _expect(restore, RESTORE)
    _expect(checkpoint, CHECKPOINT)
    validate_fence(restore["session"], current, operation="restore")
    if (restore["checkpoint_id"] != checkpoint["checkpoint_id"]
            or restore["backend"] != checkpoint["backend"]
            or current["playbox_id"] != checkpoint["playbox_id"]
            or current["capsule_session"] != checkpoint["session"]["capsule_session"]
            or checkpoint["session"]["generation"] > restore["generation_before"]):
        raise KernelError("restore_checkpoint_mismatch", "$/checkpoint_id")
    if restore["state_digest_observed"] != checkpoint["state_digest"]:
        raise KernelError("restore_state_mismatch", "$/state_digest_observed", rc=4)
    if not restore["match"]:
        raise KernelError("restore_match_flag_mismatch", "$/match")


def validate_frame_link(row, previous):
    """Verify a frame's chain link and declared gaps within one generation."""
    _expect(row, FRAME_INDEX)
    _expect(previous, FRAME_INDEX)
    for key in ("capsule_session", "generation", "boot_id"):
        if row[key] != previous[key]:
            raise KernelError("frame_stream_mismatch", pointer("$", key))
    if row["prev_row_sha256"] != sha256_strict(previous).sha256:
        raise KernelError("frame_chain_mismatch", "$/prev_row_sha256")
    next_seq = previous["seq"] + 1
    if row["seq"] < next_seq:
        raise KernelError("frame_sequence_reused", "$/seq")
    gap = row["gap"]
    if gap is None and row["seq"] != next_seq:
        raise KernelError("undeclared_frame_gap", "$/gap")
    if gap is not None and gap["from_seq"] != next_seq:
        raise KernelError("invalid_frame_gap", "$/gap/from_seq")
