# SPDX-License-Identifier: AGPL-3.0-only
"""Read a retained tracer stream as bytes and check its dispatches against an independent list.

The reader uses only the standard library. It reads retained bytes and runs
no tracer, runner or discovery command. Two steps refuse under different
codes. The byte reader splits a stream into frames without decoding it and
refuses only its framing. The reconciliation compares the dispatches it read
with a list the caller authored independently, by identity, multiplicity and
order, and refuses only that comparison. A frame carries no position, so
removing, repeating, reordering or replacing whole frames leaves the framing
valid, and a torn frame is never reported as a dispatch that is missing,
repeated, reordered or unknown.

This is parser evidence for the fixture tracer only. A measured capture is
AUSENTE: the live path refuses, and a capture that declares another scope is
refused without being read.

A capture is one closed record the harness retains beside its run::

    {"scope": "offline_fixture", "tree": "<tree>", "run_id": "...", "report_sha256": "<sha256>",
     "tracer_exit": 0, "raw_sha256": "<sha256>", "raw": b"..."}

``raw`` is the tracer's output as bytes and ``raw_sha256`` its digest.
``tracer_exit`` is the tracer's exit. ``tree``, ``run_id`` and
``report_sha256`` name the run the tracer observed and must equal the bound
run's. The reader trusts the harness's record and never runs a tracer.

The wire grammar of ``FORMAT``, ``re.runtime_trace/v1``, has big-endian integers::

    stream    := header dispatch* terminal
    frame     := magic kind length payload checksum
    magic     := 4 bytes "RTF1"
    kind      := 1 byte: 1 header, 2 dispatch, 3 terminal
    length    := 4 bytes, the payload length, at most 1048576
    payload   := length bytes, never decoded
    checksum  := 4 bytes, the CRC-32 of kind, length and payload
    header    := a kind 1 frame whose payload is the 19 bytes "re.runtime_trace/v1"
    dispatch  := a kind 2 frame whose payload is a body
    terminal  := a kind 3 frame whose payload is 4 bytes: the dispatches the tracer emitted
    body      := path_length pathname argc (argument_length argument)*argc
    path_length, argc, argument_length := 2 bytes
    pathname  := 1 to 4096 bytes without NUL; an argument is without NUL and at most 65535 bytes;
                 argc is at least 1

A dispatch is one process launch the tracer observed. Its identity is
``(pathname, argv)``, both bytes: a pathname is whatever bytes the launch
used, UTF-8 or not. The checksum covers a frame torn inside the stream, where
the bytes after it could otherwise be read as its payload. A frame is refused
whose body's lengths do not add up to its payload.

``read_trace`` returns ``{"status", "reasons", "findings", "dispatches"}``
and refuses only ``RUNTIME_TRACE_FRAME``. ``dispatches`` is the ordered
identity list once the stream frames whole, and None otherwise.
``verify_trace`` returns the same shape for one capture record of a bound
run. Its ``dispatches`` is None until the stream frames whole and the list
read afterwards, whatever the reconciliation then says. The binding is a
built-in ``dict``; another mapping, a read-only proxy among them, is not of
its form, as an expected list of another form is not. Either raises
``ValueError``; ``read_trace`` raises ``TypeError`` for anything but bytes.
``capture`` is the live path and returns its refusal.

Every finding is ``{code, path, defect}``; the reasons are its distinct
codes in order. This is the closed reason table:

    ============================  ======================  ===================================================
    Code                          Path                   Defects
    ============================  ======================  ===================================================
    ``RUNTIME_TRACE_SHAPE``       ``""`` or a field      ``KEYS``: not an object of exactly the seven keys.
                                                        ``FIELD``: a field is not of its form.
    ``LIVE_PATH_REFUSED``         ``scope``              ``SCOPE``: the capture declares another scope.
                                  ``capture``            ``LIVE_CAPTURE``: the caller asked for a live capture.
    ``RUNTIME_TRACE_EXIT``        ``tracer_exit``        The tracer did not exit zero.
    ``RUNTIME_TRACE_DIGEST``      ``raw_sha256``         The SHA-256 of ``raw`` is not ``raw_sha256``.
    ``RUNTIME_TRACE_BINDING``     ``tree``, ``run_id``,  The capture is not the bound run's.
                                  ``report_sha256``
    ``RUNTIME_TRACE_FRAME``       ``raw[offset]``        ``HEADER``: the stream does not open with its header.
                                                        ``ANCHOR``: no magic where a frame starts.
                                                        ``KIND``: a frame of a kind the grammar does not name.
                                                        ``LIMIT``: a payload over the encoded limit.
                                                        ``TORN``: the stream holds less than the frame declares,
                                                       its head included.
                                                        ``CHECKSUM``: the frame fails its checksum.
                                                        ``SEQUENCE``: a header again, or a frame after the terminal.
                                                        ``BODY``: a dispatch body that is not whole.
                                                        ``TERMINAL``: a terminal whose payload is not 4 bytes, or
                                                        no terminal before the stream ends (at ``raw[len(raw)]``).
    ``RUNTIME_TRACE_DISPATCHES``  ``terminal``           ``COUNT``: the tracer emitted another number of
                                                        dispatches than the stream holds.
                                  ``dispatches[i]``     ``UNKNOWN``: a dispatch that is not expected.
                                                        ``DUPLICATED``: one over its expected multiplicity.
                                                        ``REORDERED``: one that is not at its expected place.
                                  ``expected[j]``       ``REMOVED``: an expected dispatch the stream lacks.
    ============================  ======================  ===================================================

A record is refused before its stream is read: ``RUNTIME_TRACE_SHAPE`` and
``LIVE_PATH_REFUSED`` alone, then ``RUNTIME_TRACE_EXIT``, ``RUNTIME_TRACE_DIGEST``
and ``RUNTIME_TRACE_BINDING`` together. The reconciliation refuses
``COUNT``, then each dispatch that is unknown or over its multiplicity and
each expected dispatch that is lacking; it compares places only when those
agree. Torn and surplus frames and payloads over their encoded limit refuse
as the C5 framing rule requires [CITED: REA architecture v5, section 3.2.6, C5 row].
That rule also rejects swapped frames; here a swapped whole frame is no
framing failure, because a frame carries no position: it refuses under
``RUNTIME_TRACE_DISPATCHES``, so the byte reader never names a dispatch
that is only missing, repeated, reordered or unknown.
"""

