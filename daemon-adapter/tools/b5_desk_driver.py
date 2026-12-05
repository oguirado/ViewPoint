#!/usr/bin/python3
"""Live Scaler B5 driver: open and stop one QEMU desk under Tools custody.

The private owner configuration selects TOOLS_SOCKET and pins the Tools socket, schema
root, signers, desk profile, guardian policy and a runtime adapter that exposes
launch(), stop() and observe(). Each invocation runs in its own systemd user scope.
"""

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import hmac
import inspect
import json
import os
from pathlib import Path
import pwd
import re
import signal
import site
import stat
import subprocess
import sys
import time
from types import ModuleType
import uuid

for _local_dir in (
    str(Path(__file__).resolve().parent),
    str(Path(__file__).resolve().parents[1] / "internal" / "headless"),
):
    if _local_dir not in sys.path:
        sys.path.insert(0, _local_dir)
for _extra_dep in (
    os.environ.get("VP_PYDEPS"),
    site.getusersitepackages(),
):
    if _extra_dep and os.path.isdir(_extra_dep) and _extra_dep not in sys.path:
        sys.path.append(_extra_dep)

import b5_desk_preflight as preflight

try:
    from cryptography.exceptions import InvalidSignature
    from jsonschema import ValidationError

    from fc_boot import (BINDING, BOOT_ID, WITNESS_BINDING, GuardianPolicyMismatch, RuntimeFailure, canonical, decode,
                         digest, hash_bytes, make_witness, parse_guardian_policy, selected, sync_directory,
                         verify_release, verify_signature, write_record)
    from fc_boot_owner import (OWNER, TOOLS_SOCKET, launch_owner, load_signers, owned, private_read, read_record,
                               record_once)
    from qemu_desk import DeskContract, DeskCustody, DeskRefusal, early_fence_transaction
except ModuleNotFoundError as error:
    # The entry stays answerable without its runtime: a traceback would read as a refusal.
    MISSING_RUNTIME = error.name
else:
    MISSING_RUNTIME = None


FRONT, WHAT = "MAIN", "SCALER-B5"
MODES = ("--open", "--stop", "--replay", "--watch")
RUN_ID = re.compile(r"[0-9a-f]{32}")
LAUNCH_FIELDS = {"schema", "claim", "incarnation", "scope", "members", "sockets", "overlay_path"}
GUARDIAN = {"memory.high": "memory_high", "memory.max": "memory_max",
            "memory.swap.max": "memory_swap_max", "pids.max": "pids_max"}
HELD = "its RAM charge stays reserved"
LEDGER_LIMIT = preflight.LEDGER_LIMIT
# Correlated Tools admission refusals decided before any reservation is
# persisted (pinned Tools 8a00cea: capacity, pressure and telemetry checks of
# the desk headroom). Such a refusal carries no grant, so the run never reached
# birth and its START bracket closes as refused without any release basis.
PREBIRTH_ADMISSION_REFUSALS = frozenset({
    "CAPACITY_BELOW_FLOOR", "DESK_ADMISSION_HELD", "OWNERSHIP_REFUSED", "PSI_PRESSURE_EXCEEDED",
    "TELEMETRY_MISSING_OR_INVALID", "TELEMETRY_STALE", "TELEMETRY_CLOCK_SKEW", "TELEMETRY_NON_MONOTONIC",
    "TELEMETRY_REUSED", "COMPETING_LEASE_ACTIVE",
})
# A replayed grant can be refused HOLD even though the original was committed,
# and an ownership refusal on replay does not decide the original admission.
# Only the refusals Tools stores as the transaction's own outcome settle a replay.
REPLAYED_PREBIRTH_REFUSALS = PREBIRTH_ADMISSION_REFUSALS - {"DESK_ADMISSION_HELD", "OWNERSHIP_REFUSED"}


class DriverRefusal(ValueError):
    def __init__(self, code, reason, recovery, retry_after=None, scope="current_lane", retry_on=None):
        super().__init__(code)
        effective_retry_on = retry_on
        if effective_retry_on is None and retry_after is None:
            effective_retry_on = "owner_or_tools_evidence_changed"
        self.reply = {
            "code": code,
            "reason": reason,
            "retry_after": retry_after,
            "retry_on": effective_retry_on,
            "next_command": {"argv": list(recovery), "scope": scope},
        }


