#!/usr/bin/env python3
"""Drive one Scaler B6 managed-program edit against the dedicated Tools service.

--check is read-only and sends no Tools request. --config runs one idempotent
desk transaction: grant, claim, a fenced desk launch, one vision observation,
one protected send, an independent saved-byte readback and a Tools-signed debit.
Every attempt writes one START and at most one END to LIVE_LINES under the
resource of its desk, and every refusal names a reason, a retry delay and a
next command. The attempt stays open, with no END, until Tools signs its release.
Every live report tracks delivery, effect and goal separately, measures the two
budgets of the installed route (request to verified goal, stop to signed debit)
and counts the operator touches, which are 0 because a terminal or an operator
display refuses the run. The desk binding is needed to launch, not to ask Tools
for the desk: an unbound driver writes its START, sends the grant and stops
without claiming, so the answer of the served Tools is on record.

The private owner configuration pins the dedicated socket, the journal root,
the Tools signer, the witness key, the desk profile, the managed program, the
saved document and the Tools custody roots, plus the desk binding when one is
provisioned. The Tools wire protocol, signatures and schemas are the pinned
revision's; the managed program is the mw_run CLI of this repository.
"""

import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
from types import ModuleType


UNIT = "vp-fcbootl-next"
TOOLS_REVISION = "795f65f806a44441dcdd8b9c954eab4ddbb13c8a"
MAX_LEDGER_RECORD_BYTES = 64 * 1024
MAX_LEDGER_SKIP_BYTES = 16 * MAX_LEDGER_RECORD_BYTES
LIVE_SLOT_SECONDS = 2 * 60 * 60
READY_GRACE_SECONDS = 120
FRONT = "MAIN"
WHAT = "B6-G06"
# LIVE_LINES rule v2: these resources admit no other front while they are held.
EXCLUSIVE_RESOURCES = ("host-quiet",)
LOCAL_ID = "local-user"
MAX_FRAME = 256 * 1024
MAX_DOCUMENT_BYTES = 64 * 1024
EXCHANGE_TIMEOUT = 5
SEND_TIMEOUT_MS = 10_000
PROGRAM_GRACE_SECONDS = 30
BINDING = ("host_id", "boot_id", "slot_id", "lease_id", "epoch", "attempt_id")
RELEASE_BINDING = (*BINDING, "backend", "profile_sha256")
GRANT_BINDING = ("host_id", "boot_id", "principal_id", "backend", "profile_sha256")
SIGNING_CONTEXT = b"viewpoint.fc.v1\n"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}")
SHA256 = re.compile(r"[0-9a-f]{64}")
DECIMAL = re.compile(r"(0|[1-9][0-9]{0,19})")
RUN_ID = re.compile(r"[0-9a-f]{32}")
MARKER = re.compile(rb"B6-[0-9a-f]{32}")
DELIVERED = ("PROGRAM_BOUNDED_ACTIONS_VERIFIED", "PROGRAM_TEXT_UNCERTIFIED_NOT_READABLE")
SCOPE = ["systemd-run", "--user", "--scope", "--slice=newton-ia.slice", "-p", "MemoryHigh=6G",
         "-p", "MemoryMax=8G", "env", "-u", "DISPLAY", "-u", "WAYLAND_DISPLAY", "taskset", "-c", "0-15"]
# Tools names the retry of each refusal in next_action; these are its transient codes.
TOOLS_RETRY = {"SERVER_BUSY": 1, "OUTCOME_UNKNOWN": 1, "GRANT_UNAVAILABLE": 5, "FCBOOTL_UNAVAILABLE": 5,
               "CAPACITY_BELOW_FLOOR": 30, "PSI_PRESSURE_EXCEEDED": 30,
               "TELEMETRY_MISSING_OR_INVALID": 30, "NOT_FENCEABLE": 30}
TOOLS_REASONS = {
    "OWNERSHIP_REFUSED": "Tools refused the request: this service has no desk authority for the profile.",
    "CAPACITY_BELOW_FLOOR": "Tools holds the host memory floor above this desk.",
    "PSI_PRESSURE_EXCEEDED": "Tools measured host pressure above its policy.",
    "TELEMETRY_MISSING_OR_INVALID": "Tools could not sample current host telemetry.",
    "SERVER_BUSY": "Tools is serving its connection limit.",
    "GRANT_UNAVAILABLE": "Tools could not issue a grant from its ledger.",
    "WITNESS_INVALID": "Tools does not hold the witness key that signed this closure.",
    "CUSTODY_UNPROVED": "Tools holds the desk because the signed closure is not proved.",
    "NOT_FENCEABLE": "Tools keeps the unclaimed reservation until its lease expires.",
}
REASONS = {
    "FCBOOTL_NEXT_NOT_READY": "The Tools socket is absent or its user service is not active.",
    "FCBOOTL_NEXT_UNAVAILABLE": "The Tools service state could not be verified.",
    "FCBOOTL_NEXT_SOCKET_UNSAFE": "The Tools socket must be a canonical, same-user mode 0600 socket.",
    "FCBOOTL_NEXT_READY_UNWITNESSED": "LIVE_LINES has no Tools READY record for the active service invocation.",
    "FCBOOTL_NEXT_READY_STALE": "LIVE_LINES holds only a Tools READY record of an earlier service invocation.",
    "FCBOOTL_NEXT_READY_FAILED": "Tools published READY with a failing result for the active service invocation.",
    "FCBOOTL_NEXT_PIN_MISMATCH": "The Tools READY record names an absent or different revision pin.",
    "FCBOOTL_NEXT_CHANGED": "The Tools invocation or socket changed during preflight.",
    "LIVE_LINES_BUSY": "A live writer holds the ledger lock.",
    "LIVE_LINES_UNAVAILABLE": "A canonical, same-user LIVE_LINES file is required.",
    "LIVE_SLOT_BUSY": "Another front holds an open live run on this desk resource inside the two-hour window.",
    "QEMU_DESK_LIFECYCLE_UNBOUND": "No desk binding is provisioned: nothing can launch a fenced desk.",
    "OPERATOR_CHANNEL_OPEN": "The live transaction runs unattended, with no terminal or operator display.",
    "DESK_BINDING_PIN_MISMATCH": "The provisioned desk binding differs from its pinned digest.",
    "PROGRAM_PIN_MISMATCH": "The managed program differs from its pinned digest.",
    "DESK_PROFILE_PIN_MISMATCH": "The desk profile differs from its pinned digest.",
    "OUTCOME_UNKNOWN": "The Tools outcome is unknown; the same journaled request is replayed.",
    "TOOLS_GRANT_UNVERIFIED": "The Tools grant is not signed by the pinned Tools signer.",
    "TOOLS_RECEIPT_UNVERIFIED": "The Tools release receipt is not signed by the pinned Tools signer.",
    "DESK_UNLAUNCHABLE": "The desk binding could not launch the desk; nothing was dispatched.",
    "DESK_LAUNCH_EXPIRED": "The desk lease expired with a dispatch of this attempt unsettled; nothing further can launch.",
    "DESK_LAUNCH_UNKNOWN": "The desk dispatch outcome is unknown; the binding is asked again.",
    "DESK_CLOSURE_UNPROVED": "A desk member, scope, endpoint or overlay is still present.",
    "DESK_RESERVATION_HELD": "Tools still charges the desk reservation.",
    "DOCUMENT_UNCLEAN": "The saved document already holds the marker of another attempt.",
    "MARKER_ABSENT": "The program reported the send, but the saved bytes do not hold the marker.",
    "EDIT_NOT_DELIVERED": "The protected send was not delivered and the saved bytes are unchanged.",
    "MARKER_DUPLICATED": "The saved bytes hold the marker or a foreign marker more than once.",
    "EDIT_FRAME_TABLE_MISMATCH": "The observation frame and its element table disagree.",
    "OBSERVATION_REFUSED": "The managed program did not return a vision observation.",
    "DOCUMENT_UNSUPPORTED": "The saved document is not a regular file of at most 64 KiB.",
    "B6_CONFIG_INVALID": "The owner configuration is incomplete or unsafe.",
    "B6_INPUT_UNSAFE": "A provisioned input is not a single-link file of this user.",
    "B6_INPUT_UNAVAILABLE": "A provisioned input could not be read.",
    "B6_RUNTIME_MISSING": "The live transaction needs the cryptography package.",
    "B6_OWNER_BUSY": "Another Scaler B6 driver holds the owner lock.",
    "B6_ATTEMPT_OPEN": "An earlier attempt is still open and must settle first.",
    "B6_JOURNAL_CONFLICT": "The attempt journal already holds a different record for a stage.",
    "B6_RUN_INVALID": "The attempt ID must be 32 lowercase hexadecimal digits.",
    "B6_MODE_REQUIRED": "Select --check or --config.",
    "B6_DRIVER_FAULT": "A structured step of the Scaler B6 driver failed.",
}