from hashlib import sha256
import re
import zlib

__all__ = ["BINDING", "BOUND", "CAPTURE_KEYS", "DEFECTS", "DIGEST", "DISPATCH", "DISPATCHES", "EXIT", "FORMAT",
           "FRAME", "HEADER", "LIMIT", "LIVE", "MAGIC", "PATH_LIMIT", "REASONS", "SCOPE", "SHAPE", "TERMINAL",
           "capture", "read_trace", "verify_trace"]

FORMAT = "re.runtime_trace/v1"
SCOPE = "offline_fixture"
SHAPE = "RUNTIME_TRACE_SHAPE"
LIVE = "LIVE_PATH_REFUSED"
EXIT = "RUNTIME_TRACE_EXIT"
DIGEST = "RUNTIME_TRACE_DIGEST"
BINDING = "RUNTIME_TRACE_BINDING"
FRAME = "RUNTIME_TRACE_FRAME"
DISPATCHES = "RUNTIME_TRACE_DISPATCHES"
# Every reason a verdict can carry, in the order the stages refuse.
REASONS = (SHAPE, LIVE, EXIT, DIGEST, BINDING, FRAME, DISPATCHES)
# The defects each code's findings name.
DEFECTS = {
    SHAPE: ("KEYS", "FIELD"),
    LIVE: ("SCOPE", "LIVE_CAPTURE"),
    EXIT: ("TRACER_EXIT",),
    DIGEST: ("RAW_DIGEST",),
    BINDING: ("RUN_BINDING",),
    FRAME: ("HEADER", "ANCHOR", "KIND", "LIMIT", "TORN", "CHECKSUM", "SEQUENCE", "BODY", "TERMINAL"),
    DISPATCHES: ("COUNT", "REMOVED", "DUPLICATED", "UNKNOWN", "REORDERED"),
}

CAPTURE_KEYS = frozenset({"scope", "tree", "run_id", "report_sha256", "tracer_exit", "raw_sha256", "raw"})
# What a capture must name as the bound run does.
BOUND = ("tree", "run_id", "report_sha256")

MAGIC = b"RTF1"
HEADER, DISPATCH, TERMINAL = 1, 2, 3
_KINDS = frozenset((HEADER, DISPATCH, TERMINAL))
_FORMAT = FORMAT.encode("ascii")
_HEAD = len(MAGIC) + 1 + 4
_SUM = 4
LIMIT = 1 << 20
PATH_LIMIT = 4096

_TREE = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class _Findings:
    def __init__(self):
        self.items = []

    def refuse(self, code, path, defect):
        self.items.append({"code": code, "path": path, "defect": defect})


