# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded in-memory framing for synthetic C5 guest data."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from struct import Struct

from ..kernel import (
    MAX_JSON_BYTES, KernelError, canonical_s, decode_json, load_json, validate_strict,
)
from ..kernel.profiles import is_sha256

_LENGTH = Struct(">I")
_SCHEMA = "re.playbox_guest_fixture/v1"


@lru_cache(maxsize=2)
def fixture_schema(name):
    path = Path(__file__).with_name("schemas") / (name.replace("/", "_") + ".schema.json")
    return load_json(path, profile="S")


def frame_packet(kind, record, payload, previous_sha256):
    """Encode one packet. The case digest seeds the packet predecessor chain."""
    if type(payload) is not bytes or not is_sha256(previous_sha256):
        raise KernelError("invalid_guest_packet")
    if len(payload) > MAX_JSON_BYTES:
        raise KernelError("packet_size_limit", rc=6)
    envelope = {
        "schema": _SCHEMA,
        "kind": kind,
        "prev_sha256": previous_sha256,
        "payload_bytes": len(payload),
        "payload_sha256": sha256(payload).hexdigest(),
        "record": record,
    }
    validate_strict(envelope, fixture_schema(_SCHEMA))
    metadata = canonical_s(envelope)
    if _LENGTH.size + len(metadata) + len(payload) > MAX_JSON_BYTES:
        raise KernelError("packet_size_limit", rc=6)
    return _LENGTH.pack(len(metadata)) + metadata + payload


def read_packet(stream, offset, previous_sha256, packet_limit):
    """Reopen a bounded packet and return its exact end offset and digest."""
    start = offset + _LENGTH.size
    if start > len(stream):
        raise KernelError("torn_guest_packet")
    length, = _LENGTH.unpack_from(stream, offset)
    if _LENGTH.size + length > packet_limit:
        raise KernelError("packet_size_limit", rc=6)
    metadata_end = start + length
    if metadata_end > len(stream):
        raise KernelError("torn_guest_packet")
    raw = stream[start:metadata_end]
    envelope = decode_json(raw, profile="S")
    validate_strict(envelope, fixture_schema(_SCHEMA))
    if canonical_s(envelope) != raw:
        raise KernelError("noncanonical_guest_packet")
    payload_bytes = envelope["payload_bytes"]
    if payload_bytes < 0:
        raise KernelError("invalid_guest_payload_extent")
    end = metadata_end + payload_bytes
    if end - offset > packet_limit:
        raise KernelError("packet_size_limit", rc=6)
    if end > len(stream):
        raise KernelError("torn_guest_packet")
    if envelope["prev_sha256"] != previous_sha256:
        raise KernelError("guest_predecessor_mismatch")
    payload = memoryview(stream)[metadata_end:end]
    payload_sha256 = sha256(payload).hexdigest()
    if envelope["payload_sha256"] != payload_sha256:
        raise KernelError("guest_payload_digest_mismatch")
    packet_sha256 = sha256(memoryview(stream)[offset:end]).hexdigest()
    return envelope["kind"], envelope["record"], payload, payload_sha256, packet_sha256, end