# The reader is a separate isolated interpreter: it shares no handle, frame or
# program receipt with the driver or the managed program.
READER = (
    "import base64,os,stat,sys\n"
    "try:\n"
    "    fd=os.open(sys.argv[1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)\n"
    "except FileNotFoundError:\n"
    "    print('{\"outcome\":\"absent\"}');sys.exit(0)\n"
    "info=os.fstat(fd)\n"
    "if not stat.S_ISREG(info.st_mode) or info.st_size>int(sys.argv[2]):\n"
    "    print('{\"outcome\":\"unsupported\"}');sys.exit(0)\n"
    "data=b''\n"
    "while len(data)<=int(sys.argv[2]):\n"
    "    chunk=os.read(fd,65536)\n"
    "    if not chunk:\n"
    "        break\n"
    "    data+=chunk\n"
    "print('{\"outcome\":\"present\",\"data\":\"'+base64.b64encode(data).decode('ascii')+'\"}')\n"
)


class Refusal(Exception):
    def __init__(self, code, reason=None, retry_after=None, *, stage=None, pending=False, **details):
        super().__init__(reason or REASONS.get(code, code))
        self.code = code
        self.retry_after = retry_after
        self.stage = stage
        # A pending refusal leaves the attempt open: Tools may still charge the desk.
        self.pending = pending
        self.details = details


class OutcomeUnknown(Exception):
    def __init__(self, op, transaction_id):
        super().__init__(op)
        self.op = op
        self.transaction_id = transaction_id


def unique_object(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate JSON key")
    return record


def invalid_constant(_):
    raise ValueError("non-JSON constant")


def canonical(value):
    """RFC 8785 for the FC wire domain, which has no floating point numbers."""
    if value is None:
        return b"null"
    if value is True:
        return b"true"
    if value is False:
        return b"false"
    if type(value) is int:
        return str(value).encode("ascii")
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).encode("utf-8")
    if isinstance(value, list):
        return b"[" + b",".join(map(canonical, value)) + b"]"
    if isinstance(value, dict):
        # Object keys sort by UTF-16 code unit, as ECMAScript orders them.
        keys = sorted(value, key=lambda key: key.encode("utf-16-be"))
        return b"{" + b",".join(canonical(key) + b":" + canonical(value[key]) for key in keys) + b"}"
    raise ValueError("value is outside the FC wire domain")


def decode(raw):
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object, parse_constant=invalid_constant)
    canonical(value)
    return value


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def selected(value, fields):
    return {key: value[key] for key in fields}


def decimal(value):
    return isinstance(value, str) and DECIMAL.fullmatch(value) is not None


def signing_bytes(record):
    signer = {key: value for key, value in record["signer"].items() if key != "sig"}
    return SIGNING_CONTEXT + canonical({**record, "signer": signer})


def encode(signature):
    return base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")


def monotonic_ns():
    return time.monotonic_ns()


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()


def next_socket():
    return Path(f"/run/user/{os.geteuid()}/viewpoint-tools/{UNIT.removeprefix('vp-')}.sock")


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def private_read(path, limit, *, public=False):
    """Read one single-link file of this user that other users cannot write.

    A fault here is pending: a journal that cannot be read says nothing about
    the Tools charge, so it never ends an attempt.
    """
    path = Path(path)
    try:
        source = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb", buffering=0)
    except OSError as error:
        raise Refusal("B6_INPUT_UNAVAILABLE", f"{path.name} could not be opened.", pending=True) from error
    with source as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & (0o022 if public else 0o077)
                or info.st_uid != os.geteuid() or not 0 < info.st_size <= limit):
            raise Refusal("B6_INPUT_UNSAFE", f"{path.name} is not a single-link file of this user.",
                          pending=True)
        data = b""
        while len(data) <= limit:
            chunk = stream.read(min(65536, limit + 1 - len(data)))
            if not chunk:
                break
            data += chunk
        if len(data) != info.st_size or os.fstat(stream.fileno()).st_ctime_ns != info.st_ctime_ns:
            raise Refusal("B6_INPUT_UNSAFE", f"{path.name} changed while it was read.", pending=True)
        return data


def read_optional(path):
    return decode(private_read(path, MAX_FRAME)) if os.path.lexists(path) else None