def _hex(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _text(value):
    return type(value) is str and value != ""


# Each field of a capture and the one form the reader admits.
_FIELDS = (
    ("scope", lambda value: type(value) is str),
    ("tree", lambda value: _hex(value, _TREE)),
    ("run_id", _text),
    ("report_sha256", lambda value: _hex(value, _SHA256)),
    ("tracer_exit", lambda value: type(value) is int),
    ("raw_sha256", lambda value: _hex(value, _SHA256)),
    ("raw", lambda value: type(value) is bytes),
)


def _verdict(findings, dispatches):
    return {"status": "HOLD" if findings.items else "OK",
            "reasons": list(dict.fromkeys(item["code"] for item in findings.items)),
            "findings": findings.items, "dispatches": dispatches}


def capture(*arguments, **options):
    """Refuse the live capture path. No tracer is started and nothing is observed.

    A measured capture is AUSENTE: whatever is asked for, the refusal is the
    only result.
    """
    findings = _Findings()
    findings.refuse(LIVE, "capture", "LIVE_CAPTURE")
    return _verdict(findings, None)


def read_trace(raw):
    """Return the verdict of one tracer stream given as bytes.

    Only ``RUNTIME_TRACE_FRAME`` refuses here. ``dispatches`` is the ordered
    identity list once the stream frames whole, and None otherwise.
    """
    if type(raw) is not bytes:
        raise TypeError("trace must be bytes")
    findings = _Findings()
    findings.items, dispatches, _ = _read(raw)
    return _verdict(findings, dispatches)


def verify_trace(record, *, binding, expected):
    """Return the verdict of one retained capture record against its run and the expected dispatches.

    ``binding`` is a built-in ``dict`` holding the bound run's ``tree``,
    ``run_id`` and ``report_sha256``; its other keys are ignored. Any other
    mapping is not admitted, a read-only proxy or a ``dict`` subclass among
    them: pass ``dict(binding)``. ``expected`` is the ordered dispatch list
    authored independently of the tracer, each dispatch being the pair
    ``(pathname bytes, argv bytes)``. A binding or a list not of that form
    is the caller's error and raises ``ValueError``.
    """
    wanted, pin = _expected(expected), _binding(binding)
    findings = _Findings()
    dispatches = None
    if _capture(record, findings):
        if record["scope"] != SCOPE:
            # A declared live pass refuses and is never read as one.
            findings.refuse(LIVE, "scope", "SCOPE")
        else:
            if record["tracer_exit"]:
                findings.refuse(EXIT, "tracer_exit", "TRACER_EXIT")
            if sha256(record["raw"]).hexdigest() != record["raw_sha256"]:
                findings.refuse(DIGEST, "raw_sha256", "RAW_DIGEST")
            for name in BOUND:
                if record[name] != pin[name]:
                    findings.refuse(BINDING, name, "RUN_BINDING")
            if not findings.items:
                refused, dispatches, count = _read(record["raw"])
                findings.items = refused
                if not refused:
                    _reconcile(dispatches, wanted, count, findings)
    return _verdict(findings, dispatches)


def _capture(record, findings):
    """Refuse a record that is not one closed capture of the right forms; return whether it is one."""
    if type(record) is not dict or record.keys() != CAPTURE_KEYS:
        findings.refuse(SHAPE, "", "KEYS")
        return False
    for name, admitted in _FIELDS:
        if not admitted(record[name]):
            findings.refuse(SHAPE, name, "FIELD")
    return not findings.items


def _binding(binding):
    """The run's identity the capture must name: one built-in dict. A malformed pin is the caller's error."""
    if (type(binding) is not dict or not frozenset(BOUND) <= binding.keys()
            or not _hex(binding["tree"], _TREE) or not _text(binding["run_id"])
            or not _hex(binding["report_sha256"], _SHA256)):
        raise ValueError("binding must be a dict carrying a 40-hex tree, a run_id and a 64-hex report_sha256")
    return {name: binding[name] for name in BOUND}


def _expected(expected):
    """The independently authored dispatch list as ``(pathname, argv)`` byte identities.

    Text is not an identity: the expected pathname and arguments are the
    bytes the dispatches must equal.
    """
    if type(expected) not in (list, tuple):
        raise ValueError("expected must be a list of dispatch identities")
    identities = []
    for identity in expected:
        if (type(identity) not in (list, tuple) or len(identity) != 2 or type(identity[0]) is not bytes
                or type(identity[1]) not in (list, tuple) or not identity[1]
                or not all(type(argument) is bytes for argument in identity[1])):
            raise ValueError("each expected dispatch is (pathname bytes, argv bytes)")
        identities.append((identity[0], tuple(identity[1])))
    return identities


def _read(raw):
    """Split a stream into whole frames.

    Return its findings, the ordered dispatch identities and the terminal's
    count; the last two are None unless the stream frames whole.
    """
    findings = _Findings()
    dispatches, count = [], None
    offset, opened, closed = 0, False, False
    while offset < len(raw):
        # Every refusal names the offset of the frame that carries it.
        first = offset == 0
        if len(raw) - offset < _HEAD:
            _refuse(findings, "HEADER" if first else "TORN", offset)
            break
        if raw[offset:offset + len(MAGIC)] != MAGIC:
            _refuse(findings, "HEADER" if first else "ANCHOR", offset)
            break
        kind = raw[offset + 4]
        length = int.from_bytes(raw[offset + 5:offset + _HEAD], "big")
        if kind not in _KINDS:
            _refuse(findings, "HEADER" if first else "KIND", offset)
            break
        if length > LIMIT:
            _refuse(findings, "LIMIT", offset)
            break
        end = offset + _HEAD + length
        if len(raw) < end + _SUM:
            _refuse(findings, "TORN", offset)
            break
        payload = raw[offset + _HEAD:end]
        if zlib.crc32(raw[offset + 4:end]) != int.from_bytes(raw[end:end + _SUM], "big"):
            _refuse(findings, "CHECKSUM", offset)
            break
        if closed or (opened and kind == HEADER):
            _refuse(findings, "SEQUENCE", offset)
            break
        if not opened:
            if kind != HEADER or payload != _FORMAT:
                _refuse(findings, "HEADER", offset)
                break
            opened = True
        elif kind == DISPATCH:
            dispatch = _dispatch(payload)
            if dispatch is None:
                _refuse(findings, "BODY", offset)
                break
            dispatches.append(dispatch)
        elif len(payload) != 4:
            _refuse(findings, "TERMINAL", offset)
            break
        else:
            count, closed = int.from_bytes(payload, "big"), True
        offset = end + _SUM
    if not findings.items and not closed:
        # An empty stream, or one that stops without its terminal.
        _refuse(findings, "TERMINAL", len(raw))
    whole = not findings.items
    return findings.items, dispatches if whole else None, count if whole else None


def _refuse(findings, defect, offset):
    findings.refuse(FRAME, f"raw[{offset}]", defect)


def _dispatch(payload):
    """The ``(pathname, argv)`` identity of one dispatch body, or None when the body is not whole."""
    if len(payload) < 4:
        return None
    size = int.from_bytes(payload[0:2], "big")
    pathname = payload[2:2 + size]
    if not 0 < size <= PATH_LIMIT or len(pathname) != size or b"\0" in pathname:
        return None
    at = 2 + size
    if len(payload) < at + 2:
        return None
    count = int.from_bytes(payload[at:at + 2], "big")
    at += 2
    if not count:
        return None
    arguments = []
    for _ in range(count):
        if len(payload) < at + 2:
            return None
        size = int.from_bytes(payload[at:at + 2], "big")
        at += 2
        argument = payload[at:at + size]
        if len(argument) != size or b"\0" in argument:
            return None
        arguments.append(argument)
        at += size
    return (pathname, tuple(arguments)) if at == len(payload) else None


def _reconcile(dispatches, expected, count, findings):
    """The dispatches read are the expected list: each as often as expected, in order, as many as were emitted.

    A dispatch that is not expected, or beyond its expected multiplicity, is
    refused where it was read; an expected dispatch the stream lacks is
    refused where it was expected. Places are compared only when the two
    lists hold the same dispatches.
    """
    if count != len(dispatches):
        findings.refuse(DISPATCHES, "terminal", "COUNT")
    seats = {}
    for index, identity in enumerate(expected):
        seats.setdefault(identity, []).append(index)
    for index, identity in enumerate(dispatches):
        if seats.get(identity):
            seats[identity].pop(0)
        else:
            findings.refuse(DISPATCHES, f"dispatches[{index}]",
                            "DUPLICATED" if identity in seats else "UNKNOWN")
    lacking = [index for indices in seats.values() for index in indices]
    for index in sorted(lacking):
        findings.refuse(DISPATCHES, f"expected[{index}]", "REMOVED")
    if not findings.items:
        for index, (read, wanted) in enumerate(zip(dispatches, expected)):
            if read != wanted:
                findings.refuse(DISPATCHES, f"dispatches[{index}]", "REORDERED")