class _ArgParseRefusal(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class _R34ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise _ArgParseRefusal(str(message))


@contextmanager
def _spawn_gate_lock(attempt):
    lock_path = Path(attempt) / "spawn-gate.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or (info.st_mode & 0o077):
            raise PermissionError("unsafe spawn-gate lock")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


@contextmanager
def _owned_with_wait(attempt, wait_s=0.0):
    if wait_s <= 0.0:
        with owned(attempt):
            yield
        return
    deadline = time.monotonic() + float(wait_s)
    while True:
        try:
            with owned(attempt):
                yield
                return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def _is_owner_locked(attempt):
    lock_path = Path(attempt) / "owner.lock"
    if not os.path.lexists(lock_path):
        return False
    try:
        fd = os.open(lock_path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


class RuntimeUnavailable(Exception):
    def __init__(self, run_id, recovery):
        super().__init__(MISSING_RUNTIME)
        self.reply = {"outcome": "refused", "run": run_id, "code": "DRIVER_RUNTIME_UNAVAILABLE",
                      "reason": f"This interpreter cannot load {MISSING_RUNTIME}; the driver did not run.",
                      "retry_after": None, "retry_on": "owner_or_tools_evidence_changed",
                      "next_command": {"argv": list(recovery), "scope": "after_required_evidence"}}


def transactions(run_id):
    return {op: hash_bytes(canonical(["b5-desk", run_id, op]))[:32] for op in ("grant", "claim", "release")}


def launch_transactions(run_id):
    return {
        op: hash_bytes(canonical(["b5-desk", run_id, op]))[:32]
        for op in ("begin_desk_launch", "register_desk_launch")
    }


def all_transactions(run_id):
    return {**transactions(run_id), **launch_transactions(run_id)}


BOOT_ID_LIMIT = 64
BOOT_ID_FORMAT = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def read_boot_id():
    """Read the kernel boot id with a fixed byte cap and an exact UUID check."""
    with open(BOOT_ID, "rb", buffering=0) as source:
        raw = source.read(BOOT_ID_LIMIT + 1)
    if len(raw) > BOOT_ID_LIMIT:
        raise ValueError("boot id exceeds its size limit")
    value = raw.decode("ascii").removesuffix("\n")
    if not BOOT_ID_FORMAT.fullmatch(value):
        raise ValueError("boot id is not a canonical UUID")
    return value


# Tools outcomes that are not failures: the transaction may still settle, or
# the owner asked for a retry of the same step.
UNCERTAIN_CODES = frozenset({"OUTCOME_UNKNOWN", "OWNER_BUSY", "SERVER_BUSY", "FCBOOTL_UNAVAILABLE"})


def _pending_custody_transaction(custody):
    """Return the Tools transaction whose outcome this owner has not settled, if any."""
    for path in (custody.journal, custody.cleanup):
        record = custody._load(path)
        if record is not None and not record["settled"]:
            return record["request"]["transaction_id"]
    return None


def _startup_failure_proven(error, recovery):
    """True only when the failure proves this start cannot complete.

    An interrupted start, a retryable refusal, an uncertain Tools outcome and any
    refusal whose next step is not the same-run stop are reconciled by their own
    command for the original run, never retired inside ``--open``.
    """
    if isinstance(error, KeyboardInterrupt):
        return False
    if isinstance(error, (DriverRefusal, DeskRefusal)):
        reply = error.reply
        return (reply["code"] not in UNCERTAIN_CODES and reply["retry_after"] is None
                and reply["next_command"]["argv"] == list(recovery))
    return True


def _accepts_keyword(fn, keyword):
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        p.kind == inspect.Parameter.VAR_KEYWORD or p.name == keyword
        for p in params
    )


def command(config, run_id, *arguments):
    """The driver command for one run: its mode and options follow the run."""
    return [sys.executable, "-B", str(Path(__file__).resolve()),
            "--config", str(config), "--run-id", run_id, *arguments]


def options(args, mode=None):
    """The options of one mode: its ledger, plus the replay transaction or superseded run of that mode.

    A recovery built for another mode keeps only what that mode's parser accepts, so an
    emitted --stop never carries --replaces-run and --replay never carries a superseded run.
    """
    if mode is None:
        mode = next(("--" + name for name in ("replay", "open", "stop") if getattr(args, name, False)), "--stop")
    chosen = ["--live-lines", str(Path(args.live_lines).resolve())] if args.live_lines is not None else []
    if mode == "--replay" and args.desk_transaction is not None:
        chosen += ["--desk-transaction", args.desk_transaction]
    if mode == "--open" and getattr(args, "replaces_run", None) is not None:
        chosen += ["--replaces-run", args.replaces_run]
    return chosen


def prepare_attempt(root, run_id, *, create=True):
    attempt = Path(root) / f"desk-{run_id}"
    if not os.path.lexists(attempt):
        if not create:
            return None
        attempt.mkdir(mode=0o700, exist_ok=True)
        sync_directory(attempt.parent)
    info = attempt.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise PermissionError("a private desk attempt journal is required")
    return attempt


def settled(path, record):
    """Return the first record written at path; this run's copy only fills an absent one."""
    if not os.path.lexists(path):
        write_record(path, record)
    return read_record(path)


def read_stop_terminal(path, run_id, recovery):
    if not os.path.lexists(path):
        return None
    try:
        record = read_record(path)
    except (OSError, ValueError, RecursionError):
        record = None
    if not isinstance(record, dict) or record.get("outcome") != "stopped" or record.get("run") != run_id:
        raise DriverRefusal("DESK_CUSTODY_UNPROVED", "The saved desk stop terminal is invalid; retaining custody.",
                            recovery, scope="after_required_evidence")
    return record


def claim_body(grant, create):
    return {**selected(grant, ("host_id", "boot_id", *BINDING)), "boot_owner": OWNER,
            "create_request_sha256": digest(create)}


def load_profile(pin):
    profile = decode(private_read(pin["path"]))
    if digest(profile) != pin["sha256"]:
        raise ValueError("desk profile differs from its pin")
    return profile, pin["sha256"]


def load_desk_adapter(pin):
    source = Path(pin["path"]).read_bytes()
    if hash_bytes(source) != pin["sha256"]:
        raise ValueError("desk adapter pin differs")
    module = ModuleType("b5_desk_adapter")
    module.__file__ = pin["path"]
    exec(compile(source, module.__file__, "exec"), vars(module))
    return module


def read_evidence(path):
    """Read published evidence under the custody Tools requires of it."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb", buffering=0) as source:
        info = os.fstat(source.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o222
                or info.st_uid != os.getuid() or not 0 < info.st_size <= LEDGER_LIMIT):
            raise PermissionError("unsafe independent evidence")
        return source.read(LEDGER_LIMIT + 1)


def publish(root, name, value):
    """Write independent evidence once, never writable, the way Tools reads it."""
    payload = canonical(value)
    path = Path(root) / f"{name}.json"
    if os.path.lexists(path):
        if read_evidence(path) != payload:
            raise ValueError(f"conflicting independent evidence: {name}")
    else:
        temporary = path.with_name(f".{name}.{uuid.uuid4().hex}.tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
                os.fchmod(stream.fileno(), 0o444)
            os.link(temporary, path, follow_symlinks=False)
        finally:
            os.unlink(temporary)
        sync_directory(path.parent)
    return {"id": name, "sha256": hash_bytes(payload)}


class LedgerConflict(ValueError):
    pass


class LedgerFull(ValueError):
    pass


class Ledger:
    """Append a bracket under an exclusive lock on the pinned ledger inode."""

    def __init__(self, path, run_id, what=WHAT, identity=None):
        self.path = Path(path)
        self.run_id = run_id
        self.what = what
        self.identity = identity
        if not self.path.is_absolute() or self.path.resolve(strict=True) != self.path:
            raise ValueError("the LIVE_LINES ledger path must be canonical")

    @staticmethod
    def checked(info):
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o002):
            raise PermissionError("unsafe LIVE_LINES ledger")
        return {"device": str(info.st_dev), "inode": str(info.st_ino)}

    def checked_identity(self, descriptor):
        identity = self.checked(os.fstat(descriptor))
        if self.identity is not None and self.identity != identity:
            raise PermissionError("the pinned LIVE_LINES ledger was replaced")
        return identity

    @staticmethod
    def rows(source, *, end=None, skip_oversized=True):
        for row in preflight.ledger_rows(source, decode, skip_oversized=skip_oversized,
                                         end=end, limit=LEDGER_LIMIT):
            if row.get("event") in ("START", "END"):
                yield row

    @property
    def owner(self):
        return FRONT, self.what, self.run_id

    @staticmethod
    def row_owner(row):
        return row.get("front"), row.get("what"), row.get("run") or row.get("run_id") or row.get("at")

    def reader(self):
        descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        return os.fdopen(descriptor, "rb")

    def verify_identity(self):
        with self.reader() as source:
            self.checked_identity(source.fileno())

    def attempt_rows(self):
        with self.reader() as source:
            self.checked_identity(source.fileno())
            for row in self.rows(source):
                if self.row_owner(row) == self.owner:
                    yield row

    def starts(self):
        # Historical recovery needs to distinguish no START, one START and a duplicate.
        # A START closed by a pre-admission refused END does not bind a later retry.
        active = []
        with closing(self.attempt_rows()) as rows:
            for row in rows:
                if row["event"] == "START":
                    active.append(row)
                    if len(active) > 1:
                        return active[:2]
                elif row["event"] == "END" and row.get("status") == "refused" and len(active) == 1:
                    active.pop()
        return active

    def events(self):
        return {row["event"] for row in self.attempt_rows()}

    @staticmethod
    def line(event, owner, at, **fields):
        front, what, run_id = owner
        return canonical({"event": event, "at": at, "front": front, "what": what, "run": run_id,
                          **fields}) + b"\n"

    def closing_bytes(self, open_runs, at):
        # The pinned release receipt allows 160 ASCII ID characters and a
        # safe integer. This retired row also bounds a pre-grant refusal END.
        return sum(len(self.line("END", owner, at, resource=resource, rc=0, status="retired",
                                 release_receipt="x" * 160, ram_released_bytes=9_007_199_254_740_991))
                   for owner, resource in open_runs)

    def emit(self, event, *, if_started=False, committed=False, **fields):
        descriptor = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "r+b") as log:
            fd = log.fileno()
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.checked_identity(fd)
            scanned = 0
            active_start = closed_end = None
            conflict_at_start = False
            holders, open_runs = [], set()

            def decode_checked(line):
                record = decode(line)
                if isinstance(record, dict) and self.row_owner(record) == self.owner and bytes(line[:1]) != b"{":
                    raise ValueError("unframed owner scheduling record")
                return record

            def apply_record(record):
                nonlocal active_start, closed_end, conflict_at_start
                owner, resource = self.row_owner(record), record.get("resource")
                started = record["event"] == "START"
                if owner == self.owner:
                    if started:
                        if self.what == WHAT:
                            if active_start is not None or (
                                    closed_end is not None and closed_end.get("status") != "refused"):
                                raise LedgerConflict("the existing scheduling record differs from this transition")
                            if event == "START" and any(
                                    record.get(key) != value for key, value in fields.items()):
                                raise LedgerConflict("the existing scheduling record differs from this transition")
                            conflict_at_start = (
                                event == "START" and any(holder != self.owner for holder in holders)
                            )
                        active_start = record
                        closed_end = None
                    else:
                        if self.what == WHAT and active_start is None:
                            raise LedgerConflict("the existing scheduling record differs from this transition")
                        active_start = None
                        closed_end = record
                        conflict_at_start = False
                if event != "START":
                    return
                if self.what == WHAT and resource == fields["resource"]:
                    if started:
                        holders.append(owner)
                    elif owner in holders:
                        holders.remove(owner)
                if owner[:2] == (FRONT, WHAT) and isinstance(owner[2], str) and isinstance(resource, str):
                    if started:
                        open_runs.add((owner, resource))
                    else:
                        open_runs.discard((owner, resource))

            def scan_to(target, *, allow_oversized):
                for row in preflight.ledger_rows(log, decode_checked, skip_oversized=allow_oversized,
                                                 end=target, limit=LEDGER_LIMIT):
                    if row.get("event") in ("START", "END"):
                        apply_record(row)

            def refuse_open_start(at, *, conflicted):
                code = "LIVE_LINES_CONFLICT" if conflicted else "LIVE_LINES_FULL"
                end_row = self.line("END", self.owner, at, resource=fields["resource"],
                                    rc=1, status="refused", code=code)
                if os.write(fd, end_row) != len(end_row):
                    raise OSError("short LIVE_LINES record")
                os.fsync(fd)
                if conflicted:
                    raise LedgerConflict("another front owns the requested desk resource")
                raise LedgerFull("LIVE_LINES lacks admission headroom for the scheduling record and its closure.")

            for _ in range(64):
                size = os.fstat(fd).st_size
                if size > scanned:
                    log.seek(size - 1)
                    if log.read(1) not in (b"\n", b"\r"):
                        # Preserve the old bytes and frame a record interrupted before its delimiter.
                        os.write(fd, b"\n")
                        os.fsync(fd)
                        size = os.fstat(fd).st_size
                    log.seek(scanned)
                    scan_to(size, allow_oversized=(event != "START" or size >= LEDGER_LIMIT))
                    scanned = size
                    if os.fstat(fd).st_size == scanned:
                        break
                else:
                    break
            else:
                if event == "END" and closed_end is not None and (
                        self.what != WHAT or all(closed_end.get(k) == v for k, v in fields.items())):
                    os.fsync(fd)
                    return False
                if event == "START" and active_start is not None and committed and not conflict_at_start:
                    os.fsync(fd)
                    return False
                raise LedgerConflict("LIVE_LINES changed continuously during scheduling")

            at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            if event == "END":
                if active_start is None:
                    if closed_end is not None:
                        if self.what != WHAT or all(closed_end.get(k) == v for k, v in fields.items()):
                            os.fsync(fd)
                            return False
                        if if_started and closed_end.get("status") == "refused":
                            os.fsync(fd)
                            return False
                        raise LedgerConflict("the existing scheduling record differs from this transition")
                    if self.what == WHAT:
                        if if_started:
                            return False
                        raise LedgerConflict("the exact scheduling START is missing")
                elif self.what == WHAT and active_start.get("resource") != fields.get("resource"):
                    raise LedgerConflict("the exact scheduling START is missing")
                row = self.line(event, self.owner, at, **fields)
                if os.write(fd, row) != len(row):
                    raise OSError("short LIVE_LINES record")
                os.fsync(fd)
                return True

            if active_start is not None:
                if self.what == WHAT and not committed:
                    conflicted = conflict_at_start or any(holder != self.owner for holder in holders)
                    over_limit = (scanned >= LEDGER_LIMIT
                                  or scanned + self.closing_bytes(open_runs, at) > LEDGER_LIMIT)
                    if conflicted or over_limit:
                        refuse_open_start(at, conflicted=conflicted)
                elif self.what == WHAT and conflict_at_start:
                    refuse_open_start(at, conflicted=True)
                os.fsync(fd)
                return False

            if holders:
                raise LedgerConflict("another front owns the requested desk resource")
            row = self.line(event, self.owner, at, **fields)
            projected_runs = open_runs | ({(self.owner, fields["resource"])} if self.what == WHAT else set())
            if (scanned >= LEDGER_LIMIT
                    or scanned + len(row) + self.closing_bytes(projected_runs, at) > LEDGER_LIMIT):
                raise LedgerFull("LIVE_LINES lacks admission headroom for the scheduling record and its closure.")
            if os.write(fd, row) != len(row):
                raise OSError("short LIVE_LINES record")
            os.fsync(fd)
            if self.what == WHAT:
                post_size = os.fstat(fd).st_size
                if post_size < scanned + len(row):
                    raise ValueError("LIVE_LINES was truncated during admission.")
                if post_size > scanned + len(row):
                    log.seek(post_size - 1)
                    if log.read(1) not in (b"\n", b"\r"):
                        os.write(fd, b"\n")
                        os.fsync(fd)
                        post_size = os.fstat(fd).st_size
                    log.seek(scanned)
                    scan_to(post_size, allow_oversized=(post_size >= LEDGER_LIMIT))
                    if active_start is None:
                        raise LedgerConflict("concurrent unlocked append corrupted START framing")
                    conflicted = conflict_at_start or any(holder != self.owner for holder in holders)
                    over_limit = (post_size >= LEDGER_LIMIT
                                  or post_size + self.closing_bytes(open_runs, at) > LEDGER_LIMIT)
                    if conflicted or over_limit:
                        refuse_open_start(at, conflicted=conflicted)
        return True


def identities(members):
    return [(member["pid"], member["role"], member["start_ticks"]) for member in members]


def checked_launch(inventory, claim, cgroup_root, attempt_id, recovery):
    valid = isinstance(inventory, dict) and set(inventory) == LAUNCH_FIELDS
    members = inventory.get("members") if valid else None
    valid = (valid and isinstance(members, list) and bool(members)
             and all(isinstance(member, dict) and set(member) == {"pid", "role", "start_ticks"}
                     and member["role"] in {"runtime", "supervisor", "helper"} for member in members))
    if valid:
        scope, sockets = inventory["scope"], inventory["sockets"]
        roles = [member["role"] for member in members]
        valid = (inventory["schema"] == "vp.qemu_desk_launch/v1"
                 and canonical(inventory["claim"]) == canonical(claim)
                 and isinstance(inventory["incarnation"], str) and bool(inventory["incarnation"])
                 and isinstance(scope, dict) and set(scope) == {"path", "device", "inode", "invocation_id"}
                 and scope["path"] == str(Path(cgroup_root) / f"{attempt_id}.scope")
                 and isinstance(sockets, dict) and set(sockets) == {"control", "guest_ready", "xpra", "helpers"}
                 and isinstance(sockets["helpers"], list)
                 and len(set(identities(members))) == len(members)
                 and roles.count("runtime") == 1 and roles.count("supervisor") == 1)
    if not valid:
        raise DriverRefusal("DESK_INVENTORY_INVALID",
                            "The desk launch did not return a complete inventory for this claim.", recovery)
    return inventory


_GUARDIAN_BYTES = re.compile(r"\A([1-9][0-9]*)(?:([KMGT])i?B?)?\Z")
_GUARDIAN_UNITS = {None: 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}


def _guardian_byte_limit(value):
    if type(value) is int and 1 <= value < 2 ** 53:
        return value
    if not isinstance(value, str):
        return None
    match = _GUARDIAN_BYTES.fullmatch(value.strip())
    if match is None:
        return None
    amount = int(match.group(1), 10) * _GUARDIAN_UNITS[match.group(2)]
    return amount if 1 <= amount < 2 ** 53 else None


def _guardian_cpu_count(value):
    if type(value) is int and 1 <= value <= 4096:
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    cpus = set()
    for token in re.split(r"[,\s]+", value.strip()):
        if not token:
            continue
        if "-" in token:
            left, sep, right = token.partition("-")
            if not (sep and left.isascii() and right.isascii() and left.isdigit() and right.isdigit()):
                return None
            lo, hi = int(left, 10), int(right, 10)
            if lo > hi or hi > 4096:
                return None
            cpus.update(range(lo, hi + 1))
        else:
            if not (token.isascii() and token.isdigit()):
                return None
            cpu = int(token, 10)
            if cpu > 4096:
                return None
            cpus.add(cpu)
    return len(cpus) if cpus else None


def parse_desk_guardian(policy):
    """Normalize a desk guardian or systemd cell guardian into canonical cgroup limits."""
    if not isinstance(policy, dict):
        return None
    flat_fields = {"memory_high", "memory_max", "memory_swap_max", "cpu_quota_us", "cpu_period_us", "pids_max"}
    if set(policy) == flat_fields:
        if (all(type(policy[k]) is int for k in flat_fields)
                and policy["memory_high"] >= 1
                and policy["memory_max"] >= policy["memory_high"]
                and policy["memory_swap_max"] == 0
                and policy["cpu_quota_us"] >= 1
                and policy["cpu_period_us"] >= 1
                and policy["pids_max"] >= 1):
            return dict(policy)
        return None
    props = policy.get("properties")
    if not isinstance(props, dict):
        return None
    mem_high = _guardian_byte_limit(props.get("MemoryHigh"))
    mem_max = _guardian_byte_limit(props.get("MemoryMax"))
    swap_raw = props.get("MemorySwapMax", 0)
    swap_ok = (swap_raw == 0 and type(swap_raw) is not bool) or swap_raw == "0"
    tasks_max = props.get("TasksMax")
    cpu_count = _guardian_cpu_count(props.get("AllowedCPUs"))
    if (mem_high is None or mem_max is None or mem_high > mem_max or not swap_ok
            or type(tasks_max) is not int or tasks_max < 1 or cpu_count is None):
        return None
    return {
        "memory_high": mem_high,
        "memory_max": mem_max,
        "memory_swap_max": 0,
        "cpu_quota_us": cpu_count * 100_000,
        "cpu_period_us": 100_000,
        "pids_max": tasks_max,
    }


def load_guardian_policy(config, profile, retry):
    """Verify guardian policy strictly under FC_BOOT_CONTRACT RFC 8785 JCS rules.

    FC_BOOT_CONTRACT.md:27,33: "Production emitters and verifiers must implement
    full UTF-8 RFC 8785 JCS [CITED] and reject duplicate JSON keys at every depth
    before canonicalization. For the JSON digest preimages below, hash the complete
    canonical value with SHA-256 and omit the trailing LF."
    guardian_policy_sha256 binds "The complete immutable effective guardian policy
    JSON object selected for the capsule". Raw file SHA-256 pins (raw-sha256) are
    refused without weakening the check.
    """
    guardian_cfg = config.get("guardian") if isinstance(config, dict) else None
    if (not isinstance(guardian_cfg, dict)
            or not isinstance(guardian_cfg.get("path"), str)
            or not isinstance(guardian_cfg.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", guardian_cfg["sha256"])):
        raise DriverRefusal(
            "DESK_GUARDIAN_POLICY_MISMATCH",
            "The owner configuration lacks a valid guardian policy path and JCS SHA-256 pin.",
            retry, None, "after_required_evidence",
        )
    digest_mode = guardian_cfg.get("digest_mode") or guardian_cfg.get("guardian_digest_mode")
    if digest_mode is not None and digest_mode != "jcs-sha256":
        raise DriverRefusal(
            "DESK_GUARDIAN_POLICY_MISMATCH",
            "FC_BOOT_CONTRACT requires RFC 8785 JCS SHA-256 for guardian_policy_sha256; raw-sha256 mode is refused.",
            retry, None, "after_required_evidence",
        )
    try:
        raw = private_read(guardian_cfg["path"])
    except (OSError, ValueError) as error:
        raise DriverRefusal(
            "DESK_GUARDIAN_POLICY_MISMATCH",
            f"Guardian policy failed strict RFC 8785 JCS read: {error}",
            retry, None, "after_required_evidence",
        ) from error
    try:
        policy, policy_pin = parse_guardian_policy(raw, recovery=retry)
    except GuardianPolicyMismatch as error:
        raise DriverRefusal(
            "DESK_GUARDIAN_POLICY_MISMATCH",
            error.reason,
            retry, None, "after_required_evidence",
        ) from error
    raw_pin = hash_bytes(raw)
    if policy_pin != guardian_cfg["sha256"] or profile.get("guardian_policy_sha256") != policy_pin:
        if raw_pin in {guardian_cfg["sha256"], profile.get("guardian_policy_sha256")} and raw_pin != policy_pin:
            reason = (
                f"Guardian policy digest mismatch: FC_BOOT_CONTRACT requires RFC 8785 JCS SHA-256 "
                f"({policy_pin}) without trailing LF for guardian_policy_sha256, not raw-sha256 ({raw_pin})."
            )
        else:
            reason = "The guardian policy JCS SHA-256 differs from the desk profile or owner pin."
        raise DriverRefusal("DESK_GUARDIAN_POLICY_MISMATCH", reason, retry, None, "after_required_evidence")
    limits = parse_desk_guardian(policy)
    if limits is None:
        raise DriverRefusal(
            "DESK_GUARDIAN_POLICY_MISMATCH",
            "The pinned guardian policy does not define valid desk cgroup limits.",
            retry, None, "after_required_evidence",
        )
    return policy, limits


def check_guardian(scope, policy, recovery):
    """Read back the desk guardian limits before the desk takes guest work."""
    try:
        limits = {name: (scope / name).read_text(encoding="ascii").strip() for name in (*GUARDIAN, "cpu.max")}
    except (OSError, UnicodeError) as error:
        raise DriverRefusal(
            "DESK_GUARDIAN_MISMATCH",
            f"Desk scope guardian readback failed: {error}",
            recovery,
        ) from error
    if (any(limits[name] != str(policy[field]) for name, field in GUARDIAN.items())
            or limits["cpu.max"] != f'{policy["cpu_quota_us"]} {policy["cpu_period_us"]}'):
        # The desk stays charged until the lane stops and retires it.
        raise DriverRefusal("DESK_GUARDIAN_MISMATCH",
                            "A desk scope limit differs from the pinned guardian policy.", recovery)


def _guardian_controls(policy):
    return {**{name: str(policy[field]) for name, field in GUARDIAN.items()},
            "cpu.max": f'{policy["cpu_quota_us"]} {policy["cpu_period_us"]}'}


def _read_guardian_at(scope_fd):
    values = {}
    for name in (*GUARDIAN, "cpu.max"):
        control = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=scope_fd)
        with os.fdopen(control, "rb") as stream:
            values[name] = stream.read(4096).decode("ascii").strip()
    return values


def restore_guardian(attempt, scope, policy, recovery):
    """Write the pinned guardian limits back to the owned desk scope and prove them by readback.

    Only a stop calls this, for a desk that never served: the restored limits let
    Tools register the birth it must see before the desk is reaped, so the original
    run settles exactly once. The scope is addressed by the device and inode of the
    staged inventory. Without a proven restoration nothing is torn down.
    """
    expected = _guardian_controls(policy)
    refusal = DriverRefusal("DESK_GUARDIAN_MISMATCH",
                            f"A desk scope limit differs from the pinned guardian policy and was not restored; {HELD}.",
                            recovery, None, "after_required_evidence")
    try:
        scope_fd = os.open(scope["path"], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as error:
        raise refusal from error
    try:
        info = os.fstat(scope_fd)
        if (str(info.st_dev), str(info.st_ino)) != (str(scope["device"]), str(scope["inode"])):
            raise refusal
        before = _read_guardian_at(scope_fd)
        for name, value in expected.items():
            if before[name] != value:
                control = os.open(name, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=scope_fd)
                try:
                    os.write(control, f"{value}\n".encode("ascii"))
                finally:
                    os.close(control)
        after = _read_guardian_at(scope_fd)
    except (OSError, UnicodeError) as error:
        raise refusal from error
    finally:
        os.close(scope_fd)
    if after != expected:
        raise refusal
    settled(attempt / "guardian-restored.json", {"scope": scope, "policy": expected, "before": before, "after": after})


def verify_live_opened_desk(attempt, custody, config, adapter, opened, recovery, retry, *, config_path=None):
    """Re-verify lease freshness, guardian limits, OS membership, and live bridge/Core join before returning terminal-open.json."""
    if os.path.lexists(attempt / "terminal-stop.json") or os.path.lexists(attempt / "stop-request.json"):
        raise DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested for this desk.", recovery)
    expires_raw = opened.get("expires_mono_ns") if isinstance(opened, dict) else None
    if not isinstance(expires_raw, str) or not expires_raw.isdigit() or custody.clock() >= int(expires_raw):
        raise DriverRefusal("GRANT_EXPIRED", "The opened desk grant has expired; retire the desk.", recovery)
    try:
        profile, _ = load_profile(config["profile"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DriverRefusal("DESK_PROFILE_INVALID", f"Desk profile verification failed: {error}",
                            retry, None, "after_required_evidence") from error
    _, policy_limits = load_guardian_policy(config, profile, retry)
    launch_ref = opened.get("launch") if isinstance(opened, dict) else None
    if (not isinstance(launch_ref, dict)
            or not isinstance(launch_ref.get("id"), str) or not launch_ref["id"]
            or not isinstance(launch_ref.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", launch_ref["sha256"])):
        raise DriverRefusal("DESK_INVENTORY_INVALID", f"Opened desk record lacks a verified launch reference; {HELD}.", recovery)
    if not os.path.lexists(attempt / "launch.json"):
        raise DriverRefusal("DESK_LAUNCH_UNKNOWN", f"Opened desk lacks launch.json inventory; {HELD}.",
                            recovery, None, "after_required_evidence")
    launch = read_record(attempt / "launch.json")
    inventory = launch.get("inventory") if isinstance(launch, dict) else None
    if not isinstance(inventory, dict) or launch.get("evidence_ref") != launch_ref:
        raise DriverRefusal("DESK_INVENTORY_INVALID", f"Opened desk launch inventory is invalid; {HELD}.", recovery)
    grant, claim = load_grant(attempt, custody, recovery)
    checked_launch(inventory, claim, config["cgroup_root"], grant["attempt_id"], recovery)
    launch_receipt = launch.get("launch_receipt")
    launch_token = launch.get("launch_token")
    run_id_val = opened.get("run")
    if (not isinstance(launch_receipt, dict) or not isinstance(launch_token, str)
            or not isinstance(run_id_val, str) or not RUN_ID.fullmatch(run_id_val)):
        raise DriverRefusal("DESK_CUSTODY_UNPROVED", f"Opened desk lacks a signed launch receipt; {HELD}.",
                            recovery, None, "after_required_evidence")
    try:
        ltx = launch_transactions(run_id_val)
        custody.verify_launch_receipt(launch_receipt, grant, launch_token, launch_ref, ltx["register_desk_launch"])
        if hasattr(custody, "_verify_launch_receipt_inventory"):
            custody._verify_launch_receipt_inventory(
                launch_receipt, ltx["register_desk_launch"],
                intent_transaction_id=launch.get("intent_transaction_id"),
                expected_inventory=inventory,
            )
    except DeskRefusal as error:
        raise DriverRefusal("DESK_CUSTODY_UNPROVED", f"Opened desk launch receipt verification failed; {HELD}.",
                            recovery, None, "after_required_evidence") from error
    scope = Path(inventory["scope"]["path"])
    check_guardian(scope, policy_limits, recovery)
    proc_root = Path(config.get("proc_root") or getattr(adapter, "PROC", None) or "/proc")
    members = inventory["members"]
    member_pids = {row["pid"] for row in members}
    settle_deadline = time.monotonic() + 0.5
    while True:
        try:
            scoped_pids = {int(x) for x in (scope / "cgroup.procs").read_text(encoding="ascii").split()}
        except (OSError, UnicodeError, ValueError) as error:
            raise DriverRefusal("DESK_STALE_OPEN", f"Opened desk cgroup membership unreadable: {error}; {HELD}.", recovery) from error
        if scoped_pids == member_pids:
            break
        # A previous dispatch can still be retiring its surface helper.
        # Only an exact settled census passes, and missing members never retry.
        remaining = settle_deadline - time.monotonic()
        if not member_pids.issubset(scoped_pids) or remaining <= 0:
            raise DriverRefusal("DESK_STALE_OPEN", f"Opened desk cgroup membership changed; {HELD}.", recovery)
        time.sleep(min(0.02, remaining))
    for row in members:
        pid = row["pid"]
        ticks = str(row["start_ticks"])
        try:
            raw = (proc_root / str(pid) / "stat").read_text(encoding="ascii")
            actual_ticks = raw[raw.rindex(")") + 2:].split()[19]
        except (OSError, UnicodeError, ValueError, IndexError) as error:
            raise DriverRefusal("DESK_STALE_OPEN", f"Registered desk member {pid} is absent: {error}; {HELD}.", recovery) from error
        if actual_ticks != ticks:
            raise DriverRefusal("DESK_STALE_OPEN", f"Registered desk member {pid} start_ticks changed; {HELD}.", recovery)
    if adapter is not None and hasattr(adapter, "observe_live"):
        if hasattr(adapter, "bind_owner"):
            bind_kw = {"recovery": recovery, "retry": retry}
            if config_path is not None and _accepts_keyword(adapter.bind_owner, "config_path"):
                bind_kw["config_path"] = config_path
            adapter.bind_owner(config, policy_limits, **bind_kw)
        live = adapter.observe_live(inventory, attempt)
        if not isinstance(live, dict) or live.get("ok") is not True:
            reason = live.get("reason") if isinstance(live, dict) else "live_probe_failed"
            raise DriverRefusal(
                "DESK_STALE_OPEN",
                f"Opened desk failed live guardian/OS/xpra/Core recheck ({reason}); {HELD}.",
                recovery,
            )
    return opened


def load_grant(attempt, custody, recovery):
    try:
        grant = read_record(attempt / "grant.json")
        create = read_record(attempt / "create.json")
        claim = read_record(attempt / "claim.json")
    except FileNotFoundError as error:
        raise DriverRefusal("DESK_NOT_OPEN", "This run has no claimed desk journal.", recovery) from error
    tx = grant.get("admission_request_id") if isinstance(grant, dict) else None
    custody._verify_grant(grant, tx)
    if claim != claim_body(grant, create):
        raise ValueError("desk claim journal differs from its grant")
    return grant, claim


def require_tools_ready(live_lines, endpoint, *, retry=None):
    problem = preflight.check_tools(live_lines, endpoint)
    if problem:
        code, reason = problem
        if retry is not None:
            raise DriverRefusal(code, reason, retry, preflight.RETRY_AFTER)
        transient = code in preflight.TRANSIENT
        check = preflight.scoped("--check", "--live-lines", str(live_lines), "--socket", str(endpoint))
        raise DriverRefusal(code, reason, check, preflight.RETRY_AFTER if transient else None,
                            "current_lane" if transient else "after_required_evidence")


def readiness_refusal(attempt):
    """Read the saved refusal for a desk cancelled before launch."""
    for name in ("withdrawn-grant.json", "launch.json"):
        try:
            return read_record(attempt / name).get("readiness_refusal")
        except FileNotFoundError:
            continue
    return None


def record_start(ledger, grant):
    start = ledger.starts()
    if start:
        if (len(start) != 1 or not isinstance(start[0].get("resource"), str)
                or start[0].get("profile_sha256") != grant["profile_sha256"]
                or (start[0].get("admission_request_id") != grant["admission_request_id"]
                    and start[0].get("admission_receipt") != grant["receipt_ref"]["sha256"])):
            raise LedgerConflict("the desk scheduling START does not bind the grant")
        return start[0]["resource"]
    # Older records used the signed attempt ID as their resource.
    desk = f"vm-desk:{grant['attempt_id']}"
    ledger.emit("START", resource=desk, attempt_id=grant["attempt_id"], profile_sha256=grant["profile_sha256"],
                ram_reservation_bytes=grant["ram_reservation_bytes"], admission_receipt=grant["receipt_ref"]["sha256"])
    return desk


def hold_unclaimed(attempt, grant, recovery, remaining):
    retry_after = (remaining + 999_999_999) // 1_000_000_000
    refusal = DriverRefusal("DESK_UNCLAIMED_RELEASE_PENDING",
                            "Tools withdrew desk readiness. The unclaimed RAM charge is held until expiry.",
                            recovery, retry_after)
    refusal.reply.update(disposition="held_until_expiry", expires_mono_ns=grant["expires_mono_ns"],
                         ram_reserved_bytes=grant["ram_reservation_bytes"])
    settled(attempt / "unclaimed-release-held.json", refusal.reply)
    raise refusal


def retire_unclaimed(attempt, custody, ledger, run_id, recovery):
    """Retire an unclaimed grant using the signed Tools tombstone transaction."""
    terminal = proven_stop_terminal(attempt, custody, run_id, recovery)
    if terminal is not None:
        return terminal
    grant = read_record(attempt / "grant.json")
    custody._verify_grant(grant, transactions(run_id)["grant"])
    if grant["admission_request_id"] != transactions(run_id)["grant"]:
        raise ValueError("withdrawn desk grant differs from this attempt")
    desk = record_start(ledger, grant)
    expiry = hash_bytes(canonical(["desk-expiry", transactions(run_id)["grant"]]))[:32]
    early_path = attempt / "early-release.json"
    declined = attempt / "early-release-declined.json"
    remaining = int(grant["expires_mono_ns"]) - custody.clock()
    early = None
    if not os.path.lexists(declined):
        rel3 = {"transaction_id": grant["admission_request_id"], "operation": "desk-release"}
        legacy = {"transaction_id": early_fence_transaction(grant)}
        if os.path.lexists(early_path):
            # An outstanding send is replayed independently of the current advertisement.
            early = read_record(early_path)
            if early not in (legacy, rel3):
                raise ValueError("early release journal differs from this grant")
        elif remaining > 0 and preflight.early_release_advertised(ledger.path, custody.path):
            record_once(early_path, rel3)
            early = rel3
    if early is None and remaining > 0:
        hold_unclaimed(attempt, grant, recovery, remaining)
    try:
        if early is not None and early.get("operation") == "desk-release":
            receipt = custody.withdraw_unclaimed(grant)
        else:
            receipt = custody.fence_unclaimed(grant, early["transaction_id"] if early else expiry)
    except DeskRefusal as error:
        code = error.reply["code"]
        if code == "OUTCOME_UNKNOWN":
            raise
        if early is not None and code in {"NOT_FENCEABLE", "NOT_WITHDRAWABLE", "GRANT_EXPIRED"}:
            record_once(declined, {**early, "code": code})
            remaining = int(grant["expires_mono_ns"]) - custody.clock()
            if remaining > 0:
                hold_unclaimed(attempt, grant, recovery, remaining)
            return retire_unclaimed(attempt, custody, ledger, run_id, recovery)
        if code == "GRANT_ALREADY_CLAIMED":
            raise DriverRefusal(
                code,
                f"Tools reports the desk grant is already claimed without a local claim receipt; {HELD}.",
                recovery, None, "after_required_evidence",
            ) from error
        raise DriverRefusal(code, error.reply["reason"], recovery, error.reply["retry_after"]) from error
    return finish_stop(attempt, ledger, run_id, desk, receipt)


def finish_refused_grant(attempt, ledger, resource):
    result = read_record(attempt / "pregrant-refusal.json")
    ledger.emit("END", if_started=True, resource=resource, rc=1, status="refused", code=result["code"])
    raise DriverRefusal(result["code"], result["reason"], result["next_command"]["argv"], result["retry_after"])


def grant_may_have_been_sent(attempt, custody, admission_id):
    if os.path.lexists(attempt / "grant-dispatch.json") or custody.has_admission(admission_id):
        return True
    path = attempt / "grant-intent.json"
    return os.path.lexists(path) and read_record(path).get("dispatch_journaled") is not True


def record_grant_dispatch(attempt, request):
    record_once(attempt / "grant-dispatch.json",
                {"transaction_id": request["transaction_id"], "request_sha256": digest(request["body"])})


def _resolve_attempt_invocation_id(attempt, config, custody, ledger, run_id):
    attempt = Path(attempt)
    if os.path.lexists(attempt / "desk-custody.json"):
        try:
            cust_d = read_record(attempt / "desk-custody.json")
            if isinstance(cust_d, dict) and isinstance(cust_d.get("scope"), dict):
                sinv = cust_d["scope"].get("invocation_id")
                if isinstance(sinv, str) and sinv:
                    return sinv, sinv, None
        except (OSError, ValueError):
            pass
    tools_inv = None
    if os.path.lexists(attempt / "attempt.json"):
        try:
            hdr = read_record(attempt / "attempt.json")
            if isinstance(hdr, dict) and isinstance(hdr.get("tools_invocation_id"), str) and hdr["tools_invocation_id"]:
                tools_inv = hdr["tools_invocation_id"]
        except (OSError, ValueError):
            pass
    if tools_inv is None and ledger is not None and custody is not None:
        try:
            pub, prob = preflight.ledger_publication(ledger.path, custody.path)
            if not prob and isinstance(pub, dict) and isinstance(pub.get("invocation_id"), str) and pub["invocation_id"]:
                tools_inv = pub["invocation_id"]
        except Exception:
            pass
    inv_id = tools_inv or f"owner-fenced:{run_id}"
    return inv_id, None, tools_inv


def _seal_driver_never_started(attempt, run_id, grant, sign, *, custody_stage, reason, invocation_id,
                               scope_invocation_id=None, tools_invocation_id=None, intent_receipt=None,
                               outcome_doc=None, replay=False):
    attempt = Path(attempt)
    boot_id = grant["boot_id"] if isinstance(grant, dict) and isinstance(grant.get("boot_id"), str) else read_boot_id()
    attempt_id = grant["attempt_id"]
    has_intent = isinstance(intent_receipt, dict)
    doc = {
        "schema": "vp.qemu_desk_never_spawned/v1",
        "run_id": run_id,
        "attempt_id": attempt_id,
        "boot_id": boot_id,
        "invocation_id": invocation_id,
        "scope_invocation_id": scope_invocation_id,
        "tools_invocation_id": tools_invocation_id,
        "custody_stage": custody_stage,
        "intent_issued": has_intent,
        "gate_closed": True,
        "spawn_in_progress": False,
        "spawned": False,
        "launch_token": intent_receipt["launch_token"] if has_intent else None,
        "intent_transaction_id": intent_receipt["transaction_id"] if has_intent else None,
        "intent_receipt_sha256": digest(intent_receipt) if has_intent else None,
        "outcome_sha256": digest(outcome_doc) if isinstance(outcome_doc, dict) else None,
        "reason": reason,
        "recorded_mono_ns": str(time.monotonic_ns()),
    }
    path = attempt / "desk-never-spawned.json"
    if replay:
        try:
            previous = read_record(path)
        except FileNotFoundError:
            pass
        else:
            recorded = previous.get("recorded_mono_ns") if isinstance(previous, dict) else None
            if not isinstance(recorded, str) or not re.fullmatch(r"[0-9]+", recorded):
                raise ValueError("invalid never-spawned observation time")
            doc["recorded_mono_ns"] = recorded
        signed_doc = sign(doc)
        record_once(path, signed_doc)
    else:
        signed_doc = sign(doc)
        write_record(path, signed_doc, replace=True)
    return signed_doc


def _attempt_header(run_id, tx, body, config, ledger, ledger_identity, profile, invocation_id):
    header = {
        "run": run_id, "transactions": tx, "admission_sha256": digest(body),
        "owner_sha256": owner_identity(config), "tools_revision": preflight.TOOLS_REVISION,
        "ledger": {"path": str(ledger.path), **ledger_identity},
        "resource": f"vm-desk:{profile['profile_id']}",
    }
    if invocation_id is not None:
        header["tools_invocation_id"] = invocation_id
    return header


def _existing_grant_invocation(ledger, custody, grant, retry):
    before = preflight.active_invocation()
    require_tools_ready(ledger.path, custody.path, retry=retry)
    publication, problem = preflight.ledger_publication(ledger.path, custody.path)
    after = preflight.active_invocation()
    if (problem or before is None or after is None or before[0] != after[0]
            or not isinstance(publication, dict) or publication.get("event") != "READY"
            or publication.get("invocation_id") != after[0]
            or int(grant["issued_mono_ns"]) + time.time_ns() - time.monotonic_ns() < after[1]):
        raise DriverRefusal(
            "TOOLS_NEXT_INVOCATION_CHANGED",
            "Cannot join the existing grant to a stable Tools InvocationID.",
            retry, None, "after_required_evidence",
        )
    return after[0]


def open_desk(attempt, custody, config, adapter, ledger, run_id, recovery, retry, *, config_path=None, keys=None, replaces_run=None):
    if keys is None:
        keys = load_signers(config)
    tools_key, main_key, sign = keys
    if os.path.lexists(attempt / "pregrant-refusal.json"):
        finish_refused_grant(attempt, ledger, read_record(attempt / "attempt.json")["resource"])
    refused = readiness_refusal(attempt)
    if refused is not None:
        if os.path.lexists(attempt / "withdrawn-grant.json"):
            retire_unclaimed(attempt, custody, ledger, run_id, recovery)
        raise DriverRefusal(refused["code"], refused["reason"], recovery, refused["retry_after"])
    if os.path.lexists(attempt / "terminal-stop.json") or os.path.lexists(attempt / "release.json"):
        terminal = attempt / "terminal-stop.json"
        stopped = read_stop_terminal(terminal, run_id, recovery)
        if stopped is not None and stopped.get("release_basis") == "never_started":
            raise DriverRefusal("DESK_NEVER_STARTED", "The desk was retired before any VM birth.", recovery)
        raise DriverRefusal(
            "DESK_STOP_REQUESTED",
            "This desk run was already retired without an active surface.",
            recovery,
        )
    if adapter is None:
        # Nothing could launch or observe this desk, so its debit could never be retired from here.
        raise DriverRefusal("DESK_ADAPTER_UNAVAILABLE",
                            "The pinned desk adapter is required to open a desk; nothing was reserved.",
                            retry, None, "after_required_evidence")
    try:
        profile, pin = load_profile(config["profile"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DriverRefusal("DESK_PROFILE_INVALID", f"Desk profile verification failed: {error}",
                            retry, None, "after_required_evidence") from error
    if pin != preflight.DESK_PROFILE_SHA256:
        raise DriverRefusal("DESK_PROFILE_UNQUALIFIED", "The configured profile differs from the desk READY pin.",
                            retry, None, "after_required_evidence")
    _, policy_limits = load_guardian_policy(config, profile, retry)
    if os.path.lexists(attempt / "stop-request.json") or os.path.lexists(attempt / "desk-stop-fenced.json"):
        if not os.path.lexists(attempt / "attempt.json") and not os.path.lexists(attempt / "grant.json") and ledger is not None:
            tx_early = transactions(run_id)
            body_early = custody.admission_body(profile, pin, tx_early["grant"])
            led_id_early = ledger.checked(ledger.path.lstat())
            hdr_early = {
                "run": run_id, "transactions": tx_early, "admission_sha256": digest(body_early),
                "owner_sha256": owner_identity(config), "tools_revision": preflight.TOOLS_REVISION,
                "ledger": {"path": str(ledger.path), **led_id_early},
                "resource": f"vm-desk:{profile['profile_id']}",
            }
            record_once(attempt / "attempt.json", hdr_early)
            record_once(attempt / "live-lines.json", {"path": str(ledger.path), "identity": led_id_early})
            stop_ref = DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested for this desk.", recovery)
            record_once(attempt / "pregrant-refusal.json", stop_ref.reply)
            finish_refused_grant(attempt, ledger, hdr_early["resource"])
        raise DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested for this desk.", recovery)
    if hasattr(adapter, "bind_owner"):
        bind_kw = {"recovery": recovery, "retry": retry}
        if config_path is not None and _accepts_keyword(adapter.bind_owner, "config_path"):
            bind_kw["config_path"] = config_path
        adapter.bind_owner(config, policy_limits, **bind_kw)
    tx = transactions(run_id)
    ltx = launch_transactions(run_id)
    rep_target_path = attempt / "replacement-target.json"
    if replaces_run is None and os.path.lexists(rep_target_path):
        try:
            saved_rep = read_record(rep_target_path)
        except (OSError, ValueError) as error:
            raise DriverRefusal(
                "DESK_CUSTODY_UNPROVED",
                "The recorded replacement target is corrupt or unreadable.",
                retry, None, "after_required_evidence",
            ) from error
        if isinstance(saved_rep, dict) and isinstance(saved_rep.get("replaces_run"), str):
            replaces_run = saved_rep["replaces_run"]
    if replaces_run is not None:
        if not RUN_ID.fullmatch(replaces_run) or replaces_run == run_id:
            raise DriverRefusal(
                "INVALID_ARGUMENTS",
                "Replacement target run_id must be a distinct 32-hex run_id.",
                retry, None, "after_required_evidence",
            )
        prior_attempt = attempt.parent / f"desk-{replaces_run}"
        if not os.path.lexists(prior_attempt / "grant.json") or not os.path.lexists(prior_attempt / "claim.json"):
            raise DriverRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Replacement target run lacks authenticated grant and claim records.",
                retry, None, "after_required_evidence",
            )
        try:
            prior_grant = read_record(prior_attempt / "grant.json")
            prior_claim = read_record(prior_attempt / "claim.json")
        except (OSError, ValueError) as error:
            raise DriverRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Replacement target grant or claim record is corrupt or unreadable.",
                retry, None, "after_required_evidence",
            ) from error
        custody._verify_grant(prior_grant, transactions(replaces_run)["grant"])
        if (
            not isinstance(prior_claim, dict)
            or prior_claim.get("attempt_id") != prior_grant.get("attempt_id")
            or prior_claim.get("slot_id") != prior_grant.get("slot_id")
            or prior_claim.get("boot_id") != prior_grant.get("boot_id")
        ):
            raise DriverRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Replacement target claim disagrees with its signed grant.",
                retry, None, "after_required_evidence",
            )
        rep_doc = {
            "schema": "vp.desk_replacement_target/v1",
            "run": run_id,
            "replaces_run": replaces_run,
            "replaces_attempt_id": prior_claim["attempt_id"],
            "replaces_slot_id": prior_claim["slot_id"],
            "replaces_grant_sha256": digest(prior_grant),
        }
        if os.path.lexists(rep_target_path):
            if read_record(rep_target_path) != rep_doc:
                raise DriverRefusal(
                    "DESK_TRANSACTION_MISMATCH",
                    "Replacement target differs from the recorded attempt target.",
                    retry, None, "after_required_evidence",
                )
        else:
            record_once(rep_target_path, rep_doc)
    start = attempt / "attempt.json"
    grant_path, claim_intent = attempt / "grant.json", attempt / "claim-intent.json"
    if not os.path.lexists(grant_path):
        if hasattr(adapter, "validate_before_admission"):
            adapter.validate_before_admission(profile, config, policy_limits, recovery=retry)
        require_tools_ready(ledger.path, custody.path, retry=retry if start.exists() else None)
        body = custody.admission_body(profile, pin, tx["grant"])
        ledger_identity = ledger.checked(ledger.path.lstat())
        pub_latest, pub_prob = preflight.ledger_publication(ledger.path, custody.path)
        invocation_id = pub_latest.get("invocation_id") if not pub_prob and isinstance(pub_latest, dict) else None
        header = _attempt_header(run_id, tx, body, config, ledger, ledger_identity, profile,
                                 invocation_id if isinstance(invocation_id, str) and invocation_id else None)
        record_once(start, header)
        ledger.identity = ledger_identity
        record_once(attempt / "live-lines.json", {"path": str(ledger.path), "identity": ledger_identity})
        may_have_sent = grant_may_have_been_sent(attempt, custody, tx["grant"])
        refused = attempt / "pregrant-refusal.json"
        if not may_have_sent and (os.path.lexists(attempt / "stop-request.json") or os.path.lexists(attempt / "desk-stop-fenced.json")):
            stop_ref = DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested before admission.", recovery)
            record_once(refused, stop_ref.reply)
            finish_refused_grant(attempt, ledger, header["resource"])
        try:
            ledger.emit("START", resource=header["resource"], committed=may_have_sent,
                        admission_request_id=tx["grant"],
                        admission_sha256=header["admission_sha256"], profile_sha256=pin)
        except LedgerConflict as error:
            raise DriverRefusal("LIVE_LINES_CONFLICT", str(error), retry, preflight.RETRY_AFTER) from error
        if not may_have_sent and (os.path.lexists(attempt / "stop-request.json") or os.path.lexists(attempt / "desk-stop-fenced.json")):
            stop_ref = DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested before admission.", recovery)
            record_once(refused, stop_ref.reply)
            finish_refused_grant(attempt, ledger, header["resource"])
        intent = attempt / "grant-intent.json"
        expected = {"transaction_id": tx["grant"], "request_sha256": digest(body)}
        if os.path.lexists(intent):
            if selected(read_record(intent), tuple(expected)) != expected:
                raise DriverRefusal("DESK_TRANSACTION_MISMATCH", "The grant intent differs from the admission.",
                                     retry, None, "after_required_evidence")
        else:
            record_once(intent, {**expected, "dispatch_journaled": True})
        try:
            grant = custody.reserve(profile, pin, tx["grant"],
                                    authorize_request=lambda request, _: record_grant_dispatch(attempt, request))
        except DeskRefusal as error:
            retirement = error.reply.get("retirement")
            if retirement is not None and retirement["claim"] is None:
                record_once(grant_path, retirement["grant"])
                record_once(attempt / "withdrawn-grant.json", {"readiness_refusal": error.reply})
                retire_unclaimed(attempt, custody, ledger, run_id, recovery)
                raise DriverRefusal("GRANT_EXPIRED",
                                    "The desk admission grant expired before claim; its reservation was retired.",
                                    recovery) from error
            if not may_have_sent and error.reply["code"] in PREBIRTH_ADMISSION_REFUSALS:
                reply = error.reply
                if reply["code"] not in {"DESK_ADMISSION_HELD", "OWNERSHIP_REFUSED"}:
                    # The first, correlated Tools refusal carries no grant. Close the
                    # bracket and expose stop to verify it, without resending admission.
                    reply = {**reply, "next_command": {"argv": recovery, "scope": "current_lane"}}
                record_once(refused, reply)
                finish_refused_grant(attempt, ledger, header["resource"])
            raise
        record_once(grant_path, grant)
    else:
        try:
            grant = read_record(grant_path)
            custody._verify_grant(grant, tx["grant"])
            body = custody.admission_body(profile, pin, tx["grant"])
            if ((grant["admission_request_id"], grant["profile_sha256"], grant["priority_class"])
                    != (tx["grant"], pin, profile["priority_class"])
                    or grant["ram_reservation_bytes"] < body["requested_ram_bytes"]):
                raise ValueError("grant and admission differ")
            ledger.verify_identity()
            invocation_id = _existing_grant_invocation(ledger, custody, grant, recovery)
            ledger_identity = ledger.checked(ledger.path.lstat())
            header = _attempt_header(run_id, tx, body, config, ledger, ledger_identity, profile, invocation_id)
            record_once(start, header)
            if _existing_grant_invocation(ledger, custody, grant, recovery) != invocation_id:
                raise ValueError("Tools invocation changed after persisting the attempt")
        except DriverRefusal:
            raise
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise DriverRefusal(
                "DESK_TRANSACTION_MISMATCH",
                "Cannot authenticate the grant and immutable attempt header for this run.",
                recovery, None, "after_required_evidence",
            ) from error
    claim_may_have_run = any(os.path.lexists(attempt / name) for name in
                             ("claim-intent.json", "create.json", "claim.json", "launch-intent.json"))
    record_once(claim_intent, {"transaction_id": tx["claim"]})
    try:
        require_tools_ready(ledger.path, custody.path, retry=retry if claim_may_have_run else None)
    except DriverRefusal as error:
        # An earlier intent may have reached Tools. Resume only with READY and the same transaction.
        if claim_may_have_run:
            raise
        record_once(attempt / "withdrawn-grant.json", {"readiness_refusal": error.reply})
        retire_unclaimed(attempt, custody, ledger, run_id, recovery)
        raise DriverRefusal(error.reply["code"], error.reply["reason"], recovery,
                            error.reply["retry_after"]) from error
    if not claim_may_have_run and (os.path.lexists(attempt / "stop-request.json") or os.path.lexists(attempt / "desk-stop-fenced.json")):
        stop_ref = DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested before claim.", recovery)
        record_once(attempt / "withdrawn-grant.json", {"readiness_refusal": stop_ref.reply})
        retire_unclaimed(attempt, custody, ledger, run_id, recovery)
        raise stop_ref
    try:
        create, _ = custody.claim(grant, profile, tx["claim"])
    except DeskRefusal as error:
        retirement = error.reply.get("retirement")
        if error.reply["code"] == "GRANT_EXPIRED" and retirement is None:
            record_once(attempt / "withdrawn-grant.json", {"readiness_refusal": error.reply})
            retire_unclaimed(attempt, custody, ledger, run_id, recovery)
            raise DriverRefusal("GRANT_EXPIRED",
                                "The desk admission grant expired before claim; its reservation was retired.",
                                recovery) from error
        if (error.reply["code"] == "GRANT_EXPIRED" and retirement is not None
                and retirement.get("claim") is not None):
            claimed_create = custody.contract.validate("boot_request", {
                "schema": "vp.boot_request/v1", "op": "create", "request_id": grant["attempt_id"],
                "grant": grant, "profile": profile,
            })
            record_once(attempt / "create.json", claimed_create)
            record_once(attempt / "claim.json", claim_body(grant, claimed_create))
            record_start(ledger, grant)
            if not os.path.lexists(attempt / "launch-intent.json") and not custody.journaled_transaction("begin_desk_launch", ltx["begin_desk_launch"]):
                scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
                runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
                with _spawn_gate_lock(attempt):
                    if (not os.path.lexists(scope_cand) and not os.path.lexists(runtime_cand)
                            and not os.path.lexists(attempt / "desk-custody.json")
                            and not os.path.lexists(attempt / "spawn-gate-outcome.json")):
                        record_once(attempt / "stop-request.json", {"run": run_id})
                        inv_id, sinv, tinv = _resolve_attempt_invocation_id(attempt, config, custody, ledger, run_id)
                        _seal_driver_never_started(
                            attempt, run_id, grant, sign, custody_stage="pre_intent",
                            reason="grant_expired_at_claim", invocation_id=inv_id,
                            scope_invocation_id=sinv, tools_invocation_id=tinv,
                        )
                        record_once(attempt / "launch.json",
                                    {"inventory": None, "evidence_ref": None, "readiness_refusal": error.reply})
                stop_desk(attempt, custody, config, None, ledger, run_id, (tools_key, main_key, sign), recovery)
                raise DriverRefusal("GRANT_EXPIRED",
                                    "The desk admission grant expired before launch; its reservation was retired.",
                                    recovery) from error
        raise
    record_once(attempt / "create.json", create)
    claim = claim_body(grant, create)
    record_once(attempt / "claim.json", claim)
    desk = record_start(ledger, grant)
    launch_intent, launch_record = attempt / "launch-intent.json", attempt / "launch.json"
    if os.path.lexists(launch_record):
        saved_launch = read_record(launch_record)
        if saved_launch.get("inventory") is None:
            closed_desk(attempt, config, adapter, grant, claim, recovery, run_id=run_id, custody=custody, main_key=main_key)
            saved_refusal = saved_launch.get("readiness_refusal") if isinstance(saved_launch, dict) else None
            if isinstance(saved_refusal, dict) and isinstance(saved_refusal.get("code"), str) and saved_refusal["code"]:
                raise DriverRefusal(
                    saved_refusal["code"],
                    saved_refusal.get("reason") or "Desk launch closed without spawning a VM; retire the reservation.",
                    recovery,
                    saved_refusal.get("retry_after"),
                )
            refusal = DriverRefusal(
                "DESK_NEVER_STARTED",
                "Authenticated closure confirmed no desk VM was spawned; retire the reservation.",
                recovery,
            )
            if isinstance(saved_launch, dict):
                write_record(launch_record, {**saved_launch, "readiness_refusal": refusal.reply}, replace=True)
            raise refusal
        inventory = checked_launch(
            saved_launch["inventory"], claim, config["cgroup_root"], grant["attempt_id"], recovery
        )
        launch_ref = saved_launch["evidence_ref"]
        check_guardian(Path(inventory["scope"]["path"]), policy_limits, recovery)
        if hasattr(adapter, "observe_live"):
            live = adapter.observe_live(inventory, attempt)
            if not isinstance(live, dict) or live.get("ok") is not True:
                reason = live.get("reason") if isinstance(live, dict) else "live_probe_failed"
                raise DriverRefusal(
                    "DESK_LAUNCH_UNHEALTHY",
                    f"Launched desk failed independent live verification ({reason}); {HELD}.",
                    recovery,
                )
        launch_receipt = saved_launch.get("launch_receipt")
        if launch_receipt is None:
            require_tools_ready(ledger.path, custody.path, retry=retry)
            saved_intent = read_record(launch_intent) if os.path.lexists(launch_intent) else {}
            intent_receipt = saved_intent.get("intent_receipt")
            if not isinstance(intent_receipt, dict):
                raise DriverRefusal(
                    "DESK_LAUNCH_UNKNOWN",
                    f"Launch record lacks durable begin_desk_launch authorization; {HELD}.",
                    recovery, None, "after_required_evidence",
                )
            custody.verify_launch_intent(
                intent_receipt, grant, claim["create_request_sha256"], ltx["begin_desk_launch"]
            )
            reg_kw = {}
            if _accepts_keyword(custody.register_desk_launch, "intent_transaction_id"):
                reg_kw["intent_transaction_id"] = intent_receipt["transaction_id"]
            if _accepts_keyword(custody.register_desk_launch, "expected_inventory"):
                reg_kw["expected_inventory"] = inventory
            launch_receipt = custody.register_desk_launch(
                grant, intent_receipt["launch_token"], launch_ref, ltx["register_desk_launch"], **reg_kw
            )
            write_record(launch_record, {**saved_launch, "launch_receipt": launch_receipt}, replace=True)
        else:
            launch_token = saved_launch.get("launch_token")
            if not isinstance(launch_receipt, dict) or not isinstance(launch_token, str):
                raise DriverRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    f"Saved launch record lacks verifiable launch_receipt bindings; {HELD}.",
                    recovery, None, "after_required_evidence",
                )
            custody.verify_launch_receipt(
                launch_receipt, grant, launch_token, launch_ref, ltx["register_desk_launch"]
            )
            if hasattr(custody, "_verify_launch_receipt_inventory"):
                custody._verify_launch_receipt_inventory(
                    launch_receipt, ltx["register_desk_launch"],
                    intent_transaction_id=saved_launch.get("intent_transaction_id"),
                    expected_inventory=inventory,
                )
        if hasattr(adapter, "activate_desk_incarnation"):
            adapter.activate_desk_incarnation(inventory, attempt, launch_receipt=launch_receipt)
        result = {"outcome": "opened", "desk": desk, "run": run_id, "profile_sha256": pin,
                  "ram_reservation_bytes": grant["ram_reservation_bytes"], "admission_receipt": grant["receipt_ref"],
                  "launch": launch_ref, "expires_mono_ns": grant["expires_mono_ns"]}
        record_once(attempt / "terminal-open.json", result)
        return result

    had_prior_launch_intent = (
        os.path.lexists(launch_intent)
        or custody.journaled_transaction("begin_desk_launch", ltx["begin_desk_launch"])
    )
    try:
        require_tools_ready(ledger.path, custody.path, retry=retry if had_prior_launch_intent else None)
    except DriverRefusal as error:
        if had_prior_launch_intent:
            raise
        refused = DriverRefusal(error.reply["code"], error.reply["reason"], recovery, error.reply["retry_after"])
        # Tools may already have charged the grant. Retire it through the usual
        # signed stop path. Only an attempt with no launch intent proves no spawn.
        scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
        runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
        with _spawn_gate_lock(attempt):
            if (not os.path.lexists(scope_cand) and not os.path.lexists(runtime_cand)
                    and not os.path.lexists(attempt / "desk-custody.json")
                    and not os.path.lexists(attempt / "spawn-gate-outcome.json")):
                inv_id, sinv, tinv = _resolve_attempt_invocation_id(attempt, config, custody, ledger, run_id)
                _seal_driver_never_started(
                    attempt, run_id, grant, sign, custody_stage="pre_intent",
                    reason="tools_unready_before_launch_intent", invocation_id=inv_id,
                    scope_invocation_id=sinv, tools_invocation_id=tinv,
                )
                record_once(launch_record, {"inventory": None, "evidence_ref": None,
                                            "readiness_refusal": error.reply})
        raise refused from error

    intent_receipt = None
    if os.path.lexists(launch_intent):
        saved_intent = read_record(launch_intent)
        if isinstance(saved_intent, dict) and isinstance(saved_intent.get("intent_receipt"), dict):
            intent_receipt = custody.verify_launch_intent(
                saved_intent["intent_receipt"],
                grant,
                claim["create_request_sha256"],
                ltx["begin_desk_launch"],
                require_fresh=False,
            )
        elif custody.journaled_transaction("begin_desk_launch", ltx["begin_desk_launch"]):
            intent_receipt = custody.begin_desk_launch(grant, create, ltx["begin_desk_launch"])
            write_record(launch_intent, {"claim": claim, "intent_receipt": intent_receipt}, replace=True)
        else:
            raise DriverRefusal("DESK_LAUNCH_UNKNOWN", f"A previous launch intent is unresolved; {HELD}.",
                                recovery, None, "after_required_evidence")
        scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
        runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
        if (os.path.lexists(scope_cand) or os.path.lexists(runtime_cand)) and not hasattr(adapter, "recover_custody_inventory"):
            raise DriverRefusal("DESK_LAUNCH_UNKNOWN", f"A previous launch intent is unresolved; {HELD}.",
                                recovery, None, "after_required_evidence")
    else:
        if custody.journaled_transaction("begin_desk_launch", ltx["begin_desk_launch"]):
            intent_receipt = custody.begin_desk_launch(grant, create, ltx["begin_desk_launch"])
        else:
            try:
                intent_receipt = custody.begin_desk_launch(grant, create, ltx["begin_desk_launch"])
            except DeskRefusal as error:
                if error.reply["code"] == "GRANT_EXPIRED" and not had_prior_launch_intent:
                    scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
                    runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
                    with _spawn_gate_lock(attempt):
                        if (not os.path.lexists(scope_cand) and not os.path.lexists(runtime_cand)
                                and not os.path.lexists(attempt / "desk-custody.json")
                                and not os.path.lexists(attempt / "spawn-gate-outcome.json")):
                            record_once(attempt / "stop-request.json", {"run": run_id})
                            inv_id, sinv, tinv = _resolve_attempt_invocation_id(attempt, config, custody, ledger, run_id)
                            _seal_driver_never_started(
                                attempt, run_id, grant, sign, custody_stage="pre_intent",
                                reason="grant_expired_before_launch_intent", invocation_id=inv_id,
                                scope_invocation_id=sinv, tools_invocation_id=tinv,
                            )
                            record_once(launch_record, {"inventory": None, "evidence_ref": None, "readiness_refusal": error.reply})
                    stop_desk(attempt, custody, config, None, ledger, run_id, (tools_key, main_key, sign), recovery)
                    raise DriverRefusal(
                        "GRANT_EXPIRED",
                        "The desk admission grant expired before launch authorization; its reservation was retired.",
                        recovery,
                    ) from error
                raise
        write_record(launch_intent, {"claim": claim, "intent_receipt": intent_receipt}, replace=True)

    try:
        return _finish_desk_start(attempt, custody, config, adapter, ledger, run_id, recovery,
                                  keys, grant, claim, desk, policy_limits, intent_receipt,
                                  had_prior_launch_intent)
    except (OSError, ValueError, KeyError, TypeError, ValidationError, InvalidSignature,
            RuntimeFailure, subprocess.SubprocessError, KeyboardInterrupt) as error:
        try:
            pending = _pending_custody_transaction(custody)
        except (OSError, ValueError, KeyError, TypeError):
            pending, journal_read = None, False
        else:
            journal_read = True
        if pending is not None or not journal_read or not _startup_failure_proven(error, recovery):
            # An uncertain or retryable outcome stays open for the original run:
            # its own command reconciles it, and nothing here reaps or releases.
            if pending is not None and not isinstance(error, (DriverRefusal, DeskRefusal)):
                raise custody._refusal("OUTCOME_UNKNOWN", pending) from error
            raise
        # A proven startup failure can have charged custody. Retire it through
        # the same signed stop path while this owner holds its lock.
        settlement = None
        try:
            stop_desk(attempt, custody, config, adapter, ledger, run_id, keys, recovery)
        except (DriverRefusal, DeskRefusal, OSError, ValueError, KeyError, TypeError, ValidationError,
                InvalidSignature, RuntimeFailure, subprocess.SubprocessError, KeyboardInterrupt) as failed:
            settlement = failed
        if isinstance(error, (DriverRefusal, DeskRefusal)):
            refusal = error
        else:
            refusal = DriverRefusal("DESK_LAUNCH_FAILED",
                                    "Desk startup did not complete; verify same-run settlement.", recovery)
        if settlement is not None:
            # The refusal keeps its same-run stop: that command re-enters the
            # same signed settlement, which replays any open Tools transaction.
            refusal.reply["settlement_code"] = (settlement.reply["code"]
                                                if isinstance(settlement, (DriverRefusal, DeskRefusal))
                                                else "DESK_CUSTODY_UNPROVED")
        if refusal is error:
            raise
        raise refusal from error


def _finish_desk_start(attempt, custody, config, adapter, ledger, run_id, recovery, keys,
                       grant, claim, desk, policy_limits, intent_receipt, had_prior_launch_intent):
    tools_key, main_key, sign = keys
    ltx = launch_transactions(run_id)
    launch_record = attempt / "launch.json"
    if os.path.lexists(attempt / "stop-request.json") or os.path.lexists(attempt / "desk-stop-fenced.json"):
        raise DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested for this desk.", recovery)
    if not isinstance(intent_receipt, dict):
        raise DriverRefusal(
            "DESK_LAUNCH_INTENT_REQUIRED",
            f"Authenticated begin_desk_launch intent receipt is required before VM spawn; {HELD}.",
            recovery, None, "after_required_evidence",
        )
    if custody.clock() >= int(grant["expires_mono_ns"]):
        scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
        runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
        if not had_prior_launch_intent:
            with _spawn_gate_lock(attempt):
                can_fence = (
                    not os.path.lexists(scope_cand)
                    and not os.path.lexists(runtime_cand)
                    and not os.path.lexists(attempt / "desk-custody.json")
                    and not os.path.lexists(attempt / "spawn-gate-outcome.json")
                )
                if can_fence:
                    exp_ref = custody._refusal("GRANT_EXPIRED", ltx["begin_desk_launch"])
                    record_once(attempt / "stop-request.json", {"run": run_id})
                    inv_id, sinv, tinv = _resolve_attempt_invocation_id(attempt, config, custody, ledger, run_id)
                    _seal_driver_never_started(
                        attempt, run_id, grant, sign, custody_stage="pre_custodian",
                        reason="grant_expired_at_driver_gate", invocation_id=inv_id,
                        scope_invocation_id=sinv, tools_invocation_id=tinv, intent_receipt=intent_receipt,
                    )
                    record_once(launch_record, {
                        "inventory": None,
                        "evidence_ref": None,
                        "fenced_launch_token": intent_receipt["launch_token"],
                        "readiness_refusal": exp_ref.reply,
                    })
            if os.path.lexists(launch_record):
                stop_desk(attempt, custody, config, None, ledger, run_id, (tools_key, main_key, sign), recovery)
                raise DriverRefusal(
                    "GRANT_EXPIRED",
                    "The desk admission grant expired at the launch execution gate; its reservation was retired.",
                    recovery,
                )
        raise DriverRefusal("GRANT_EXPIRED", "The desk admission grant expired before registration.", recovery)
    if custody.clock() >= int(intent_receipt["expires_mono_ns"]):
        scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
        runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
        if not had_prior_launch_intent:
            with _spawn_gate_lock(attempt):
                can_fence = (
                    not os.path.lexists(scope_cand)
                    and not os.path.lexists(runtime_cand)
                    and not os.path.lexists(attempt / "desk-custody.json")
                    and not os.path.lexists(attempt / "spawn-gate-outcome.json")
                )
                if can_fence:
                    exp_ref = custody._refusal("DESK_LAUNCH_INTENT_EXPIRED", ltx["begin_desk_launch"])
                    record_once(attempt / "stop-request.json", {"run": run_id})
                    inv_id, sinv, tinv = _resolve_attempt_invocation_id(attempt, config, custody, ledger, run_id)
                    _seal_driver_never_started(
                        attempt, run_id, grant, sign, custody_stage="pre_custodian",
                        reason="intent_expired_at_driver_gate", invocation_id=inv_id,
                        scope_invocation_id=sinv, tools_invocation_id=tinv, intent_receipt=intent_receipt,
                    )
                    record_once(launch_record, {
                        "inventory": None,
                        "evidence_ref": None,
                        "fenced_launch_token": intent_receipt["launch_token"],
                        "readiness_refusal": exp_ref.reply,
                    })
            if os.path.lexists(launch_record):
                stop_desk(attempt, custody, config, None, ledger, run_id, (tools_key, main_key, sign), recovery)
                raise DriverRefusal(
                    "DESK_LAUNCH_INTENT_EXPIRED",
                    "The desk launch intent expired at the launch execution gate; its reservation was retired.",
                    recovery,
                )
        raise DriverRefusal("DESK_LAUNCH_INTENT_EXPIRED", "The desk launch intent expired before registration.", recovery)
    custody.require_launch_intent(intent_receipt, grant, claim, ltx["begin_desk_launch"], require_fresh=True)

    launch_ref = None
    launch_kw = {}
    if _accepts_keyword(adapter.launch, "intent_receipt"):
        launch_kw["intent_receipt"] = intent_receipt
    try:
        inventory = adapter.launch(grant, claim, attempt, **launch_kw)
    except (DriverRefusal, DeskRefusal) as error:
        if verified_never_spawned(
            attempt, intent_receipt, run_id=run_id, grant=grant, claim=claim, main_key=main_key
        ) and not os.path.lexists(launch_record):
            record_once(launch_record, {
                "inventory": None,
                "evidence_ref": None,
                "fenced_launch_token": intent_receipt["launch_token"],
                "readiness_refusal": error.reply,
            })
        raise
    except (OSError, subprocess.SubprocessError) as error:
        raise DriverRefusal(
            "DESK_LAUNCH_FAILED",
            f"Desk launch runtime failure ({type(error).__name__}); {HELD}.",
            recovery,
            None,
            "after_required_evidence",
        ) from error

    if inventory is not None:
        checked_launch(inventory, claim, config["cgroup_root"], grant["attempt_id"], recovery)
        launch_ref = publish(config["evidence_root"], f"desk-launch-{grant['attempt_id']}", inventory)
        record_once(launch_record, {
            "inventory": inventory,
            "evidence_ref": launch_ref,
            "launch_token": intent_receipt["launch_token"],
            "intent_transaction_id": intent_receipt["transaction_id"],
            "intent_receipt_sha256": digest(intent_receipt),
        })
        check_guardian(Path(inventory["scope"]["path"]), policy_limits, recovery)
        if hasattr(adapter, "observe_live"):
            live = adapter.observe_live(inventory, attempt)
            if not isinstance(live, dict) or live.get("ok") is not True:
                reason = live.get("reason") if isinstance(live, dict) else "live_probe_failed"
                raise DriverRefusal(
                    "DESK_LAUNCH_UNHEALTHY",
                    f"Launched desk failed independent live verification ({reason}); {HELD}.",
                    recovery,
                )
        reg_kw = {}
        if _accepts_keyword(custody.register_desk_launch, "intent_transaction_id"):
            reg_kw["intent_transaction_id"] = intent_receipt["transaction_id"]
        if _accepts_keyword(custody.register_desk_launch, "expected_inventory"):
            reg_kw["expected_inventory"] = inventory
        launch_receipt = custody.register_desk_launch(
            grant, intent_receipt["launch_token"], launch_ref, ltx["register_desk_launch"], **reg_kw
        )
        write_record(launch_record, {
            "inventory": inventory,
            "evidence_ref": launch_ref,
            "launch_token": intent_receipt["launch_token"],
            "intent_transaction_id": intent_receipt["transaction_id"],
            "intent_receipt_sha256": digest(intent_receipt),
            "launch_receipt": launch_receipt,
        }, replace=True)
        if hasattr(adapter, "activate_desk_incarnation"):
            adapter.activate_desk_incarnation(inventory, attempt, launch_receipt=launch_receipt)
    else:
        scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
        runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
        with _spawn_gate_lock(attempt):
            if os.path.lexists(scope_cand) or os.path.lexists(runtime_cand):
                raise DriverRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    f"Adapter returned None while scope or runtime exists; {HELD}.",
                    recovery, None, "after_required_evidence",
                )
            if not verified_never_spawned(
                attempt, intent_receipt, run_id=run_id, grant=grant, claim=claim, main_key=main_key
            ):
                raise DriverRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    f"Adapter returned no inventory without authenticated never-spawned closure evidence; {HELD}.",
                    recovery, None, "after_required_evidence",
                )
            refusal = DriverRefusal(
                "DESK_NEVER_STARTED",
                "Authenticated gate attested no desk VM birth; retire the reservation.",
                recovery,
            )
            record_once(launch_record, {
                "inventory": None,
                "evidence_ref": None,
                "fenced_launch_token": intent_receipt["launch_token"],
                "readiness_refusal": refusal.reply,
            })
        raise refusal
    result = {"outcome": "opened", "desk": desk, "run": run_id, "profile_sha256": grant["profile_sha256"],
              "ram_reservation_bytes": grant["ram_reservation_bytes"], "admission_receipt": grant["receipt_ref"],
              "launch": launch_ref, "expires_mono_ns": grant["expires_mono_ns"]}
    record_once(attempt / "terminal-open.json", result)
    return result


def _hmac_hex(secret_hex, doc, exclude_key):
    clean = {k: v for k, v in doc.items() if k != exclude_key}
    return hmac.new(bytes.fromhex(secret_hex), canonical(clean), hashlib.sha256).hexdigest()


def _inspect_attempt_custody_and_birth_state(attempt, grant, claim, intent_receipt=None):
    """Return ('ok_absent' | 'ok_closed' | 'exit_unobserved' | 'unproved', cust_doc, outcome_doc)."""
    attempt = Path(attempt)
    has_cust = os.path.lexists(attempt / "desk-custody.json")
    has_outcome = os.path.lexists(attempt / "spawn-gate-outcome.json")
    has_pop = os.path.lexists(attempt / "scope-populated-zero.json")
    cust_doc = None
    outcome_doc = None
    holders_doc = None
    if has_cust:
        try:
            cust_doc = read_record(attempt / "desk-custody.json")
        except (OSError, ValueError):
            return "unproved", None, None
        if not isinstance(cust_doc, dict) or cust_doc.get("schema") != "vp.qemu_desk_custody/v2":
            return "unproved", cust_doc, None
        secret = cust_doc.get("control_secret")
        if not isinstance(secret, str) or not re.fullmatch(r"[0-9a-f]{64}", secret):
            return "unproved", cust_doc, None
        if not hmac.compare_digest(str(cust_doc.get("custody_hmac", "")), _hmac_hex(secret, cust_doc, "custody_hmac")):
            return "unproved", cust_doc, None
        if isinstance(grant, dict):
            if cust_doc.get("attempt_id") != grant.get("attempt_id") or cust_doc.get("boot_id") != grant.get("boot_id"):
                return "unproved", cust_doc, None
        if isinstance(claim, dict) and canonical(cust_doc.get("claim")) != canonical(claim):
            return "unproved", cust_doc, None
        cap_dir_m = cust_doc.get("capsule_dir")
        if isinstance(cap_dir_m, dict) and isinstance(cap_dir_m.get("path"), str):
            hp = Path(cap_dir_m["path"]) / "vmrt" / "vm-holders.json"
            if os.path.lexists(hp):
                try:
                    holders_doc = read_record(hp)
                except (OSError, ValueError):
                    return "unproved", cust_doc, None
        if cust_doc.get("phase") == "reaped_exit_unobserved":
            return "exit_unobserved", cust_doc, None
    elif os.path.lexists(attempt / "expanded-launch-spec.json"):
        try:
            exp_doc = read_record(attempt / "expanded-launch-spec.json")
            if isinstance(exp_doc, dict) and isinstance(exp_doc.get("vm_runtime_dir"), str):
                hp = Path(exp_doc["vm_runtime_dir"]) / "vm-holders.json"
                if os.path.lexists(hp):
                    holders_doc = read_record(hp)
        except (OSError, ValueError):
            return "unproved", None, None

    if holders_doc is None and os.path.lexists(attempt / "closed-holders.json"):
        try:
            holders_doc = read_record(attempt / "closed-holders.json")
        except (OSError, ValueError):
            return "unproved", cust_doc, None

    if holders_doc is not None:
        if not isinstance(holders_doc, dict):
            return "unproved", cust_doc, None
        if holders_doc.get("phase") == "born" or int(holders_doc.get("qemu_pid") or 0) > 0:
            return "exit_unobserved", cust_doc, None
        if holders_doc.get("phase") != "aborted_unspawned" or holders_doc.get("qemu_pid") != 0:
            return "unproved", cust_doc, None

    if has_outcome:
        try:
            outcome_doc = read_record(attempt / "spawn-gate-outcome.json")
        except (OSError, ValueError):
            return "unproved", cust_doc, None
        if not isinstance(outcome_doc, dict) or outcome_doc.get("schema") != "vp.spawn_gate_outcome/v1":
            return "unproved", cust_doc, outcome_doc
        if outcome_doc.get("spawned") is True or int(outcome_doc.get("qemu_pid") or 0) > 0:
            return "exit_unobserved", cust_doc, outcome_doc
        if cust_doc is None:
            return "unproved", None, outcome_doc
        gate_key = cust_doc.get("gate_hmac_key")
        gate_mac = outcome_doc.get("gate_hmac")
        if (not isinstance(gate_key, str) or not re.fullmatch(r"[0-9a-f]{64}", gate_key)
                or not isinstance(gate_mac, str) or not re.fullmatch(r"[0-9a-f]{64}", gate_mac)):
            return "unproved", cust_doc, outcome_doc
        if not hmac.compare_digest(gate_mac, _hmac_hex(gate_key, outcome_doc, "gate_hmac")):
            return "unproved", cust_doc, outcome_doc
        scope_inv = (cust_doc.get("scope") or {}).get("invocation_id")
        if (outcome_doc.get("gate_closed") is not True
                or outcome_doc.get("spawn_in_progress") is not False
                or outcome_doc.get("spawned") is not False
                or outcome_doc.get("qemu_pid") != 0
                or outcome_doc.get("attempt_id") != cust_doc.get("attempt_id")
                or outcome_doc.get("boot_id") != cust_doc.get("boot_id")
                or outcome_doc.get("incarnation") != cust_doc.get("incarnation")
                or not isinstance(scope_inv, str) or not scope_inv
                or outcome_doc.get("scope_invocation_id") != scope_inv
                or outcome_doc.get("intent_transaction_id") != cust_doc.get("intent_transaction_id")
                or outcome_doc.get("intent_receipt_sha256") != cust_doc.get("intent_receipt_sha256")
                or outcome_doc.get("launch_token") != cust_doc.get("launch_token")):
            return "unproved", cust_doc, outcome_doc
        if outcome_doc.get("pre_birth_persisted") is True:
            pre_sha = outcome_doc.get("pre_birth_outcome_sha256")
            if not isinstance(pre_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", pre_sha):
                return "unproved", cust_doc, outcome_doc
            if not os.path.lexists(attempt / "pre-birth-holders.json"):
                return "unproved", cust_doc, outcome_doc
            try:
                pre_h = read_record(attempt / "pre-birth-holders.json")
            except (OSError, ValueError):
                return "unproved", cust_doc, outcome_doc
            if (not isinstance(pre_h, dict)
                    or pre_h.get("phase") != "spawning"
                    or pre_h.get("qemu_pid") != 0
                    or pre_h.get("attempt_id") != cust_doc.get("attempt_id")):
                return "unproved", cust_doc, outcome_doc
        if isinstance(intent_receipt, dict):
            if (outcome_doc.get("launch_token") != intent_receipt.get("launch_token")
                    or outcome_doc.get("intent_transaction_id") != intent_receipt.get("transaction_id")
                    or outcome_doc.get("intent_receipt_sha256") != digest(intent_receipt)):
                return "unproved", cust_doc, outcome_doc

    if cust_doc is not None:
        if cust_doc.get("phase") != "aborted_unspawned" or outcome_doc is None or not has_pop:
            return "unproved", cust_doc, outcome_doc
        try:
            pop_doc = read_record(attempt / "scope-populated-zero.json")
        except (OSError, ValueError):
            return "unproved", cust_doc, outcome_doc
        secret = cust_doc["control_secret"]
        if (not isinstance(pop_doc, dict)
                or pop_doc.get("schema") != "vp.qemu_desk_scope_populated_zero/v1"
                or pop_doc.get("populated") != 0
                or pop_doc.get("scope") != cust_doc.get("scope")
                or (cust_doc.get("attempt_id") is not None and pop_doc.get("attempt_id") != cust_doc.get("attempt_id"))
                or (cust_doc.get("boot_id") is not None and pop_doc.get("boot_id") != cust_doc.get("boot_id"))
                or (cust_doc.get("incarnation") is not None and pop_doc.get("incarnation") != cust_doc.get("incarnation"))
                or not hmac.compare_digest(str(pop_doc.get("custody_hmac", "")), _hmac_hex(secret, pop_doc, "custody_hmac"))):
            return "unproved", cust_doc, outcome_doc
        return "ok_closed", cust_doc, outcome_doc

    return "ok_absent", None, None


def verified_never_spawned(attempt, intent_receipt=None, *, run_id=None, grant=None, claim=None, main_key=None):
    """Require authenticated, authority-bound closure evidence before claiming never_started."""
    attempt = Path(attempt)
    path = attempt / "desk-never-spawned.json"
    if not os.path.lexists(path):
        return False
    try:
        doc = read_record(path)
    except (OSError, ValueError):
        return False
    if (not isinstance(doc, dict)
            or doc.get("schema") != "vp.qemu_desk_never_spawned/v1"
            or doc.get("spawned") is not False
            or doc.get("gate_closed") is not True
            or doc.get("spawn_in_progress") is not False
            or doc.get("reason") in ("fixture_no_spawn", "adapter_attested_no_spawn")):
        return False
    signer_obj = doc.get("signer")
    if (not isinstance(signer_obj, dict)
            or not isinstance(signer_obj.get("iss"), str) or not signer_obj["iss"]
            or not isinstance(signer_obj.get("kid"), str) or not signer_obj["kid"]
            or not isinstance(signer_obj.get("sig"), str) or not signer_obj["sig"]):
        return False
    if main_key is None:
        return False
    try:
        verify_signature(doc, *main_key)
    except Exception:
        return False
    for req_str in ("run_id", "attempt_id", "boot_id", "invocation_id"):
        val = doc.get(req_str)
        if not isinstance(val, str) or not val:
            return False
    if run_id is not None and doc.get("run_id") != run_id:
        return False
    if os.path.lexists(attempt / "attempt.json"):
        try:
            hdr = read_record(attempt / "attempt.json")
        except (OSError, ValueError):
            return False
        if isinstance(hdr, dict):
            if isinstance(hdr.get("run"), str) and doc.get("run_id") != hdr["run"]:
                return False
            if isinstance(hdr.get("tools_invocation_id"), str) and hdr["tools_invocation_id"]:
                if doc.get("tools_invocation_id") not in (hdr["tools_invocation_id"],) and doc.get("invocation_id") != hdr["tools_invocation_id"] and not os.path.lexists(attempt / "desk-custody.json"):
                    return False
    boot_now = read_boot_id()
    if doc.get("boot_id") != boot_now:
        return False
    if isinstance(grant, dict):
        if doc.get("attempt_id") != grant.get("attempt_id") or doc.get("boot_id") != grant.get("boot_id"):
            return False

    state, cust_doc, outcome_doc = _inspect_attempt_custody_and_birth_state(attempt, grant, claim, intent_receipt=intent_receipt)
    if state not in ("ok_absent", "ok_closed"):
        return False
    if state == "ok_closed":
        scope_inv = (cust_doc.get("scope") or {}).get("invocation_id")
        if doc.get("invocation_id") != scope_inv or doc.get("outcome_sha256") != digest(outcome_doc):
            return False

    if intent_receipt is None and os.path.lexists(attempt / "launch-intent.json"):
        try:
            j_doc = read_record(attempt / "launch-intent.json")
            if isinstance(j_doc, dict):
                intent_receipt = j_doc.get("intent_receipt")
        except (OSError, ValueError):
            return False

    if intent_receipt is not None or os.path.lexists(attempt / "launch-intent.json"):
        if not isinstance(intent_receipt, dict):
            return False
        tok = intent_receipt.get("launch_token")
        tx_id = intent_receipt.get("transaction_id")
        att_id = intent_receipt.get("attempt_id")
        b_id = intent_receipt.get("boot_id")
        if not all(isinstance(v, str) and v for v in (tok, tx_id, att_id, b_id)):
            return False
        if (doc.get("launch_token") != tok
                or doc.get("intent_transaction_id") != tx_id
                or doc.get("intent_receipt_sha256") != digest(intent_receipt)
                or doc.get("attempt_id") != att_id
                or doc.get("boot_id") != b_id):
            return False
    else:
        if (doc.get("custody_stage") != "pre_intent"
                or doc.get("launch_token") is not None
                or doc.get("intent_transaction_id") is not None
                or doc.get("intent_receipt_sha256") is not None):
            return False
    return True


def closed_desk(attempt, config, adapter, grant, claim, recovery, *, run_id=None, custody=None, main_key=None):
    """Prove from authenticated closure or independent inventory that the desk is gone before any release."""
    attempt = Path(attempt)
    if main_key is None and custody is not None and getattr(custody, "main_key", None) is not None:
        main_key = custody.main_key
    if main_key is None and isinstance(config, dict) and "main_signer" in config and "tools_signer" in config:
        _, main_key, _ = load_signers(config)
    if run_id is None:
        leaf = attempt.name
        if leaf.startswith("desk-") and RUN_ID.fullmatch(leaf[5:]):
            run_id = leaf[5:]
    runtime = Path(config["runtime_root"]) / grant["attempt_id"]
    scope = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
    launch = read_record(attempt / "launch.json") if os.path.lexists(attempt / "launch.json") else None
    intent_doc = read_record(attempt / "launch-intent.json") if os.path.lexists(attempt / "launch-intent.json") else None
    intent_receipt = intent_doc.get("intent_receipt") if isinstance(intent_doc, dict) else None
    if launch is None and os.path.lexists(attempt / "launch-intent.json"):
        state_u, _, _ = _inspect_attempt_custody_and_birth_state(attempt, grant, claim, intent_receipt=intent_receipt)
        if state_u == "exit_unobserved":
            raise DriverRefusal("DESK_EXIT_UNOBSERVED",
                                f"A desk VM birth was recorded without observed exit evidence; {HELD}.",
                                recovery, None, "after_required_evidence")
        if os.path.lexists(attempt / "desk-custody.json") or os.path.lexists(attempt / "spawn-gate-outcome.json"):
            raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                                f"Desk custody or spawn-gate evidence is unresolved; {HELD}.",
                                recovery, None, "after_required_evidence")
        raise DriverRefusal("DESK_LAUNCH_UNKNOWN",
                            f"A desk launch was attempted without a recorded outcome; {HELD}.",
                            recovery, None, "after_required_evidence")
    if launch is None or launch["inventory"] is None:
        if os.path.lexists(scope) or os.path.lexists(runtime):
            raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                                f"Desk runtime files exist without a launch inventory; {HELD}.",
                                recovery, None, "after_required_evidence")
        has_intent = (
            os.path.lexists(attempt / "launch-intent.json")
            or intent_receipt is not None
            or (isinstance(launch, dict) and launch.get("fenced_launch_token") is not None)
            or (custody is not None and run_id is not None
                and custody.journaled_transaction("begin_desk_launch", launch_transactions(run_id)["begin_desk_launch"]))
        )
        if has_intent:
            if not isinstance(intent_receipt, dict):
                raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                                    f"Missing begin_desk_launch receipt for never_started claim; {HELD}.",
                                    recovery, None, "after_required_evidence")
            if custody is not None and run_id is not None:
                try:
                    custody.verify_launch_intent(
                        intent_receipt,
                        grant,
                        claim["create_request_sha256"],
                        launch_transactions(run_id)["begin_desk_launch"],
                        require_fresh=False,
                    )
                except DeskRefusal as exc:
                    raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                                        f"Launch intent receipt failed custody verification ({exc.reply['code']}); {HELD}.",
                                        recovery, None, "after_required_evidence") from exc
            if isinstance(launch, dict) and launch.get("fenced_launch_token") != intent_receipt.get("launch_token"):
                raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                                    f"Inventory-free launch.json disagrees with launch_token; {HELD}.",
                                    recovery, None, "after_required_evidence")
        state, _, _ = _inspect_attempt_custody_and_birth_state(attempt, grant, claim, intent_receipt=intent_receipt)
        if state == "exit_unobserved":
            raise DriverRefusal("DESK_EXIT_UNOBSERVED",
                                f"A desk VM birth was recorded without observed exit evidence; {HELD}.",
                                recovery, None, "after_required_evidence")
        if state not in ("ok_absent", "ok_closed") or not verified_never_spawned(
            attempt, intent_receipt, run_id=run_id, grant=grant, claim=claim, main_key=main_key
        ):
            raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                                f"Inventory-free desk lacks authenticated never-started closure evidence; {HELD}.",
                                recovery, None, "after_required_evidence")
        fenced_token = intent_receipt["launch_token"] if isinstance(intent_receipt, dict) else None
        never_closure = {"launch_sha256": None}
        if fenced_token is not None:
            never_closure["fenced_launch_token"] = fenced_token
        return {"kind": "never_started", "launch_fenced": True, "spawn_count": 0,
                "runtime_inventory_absent": True, "sockets_absent": True}, never_closure, scope, runtime
    if adapter is None:
        raise DriverRefusal("DESK_ADAPTER_UNAVAILABLE",
                            f"The pinned desk adapter is required to stop and observe this desk; {HELD}.",
                            recovery, None, "after_required_evidence")
    inventory = launch["inventory"]
    checked_launch(inventory, claim, config["cgroup_root"], grant["attempt_id"], recovery)
    scope = Path(inventory["scope"]["path"])
    try:
        adapter.stop(inventory, attempt)
        proofs = []
        for sample in range(2):
            if sample:
                time.sleep(0.01)
            proofs.append(adapter.observe(inventory, attempt))
    except (OSError, subprocess.SubprocessError) as error:
        raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                            f"Desk stop or observe runtime failure ({type(error).__name__}); {HELD}.",
                            recovery, None, "after_required_evidence") from error
    registered = identities(inventory["members"])
    if any(not isinstance(proof, dict) for proof in proofs):
        raise DriverRefusal("DESK_STILL_LIVE",
                            f"A registered desk member is still present; {HELD}.", recovery, 5)
    for proof in proofs:
        members = proof.get("members")
        if (not isinstance(members, list) or len(members) != len(registered)
                or set(identities(members)) != set(registered)):
            raise DriverRefusal("DESK_INVENTORY_CHANGED",
                                f"The desk closure does not cover the registered members; {HELD}.",
                                recovery, None, "after_required_evidence")
    if proofs[0] != proofs[1] or os.path.lexists(scope) or os.path.lexists(runtime):
        raise DriverRefusal("DESK_STILL_LIVE",
                            f"The desk scope, runtime directory or a registered member is still present; {HELD}.",
                            recovery, 5)
    report = proofs[0]
    if (report["overlay_removed"] is not True or type(report["open_overlay_users"]) is not int
            or report["open_overlay_users"] != 0):
        raise DriverRefusal("DESK_OVERLAY_OPEN", f"The desk overlay is open or retained; {HELD}.",
                            recovery, None, "after_required_evidence")
    if (report["backstop"] not in {"none", "reconciled"}
            or any(member["exit"]["kind"] == "unobserved" for member in report["members"]
                   if member["role"] != "helper")):
        raise DriverRefusal("DESK_EXIT_UNOBSERVED",
                            f"The desk runtime or supervisor exit was not observed; {HELD}.",
                            recovery, None, "after_required_evidence")
    names = inventory["sockets"]
    proof = {"kind": "reaped", "launch_fenced": True, "runtime_dir_gone": True, "backstop": report["backstop"],
             "scope": {**inventory["scope"], "membership_complete": True, "gone": True},
             "members": report["members"],
             "sockets": [{"path": str(runtime / name), "state": "removed"}
                         for name in (names["control"], names["guest_ready"], names["xpra"], *names["helpers"])]}
    closure = {"launch_sha256": launch["evidence_ref"]["sha256"], "incarnation": inventory["incarnation"],
               "overlay_removed": True, "open_overlay_users": 0, "memory_peak_bytes": report["peak_bytes"]}
    return proof, closure, scope, runtime


def reconcile_reaped_desk(attempt, config, grant, claim, intent, run_id, sign, recovery):
    """Seal zero-birth evidence left after the runtime reaped an interrupted launch."""
    def unproved():
        return DriverRefusal("DESK_CUSTODY_UNPROVED",
                             "The reaped desk lacks binding, populated-zero or closed spawn evidence; retaining charge.",
                             recovery, scope="after_required_evidence")

    path = attempt / "desk-custody.json"
    with _spawn_gate_lock(attempt):
        try:
            record = read_record(path)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            raise unproved() from error
        if not isinstance(record, dict):
            raise unproved()
        if record.get("phase") != "reaped_unproved":
            return

        from qemu_desk_launch import (_absent_child, _custody_seal, _verify_bound_populated_zero,
                                      _verify_closed_spawn_gate_outcome, _verify_custody_record,
                                      _verify_spawn_gate_record)

        attempt_id = grant.get("attempt_id")
        incarnation = record.get("incarnation")
        token, tx = intent.get("launch_token"), intent.get("transaction_id")
        if not (isinstance(attempt_id, str) and RUN_ID.fullmatch(attempt_id)
                and isinstance(incarnation, str) and re.fullmatch(r"[A-Za-z0-9._-]+", incarnation)
                and isinstance(token, str) and RUN_ID.fullmatch(token)
                and isinstance(tx, str) and RUN_ID.fullmatch(tx)):
            raise unproved()
        boot = read_boot_id()
        scope_path = Path(config["cgroup_root"]) / f"{attempt_id}.scope"
        runtime = Path(config["runtime_root"]) / attempt_id
        capsule = runtime.parent / ("c-" + hash_bytes(f"{attempt_id}:{incarnation}".encode("ascii"))[:10])
        frames = Path(config.get("shm_root", "/dev/shm")) / ("b5-desk-" + hash_bytes(attempt_id.encode("ascii"))[:12])
        expected_paths = {"scope": scope_path, "runtime": runtime, "capsule_dir": capsule, "shm": frames}
        paths = {key: record.get(key) for key in expected_paths}
        if (not _verify_custody_record(record, expected_attempt_id=attempt_id, expected_boot_id=boot, expected_claim=claim)
                or record.get("run_id") != run_id or record.get("intent_receipt_sha256") != digest(intent)
                or record.get("launch_token") != token or record.get("intent_transaction_id") != tx
                or any(not isinstance(paths[key], dict) or paths[key].get("path") != str(leaf)
                       for key, leaf in expected_paths.items())
                or not _verify_bound_populated_zero(attempt, record)):
            raise unproved()
        try:
            outcome = read_record(attempt / "spawn-gate-outcome.json")
        except (OSError, ValueError) as error:
            raise unproved() from error
        invocation = paths["scope"].get("invocation_id")
        if not _verify_spawn_gate_record(outcome, record, invocation) or type(outcome.get("qemu_pid")) is not int:
            raise unproved()
        if outcome.get("spawned") is True:
            raise DriverRefusal("DESK_RECOVERY_LAUNCH_UNREGISTERED",
                                "The spawn gate recorded a VM birth without registered launch inventory for release; retaining charge.",
                                recovery, scope="after_required_evidence")

        try:
            try:
                holders = read_record(attempt / "closed-holders.json")
            except FileNotFoundError:
                holders = None
            if (not _verify_closed_spawn_gate_outcome(outcome, record, holders)
                    or not all(_absent_child(leaf.parent, leaf.name) for leaf in expected_paths.values())):
                raise unproved()
            record_once(attempt / "desk-stop-fenced.json", {"attempt_id": attempt_id})
            _seal_driver_never_started(attempt, run_id, grant, sign, custody_stage="spawn_gate_closed",
                                       reason="spawn_gate_closed", invocation_id=invocation,
                                       scope_invocation_id=invocation, tools_invocation_id=record.get("tools_invocation_id"),
                                       intent_receipt=intent, outcome_doc=outcome, replay=True)
            record["phase"] = "aborted_unspawned"
            record["custody_hmac"] = _custody_seal(record["control_secret"], record)
            write_record(path, record, replace=True)
        except DriverRefusal:
            raise
        except (OSError, ValueError) as error:
            raise unproved() from error


def hold_live_birth(attempt, grant, claim, recovery):
    """Refuse to recover a birthing desk while its sealed custodian still runs.

    After the owner dies between VM birth and launch.json, the custodian keeps
    going: it seals the ready inventory, which the same-run stop adopts and
    registers with Tools before it reaps anything, or it closes the gate and
    records its own cleanup. Reaping it earlier destroys the only birth Tools can
    register, and the run could never settle.
    """
    path = attempt / "desk-custody.json"
    if not os.path.lexists(path) or os.path.lexists(attempt / "custodian-error.json"):
        return
    try:
        record = read_record(path)
    except (OSError, ValueError):
        return
    if not isinstance(record, dict) or record.get("phase") != "birthing":
        return
    from qemu_desk_launch import _safe_read_stat, _verify_custody_record

    if not _verify_custody_record(record, expected_attempt_id=grant["attempt_id"], expected_boot_id=read_boot_id(),
                                  expected_claim=claim):
        return
    custodian = record.get("custodian")
    pid = custodian.get("pid") if isinstance(custodian, dict) else None
    ticks = custodian.get("start_ticks") if isinstance(custodian, dict) else None
    proc_root = record.get("proc_root", "/proc")
    if type(pid) is not int or pid <= 1 or not isinstance(ticks, str) or not isinstance(proc_root, str):
        return
    identity = _safe_read_stat(Path(proc_root), pid)
    if isinstance(identity, tuple) and identity[1] == ticks and identity[0] not in (b"Z", b"X", b"x"):
        raise DriverRefusal("DESK_STARTUP_IN_PROGRESS",
                            "The desk custodian is still publishing this birth; the same-run stop settles it once it is sealed.",
                            recovery, 5, "current_lane")


def register_inventory_for_stop(attempt, custody, config, grant, claim, intent, run_id, recovery):
    """Pin a staged live inventory with Tools before stop destroys the evidence."""
    path = attempt / "launch.json"
    if not os.path.lexists(path):
        return
    launch = read_record(path)
    inventory = launch["inventory"]
    if inventory is None or launch.get("launch_receipt") is not None:
        return
    tx = launch_transactions(run_id)
    if not isinstance(intent, dict):
        raise DriverRefusal("DESK_CUSTODY_UNPROVED", "Staged inventory lacks a signed launch intent; retaining charge.",
                            recovery, scope="after_required_evidence")
    custody.verify_launch_intent(intent, grant, claim["create_request_sha256"], tx["begin_desk_launch"],
                                 require_fresh=False)
    checked_launch(inventory, claim, config["cgroup_root"], grant["attempt_id"], recovery)
    name = f"desk-launch-{grant['attempt_id']}"
    reference = {"id": name, "sha256": digest(inventory)}
    if (launch.get("launch_token") != intent["launch_token"] or launch.get("evidence_ref") != reference
            or launch.get("intent_transaction_id") != intent["transaction_id"]
            or launch.get("intent_receipt_sha256") != digest(intent)):
        raise DriverRefusal("DESK_CUSTODY_UNPROVED", "Staged inventory differs from the signed launch intent.",
                            recovery, scope="after_required_evidence")
    try:
        profile, _ = load_profile(config["profile"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DriverRefusal("DESK_PROFILE_INVALID", "The pinned desk profile could not be verified for settlement.",
                            recovery, scope="after_required_evidence") from error
    _, limits = load_guardian_policy(config, profile, recovery)
    try:
        check_guardian(Path(inventory["scope"]["path"]), limits, recovery)
    except DriverRefusal:
        # Tools registers only a desk whose guardian matches the pinned policy,
        # and only a registered desk can settle as reaped. Restore the pinned
        # limits on the owned scope and read them back. When that is not proven,
        # refuse before any teardown so the live scope and the staged inventory
        # survive for the same-run stop.
        restore_guardian(attempt, inventory["scope"], limits, recovery)
    reg_kw = {}
    if _accepts_keyword(custody.register_desk_launch, "intent_transaction_id"):
        reg_kw["intent_transaction_id"] = intent["transaction_id"]
    if _accepts_keyword(custody.register_desk_launch, "expected_inventory"):
        reg_kw["expected_inventory"] = inventory
    receipt = custody.register_desk_launch(
        grant, intent["launch_token"], reference, tx["register_desk_launch"], **reg_kw
    )
    write_record(path, {**launch, "launch_receipt": receipt}, replace=True)


def verified_saved_release(attempt, custody, run_id):
    """Verify the saved signed release journal of this run against its grant."""
    receipt = read_record(attempt / "release.json")
    grant = custody.contract.validate("admission_grant", read_record(attempt / "grant.json"))
    tx = transactions(run_id)["grant"]
    custody._verify_grant(grant, tx)
    if grant["admission_request_id"] != tx:
        raise ValueError("release journal differs from this run")
    basis = receipt["release_basis"]
    witness = None
    if basis == "unclaimed_withdrawn":
        custody.verify_withdrawal(receipt, grant)
    elif basis == "unclaimed_fenced":
        early_path = attempt / "early-release.json"
        early = read_record(early_path) if os.path.lexists(early_path) else None
        expiry = hash_bytes(canonical(["desk-expiry", tx]))[:32]
        custody.verify_unclaimed(receipt, grant, early["transaction_id"] if early else expiry)
    else:
        witness = read_record(attempt / "witness.json")
        custody.contract.validate("reap_witness", witness)
        verify_signature(witness, *custody.main_key)
        verify_release(custody.contract, receipt, grant, witness, custody.tools_key)
    return grant, receipt, witness


def proven_stop_terminal(attempt, custody, run_id, recovery):
    """Return the saved stop terminal only while the signed release it names still verifies."""
    terminal = read_stop_terminal(attempt / "terminal-stop.json", run_id, recovery)
    if terminal is None:
        return None
    try:
        _, receipt, witness = verified_saved_release(attempt, custody, run_id)
        expected = {"outcome": "stopped", "desk": terminal.get("desk"), "run": run_id,
                    "release_receipt": receipt["receipt_id"], "release_basis": receipt["release_basis"],
                    "ram_released_bytes": receipt["ram_released_bytes"], "receipt_sha256": digest(receipt)}
        if witness is not None:
            expected["witness_sha256"] = digest(witness)
        proven = isinstance(terminal.get("desk"), str) and canonical(terminal) == canonical(expected)
    except (OSError, ValueError, KeyError, TypeError, ValidationError, InvalidSignature, RuntimeFailure,
            DeskRefusal) as error:
        raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                            "The saved desk stop terminal lacks its verified signed release; retaining custody.",
                            recovery, scope="after_required_evidence") from error
    if not proven:
        raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                            "The saved desk stop terminal differs from its signed release; retaining custody.",
                            recovery, scope="after_required_evidence")
    return terminal


def stop_desk(attempt, custody, config, adapter, ledger, run_id, keys, recovery):
    terminal = proven_stop_terminal(attempt, custody, run_id, recovery)
    if terminal is not None:
        return terminal
    if os.path.lexists(attempt / "release.json"):
        grant, receipt, witness = verified_saved_release(attempt, custody, run_id)
        return finish_stop(attempt, ledger, run_id, record_start(ledger, grant), receipt, witness)
    if os.path.lexists(attempt / "withdrawn-grant.json"):
        return retire_unclaimed(attempt, custody, ledger, run_id, recovery)
    header = attempt / "attempt.json"
    grant_exists = os.path.lexists(attempt / "grant.json")
    may_have_sent = not grant_exists and grant_may_have_been_sent(attempt, custody, transactions(run_id)["grant"])
    if os.path.lexists(header) or grant_exists or may_have_sent or os.path.lexists(attempt / "grant-intent.json"):
        record_once(attempt / "stop-request.json", {"run": run_id})
    if grant_exists:
        if not os.path.lexists(attempt / "claim.json"):
            tx = transactions(run_id)["claim"]
            if custody.journaled_transaction("claim", tx) or any(
                    os.path.lexists(attempt / name) for name in ("create.json", "launch-intent.json", "launch.json")):
                raise custody._refusal("OUTCOME_UNKNOWN", tx)
            # An intent alone does not prove dispatch. Tools serializes
            # withdrawal against claim and only its signed receipt settles it.
            return retire_unclaimed(attempt, custody, ledger, run_id, recovery)
    else:
        refused = attempt / "pregrant-refusal.json"
        if os.path.lexists(refused):
            return finish_refused_grant(attempt, ledger, read_record(header)["resource"])
        if may_have_sent:
            raise custody._refusal("OUTCOME_UNKNOWN", transactions(run_id)["grant"])
        if os.path.lexists(header):
            refusal = DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested before admission.", recovery)
            record_once(refused, refusal.reply)
            return finish_refused_grant(attempt, ledger, read_record(header)["resource"])
    tools_key, main_key, sign = keys
    grant, claim = load_grant(attempt, custody, recovery)
    if grant.get("admission_request_id") != transactions(run_id)["grant"]:
        raise DriverRefusal("DESK_CUSTODY_UNPROVED", "The grant does not bind the requested run.", recovery)
    desk = record_start(ledger, grant)
    ltx = launch_transactions(run_id)
    intent_doc = read_record(attempt / "launch-intent.json") if os.path.lexists(attempt / "launch-intent.json") else None
    intent_receipt = intent_doc.get("intent_receipt") if isinstance(intent_doc, dict) else None
    if intent_receipt is None and custody.journaled_transaction("begin_desk_launch", ltx["begin_desk_launch"]):
        create = read_record(attempt / "create.json")
        intent_receipt = custody.begin_desk_launch(grant, create, ltx["begin_desk_launch"])
        write_record(attempt / "launch-intent.json", {"claim": claim, "intent_receipt": intent_receipt}, replace=True)
    scope_cand = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
    runtime_cand = Path(config["runtime_root"]) / grant["attempt_id"]
    if (not os.path.lexists(attempt / "launch.json")
            and intent_receipt is None
            and not os.path.lexists(attempt / "launch-intent.json")
            and not custody.journaled_transaction("begin_desk_launch", ltx["begin_desk_launch"])):
        with _spawn_gate_lock(attempt):
            if (not os.path.lexists(scope_cand) and not os.path.lexists(runtime_cand)
                    and not os.path.lexists(attempt / "desk-custody.json")
                    and not os.path.lexists(attempt / "spawn-gate-outcome.json")
                    and not verified_never_spawned(attempt, None, run_id=run_id, grant=grant, claim=claim, main_key=main_key)):
                write_record(attempt / "desk-stop-fenced.json", {"attempt_id": grant["attempt_id"]}, replace=True)
                inv_id, sinv, tinv = _resolve_attempt_invocation_id(attempt, config, custody, ledger, run_id)
                _seal_driver_never_started(
                    attempt, run_id, grant, sign, custody_stage="pre_intent",
                    reason="claimed_interrupted_before_launch_intent", invocation_id=inv_id,
                    scope_invocation_id=sinv, tools_invocation_id=tinv,
                )
    if not os.path.lexists(attempt / "launch.json") and isinstance(intent_receipt, dict):
        custody.verify_launch_intent(intent_receipt, grant, claim["create_request_sha256"],
                                     ltx["begin_desk_launch"], require_fresh=False)
        reconcile_reaped_desk(attempt, config, grant, claim, intent_receipt, run_id, sign, recovery)
        recoverable = (adapter is not None and hasattr(adapter, "recover_custody_inventory")
                       and not verified_never_spawned(attempt, intent_receipt, run_id=run_id, grant=grant,
                                                      claim=claim, main_key=main_key))
        if recoverable:
            hold_live_birth(attempt, grant, claim, recovery)
        try:
            recovered_inv = adapter.recover_custody_inventory(grant, claim, attempt) if recoverable else None
        except DeskRefusal as error:
            # A refusal of the runtime recovery keeps this run's own same-run stop.
            reply = error.reply
            raise DriverRefusal(reply["code"], reply["reason"], recovery, reply["retry_after"],
                                reply["next_command"]["scope"], retry_on=reply.get("retry_on")) from error
        if recovered_inv is not None:
            checked_launch(recovered_inv, claim, config["cgroup_root"], grant["attempt_id"], recovery)
            launch_ref = publish(config["evidence_root"], f"desk-launch-{grant['attempt_id']}", recovered_inv)
            record_once(attempt / "launch.json", {
                "inventory": recovered_inv,
                "evidence_ref": launch_ref,
                "launch_token": intent_receipt["launch_token"],
                "intent_transaction_id": intent_receipt["transaction_id"],
                "intent_receipt_sha256": digest(intent_receipt),
            })
        elif (not os.path.lexists(scope_cand) and not os.path.lexists(runtime_cand)
              and verified_never_spawned(
                  attempt, intent_receipt, run_id=run_id, grant=grant, claim=claim, main_key=main_key
              )):
            record_once(attempt / "launch.json", {
                "inventory": None,
                "evidence_ref": None,
                "fenced_launch_token": intent_receipt["launch_token"],
            })
    register_inventory_for_stop(attempt, custody, config, grant, claim, intent_receipt, run_id, recovery)
    proof, closure, scope, runtime = closed_desk(
        attempt, config, adapter, grant, claim, recovery,
        run_id=run_id, custody=custody, main_key=main_key,
    )
    obs_ns = custody.clock()
    if isinstance(intent_receipt, dict) and str(intent_receipt.get("begun_mono_ns", "")).isdigit():
        obs_ns = max(obs_ns, int(intent_receipt["begun_mono_ns"]))
    sealed = settled(attempt / "closure.json", {"proof": proof, "closure": closure,
                                                "observed_mono_ns": str(obs_ns)})
    evidence = {"schema": "vp.fc_custody/v2", "claim": claim, "proof": sealed["proof"], "desk": sealed["closure"],
                "observed_mono_ns": sealed["observed_mono_ns"], "scope_path": str(scope), "runtime_dir": str(runtime)}
    reference = publish(config["evidence_root"], f"close-{grant['attempt_id']}", evidence)
    witness = settled(attempt / "witness.json",
                      make_witness(custody.contract, grant, sealed["proof"], reference,
                                   sealed["observed_mono_ns"], sign, main_key))
    verify_signature(witness, *main_key)
    if selected(witness, WITNESS_BINDING) != selected(grant, WITNESS_BINDING):
        raise ValueError("desk witness does not bind this attempt")
    receipt = custody.release(grant, witness, transactions(run_id)["release"])
    return finish_stop(attempt, ledger, run_id, desk, receipt, witness)


def finish_stop(attempt, ledger, run_id, desk, receipt, witness=None):
    record_once(attempt / "release.json", receipt)
    if not os.path.lexists(attempt / "live-lines.json"):
        record_once(attempt / "live-lines.json",
                    {"path": str(ledger.path), "identity": ledger.checked(ledger.path.lstat())})
    result = {"outcome": "stopped", "desk": desk, "run": run_id, "release_receipt": receipt["receipt_id"],
              "release_basis": receipt["release_basis"], "ram_released_bytes": receipt["ram_released_bytes"],
              "receipt_sha256": digest(receipt)}
    if witness is not None:
        result["witness_sha256"] = digest(witness)
    ledger.emit("END", resource=desk, rc=0, status="retired", release_receipt=receipt["receipt_id"],
                ram_released_bytes=receipt["ram_released_bytes"])
    record_once(attempt / "terminal-stop.json", result)
    return result


def owner_identity(config):
    return digest({key: value for key, value in config.items() if key != "legacy_live_lines"})


def established_ledger(attempt, config, run_id, custody):
    """Prefer durable attempt evidence, then the original private owner evidence."""
    header_path = attempt / "attempt.json"
    pin_path = attempt / "live-lines.json"
    pin = read_record(pin_path) if os.path.lexists(pin_path) else None
    if os.path.lexists(header_path):
        header = read_record(header_path)
        if header["run"] != run_id or header["transactions"] != transactions(run_id):
            raise ValueError("desk attempt header differs from its transaction")
        ledger = header["ledger"]
        if pin is not None and pin["path"] != ledger["path"]:
            raise ValueError("desk ledger pin differs from its attempt header")
        return ledger["path"], {name: ledger[name] for name in ("device", "inode")}
    if pin is not None:
        return pin["path"], pin.get("identity")
    mapped = config.get("legacy_live_lines", {}).get(run_id)
    if mapped is not None:
        return mapped, None
    candidate = config.get("live_lines")
    if candidate is None or not os.path.lexists(attempt / "grant.json"):
        return None, None
    # The owner selects the candidate. A historical START must bind it to
    # the exact signed grant. An otherwise valid publication proves no such join.
    grant = read_record(attempt / "grant.json")
    tx = transactions(run_id)["grant"]
    custody._verify_grant(grant, tx)
    if grant["admission_request_id"] != tx:
        return None, None
    expected = {"event": "START", "resource": f"vm-desk:{grant['attempt_id']}",
                "attempt_id": grant["attempt_id"], "profile_sha256": grant["profile_sha256"],
                "ram_reservation_bytes": grant["ram_reservation_bytes"],
                "admission_receipt": grant["receipt_ref"]["sha256"]}
    ledger = Ledger(candidate, run_id)
    starts = ledger.starts()
    if len(starts) == 1 and all(starts[0].get(key) == value for key, value in expected.items()):
        return candidate, ledger.checked(ledger.path.lstat())
    return None, None


def admission_run(custody, op, transaction_id):
    """Find the unique private attempt with evidence binding the transaction."""
    if transaction_id is None:
        return None
    runs = []
    for path in custody.root.glob("desk-*"):
        run_id = path.name.removeprefix("desk-")
        if not RUN_ID.fullmatch(run_id):
            continue
        all_tx = all_transactions(run_id)
        matches_id = all_tx.get(op) == transaction_id
        try:
            attempt = prepare_attempt(custody.root, run_id, create=False)
            if attempt is None:
                continue
            header = attempt / "attempt.json"
            if os.path.lexists(header):
                record = read_record(header)
                if matches_id:
                    if record["run"] == run_id and record["transactions"] == transactions(run_id):
                        runs.append(run_id)
                    else:
                        return None
                elif record.get("transactions", {}).get(op) == transaction_id:
                    return None
                continue
            if not matches_id:
                if os.path.lexists(attempt / "grant.json"):
                    grant = read_record(attempt / "grant.json")
                    if op == "grant" and grant.get("admission_request_id") == transaction_id:
                        return None
                continue
            grant = read_record(attempt / "grant.json")
            grant_tx = transactions(run_id)["grant"]
            custody._verify_grant(grant, grant_tx)
            if grant["admission_request_id"] == grant_tx:
                runs.append(run_id)
        except (OSError, DeskRefusal, ValueError, KeyError):
            if matches_id:
                return None
    return runs[0] if len(runs) == 1 else None


def transaction_refusal(custody, run_id, transaction_id, config_path, ops, *, admission_id=None):
    selector = ["--replay"] if transaction_id is None else ["--replay", "--desk-transaction", transaction_id]
    target = admission_id or transaction_id
    if target is not None:
        owners = {admission_run(custody, op, target) for op in ops} - {None}
    else:
        owners = set()
        ambiguous = False
        try:
            primary = custody._load(custody.journal)
            cleanup = custody._load(custody.cleanup)
        except (OSError, ValueError):
            primary = cleanup = None
            ambiguous = True
        candidates = []
        if cleanup is not None and (not cleanup["settled"] or primary is None):
            candidates.append(("grant", cleanup["args"][0]["admission_request_id"]))
        if primary is not None and (not primary["settled"] or cleanup is None):
            p_op = primary["request"]["op"]
            if p_op in {"grant", "claim", "release", "begin_desk_launch", "register_desk_launch"}:
                candidates.append((p_op, primary["request"]["transaction_id"]))
            else:
                candidates.append(("grant", primary["args"][0]["admission_request_id"]))
        for c_op, c_id in candidates:
            owner_run = admission_run(custody, c_op, c_id)
            if owner_run is None:
                ambiguous = True
            else:
                owners.add(owner_run)
        if ambiguous:
            owners.clear()
    if len(owners) == 1:
        return DriverRefusal("DESK_TRANSACTION_MISMATCH", "Resume this transaction under its proved desk owner.",
                             command(config_path, owners.pop(), *selector))
    return DriverRefusal("DESK_TRANSACTION_MISMATCH", "No unique private attempt proves ownership of the transaction.",
                         command(config_path, run_id, *selector), None, "after_required_evidence")


def replay(custody, transaction_id, *, run_id, attempt, ledger, config_path, retry):
    tx = transactions(run_id)
    all_tx = all_transactions(run_id)
    ledger_pin = attempt / "live-lines.json"
    header_path = attempt / "attempt.json"
    replayed = None

    def authorize(request, args):
        nonlocal replayed
        op, pending_id = request["op"], request["transaction_id"]
        if op in all_tx:
            if pending_id != all_tx[op]:
                raise transaction_refusal(custody, run_id, pending_id, config_path, (op,))
        elif args[0]["admission_request_id"] != tx["grant"]:
            raise transaction_refusal(custody, run_id, pending_id, config_path, ("grant",),
                                      admission_id=args[0]["admission_request_id"])
        if ledger is None:
            raise DriverRefusal("LIVE_LINES_REQUIRED", "The private owner records do not establish the original ledger.",
                                command(config_path, run_id, "--replay", "--desk-transaction", pending_id),
                                None, "after_required_evidence")
        ledger.verify_identity()
        if op in {"grant", "claim", "begin_desk_launch", "register_desk_launch"}:
            if os.path.lexists(attempt / "pregrant-refusal.json"):
                raise DriverRefusal("DESK_ADMISSION_CLOSED", "This admission already has a settled refusal.",
                                    command(config_path, run_id, "--open"))
            require_tools_ready(ledger.path, custody.path, retry=retry)
            if op == "grant":
                header = read_record(header_path) if os.path.lexists(header_path) else None
                grant_path = attempt / "grant.json"
                try:
                    if os.path.lexists(grant_path):
                        grant = read_record(grant_path)
                        custody._verify_grant(grant, tx["grant"])
                    if header is None and os.path.lexists(grant_path):
                        record_start(ledger, grant)
                    else:
                        body = request["body"]
                        body_pin = digest(body)
                        if header is not None and body_pin != header["admission_sha256"]:
                            raise DriverRefusal("DESK_TRANSACTION_MISMATCH",
                                                "The replay payload differs from the attempt.",
                                                retry, None, "after_required_evidence")
                        resource = header["resource"] if header else f"vm-desk:{body['profile']['profile_id']}"
                        committed = grant_may_have_been_sent(attempt, custody, tx["grant"])
                        ledger.emit("START", resource=resource, committed=committed,
                                    admission_request_id=tx["grant"],
                                    admission_sha256=body_pin, profile_sha256=body["profile_sha256"])
                except LedgerConflict as error:
                    raise DriverRefusal("LIVE_LINES_CONFLICT", str(error), retry, preflight.RETRY_AFTER) from error
                record_grant_dispatch(attempt, request)
        if not os.path.lexists(ledger_pin):
            record_once(ledger_pin, {"path": str(ledger.path), "identity": ledger.checked(ledger.path.lstat())})
        replayed = op

    try:
        result = custody.replay_pending(transaction_id, authorize_request=authorize)
    except DeskRefusal as error:
        retirement = error.reply.get("retirement")
        if (replayed == "grant" and retirement is None and ledger is not None
                and error.reply["code"] in REPLAYED_PREBIRTH_REFUSALS
                and os.path.lexists(header_path) and not os.path.lexists(attempt / "grant.json")):
            # Tools answered the original grant transaction with its stored
            # pre-reservation refusal: the run was never admitted, never born
            # and holds no charge. Close its bracket once, as the open would have.
            header = read_record(header_path)
            if header.get("run") != run_id or header.get("transactions") != tx:
                raise
            stop = command(config_path, run_id, "--stop", "--live-lines", str(ledger.path))
            record_once(attempt / "pregrant-refusal.json",
                        {**error.reply, "next_command": {"argv": stop, "scope": "current_lane"}})
            finish_refused_grant(attempt, ledger, header["resource"])
        if retirement is not None and retirement["claim"] is None and ledger is not None:
            grant = retirement["grant"]
        elif (retirement is None and error.reply["code"] == "GRANT_EXPIRED" and replayed == "claim"
              and ledger is not None and os.path.lexists(attempt / "grant.json")):
            grant = read_record(attempt / "grant.json")
            custody._verify_grant(grant, tx["grant"])
        else:
            raise
        if grant["admission_request_id"] != tx["grant"]:
            raise
        record_once(attempt / "grant.json", grant)
        fence = hash_bytes(canonical(["desk-expiry", tx["grant"]]))[:32]
        try:
            receipt = custody.fence_unclaimed(grant, fence)
            finish_stop(attempt, ledger, run_id, record_start(ledger, grant), receipt)
            return receipt
        except DeskRefusal as refusal:
            if refusal.reply["code"] == "NOT_FENCEABLE":
                raise error from refusal
            raise
    if replayed == "grant":
        record_once(attempt / "grant.json", result)
    elif replayed == "claim":
        create, _ = result
        grant = create["grant"]
        record_once(attempt / "grant.json", grant)
        record_once(attempt / "create.json", create)
        record_once(attempt / "claim.json", claim_body(grant, create))
    elif replayed == "begin_desk_launch":
        grant = read_record(attempt / "grant.json")
        create = read_record(attempt / "create.json")
        claim = read_record(attempt / "claim.json") if os.path.lexists(attempt / "claim.json") else claim_body(grant, create)
        write_record(attempt / "launch-intent.json", {"claim": claim, "intent_receipt": result}, replace=True)
    elif replayed == "register_desk_launch":
        if os.path.lexists(attempt / "launch.json"):
            existing = read_record(attempt / "launch.json")
            write_record(attempt / "launch.json", {**existing, "launch_receipt": result}, replace=True)
    elif replayed in {"release", "tombstone", "desk-release"}:
        grant = read_record(attempt / "grant.json")
        if result["prior_admission_receipt_ref"] != grant["receipt_ref"]:
            raise ValueError("the replayed release does not settle this desk")
        witness = read_record(attempt / "witness.json") if replayed == "release" else None
        finish_stop(attempt, ledger, run_id, record_start(ledger, grant), result, witness)
    return result


def owner_config(path):
    config = decode(private_read(path))
    if config.get("mode") != TOOLS_SOCKET:
        raise ValueError("driver configuration must select TOOLS_SOCKET")
    journal_root = Path(config["journal_root"])
    info = journal_root.lstat()
    if (journal_root.resolve(strict=True) != journal_root or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise PermissionError("a canonical private desk journal root is required")
    return config, journal_root


def drive(args, *, reconcile=False):
    config, journal_root = owner_config(args.config)
    config_path = str(Path(args.config).resolve())
    live_lines = None if args.live_lines is None else str(Path(args.live_lines).resolve())
    mode = next(name for name in MODES if getattr(args, name[2:]))
    retry = command(config_path, args.run_id, mode, *options(args, mode))
    tools_key, main_key, sign = load_signers(config)
    custody = DeskCustody(
        DeskContract(config["contract_root"]), config["socket_path"], host_id=config["host_id"],
        tools_key=tools_key, main_key=main_key, journal_root=journal_root, clock=lambda: time.monotonic_ns(),
        recovery=command(config_path, args.run_id, "--replay"),
    )
    try:
        attempt = prepare_attempt(journal_root, args.run_id, create=False)
    except PermissionError as error:
        raise transaction_refusal(
            custody, args.run_id, args.desk_transaction, config_path,
            ("grant", "claim", "release", "begin_desk_launch", "register_desk_launch"),
        ) from error
    if attempt is None:
        if reconcile:
            return None
        if args.replay:
            raise transaction_refusal(
                custody, args.run_id, args.desk_transaction, config_path,
                ("grant", "claim", "release", "begin_desk_launch", "register_desk_launch"),
            )
        if args.stop:
            raise DriverRefusal("DESK_NOT_OPEN", "There is no private attempt for this run.", retry)
        if custody.has_admission(transactions(args.run_id)["grant"]):
            raise DriverRefusal("LIVE_LINES_REQUIRED", "The pending admission has no private attempt ledger proof.",
                                command(config_path, args.run_id, "--replay", "--desk-transaction",
                                        transactions(args.run_id)["grant"]), None, "after_required_evidence")
        authority = config.get("live_lines")
        if authority is not None and live_lines is not None and live_lines != authority:
            raise DriverRefusal("LIVE_LINES_MISMATCH", "Use the ledger selected by the private owner.",
                                command(config_path, args.run_id, "--open", "--live-lines", authority))
        if authority is None:
            raise DriverRefusal("LIVE_LINES_REQUIRED", "The private owner does not select a LIVE_LINES ledger.",
                                command(config_path, args.run_id, "--open"), None, "after_required_evidence")
        require_tools_ready(authority, custody.path)
        attempt = prepare_attempt(journal_root, args.run_id)
    def _fence_inflight_open() -> None:
        with _spawn_gate_lock(attempt):
            record_once(attempt / "stop-request.json", {"run": args.run_id})
            if os.path.lexists(attempt / "spawn-gate-paused.json") and not os.path.lexists(
                attempt / "spawn-gate-release.json"
            ):
                write_record(
                    attempt / "spawn-gate-release.json",
                    {"released": True, "reason": "stop_fenced"},
                    replace=True,
                )
            if os.path.lexists(attempt / "after-prebirth-paused.json") and not os.path.lexists(
                attempt / "after-prebirth-release.json"
            ):
                write_record(
                    attempt / "after-prebirth-release.json",
                    {"released": True, "reason": "stop_fenced"},
                    replace=True,
                )

    wait_owner_s = 0.0
    if args.stop and not reconcile and attempt is not None:
        header_pre = attempt / "attempt.json"
        if os.path.lexists(header_pre):
            if read_record(header_pre)["owner_sha256"] != owner_identity(config):
                raise DriverRefusal("DESK_TRANSACTION_MISMATCH", "The current owner configuration differs from the attempt.",
                                    retry, None, "after_required_evidence")
        pinned_pre, _ = established_ledger(attempt, config, args.run_id, custody)
        if pinned_pre is not None and live_lines is not None and live_lines != pinned_pre:
            fixed = ["--live-lines", pinned_pre]
            if args.desk_transaction is not None:
                fixed += ["--desk-transaction", args.desk_transaction]
            raise DriverRefusal("LIVE_LINES_MISMATCH", "Use the original LIVE_LINES ledger for this attempt.",
                                command(config_path, args.run_id, mode, *fixed))
        owner_busy_now = _is_owner_locked(attempt)
        if not os.path.lexists(attempt / "terminal-stop.json") and (
            owner_busy_now
            or any(
                os.path.lexists(attempt / n)
                for n in ("attempt.json", "grant-intent.json", "grant.json", "launch-intent.json", "desk-custody.json")
            )
        ):
            already_stop_requested = os.path.lexists(attempt / "stop-request.json")
            already_launched = os.path.lexists(attempt / "launch.json")
            _fence_inflight_open()
            if owner_busy_now or (not already_stop_requested and not already_launched):
                wait_owner_s = 25.0
    owner_ctx = _owned_with_wait(attempt, wait_owner_s)
    try:
        owner_ctx.__enter__()
    except DriverRefusal as lock_ref:
        if (args.stop and not reconcile and attempt is not None
                and wait_owner_s == 0.0
                and lock_ref.reply.get("code") == "OWNER_BUSY"
                and not os.path.lexists(attempt / "terminal-stop.json")):
            _fence_inflight_open()
            owner_ctx = _owned_with_wait(attempt, 25.0)
            owner_ctx.__enter__()
        else:
            raise
    try:
        if reconcile:
            # Determine the desired state while holding the same lock as add and stop.
            if os.path.lexists(attempt / "terminal-stop.json"):
                return None
            stop = any(os.path.lexists(attempt / name) for name in
                       ("stop-request.json", "withdrawn-grant.json", "release.json", "pregrant-refusal.json"))
            stop = stop or readiness_refusal(attempt) is not None
            if not stop and (os.path.lexists(attempt / "terminal-open.json") or not (
                    any(os.path.lexists(attempt / name) for name in ("attempt.json", "grant-intent.json", "grant.json"))
                    or custody.has_admission(transactions(args.run_id)["grant"]))):
                return None
            mode = "--stop" if stop else "--open"
            args = argparse.Namespace(**{**vars(args), "stop": stop, "open": not stop})
            retry = command(config_path, args.run_id, mode)
        pinned, identity = established_ledger(attempt, config, args.run_id, custody)
        header_path = attempt / "attempt.json"
        if os.path.lexists(header_path):
            if read_record(header_path)["owner_sha256"] != owner_identity(config):
                raise DriverRefusal("DESK_TRANSACTION_MISMATCH", "The current owner configuration differs from the attempt.",
                                    retry, None, "after_required_evidence")
        if pinned is None and args.open and not (
            any(os.path.lexists(attempt / name) for name in
                ("grant.json", "claim-intent.json", "claim.json", "create.json", "attempt.json"))
            or os.path.lexists(attempt / "grant-intent.json")
            or grant_may_have_been_sent(attempt, custody, transactions(args.run_id)["grant"])
        ):
            pinned = config.get("live_lines")
        if pinned is not None and live_lines is not None and live_lines != pinned:
            fixed = ["--live-lines", pinned]
            if args.desk_transaction is not None:
                fixed += ["--desk-transaction", args.desk_transaction]
            raise DriverRefusal("LIVE_LINES_MISMATCH", "Use the original LIVE_LINES ledger for this attempt.",
                                command(config_path, args.run_id, mode, *fixed))
        ledger = Ledger(pinned, args.run_id, identity=identity) if pinned is not None else None
        all_ops = ("grant", "claim", "release", "begin_desk_launch", "register_desk_launch")
        if args.replay:
            return replay(custody, args.desk_transaction, run_id=args.run_id, attempt=attempt,
                          ledger=ledger, config_path=config_path, retry=retry)
        if ledger is None:
            raise DriverRefusal("LIVE_LINES_REQUIRED", "The private owner records do not establish a LIVE_LINES ledger.",
                                command(config_path, args.run_id, mode), None, "after_required_evidence")
        ledger.verify_identity()
        recovery = command(config_path, args.run_id, "--stop", "--live-lines", pinned)
        open_extra = ["--replaces-run", args.replaces_run] if getattr(args, "replaces_run", None) else []
        open_retry = command(config_path, args.run_id, "--open", "--live-lines", pinned, *open_extra)
        try:
            adapter = (load_desk_adapter(config["adapter"])
                       if config.get("adapter") and not os.path.lexists(attempt / "withdrawn-grant.json")
                       and not os.path.lexists(attempt / "release.json")
                       and not os.path.lexists(attempt / "pregrant-refusal.json") else None)
        except (OSError, ValueError, KeyError, TypeError) as error:
            target_argv = recovery if os.path.lexists(attempt / "grant.json") else open_retry
            raise DriverRefusal("DESK_ADAPTER_UNAVAILABLE", f"Desk adapter verification failed: {error}",
                                target_argv, None, "after_required_evidence") from error
        if adapter is not None and hasattr(adapter, "bind_owner"):
            bind_kw = {"recovery": recovery}
            if _accepts_keyword(adapter.bind_owner, "retry"):
                bind_kw["retry"] = open_retry
            if _accepts_keyword(adapter.bind_owner, "config_path"):
                bind_kw["config_path"] = config_path
            adapter.bind_owner(config, **bind_kw)
        if args.open and os.path.lexists(attempt / "terminal-open.json"):
            settled_open = read_record(attempt / "terminal-open.json")
            if os.path.lexists(attempt / "terminal-stop.json") and isinstance(settled_open.get("launch"), dict):
                return settled_open
            return verify_live_opened_desk(
                attempt, custody, config, adapter, settled_open,
                recovery, open_retry, config_path=config_path,
            )
        if args.stop:
            if reconcile and not any(os.path.lexists(attempt / name) for name in
                                     ("release.json", "pregrant-refusal.json")):
                grant_tx = transactions(args.run_id)["grant"]
                cleanup = custody._load(custody.cleanup)
                if (cleanup is not None and not cleanup["settled"] and cleanup["args"]
                        and isinstance(cleanup["args"][0], dict)
                        and cleanup["args"][0].get("admission_request_id") == grant_tx):
                    replay(custody, cleanup["request"]["transaction_id"], run_id=args.run_id,
                           attempt=attempt, ledger=ledger, config_path=config_path, retry=retry)
                for op, needed in (
                    ("release", "release.json"),
                    ("grant", "grant.json"),
                    ("claim", "claim.json"),
                ):
                    tx = all_transactions(args.run_id)[op]
                    if not os.path.lexists(attempt / needed) and custody.journaled_transaction(op, tx):
                        replay(custody, tx, run_id=args.run_id, attempt=attempt, ledger=ledger,
                               config_path=config_path, retry=retry)
                    terminal = proven_stop_terminal(attempt, custody, args.run_id, recovery)
                    if terminal is not None:
                        return terminal
            return stop_desk(attempt, custody, config, adapter, ledger, args.run_id, (tools_key, main_key, sign),
                             recovery)
        _ = all_ops
        return open_desk(attempt, custody, config, adapter, ledger, args.run_id, recovery,
                         open_retry, config_path=config_path, keys=(tools_key, main_key, sign),
                         replaces_run=getattr(args, "replaces_run", None))
    finally:
        owner_ctx.__exit__(*sys.exc_info())


def reconcile_once(config_path):
    """Run one complete reconciliation sweep across private owner attempts."""
    _, root = owner_config(config_path)
    for path in sorted(root.glob("desk-*")):
        run_id = path.name.removeprefix("desk-")
        if not RUN_ID.fullmatch(run_id):
            continue
        try:
            args = argparse.Namespace(config=config_path, run_id=run_id, live_lines=None, desk_transaction=None,
                                      replaces_run=None, open=True, stop=False, replay=False, watch=False, once=False)
            result = drive(args, reconcile=True)
        except (DriverRefusal, DeskRefusal, LedgerFull, BlockingIOError):
            continue
        except (OSError, ValueError, KeyError, ValidationError, InvalidSignature, RuntimeFailure,
                subprocess.SubprocessError):
            continue
        if result is not None:
            print(canonical(result).decode(), flush=True)


def _proc_token(pid):
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        fields = raw[raw.rindex(")") + 2:].split()
        return None if fields[0] == "Z" else f"{pid}:{fields[19]}"
    except (OSError, ValueError, IndexError):
        return None


def watch(config_path, *, once=False):
    """Recover durable work at owner startup and recheck its private evidence periodically."""
    if once:
        reconcile_once(config_path)
        return
    stopping = False
    parent = os.environ.get("B5_WATCH_PARENT")
    parent_pid = parent.split(":", 1)[0] if parent and ":" in parent else None

    def parent_gone():
        return parent_pid is not None and _proc_token(parent_pid) != parent

    def handle_stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    previous_term = signal.signal(signal.SIGTERM, handle_stop)
    previous_int = signal.signal(signal.SIGINT, handle_stop)
    try:
        while not stopping and not parent_gone():
            reconcile_once(config_path)
            if stopping or parent_gone():
                break
            if parent_pid is None:
                time.sleep(preflight.RETRY_AFTER)
            else:
                deadline = time.monotonic() + preflight.RETRY_AFTER
                while not stopping and not parent_gone() and time.monotonic() < deadline:
                    time.sleep(0.1)
    finally:
        signal.signal(signal.SIGTERM, previous_term)
        signal.signal(signal.SIGINT, previous_int)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _R34ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--config", required=True)
    parser.add_argument("--run-id", help="Stable 32 hex digit id of this live run; a replay reuses it")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--open", action="store_true", help="Reserve and claim one desk under Tools custody")
    mode.add_argument("--stop", action="store_true", help="Stop the desk and retire its signed debit")
    mode.add_argument("--replay", action="store_true", help="Recover the pending desk transaction from the journal")
    mode.add_argument("--watch", action="store_true", help="Reconcile the private owner at startup and as evidence changes")
    parser.add_argument("--once", action="store_true", help="With --watch: run one reconciliation pass and exit")
    parser.add_argument("--desk-transaction", help="With --replay: recover this one desk transaction")
    parser.add_argument("--replaces-run", help="With --open: 32 hex run_id of an incumbent desk superseded by this open")
    parser.add_argument("--live-lines", help="Existing operator-owned LIVE_LINES.jsonl")
    parser.add_argument("--inside-owner", action="store_true", help=argparse.SUPPRESS)
    args = None
    try:
        args = parser.parse_args(argv)
        if args.once and not args.watch:
            parser.error("--once requires --watch")
        if args.watch and (args.run_id is not None or args.live_lines is not None or args.replaces_run is not None):
            parser.error("--watch uses the private owner configuration and scans its attempts")
        if not args.watch and (args.run_id is None or not RUN_ID.fullmatch(args.run_id)):
            parser.error("--run-id must be 32 lowercase hex digits")
        selected_mode = next(name for name in MODES if getattr(args, name[2:]))
        if args.desk_transaction is not None and not args.replay:
            parser.error("--desk-transaction requires --replay")
        if args.replaces_run is not None:
            if not args.open:
                parser.error("--replaces-run requires --open")
            if not RUN_ID.fullmatch(args.replaces_run) or args.replaces_run == args.run_id:
                parser.error("--replaces-run must be a distinct 32 lowercase hex run_id")
    except _ArgParseRefusal as parse_err:
        run = None
        recovery = [sys.executable, "-B", str(Path(__file__).resolve()), "--help"]
        if args is not None and args.stop and args.run_id and RUN_ID.fullmatch(args.run_id):
            run = args.run_id
            recovery = command(Path(args.config).resolve(), run, "--stop", *options(args, "--stop"))
        reply = {
            "outcome": "refused",
            "run": run,
            "code": "INVALID_ARGUMENTS",
            "reason": parse_err.reason,
            "retry_after": None,
            "retry_on": "owner_or_tools_evidence_changed",
            "next_command": {
                "argv": recovery,
                "scope": "after_required_evidence",
            },
        }
        sys.stdout.buffer.write(
            json.dumps(reply, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n"
        )
        return 2
    try:
        if args.watch:
            if MISSING_RUNTIME is not None:
                raise RuntimeUnavailable(None, [sys.executable, "-B", str(Path(__file__).resolve()), *argv])
            if args.inside_owner:
                watch(args.config, once=args.once)
                return 0
            watch_cmd = [sys.executable, "-B", str(Path(__file__).resolve()),
                         "--config", str(Path(args.config).resolve()), "--inside-owner", "--watch"]
            if args.once:
                watch_cmd.append("--once")
            else:
                token = _proc_token(os.getpid())
                if token is not None:
                    watch_cmd = ["env", f"B5_WATCH_PARENT={token}", *watch_cmd]
            return launch_owner(watch_cmd)
        if MISSING_RUNTIME is not None:
            raise RuntimeUnavailable(args.run_id, command(Path(args.config).resolve(), args.run_id,
                                                          selected_mode, *options(args)))
        if not args.inside_owner:
            # The scope runs the owner itself: without the mark it would launch a scope of its own.
            return launch_owner(command(Path(args.config).resolve(), args.run_id, "--inside-owner", selected_mode,
                                        *options(args)))
        print(canonical(drive(args)).decode())
        return 0
    except RuntimeUnavailable as error:
        # canonical() belongs to the missing runtime; this reply is flat JSON.
        sys.stdout.buffer.write(json.dumps(error.reply, sort_keys=True, separators=(",", ":"),
                                           ensure_ascii=False).encode() + b"\n")
        return 3
    except BlockingIOError:
        retry = command(Path(args.config).resolve(), args.run_id, selected_mode, *options(args))
        error = DriverRefusal("OWNER_BUSY", "The private owner is reconciling this desk.", retry, 1)
        print(canonical({"outcome": "refused", "run": args.run_id, **error.reply}).decode())
        return 1
    except LedgerFull as error:
        retry = command(Path(args.config).resolve(), args.run_id, selected_mode, *options(args))
        refused = DriverRefusal("LIVE_LINES_FULL", str(error), retry, None, "after_required_evidence")
        print(canonical({"outcome": "refused", "run": args.run_id, **refused.reply}).decode())
        return 1
    except (DriverRefusal, DeskRefusal) as error:
        print(canonical({"outcome": "refused", "run": args.run_id, **error.reply}).decode())
        return 4 if error.reply["code"] == "OUTCOME_UNKNOWN" else 1
    except (OSError, ValueError, KeyError, TypeError, ValidationError, InvalidSignature, RuntimeFailure,
            subprocess.SubprocessError, RecursionError, KeyboardInterrupt) as error:
        cfg_resolved = str(Path(args.config).resolve()) if args.config else ""
        if getattr(args, "watch", False):
            rec_argv = [sys.executable, "-B", str(Path(__file__).resolve()), "--config", cfg_resolved, "--watch", "--once"]
            code_out = "DRIVER_CONFIG_INVALID"
        else:
            rec_mode = selected_mode
            try:
                _, j_root = owner_config(args.config)
                att_cand = j_root / f"desk-{args.run_id}"
                if os.path.lexists(att_cand / "grant.json") and selected_mode != "--replay":
                    rec_mode = "--stop"
            except Exception:
                pass
            # The recovery carries the options of the mode it emits, never of the mode that failed.
            rec_argv = command(cfg_resolved, args.run_id, rec_mode, *options(args, rec_mode))
            code_out = "DESK_CUSTODY_UNPROVED" if rec_mode == "--stop" else "DESK_LAUNCH_FAILED"
        refused = DriverRefusal(
            code_out,
            f"Redacted driver {selected_mode.lstrip('-')} boundary failure ({type(error).__name__}); verify owner and custody evidence.",
            rec_argv,
            None,
            "after_required_evidence",
        )
        out_doc = {"outcome": "refused", "run": getattr(args, "run_id", None), **refused.reply}
        print(json.dumps(out_doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
