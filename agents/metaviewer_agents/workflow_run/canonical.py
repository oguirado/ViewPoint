"""Canonical JSON, strict parsing and the digests this library pins.

Three digests are defined here and nowhere else, so a test vector fixes each
one:

* ``revision_sha256`` - the pinned revision of a workflow graph.
* ``step_key`` - the logical effect key of one activation.
* ``effect_sha256`` - the digest of the closed approval preimage.

All three are the lower-case hexadecimal SHA-256 over the UTF-8 bytes of the
RFC 8785 JCS serialization of their preimage object. The canonical graph digest
is **not** specified anywhere in the pack (QUESTIONS.md Q4 leaves the production
validator and the digest absent), so this library *defines* one and freezes it
with a vector rather than claiming to implement a published algorithm.

JCS sorts object members by UTF-16 code unit and refuses duplicate names. Every
key this library canonicalises is ASCII (``Id`` is ``[A-Za-z0-9][A-Za-z0-9_-]*``
and the preimage member names are fixed), so sorting by code point is the same
order; a non-ASCII key is refused rather than silently ordered differently.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat

__all__ = [
    "CANONICAL_SCHEMA",
    "MAX_JSON_BYTES",
    "MAX_JSON_DEPTH",
    "MAX_RECORD_BYTES",
    "MAX_SAFE_INTEGER",
    "canonical_digest",
    "detached",
    "effect_sha256",
    "is_digest",
    "is_generation",
    "is_id",
    "jcs_bytes",
    "read_bounded_bytes",
    "revision_sha256",
    "sha256_hex",
    "step_key",
    "strict_json",
    "text_sha256",
]

CANONICAL_SCHEMA = "vp.workflow_run.v1.canonical"

# A workflow document is read within the bound the agent package already uses
# for the same document (agents/metaviewer_agents/mw_run.py).
MAX_JSON_BYTES = 65536

# One framed journal record, and therefore one copy of anything a record carries.
# The two bounds are deliberately separate: a workflow document is read from disk
# under the smaller one, while a record the journal has already accepted must be
# copyable under the larger one. A copy bound below the framing bound is what let
# a valid write publish bytes no reader could adopt, because the append framed and
# fsynced a record the projection then declined to copy.
MAX_RECORD_BYTES = 1 << 20

# RFC 8785 numbers are ES6 doubles; integers beyond this cannot round-trip, so
# they are refused instead of being serialized to a value no reader can recover.
MAX_SAFE_INTEGER = 2**53 - 1

# The depth the walk below descends to. A JSON value deeper than this is refused
# with a typed diagnostic instead of exhausting the interpreter's stack: the
# serializer is not the place a caller learns that its input has no bounded
# shape, and a deep value is exactly what a hostile or accidental input looks
# like when it is handed to a validator that promised a typed answer.
MAX_JSON_DEPTH = 64

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_GENERATION = re.compile(r"(?:0|[1-9][0-9]*)\Z")


def is_id(value) -> bool:
    """``$defs.Id``: a letter or digit followed by letters, digits, ``_`` or ``-``."""
    return isinstance(value, str) and _ID.match(value) is not None


def is_digest(value) -> bool:
    """``$defs.Digest``: 64 lower-case hexadecimal characters."""
    return isinstance(value, str) and _DIGEST.match(value) is not None


def is_generation(value) -> bool:
    """``$defs.Generation``: a non-negative decimal counter without leading zeros."""
    return isinstance(value, str) and _GENERATION.match(value) is not None


def sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


class CanonicalError(ValueError):
    """A value has no RFC 8785 serialization, or is not the shape that is pinned."""


def _walk(value, where="", depth=0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise CanonicalError("%sthe value is nested deeper than %d" % (where, MAX_JSON_DEPTH))
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalError("%sobject member names are strings" % where)
            if not key.isascii():
                raise CanonicalError(
                    "%smember %r is not ASCII, so code-point order is not the "
                    "UTF-16 order RFC 8785 sorts by" % (where, key))
            _walk(item, where + "/" + key, depth + 1)
    elif isinstance(value, (list, tuple)):
        if isinstance(value, tuple):
            raise CanonicalError("%sJSON arrays are lists, not tuples" % where)
        for index, item in enumerate(value):
            _walk(item, "%s/%d" % (where, index), depth + 1)
    elif isinstance(value, bool) or value is None:
        return
    elif isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise CanonicalError("%s%d is outside the IEEE-754 safe integer range" % (where, value))
    elif isinstance(value, str):
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise CanonicalError("%sa string carries an unpaired surrogate" % where)
    elif isinstance(value, float):
        raise CanonicalError("%s%r is a float; the pinned form carries integers only" % (where, value))
    else:
        raise CanonicalError("%s%r is not a JSON value" % (where, value))


def jcs_bytes(value) -> bytes:
    """RFC 8785 JCS serialization of a JSON value, as UTF-8 bytes.

    Members are sorted, no insignificant whitespace is emitted, non-ASCII text
    is written as UTF-8 rather than escaped, and a value RFC 8785 cannot carry
    (a float, a duplicate name, a lone surrogate, a key outside ASCII) is
    refused before any digest is taken.
    """
    _walk(value)
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (RecursionError, TypeError, ValueError) as exc:
        # The walk above decides shape; this is the serializer speaking about a
        # value it will not carry. It is translated rather than propagated: a
        # caller of a validator that promises typed refusals must never see the
        # interpreter's own exception escape through it.
        raise CanonicalError("the value has no canonical serialization: %s"
                             % type(exc).__name__) from None


def canonical_digest(value) -> str:
    return sha256_hex(jcs_bytes(value))


def detached(value, *, limit: int = MAX_RECORD_BYTES):
    """An owned copy of a JSON value, taken through its canonical form.

    The journal keeps the pinned graph, the resolved inputs and the records it
    hands back as canonical snapshots: a caller that mutates the object it
    supplied, or the object it read, cannot reach the state the journal will
    replay. A value without a canonical form is refused rather than copied by
    reference.

    The bound is the record bound by default, not the document bound: every copy
    this library takes is of something a record already carries, so a copy that
    refuses what the framing accepted would publish a durable record no later
    reader could adopt.
    """
    return strict_json(jcs_bytes(value), limit=limit)


def _reject_duplicate_members(pairs):
    seen = set()
    for key, _ in pairs:
        if key in seen:
            raise CanonicalError("duplicate object member %r" % (key,))
        seen.add(key)
    return dict(pairs)


def _reject_constant(name):
    raise CanonicalError("%s is not a JSON value" % name)


def _reject_float(text):
    raise CanonicalError("%s is a float; the pinned form carries integers only" % text)


def strict_json(raw, *, limit: int = MAX_JSON_BYTES):
    """Parse one JSON document, refusing what ``json.load`` would silently accept.

    Duplicate member names, ``NaN``/``Infinity`` constants and float literals are
    refused before any record is read, which is the same discipline the package's
    request parser applies to its own input (agents/metaviewer_agents/mvctl.py).
    """
    if isinstance(raw, str):
        payload = raw.encode("utf-8")
    elif isinstance(raw, (bytes, bytearray)):
        payload = bytes(raw)
    else:
        raise CanonicalError("JSON input is text or bytes")
    if len(payload) > limit:
        raise CanonicalError("JSON document is %d bytes, over the %d byte limit" % (len(payload), limit))
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CanonicalError("JSON document is not UTF-8: %s" % exc) from None
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicate_members,
                          parse_constant=_reject_constant, parse_float=_reject_float)
    except json.JSONDecodeError as exc:
        raise CanonicalError("malformed JSON: %s" % exc) from None
    except RecursionError:
        # The parser descends as deep as the document does. A document beyond the
        # interpreter's stack is one this library refuses, not one that raises
        # the interpreter's own error at the boundary.
        raise CanonicalError("malformed JSON: the document is nested too deeply to read") from None


def read_bounded_bytes(path, *, limit: int) -> bytes:
    """Read one regular file without following a symlink or exceeding ``limit``.

    The descriptor is opened ``O_NOFOLLOW`` and the file must be a regular file;
    the read takes ``limit`` + 1 bytes so an oversized document is refused rather
    than truncated into a shorter valid-looking one.
    """
    target = os.fspath(path)
    descriptor = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise CanonicalError("%s is not a regular file" % target)
        if info.st_size > limit:
            raise CanonicalError("%s is %d bytes, over the %d byte limit" % (target, info.st_size, limit))
        chunks = []
        remaining = limit + 1
        while remaining > 0:
            chunk = os.read(descriptor, min(remaining, 1 << 16))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        payload = b"".join(chunks)
        if len(payload) > limit:
            raise CanonicalError("%s grew past the %d byte limit" % (target, limit))
        return payload
    finally:
        os.close(descriptor)


def text_sha256(text: str) -> str:
    """SHA-256 over the exact UTF-8 bytes of a text, whitespace and all."""
    if not isinstance(text, str):
        raise CanonicalError("a text digest is taken over a string")
    if any(0xD800 <= ord(char) <= 0xDFFF for char in text):
        raise CanonicalError("the text carries an unpaired surrogate and has no UTF-8 bytes")
    return sha256_hex(text.encode("utf-8"))


def revision_sha256(graph) -> str:
    """The pinned digest of a canonical graph document.

    The digest covers the closed ``Graph`` object itself, including
    ``baseRevision: null``: two graphs that differ in any member, member order
    aside, have different digests, and a reader that re-derives the digest of the
    stored bytes recovers the same value.
    """
    return canonical_digest(graph)


def step_key(run_id: str, node_id: str, activation: int) -> str:
    """The logical effect key of ``(run_id, node_id, activation)``.

    The pack names the triple and leaves its spelling to the service, so the
    preimage is this library's: the three members alone, under a schema tag, so
    the key cannot collide with a digest taken over another object.
    """
    if not is_id(run_id) or not is_id(node_id):
        raise CanonicalError("a step key names two identifiers")
    if type(activation) is not int or activation < 0:
        raise CanonicalError("an activation is a non-negative integer")
    return canonical_digest({
        "activation": activation,
        "node_id": node_id,
        "run_id": run_id,
        "schema": CANONICAL_SCHEMA + ".step_key",
    })


def effect_sha256(preimage) -> str:
    """The digest of the closed nine-member approval preimage.

    The member set is the contract's and is closed here: an extra member, a
    missing one, a non-ASCII name or a duplicate would make the digest describe
    an object the approval does not state (vp.workflow_run/v1 ``$defs.ApprovalPreimage``).
    """
    if not isinstance(preimage, dict):
        raise CanonicalError("the effect preimage is an object")
    members = set(preimage)
    if members != set(EFFECT_PREIMAGE_MEMBERS):
        missing = sorted(set(EFFECT_PREIMAGE_MEMBERS) - members)
        extra = sorted(members - set(EFFECT_PREIMAGE_MEMBERS))
        raise CanonicalError(
            "the effect preimage is closed: missing %r, unexpected %r" % (missing, extra))
    return canonical_digest(preimage)


# The contract's nine members, in the order the schema publishes them.
EFFECT_PREIMAGE_MEMBERS = (
    "approval_node_id",
    "checkpoint_ref",
    "edit_node_id",
    "expected_binding_generation",
    "fixture_ref",
    "revision_sha256",
    "run_id",
    "slot_id",
    "text_sha256",
)