def write_once(path, value, *, replace=False):
    """Persist one canonical record; a record already present must be identical."""
    path = Path(path)
    payload = canonical(value) + b"\n"
    if os.path.lexists(path) and not replace and private_read(path, MAX_FRAME) != payload:
        raise Refusal("B6_JOURNAL_CONFLICT", f"{path.name} already holds a different record.", pending=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
            if replace:
                os.replace(temporary, path)
            else:
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    if private_read(path, MAX_FRAME) != payload:
                        raise Refusal("B6_JOURNAL_CONFLICT",
                                      f"{path.name} already holds a different record.", pending=True)
            sync_directory(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def check_service(endpoint):
    try:
        info = endpoint.lstat()
        if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or endpoint.resolve(strict=True) != endpoint):
            raise Refusal("FCBOOTL_NEXT_SOCKET_UNSAFE",
                          "The Tools socket must be a canonical, same-user mode 0600 socket.")
    except FileNotFoundError as error:
        raise Refusal("FCBOOTL_NEXT_NOT_READY", f"The Tools socket is absent at {endpoint}.", 1) from error
    except (OSError, RuntimeError) as error:
        raise Refusal("FCBOOTL_NEXT_UNAVAILABLE", "The Tools socket could not be inspected.") from error
    try:
        result = subprocess.run(
            ["/usr/bin/systemctl", "--user", "show", "--property=LoadState", "--property=ActiveState",
             "--property=MainPID", "--property=InvocationID", "--property=ActiveEnterTimestampMonotonic",
             f"{UNIT}.service"],
            capture_output=True, text=True, timeout=5, check=True,
        )
        state = dict(line.split("=", 1) for line in result.stdout.splitlines())
        pid = int(state["MainPID"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        raise Refusal("FCBOOTL_NEXT_UNAVAILABLE", "The user service state could not be verified.") from error
    if state.get("LoadState") != "loaded" or state.get("ActiveState") != "active" or pid <= 1:
        raise Refusal("FCBOOTL_NEXT_NOT_READY", f"The user service {UNIT}.service is not active.", 1)
    invocation = state.get("InvocationID", "")
    if re.fullmatch(r"[0-9a-f]{32}", invocation) is None or invocation == "0" * 32:
        raise Refusal("FCBOOTL_NEXT_READY_UNWITNESSED", "The active Tools invocation cannot be verified.", 1)
    try:
        # systemd reports CLOCK_MONOTONIC microseconds: the clock of time.monotonic().
        started = int(state["ActiveEnterTimestampMonotonic"]) / 1e6
        if not 0 <= started <= time.monotonic():
            raise ValueError("service start is outside the monotonic clock")
    except (ValueError, KeyError) as error:
        raise Refusal("FCBOOTL_NEXT_UNAVAILABLE", "The user service start time could not be verified.") from error
    return invocation, (pid, info.st_dev, info.st_ino, info.st_ctime_ns), started


def timestamp(row):
    try:
        return datetime.fromisoformat(row["at"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def parse_ledger(stream):
    """Yield (record number, row); row is None for a record that failed to parse."""
    number = 0
    while True:
        raw = stream.readline(MAX_LEDGER_RECORD_BYTES + 1)
        if not raw:
            return
        number += 1
        if len(raw) > MAX_LEDGER_RECORD_BYTES or not raw.endswith(b"\n"):
            skipped = len(raw)
            # Consume the rest of the record without holding it in memory.
            while not raw.endswith(b"\n"):
                raw = stream.readline(MAX_LEDGER_RECORD_BYTES)
                skipped += len(raw)
                if not raw or skipped > MAX_LEDGER_SKIP_BYTES:
                    break
            yield number, None
            continue
        try:
            row = json.loads(raw, object_pairs_hook=unique_object)
            if not isinstance(row, dict):
                raise ValueError("ledger record is not a JSON object")
        except (ValueError, RecursionError):
            row = None
        yield number, row


@contextmanager
def ledger_open(path, exclusive):
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path:
            raise ValueError("noncanonical ledger path")
        flags = os.O_RDWR | os.O_APPEND if exclusive else os.O_RDONLY
        mode = "r+b" if exclusive else "rb"
        with os.fdopen(os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK), mode, buffering=0) as ledger:
            info = os.fstat(ledger.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1:
                raise ValueError("unsafe ledger file")
            fcntl.flock(ledger, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            yield ledger
    except BlockingIOError as error:
        raise Refusal("LIVE_LINES_BUSY", "A live writer holds the ledger lock.", 1) from error
    except (OSError, ValueError, RuntimeError) as error:
        raise Refusal("LIVE_LINES_UNAVAILABLE", "A canonical, same-user LIVE_LINES file is required.") from error


def ledger_rows(path):
    with ledger_open(path, False) as ledger:
        return list(parse_ledger(ledger))


def tolerate(rows):
    """Refuse a malformed record only where it can still hide an open START.

    LIVE_LINES is append-only, so a later dated record proves a malformed one
    older than the live slot window.
    """
    now = time.time()
    anchor = max((number for number, row in rows
                  if row is not None and (at := timestamp(row)) is not None and at <= now - LIVE_SLOT_SECONDS),
                 default=0)
    stale = [number for number, row in rows if row is None and number > anchor]
    if stale:
        raise Refusal("LIVE_LINES_INVALID", f"LIVE_LINES record {stale[0]} is invalid.")


def ready_facts(row, name):
    """The values a Tools READY row gives to one fact, as a field or as a note token.

    The first publisher writes note tokens (socket=, unit=, pin=); the second
    instance publishes the same facts as fields (socket, unit, revision).
    """
    note = row.get("note")
    tokens = [] if not isinstance(note, str) else [token[len(name) + 1:]
                                                   for token in note.split() if token.startswith(f"{name}=")]
    return [*tokens, *([row[name]] if name in row else [])]


def readiness(rows, endpoint, invocation, started, age):
    """Classify the Tools READY records of this socket and unit."""
    stale = failed = mismatch = False
    for _, row in rows:
        if row is None or row.get("front") != "Tools" or row.get("event") != "READY":
            continue
        if (ready_facts(row, "socket") != [endpoint] or ready_facts(row, "unit") != [UNIT]
                or not isinstance(row.get("note", ""), str)):
            continue
        if ready_facts(row, "pin") + ready_facts(row, "revision") != [TOOLS_REVISION]:
            mismatch = True
            continue
        marks = ready_facts(row, "invocation_id")
        at = timestamp(row)
        if len(marks) > 1:
            continue
        if marks and marks != [invocation]:
            stale = True
            continue
        if not marks:
            # A publisher that writes no invocation ID can only have recorded
            # an earlier invocation: by predating the start of this one.
            if at is None:
                continue
            if at < math.floor(started):
                stale = True
                continue
        if "rc" in row and (type(row["rc"]) is not int or row["rc"] != 0):
            failed = True
            continue
        return None, None
    if mismatch:
        # A different revision pin never clears by waiting.
        return "FCBOOTL_NEXT_PIN_MISMATCH", None
    if failed:
        return "FCBOOTL_NEXT_READY_FAILED", None
    # READY may still land while a young invocation is starting up.
    return ("FCBOOTL_NEXT_READY_STALE" if stale else "FCBOOTL_NEXT_READY_UNWITNESSED",
            None if age > READY_GRACE_SECONDS else 1)


def in_force(new, stored, now):
    """Whether START `new` is the hold in force over an earlier `stored` START."""
    if stored is None:
        return True
    fresh, earlier = timestamp(new), timestamp(stored)
    if earlier is not None and earlier <= now - LIVE_SLOT_SECONDS:
        return True
    return fresh is not None and earlier is not None and fresh >= earlier


def open_runs(rows, now, resources=None):
    """Open live runs inside the window, on the given resources or on any of them.

    LIVE_LINES rule v2: a front waits only on lines with its own resource value,
    never on the whole file, and a line without a resource never gates.
    """
    held = {}
    for _, row in rows:
        if row is None or not isinstance(row.get("resource"), str):
            continue
        if resources is not None and row["resource"] not in resources:
            continue
        # A row that names its run badly still holds its resource.
        front, what = (value if isinstance(value, str) else None for value in (row.get("front"), row.get("what")))
        run = next((row[key] for key in ("run_id", "run") if isinstance(row.get(key), str)), None)
        key = (row["resource"], front, what, run)
        if row.get("event") == "START":
            # An older line of the same hold never hides the line now in force.
            if in_force(row, held.get(key), now):
                held[key] = row
        elif row.get("event") == "END":
            held.pop(key, None)
    return [{"front": key[1], "what": key[2], "resource": row["resource"], "run": key[3]}
            for key, row in held.items()
            if (at := timestamp(row)) is None or at > now - LIVE_SLOT_SECONDS]


def live_slot(rows, now, resource, run):
    """The live runs that hold this desk or an exclusive window, and the caller's own among them."""
    runs = open_runs(rows, now, (resource, *EXCLUSIVE_RESOURCES))
    return runs, [item for item in runs
                  if (item["front"], item["what"], item["resource"]) == (FRONT, WHAT, resource)
                  and item["run"] == run]


def preflight(ledger):
    """Read-only readiness of the dedicated Tools service; sends no Tools request."""
    endpoint = next_socket()
    invocation, identity, started = check_service(endpoint)
    rows = ledger_rows(ledger)
    tolerate(rows)
    age = time.monotonic() - started
    started_wall = time.time() - age
    code, retry = readiness(rows, str(endpoint), invocation, started_wall, age)
    if code:
        raise Refusal(code, None, retry)
    if check_service(endpoint)[:2] != (invocation, identity):
        raise Refusal("FCBOOTL_NEXT_CHANGED", "The Tools invocation or socket changed during preflight.", 1)
    return endpoint, invocation, rows


class Keys:
    """The pinned Tools signer and the Ed25519 witness key of this owner."""

    def __init__(self, config):
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PrivateKey, Ed25519PublicKey,
            )
        except ImportError as error:
            raise Refusal("B6_RUNTIME_MISSING") from error
        try:
            tools, main = config["tools_signer"], config["main_signer"]
            public = serialization.load_pem_public_key(private_read(tools["key_path"], MAX_FRAME, public=True))
            private = serialization.load_pem_private_key(private_read(main["key_path"], MAX_FRAME), password=None)
        except (ValueError, TypeError, IndexError) as error:
            raise Refusal("B6_INPUT_UNSAFE", "The signer pins must be Ed25519 PEM files.") from error
        if not isinstance(public, Ed25519PublicKey) or not isinstance(private, Ed25519PrivateKey):
            raise Refusal("B6_INPUT_UNSAFE", "The signer pins must be Ed25519 PEM files.")
        self.invalid = InvalidSignature
        self.tools = public, (tools["iss"], tools["kid"])
        self.main = private, (main["iss"], main["kid"])

    def sign(self, value):
        key, (issuer, kid) = self.main
        record = {**value, "signer": {"iss": issuer, "kid": kid, "alg": "Ed25519"}}
        record["signer"]["sig"] = encode(key.sign(signing_bytes(record)))
        return record

    def verifies(self, record, which):
        public, (issuer, kid) = getattr(self, which)
        signer = record.get("signer") if isinstance(record, dict) else None
        if not isinstance(signer, dict) or (signer.get("iss"), signer.get("kid"), signer.get("alg")) != (
                issuer, kid, "Ed25519"):
            return False
        try:
            encoded = signer["sig"].encode("ascii")
            signature = base64.urlsafe_b64decode(encoded + b"==")
            if encode(signature).encode("ascii") != encoded:
                return False
            public.verify(signature, signing_bytes(record))
        except (self.invalid, ValueError, TypeError, KeyError, AttributeError):
            return False
        return True


class Tools:
    """Same-user client of the pinned FC-BOOT-L socket protocol."""

    def __init__(self, endpoint):
        self.endpoint = endpoint

    def call(self, op, body, transaction_id):
        frame = canonical({"op": op, "body": body, "transaction_id": transaction_id}) + b"\n"
        if len(frame) > MAX_FRAME:
            raise Refusal("INVALID_REQUEST", "The Tools request exceeds the frame limit.", stage=f"desk_{op}")
        try:
            info = self.endpoint.lstat()
            unsafe = (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid()
                      or stat.S_IMODE(info.st_mode) != 0o600)
        except OSError as error:
            raise Refusal("FCBOOTL_NEXT_NOT_READY", "The Tools socket could not be inspected.", 1,
                          stage=f"desk_{op}") from error
        if unsafe:
            raise Refusal("FCBOOTL_NEXT_SOCKET_UNSAFE", stage=f"desk_{op}")
        sent = False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
                channel.settimeout(EXCHANGE_TIMEOUT)
                channel.connect(str(self.endpoint))
                _, uid, _ = struct.unpack("iII", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != os.geteuid():
                    raise Refusal("FCBOOTL_NEXT_SOCKET_UNSAFE", "The Tools service runs as another user.",
                                  stage=f"desk_{op}")
                sent = True
                channel.sendall(frame)
                data = bytearray()
                while len(data) <= MAX_FRAME and not data.endswith(b"\n"):
                    chunk = channel.recv(min(8192, MAX_FRAME + 2 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
        except Refusal:
            raise
        except OSError as error:
            if sent:
                raise OutcomeUnknown(op, transaction_id) from error
            raise Refusal("FCBOOTL_NEXT_NOT_READY", "The Tools service could not be reached.", 1,
                          stage=f"desk_{op}") from error
        try:
            if b"\n" in data[:-1] or not data.endswith(b"\n"):
                raise ValueError("invalid Tools reply frame")
            reply = decode(bytes(data[:-1]))
        except (ValueError, UnicodeDecodeError, RecursionError) as error:
            raise OutcomeUnknown(op, transaction_id) from error
        if reply == {"outcome": "unknown", "code": "OUTCOME_UNKNOWN", "transaction_id": transaction_id}:
            raise OutcomeUnknown(op, transaction_id)
        return reply


def exchange(tools, request):
    try:
        return tools.call(request["op"], request["body"], request["transaction_id"])
    except OutcomeUnknown as error:
        raise Refusal("OUTCOME_UNKNOWN", None, 1, stage=f"desk_{request['op']}", pending=True,
                      transaction_id=request["transaction_id"]) from error


def tools_refusal(reply, op):
    code = reply.get("code")
    retry = TOOLS_RETRY.get(code)
    action = reply.get("next_action")
    if isinstance(action, dict) and action.get("retryable") is False:
        retry = None
    # Tools records a desk refusal under a receipt; its next action names the read.
    reference = reply.get("receipt_ref")
    details = {key: value for key, value in (
        ("tools_attempt_id", reply.get("attempt_id")),
        ("tools_receipt_ref", reference if isinstance(reference, dict) else None),
        ("tools_next_action", action.get("command") if isinstance(action, dict) else None)) if value is not None}
    return Refusal(code if isinstance(code, str) and code else "TOOLS_REFUSED", TOOLS_REASONS.get(code), retry,
                   stage=f"desk_{op}", **details)


class Attempt:
    """Private journal of one desk attempt; each stage is durable before its effect."""

    def __init__(self, root, run, lock):
        self.root, self.run, self.lock = root, run, lock
        self.dir = root / run

    def read(self, name):
        return read_optional(self.dir / name)

    def record(self, name, value, *, replace=False):
        write_once(self.dir / name, value, replace=replace)

    def drop(self, name):
        (self.dir / name).unlink(missing_ok=True)
        sync_directory(self.dir)

    def finish(self, terminal):
        write_once(self.root / f"{self.run}.terminal.json", terminal)
        (self.root / "current.json").unlink(missing_ok=True)
        sync_directory(self.root)


def open_attempt(root_value, run):
    """Resume the open attempt, or open the given or a fresh one under the owner lock."""
    try:
        root = Path(root_value)
        info = root.lstat()
        if (not root.is_absolute() or root.resolve(strict=True) != root or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise ValueError("unsafe journal root")
    except (OSError, ValueError) as error:
        raise Refusal("B6_CONFIG_INVALID",
                      "The journal root must be a canonical private directory of this user.") from error
    lock = os.open(root / "owner.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        os.close(lock)
        raise Refusal("B6_OWNER_BUSY", None, 1) from error
    try:
        current = read_optional(root / "current.json")
        # A crash after the terminal record leaves a pointer to a settled attempt.
        if current is not None and os.path.lexists(root / f"{current.get('run')}.terminal.json"):
            (root / "current.json").unlink(missing_ok=True)
            current = None
        if run is None:
            run = current["run"] if current else secrets.token_hex(16)
        elif current is not None and current.get("run") != run:
            raise Refusal("B6_ATTEMPT_OPEN", None, 1, run=current["run"])
        attempt = Attempt(root, run, lock)
        terminal = read_optional(root / f"{run}.terminal.json")
        if terminal is None:
            if current is None:
                write_once(root / "current.json", {"run": run})
            attempt.dir.mkdir(mode=0o700, exist_ok=True)
        return attempt, terminal
    except BaseException:
        os.close(lock)
        raise


def marker_row(ledger, event, run, resource, **fields):
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, "front": FRONT,
           "what": WHAT, "run": run, "resource": resource, **fields}
    raw = canonical(row) + b"\n"
    if ledger.write(raw) != len(raw):
        raise OSError("short LIVE_LINES record")
    os.fsync(ledger.fileno())


def start_run(path, run, invocation, resource, progress):
    """Claim the live slot and write START once; both under the ledger lock.

    An attempt whose START is on record already holds the slot: a later run of
    another front never keeps it from settling the desk it holds.
    """
    with ledger_open(path, True) as ledger:
        os.lseek(ledger.fileno(), 0, os.SEEK_SET)
        rows = list(parse_ledger(ledger))
        tolerate(rows)
        held, mine = live_slot(rows, time.time(), resource, run)
        if mine:
            progress["started"] = True
        else:
            if held:
                busy = held[0]
                raise Refusal("LIVE_SLOT_BUSY", None, 60, busy_front=busy["front"], busy_what=busy["what"],
                              busy_resource=busy["resource"])
            if not any(row is not None and row.get("front") == FRONT and row.get("what") == WHAT
                       and row.get("run") == run and row.get("event") == "START" for _, row in rows):
                marker_row(ledger, "START", run, resource, invocation_id=invocation)
            progress["started"] = True


def end_run(path, run, rc, code, resource):
    with ledger_open(path, True) as ledger:
        os.lseek(ledger.fileno(), 0, os.SEEK_SET)
        rows = list(parse_ledger(ledger))
        if not any(row is not None and row.get("front") == FRONT and row.get("what") == WHAT
                   and row.get("run") == run and row.get("event") == "END" for _, row in rows):
            marker_row(ledger, "END", run, resource, rc=rc, code=code)


def load_config(path):
    try:
        config = decode(private_read(path, MAX_FRAME))
    except ValueError as error:
        raise Refusal("B6_CONFIG_INVALID", "The owner configuration is not strict JSON of the wire domain.") from error
    roots = ("socket_path", "journal_root", "evidence_root", "cgroup_root", "runtime_root")
    keys = {*roots, "host_id", "document", "tools_signer", "main_signer", "profile", "program", "adapter"}
    if not isinstance(config, dict) or set(config) - {"proc_root"} != keys:
        raise Refusal("B6_CONFIG_INVALID", "The owner configuration keys are incomplete or unknown.")
    config.setdefault("proc_root", "/proc")
    try:
        for key in (*roots, "host_id", "document", "proc_root"):
            if not isinstance(config[key], str) or not config[key]:
                raise ValueError(key)
        if config["socket_path"] != str(next_socket()):
            raise ValueError("socket_path")
        if ID.fullmatch(config["host_id"]) is None:
            raise ValueError("host_id")
        for key in ("evidence_root", "cgroup_root", "runtime_root", "proc_root"):
            if not Path(config[key]).is_dir() or Path(config[key]).resolve(strict=True) != Path(config[key]):
                raise ValueError(key)
        evidence = Path(config["evidence_root"]).stat()
        if evidence.st_uid != os.geteuid() or evidence.st_mode & 0o077:
            raise ValueError("evidence_root")
        if not Path(config["document"]).parent.is_dir():
            raise ValueError("document")
        for role in ("tools_signer", "main_signer"):
            pin = config[role]
            if (not isinstance(pin, dict) or set(pin) != {"key_path", "iss", "kid"}
                    or not all(isinstance(pin[field], str) and pin[field] for field in pin)
                    or ID.fullmatch(pin["iss"]) is None or ID.fullmatch(pin["kid"]) is None):
                raise ValueError(role)
        profile_pin = config["profile"]
        if (not isinstance(profile_pin, dict) or set(profile_pin) != {"path", "sha256"}
                or not isinstance(profile_pin["path"], str) or not isinstance(profile_pin["sha256"], str)):
            raise ValueError("profile")
        program = config["program"]
        if (not isinstance(program, dict) or set(program) != {"path", "sha256", "identity"}
                or not all(isinstance(program[field], str) and program[field] for field in program)):
            raise ValueError("program")
        if config["adapter"] is not None and (not isinstance(config["adapter"], dict)
                                               or set(config["adapter"]) != {"path", "sha256"}
                                               or not all(isinstance(config["adapter"][f], str) and config["adapter"][f]
                                                          for f in ("path", "sha256"))):
            raise ValueError("adapter")
    except (KeyError, ValueError, OSError) as error:
        raise Refusal("B6_CONFIG_INVALID", f"The owner configuration field {error} is incomplete or unsafe.") from error
    profile = decode(private_read(profile_pin["path"], MAX_FRAME, public=True))
    if (digest(profile) != profile_pin["sha256"] or profile.get("backend") != "qemu"
            or profile.get("class") != "desk"):
        raise Refusal("DESK_PROFILE_PIN_MISMATCH", None, stage="desk_grant")
    config["profile"] = {**profile_pin, "value": profile}
    return config


def pinned_file(pin, code):
    path = Path(pin["path"])
    source = private_read(path, MAX_FRAME, public=True)
    if hashlib.sha256(source).hexdigest() != pin["sha256"]:
        raise Refusal(code)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise Refusal("B6_CONFIG_INVALID", f"{path.name} must be a canonical absolute path.")
    return path, source


def load_adapter(pin):
    """Load the provisioned desk binding: the unit that launches and stops the desk.

    The binding is a module pinned by digest in the owner configuration. It
    defines prepare(job, grant, root), which returns (launch, close):
      launch(claim, record) asks Tools for the launch fence, starts the desk,
        calls record({"launch": inventory}) with the registered
        vp.qemu_desk_launch/v1 inventory before it returns that same value, and
        raises LookupError when it dispatched nothing at all;
      close(launched) stops the desk, is safe to repeat, and returns
        {"exits": [{"pid": int, "exit": {...}}], "memory_peak_bytes": int | None}.
    The pinned Tools revision exposes the launch fence only in process, so a
    production binding is provisioned by the desk unit, not by this driver.
    """
    if pin is None:
        raise Refusal("QEMU_DESK_LIFECYCLE_UNBOUND", None, stage="desk_launch")
    path, source = pinned_file(pin, "DESK_BINDING_PIN_MISMATCH")
    module = ModuleType("scaler_b6_desk_binding")
    module.__file__ = str(path)
    try:
        exec(compile(source, module.__file__, "exec"), vars(module))
    except Exception as error:
        raise Refusal("B6_CONFIG_INVALID", "The desk binding did not load.", stage="desk_launch") from error
    if not callable(getattr(module, "prepare", None)):
        raise Refusal("QEMU_DESK_LIFECYCLE_UNBOUND", None, stage="desk_launch")
    return module.prepare


def program_command(pin):
    path, _ = pinned_file(pin, "PROGRAM_PIN_MISMATCH")
    if not path.stat().st_mode & 0o100:
        raise Refusal("B6_CONFIG_INVALID", "The managed program must be executable by this user.")
    return [str(path)]


def reserve(config, keys, tools, attempt):
    grant = attempt.read("grant.json")
    if grant is not None:
        return grant
    request = attempt.read("admission.json")
    if request is None:
        profile = config["profile"]
        transaction = secrets.token_hex(16)
        request = {"op": "grant", "transaction_id": transaction, "body": {
            "schema": "vp.admission_request/v1", "request_id": transaction, "host_id": config["host_id"],
            "boot_id": boot_id(), "principal_id": LOCAL_ID, "backend": "qemu",
            "profile_sha256": profile["sha256"], "profile": profile["value"],
            "requested_ram_bytes": profile["value"]["resources"]["memory_max_bytes"]}}
        attempt.record("admission.json", request)
    reply = exchange(tools, request)
    if "code" in reply:
        raise tools_refusal(reply, "grant")
    body = request["body"]
    if not (isinstance(reply, dict) and reply.get("schema") == "vp.admission_grant/v1"
            and reply.get("admission_request_id") == body["request_id"]
            and selected(reply, GRANT_BINDING) == selected(body, GRANT_BINDING)
            and reply.get("priority_class") == body["profile"]["priority_class"]
            and type(reply.get("epoch")) is int and reply["epoch"] >= 1
            and all(isinstance(reply.get(field), str) and ID.fullmatch(reply[field])
                    for field in ("slot_id", "lease_id", "attempt_id"))
            and decimal(reply.get("issued_mono_ns")) and decimal(reply.get("expires_mono_ns"))
            and type(reply.get("ram_reservation_bytes")) is int and reply["ram_reservation_bytes"] > 0
            and keys.verifies(reply, "tools")):
        # Tools may already charge this grant: the attempt stays open.
        raise Refusal("TOOLS_GRANT_UNVERIFIED", None, 1, stage="desk_grant", pending=True)
    attempt.record("grant.json", reply)
    return reply


def take_claim(config, keys, tools, attempt, grant):
    request = attempt.read("claim-request.json")
    if attempt.read("claim.json") is not None:
        # The claim is the journaled call, never the reply that echoed it.
        return request["body"]
    if request is None:
        request = {"op": "claim", "transaction_id": secrets.token_hex(16), "body": {
            **selected(grant, BINDING), "boot_owner": LOCAL_ID, "create_request_sha256": digest({
                "schema": "vp.boot_request/v1", "op": "create", "request_id": grant["attempt_id"],
                "grant": grant, "profile": config["profile"]["value"]})}}
        attempt.record("claim-request.json", request)
    reply = exchange(tools, request)
    if "code" in reply:
        raise tools_refusal(reply, "claim")
    expiry = grant["expires_mono_ns"]
    if not (reply.get("outcome") in ("claimed", "already_claimed")
            and reply == {"outcome": reply["outcome"], **request["body"], "expires_mono_ns": expiry}):
        raise Refusal("OUTCOME_UNKNOWN", None, 1, stage="desk_claim", pending=True)
    attempt.record("claim.json", reply)
    return request["body"]


def open_desk(config, prepare, attempt, grant, claim):
    """Ask the desk binding for one fenced launch; the inventory is durable first."""
    launched = attempt.read("launch.json")
    if launched is not None:
        return launched
    def record(value):
        attempt.record("launch.json", value)

    intent = attempt.read("launch-intent.json")
    if intent is None:
        if not int(grant["issued_mono_ns"]) <= monotonic_ns() < int(grant["expires_mono_ns"]):
            raise Refusal("DESK_UNLAUNCHABLE", "The desk lease expired before any dispatch.", stage="desk_launch")
        attempt.record("launch-intent.json", {"attempt_id": claim["attempt_id"]})
    elif not int(grant["issued_mono_ns"]) <= monotonic_ns() < int(grant["expires_mono_ns"]):
        # Tools fences and registers a launch only inside the lease. An intent
        # left by an earlier invocation cannot settle by asking the binding again.
        raise Refusal("DESK_LAUNCH_EXPIRED", None, stage="desk_launch", pending=True)
    launch, close = prepare({"identity": config["program"]["identity"], "document": config["document"]},
                            grant, str(attempt.dir))
    try:
        launch(claim, record)
    except LookupError:
        # The binding proves that it dispatched nothing.
        attempt.drop("launch-intent.json")
        attempt.record("unlaunchable.json", {"attempt_id": claim["attempt_id"]})
        return None
    except Exception as error:
        raise Refusal("DESK_LAUNCH_UNKNOWN", None, 1, stage="desk_launch", pending=True) from error
    launched = attempt.read("launch.json")
    inventory = launched.get("launch") if isinstance(launched, dict) else None
    scope = Path(config["cgroup_root"]) / f"{claim['attempt_id']}.scope"
    sockets = inventory.get("sockets") if isinstance(inventory, dict) else None
    if (not isinstance(inventory, dict) or inventory.get("schema") != "vp.qemu_desk_launch/v1"
            or inventory.get("claim") != claim or inventory.get("scope", {}).get("path") != str(scope)
            or not isinstance(inventory.get("members"), list) or not inventory["members"]
            or not isinstance(sockets, dict)
            or set(sockets) != {"control", "guest_ready", "xpra", "helpers"}):
        raise Refusal("DESK_LAUNCH_UNKNOWN", None, 1, stage="desk_launch", pending=True)
    return launched


def member_status(proc, member):
    """Mirror the kernel observation Tools makes: absent, reused or present."""
    pid, ticks = member.get("pid"), member.get("start_ticks")
    if type(pid) is not int or pid <= 1 or not isinstance(ticks, str) or not DECIMAL.fullmatch(ticks):
        return None
    try:
        contents = (proc / str(pid) / "stat").read_bytes()
    except FileNotFoundError:
        return None if os.path.lexists(proc / str(pid)) else "pid_absent"
    before, separator, after = contents.rpartition(b") ")
    fields = after.split()
    if not separator or not before.startswith(f"{pid} (".encode()) or len(fields) <= 19 or not fields[19].isdigit():
        return None
    return "start_ticks_changed" if int(fields[19]) != int(ticks) else "present"


def closure(config, close, attempt, grant, claim, launched):
    """Observe the desk closure independently before any witness is signed."""
    attempt_id = claim["attempt_id"]
    scope = Path(config["cgroup_root"]) / f"{attempt_id}.scope"
    runtime = Path(config["runtime_root"]) / attempt_id
    unproved = Refusal("DESK_CLOSURE_UNPROVED", None, 1, stage="desk_retire", pending=True)
    if launched is None:
        if os.path.lexists(scope) or os.path.lexists(runtime):
            raise unproved
        return {"proof": {"kind": "never_started", "launch_fenced": True, "spawn_count": 0,
                          "runtime_inventory_absent": True, "sockets_absent": True},
                "desk": {"launch_sha256": None}, "observed_mono_ns": str(monotonic_ns())}
    saved = attempt.read("closure.json")
    if saved is not None:
        return saved
    inventory = launched["launch"]
    sockets = inventory["sockets"]
    try:
        closed = close(launched)
        exits = closed["exits"]
        peak = closed["memory_peak_bytes"]
    except Exception as error:
        raise unproved from error
    left = {entry.get("pid"): entry.get("exit") for entry in exits} if isinstance(exits, list) else {}
    members = []
    for member in inventory["members"]:
        status = member_status(Path(config["proc_root"]), member)
        if status not in ("pid_absent", "start_ticks_changed") or member["pid"] not in left:
            raise unproved
        members.append({**member, "absence": status, "exit": left[member["pid"]]})
    leaves = [sockets["control"], sockets["guest_ready"], sockets["xpra"], *sockets["helpers"],
              inventory["overlay_path"]]
    if (any(os.path.lexists(runtime / name) for name in leaves) or os.path.lexists(runtime)
            or os.path.lexists(scope) or peak is not None and (type(peak) is not int or peak <= 0)):
        raise unproved
    saved = {
        "observed_mono_ns": str(monotonic_ns()),
        "proof": {"kind": "reaped", "launch_fenced": True,
                  "scope": {**inventory["scope"], "membership_complete": True, "gone": True},
                  "members": members,
                  "sockets": [{"path": str(runtime / name), "state": "removed"} for name in leaves[:-1]],
                  "runtime_dir_gone": True, "backstop": "none"},
        "desk": {"launch_sha256": digest(inventory), "incarnation": inventory["incarnation"],
                 "overlay_removed": True, "open_overlay_users": 0, "memory_peak_bytes": peak},
    }
    attempt.record("closure.json", saved)
    return saved


def write_evidence(config, grant, evidence):
    """Publish the independent closure record into the Tools evidence root, read-only."""
    directory = Path(config["evidence_root"])
    payload = canonical(evidence) + b"\n"
    for serial in itertools.count():
        path = directory / f"b6-close-{grant['attempt_id']}{'-' + str(serial) if serial else ''}.json"
        if not os.path.lexists(path):
            break
        if decode(private_read(path, MAX_FRAME)) == evidence:
            return {"id": path.stem, "sha256": digest(evidence)}
    fd, temporary = tempfile.mkstemp(dir=directory, prefix=".b6-close-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o444)
        os.link(temporary, path)
        sync_directory(directory)
    finally:
        os.unlink(temporary)
    return {"id": path.stem, "sha256": digest(evidence)}


def released(receipt):
    signer = receipt["signer"]
    return {key: receipt[key] for key in ("receipt_id", "attempt_id", "slot_id", "release_basis",
                                          "ram_released_bytes", "released_mono_ns")} | {
        "signer": {key: signer[key] for key in ("iss", "kid", "alg")}}


def checked_receipt(keys, reply, grant, witness):
    expected = ({"id": witness["witness_id"], "sha256": digest(witness)} if witness is not None
                else {"id": reply.get("proof_ref", {}).get("id"), "sha256": reply.get("proof_ref", {}).get("sha256")})
    if not (isinstance(reply, dict) and reply.get("schema") == "vp.slot_release_receipt/v1"
            and selected(reply, RELEASE_BINDING) == selected(grant, RELEASE_BINDING)
            and reply.get("disposition") == "released"
            and reply.get("release_basis") in ("reaped", "never_started", "unclaimed_fenced")
            and reply.get("proof_ref") == expected
            and reply.get("prior_admission_receipt_ref") == grant["receipt_ref"]
            and reply.get("ram_released_bytes") == grant["ram_reservation_bytes"]
            and decimal(reply.get("released_mono_ns")) and isinstance(reply.get("receipt_id"), str)
            and keys.verifies(reply, "tools")):
        raise Refusal("TOOLS_RECEIPT_UNVERIFIED", None, 1, stage="desk_retire", pending=True)
    return reply


def held(tools_code):
    """A definite Tools refusal that leaves the desk charged."""
    unproved = tools_code == "CUSTODY_UNPROVED"
    retry = None if tools_code in ("WITNESS_INVALID", "UNAUTHORIZED", "GRANT_MISMATCH") else TOOLS_RETRY.get(tools_code, 1)
    return Refusal("DESK_CUSTODY_UNPROVED" if unproved else "DESK_RESERVATION_HELD",
                   TOOLS_REASONS.get(tools_code), retry, stage="desk_retire", pending=True,
                   tools_code=tools_code)


def settle(keys, tools, attempt, grant, witness):
    if attempt.read("release.json") is not None:
        return attempt.read("release.json")
    request = attempt.read("release-request.json")
    if request is None or request["body"] != witness:
        request = {"op": "release", "body": witness, "transaction_id": secrets.token_hex(16)}
        attempt.record("release-request.json", request, replace=True)
    reply = exchange(tools, request)
    if "code" in reply:
        # Tools cached a definite refusal: the replay sends this witness under a new transaction.
        attempt.drop("release-request.json")
        raise held(reply.get("code"))
    receipt = checked_receipt(keys, reply, grant, witness)
    attempt.record("release.json", receipt)
    return receipt


def fence_unclaimed(keys, tools, attempt, grant):
    """Retire a reservation that was never claimed once its lease has expired."""
    if attempt.read("release.json") is not None:
        return attempt.read("release.json")
    request = attempt.read("tombstone-request.json")
    if request is None:
        request = {"op": "tombstone", "body": selected(grant, BINDING), "transaction_id": secrets.token_hex(16)}
        attempt.record("tombstone-request.json", request)
    reply = exchange(tools, request)
    if "code" in reply:
        attempt.drop("tombstone-request.json")
        raise held(reply.get("code"))
    receipt = checked_receipt(keys, reply, grant, None)
    attempt.record("release.json", receipt)
    return receipt


def retire(config, keys, tools, prepare, attempt, grant, claim, launched):
    """Retire whatever the attempt holds; a failure here leaves the attempt open."""
    if claim is None:
        return fence_unclaimed(keys, tools, attempt, grant)
    witness = attempt.read("witness.json")
    kind = "reaped" if launched is not None else "never_started"
    if witness is not None and witness["proof"]["kind"] != kind:
        # Tools held a closure that no longer describes the journaled launch state.
        attempt.drop("witness.json")
        attempt.drop("closure.json")
        witness = None
    if witness is None:
        _, close = prepare({"identity": config["program"]["identity"], "document": config["document"]},
                           grant, str(attempt.dir))
        saved = closure(config, close, attempt, grant, claim, launched)
        attempt_id = claim["attempt_id"]
        evidence = {"schema": "vp.fc_custody/v2", "claim": claim, "proof": saved["proof"], "desk": saved["desk"],
                    "observed_mono_ns": saved["observed_mono_ns"],
                    "scope_path": str(Path(config["cgroup_root"]) / f"{attempt_id}.scope"),
                    "runtime_dir": str(Path(config["runtime_root"]) / attempt_id)}
        witness = keys.sign({"schema": "vp.reap_witness/v1", **selected(grant, RELEASE_BINDING),
                             "observed_mono_ns": saved["observed_mono_ns"],
                             "witness_id": f"witness-{attempt_id}",
                             "proof": saved["proof"],
                             "evidence_ref": write_evidence(config, grant, evidence)})
        attempt.record("witness.json", witness)
    return settle(keys, tools, attempt, grant, witness)


def run_program(command, arguments):
    """Run the managed program once; a lost reply is None, never a retry."""
    try:
        reply = subprocess.run([*command, *arguments], stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=SEND_TIMEOUT_MS // 1000 + PROGRAM_GRACE_SECONDS, check=False)
        lines = reply.stdout.splitlines()
        return decode(lines[-1]) if lines else None
    except subprocess.TimeoutExpired:
        return None
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return None


def program_facts(result):
    if not isinstance(result, dict):
        return {"program_rc": None, "program_verdict": None}
    return {"program_rc": result.get("rc"), "program_verdict": result.get("verdict_code")}


def checked_observation(result):
    observation = result.get("observation") if isinstance(result, dict) else None
    frame = observation.get("frame") if isinstance(observation, dict) else None
    table = observation.get("table") if isinstance(observation, dict) else None
    known = (isinstance(result, dict) and result.get("schema") == "metaviewer.mw_run/v1"
             and result.get("rc") == 0 and result.get("verdict_code") == "PROGRAM_OBSERVATION_VERIFIED"
             and isinstance(observation, dict) and observation.get("level") == "vision"
             and isinstance(observation.get("surface_id"), str)
             and isinstance(frame, dict) and isinstance(frame.get("sha256"), str)
             and SHA256.fullmatch(frame["sha256"]) and type(frame.get("generation")) is int
             and isinstance(table, dict))
    if not known:
        raise Refusal("OBSERVATION_REFUSED", None, stage="desk_edit", **program_facts(result))
    if table.get("frame_sha256") != frame["sha256"]:
        raise Refusal("EDIT_FRAME_TABLE_MISMATCH", None, stage="desk_edit")
    return {"surface_id": observation["surface_id"], "frame_sha256": frame["sha256"],
            "generation": frame["generation"], "table_frame_sha256": table["frame_sha256"]}


def delivery_status(result, marker):
    """Delivery, effect and goal are tracked separately: this is delivery only."""
    if not isinstance(result, dict) or type(result.get("rc")) is not int:
        return "uncertain"
    if result["rc"] != 0:
        return "refused" if result["rc"] == 6 else "uncertain"
    try:
        report = decode(private_read(result["report"], MAX_FRAME, public=True))
        moves = report["moves"]
        move = moves[0]
        verification = move["verification"]
        receipt = verification["receipt"]
        after = receipt["after_frame"]
        # mw_run hands back the core action_receipt/v0.2 as it is. The frame a send
        # was based on binds the proposal; the receipt carries the frame after it.
        bound = (len(moves) == 1 and move["status"] in ("verified_text", "uncertified_text")
                 and move["action"] == {"type": "type", "text": marker}
                 and verification.get("status") == "verified"
                 and verification.get("focus_verified") is True
                 and type(verification.get("input_mono_ns")) is int and verification["input_mono_ns"] > 0
                 and receipt.get("schema") == "action_receipt/v0.2" and receipt.get("verified") is True
                 and receipt.get("error") == ""
                 and SHA256.fullmatch(after["sha256"]) and verification.get("frame_sha256") == after["sha256"]
                 and type(after["generation"]) is int
                 and result["verdict_code"] in DELIVERED)
    except (KeyError, TypeError, ValueError, Refusal, IndexError, AttributeError):
        bound = False
    return "verified" if bound else "uncertain"


def read_document(path):
    """Reopen the saved bytes through an independent isolated reader."""
    try:
        reply = subprocess.run([sys.executable, "-I", "-B", "-c", READER, str(path), str(MAX_DOCUMENT_BYTES)],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=False)
        outcome = decode(reply.stdout)
        data = base64.b64decode(outcome["data"], validate=True) if outcome.get("outcome") == "present" else b""
    except (OSError, ValueError, UnicodeDecodeError, KeyError, subprocess.SubprocessError) as error:
        raise Refusal("DOCUMENT_UNSUPPORTED", None, stage="desk_edit") from error
    if reply.returncode != 0 or outcome.get("outcome") not in ("present", "absent") or len(data) > MAX_DOCUMENT_BYTES:
        raise Refusal("DOCUMENT_UNSUPPORTED", None, stage="desk_edit")
    return data


def run_edit(config, program, attempt, run, progress):
    """One observation, at most one protected send, then the readback that settles it."""
    identity = config["program"]["identity"]
    document = Path(config["document"])
    marker = f"B6-{run}"
    edit = {"marker": marker}
    observation = attempt.read("observation.json")
    if observation is None:
        observation = checked_observation(run_program(program, [
            "--identity", identity, "--observe", "vision", "--timeout-ms", str(SEND_TIMEOUT_MS)]))
        attempt.record("observation.json", observation)
    edit.update({key: observation[key] for key in ("frame_sha256", "table_frame_sha256")})
    before = read_document(document)
    if MARKER.findall(before) not in ([], [marker.encode("ascii")]):
        raise Refusal("DOCUMENT_UNCLEAN", None, stage="desk_edit", edit=edit)
    if attempt.read("send.json") is not None:
        # The durable intent precedes the send; a replay never sends a second time.
        edit.update(delivery="earlier_attempt")
    elif marker.encode("ascii") in before:
        # No send of this attempt is journaled, so the marker is not its effect.
        raise Refusal("DOCUMENT_UNCLEAN",
                      "The saved document already holds the marker of this attempt, which never sent it.",
                      stage="desk_edit", edit=edit)
    else:
        attempt.record("send.json", {"marker": marker})
        result = run_program(program, [
            "--identity", identity, "--goal", "focused", "--text", marker, "--steps", "1",
            "--timeout-ms", str(SEND_TIMEOUT_MS)])
        edit.update(delivery=delivery_status(result, marker), **program_facts(result))
    saved = read_document(document)
    found = MARKER.findall(saved)
    edit.update(marker_sha256=hashlib.sha256(saved).hexdigest(), saved_bytes=len(saved))
    if found == [marker.encode("ascii")]:
        progress["verified_mono_ns"] = monotonic_ns()
        return edit | {"effect": "verified"}
    if found:
        raise Refusal("MARKER_DUPLICATED", None, stage="desk_edit", edit=edit)
    raise Refusal("MARKER_ABSENT" if edit.get("delivery") == "verified" else "EDIT_NOT_DELIVERED",
                  None, stage="desk_edit", edit=edit)


def elapsed_ms(start, end):
    return None if start is None or end is None else max(0, end - start) // 10 ** 6


def outcome_fields(edit):
    """Delivery, effect and goal are tracked separately; each stays null until it is measured."""
    if not isinstance(edit, dict):
        return {"delivery": None, "effect": None, "goal": None}
    return {"delivery": edit.get("delivery"), "effect": edit.get("effect"),
            "goal": "verified" if edit.get("effect") == "verified" else "not_verified"}


def transact(config, keys, tools, prepare, program, attempt, run):
    """Hold the desk for one edit, then retire whatever the attempt holds."""
    grant = claim = launched = edit = problem = None
    progress = {"requested_mono_ns": monotonic_ns()}
    try:
        grant = reserve(config, keys, tools, attempt)
        if prepare is None:
            # Nothing can launch this desk, so its reservation is never claimed.
            raise Refusal("QEMU_DESK_LIFECYCLE_UNBOUND", None, stage="desk_launch")
        claim = take_claim(config, keys, tools, attempt, grant)
        launched = open_desk(config, prepare, attempt, grant, claim)
        if launched is None:
            raise Refusal("DESK_UNLAUNCHABLE", None, stage="desk_launch")
        edit = run_edit(config, program, attempt, run, progress)
    except Refusal as refusal:
        problem = refusal
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        problem = Refusal("B6_DRIVER_FAULT", None, 1, stage="desk_edit", pending=True,
                          step=type(error).__name__)
        problem.__cause__ = error
    stop = monotonic_ns()
    # The debit is not measured until Tools signs it: a held attempt reports no stop time.
    measured = {"request_to_verified_goal_ms": elapsed_ms(progress["requested_mono_ns"],
                                                          progress.get("verified_mono_ns")),
                "stop_to_debit_ms": None}
    if problem is not None:
        problem.details["timings"] = measured
    if grant is None:
        raise problem
    try:
        receipt = retire(config, keys, tools, prepare, attempt, grant, claim, launched)
    except Refusal as held:
        # No receipt is journaled, so Tools may still charge the desk whatever
        # the fault was: a vanished socket, an unreadable journal, a held custody.
        held.pending = True
        held.details["timings"] = measured
        if problem is not None:
            held.details["cause"] = problem.code
        raise
    measured["stop_to_debit_ms"] = elapsed_ms(stop, monotonic_ns())
    if problem is not None:
        # Tools no longer charges this attempt, so the refusal is terminal.
        problem.pending = False
        problem.details["release"] = released(receipt)
        raise problem
    return edit | {"timings": measured}, receipt


def check_command(args):
    return [*SCOPE, sys.executable, "-B", str(Path(__file__).resolve()), "--check",
            "--live-lines", str(args.live_lines)]


def live_command(args, run=None):
    return [*SCOPE, sys.executable, "-B", str(Path(__file__).resolve()), "--config", str(args.config),
            *(["--run", run] if run else []), "--live-lines", str(args.live_lines)]


def refusal_report(refusal, command):
    report = {"outcome": "refused", "code": refusal.code, "reason": str(refusal), "stage": refusal.stage,
              "retry_after": refusal.retry_after,
              "next_command": {"argv": command, "scope": "current_lane"} if command else None}
    report.update(refusal.details)
    return report


def check_mode(args):
    endpoint, invocation, rows = preflight(args.live_lines)
    # Without the owner configuration the desk is unknown, so every held
    # resource is reported and none of them gates this read-only check.
    held = open_runs(rows, time.time())
    return {"outcome": "ready", "unit": UNIT, "socket": str(endpoint), "invocation_id": invocation,
            "tools_revision": TOOLS_REVISION,
            "live_slot": "busy" if held else "free",
            "held_resources": sorted({run["resource"] for run in held}),
            "malformed_records": sum(1 for _, row in rows if row is None),
            "retry_after": None, "next_command": None}, 0


def live_mode(args):
    config = load_config(args.config)
    # LIVE_LINES rule v2: the desk is the resource, one holder per desk. The
    # attempt stays identified by its own run field.
    resource = f"vm-desk:{config['program']['identity']}"
    endpoint, invocation, rows = preflight(args.live_lines)
    keys = Keys(config)
    program = program_command(config["program"])
    # The binding launches and closes the desk. Asking Tools for the desk needs
    # none: an unbound driver stops after the grant and never claims.
    prepare = load_adapter(config["adapter"]) if config["adapter"] is not None else None
    binding = "bound" if prepare is not None else "unbound"
    progress = {}
    attempt, terminal = open_attempt(config["journal_root"], args.run)
    try:
        args.attempt = attempt.run
        if terminal is not None:
            return terminal, terminal["rc"]
        try:
            start_run(args.live_lines, attempt.run, invocation, resource, progress)
        except Refusal:
            # Unless its START is on record, nothing was started for this
            # attempt: the next command is the read-only check, not a resume.
            if not progress.get("started"):
                args.attempt = None
            raise
        try:
            edit, receipt = transact(config, keys, Tools(endpoint), prepare, program, attempt, attempt.run)
        except Refusal as refusal:
            fields = {"run": attempt.run, "resource": resource, "desk_binding": binding, "g06": "fail",
                      **outcome_fields(refusal.details.get("edit"))}
            if refusal.pending:
                refusal.details.update(fields)
                raise
            report = refusal_report(refusal, check_command(args)) | fields
            end_run(args.live_lines, attempt.run, 1, refusal.code, resource)
            report["rc"] = 1
            attempt.finish(report)
            return report, 1
        report = {"outcome": "edited", "rc": 0, "run": attempt.run, "attempt_id": receipt["attempt_id"],
                  "resource": resource, "desk_binding": binding, "g06": "pass", "edit": edit,
                  **outcome_fields(edit), "timings": edit["timings"], "release": released(receipt),
                  "retry_after": None, "next_command": None}
        end_run(args.live_lines, attempt.run, 0, "edited", resource)
        attempt.finish(report)
        return report, 0
    finally:
        attempt.lock and os.close(attempt.lock)


def operator_channel():
    """The operator channels this process can reach; an unattended run has none."""
    return [name for name, open_ in (("terminal", sys.stdin is not None and sys.stdin.isatty()),
                                     ("display", os.environ.get("DISPLAY")),
                                     ("wayland display", os.environ.get("WAYLAND_DISPLAY"))) if open_]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="read-only preflight that sends no Tools request")
    mode.add_argument("--config", type=Path, help="private owner configuration; runs the live transaction")
    parser.add_argument("--live-lines", required=True, type=Path)
    parser.add_argument("--run", help="resume or replay the attempt with this 32-digit hexadecimal ID")
    args = parser.parse_args(argv)
    args.attempt = None
    touches = None
    try:
        if args.run is not None and RUN_ID.fullmatch(args.run) is None:
            raise Refusal("B6_RUN_INVALID", None, 2)
        if args.check:
            report, rc = check_mode(args)
        elif args.config is not None:
            touches = operator_channel()
            if touches:
                # A terminal or a display is an operator channel: the live transaction runs unattended.
                raise Refusal("OPERATOR_CHANNEL_OPEN", "The live transaction runs unattended; detach the "
                              f"operator terminal or display: {', '.join(touches)}.", 1)
            report, rc = live_mode(args)
        else:
            report, rc = refusal_report(Refusal("B6_MODE_REQUIRED", retry_after=2), check_command(args)), 2
    except Refusal as refusal:
        # An open operator channel is closed by the scoped live command itself.
        command = (live_command(args, refusal.details.get("run", args.attempt))
                   if args.attempt or refusal.code == "OPERATOR_CHANNEL_OPEN" else check_command(args))
        report, rc = refusal_report(refusal, command), 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RuntimeError,
            subprocess.SubprocessError) as error:
        command = live_command(args, args.attempt) if args.attempt else check_command(args)
        report, rc = refusal_report(Refusal("B6_DRIVER_FAULT", None, 1, step=type(error).__name__), command), 1
    if touches == []:
        # No terminal and no display: the operator had no channel into this run.
        report["operator_touches"] = 0
    print(json.dumps(report))
    return rc


if __name__ == "__main__":
    sys.exit(main())
