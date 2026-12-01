#!/usr/bin/python3
"""Live Scaler B5 driver: open and stop one QEMU desk under Tools custody.

The private owner configuration selects TOOLS_SOCKET and pins the Tools socket, schema
root, signers, desk profile, guardian policy and a runtime adapter that exposes
launch(), stop() and observe(). Each invocation runs in its own systemd user scope.
"""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time
from types import ModuleType
import uuid

import b5_desk_preflight as preflight

sys.path.append(str(Path(__file__).resolve().parents[1] / "internal" / "headless"))

try:
    from cryptography.exceptions import InvalidSignature
    from jsonschema import ValidationError

    from fc_boot import (BINDING, WITNESS_BINDING, RuntimeFailure, canonical, decode, digest, hash_bytes,
                         make_witness, selected, sync_directory, verify_release, verify_signature, write_record)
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


class DriverRefusal(ValueError):
    def __init__(self, code, reason, recovery, retry_after=None, scope="current_lane"):
        super().__init__(code)
        self.reply = {"code": code, "reason": reason, "retry_after": retry_after,
                      "next_command": {"argv": list(recovery), "scope": scope}}
        if scope == "after_required_evidence" and retry_after is None:
            self.reply["retry_on"] = "owner_or_tools_evidence_changed"


class RuntimeUnavailable(Exception):
    def __init__(self, run_id, recovery):
        super().__init__(MISSING_RUNTIME)
        self.reply = {"outcome": "refused", "run": run_id, "code": "DRIVER_RUNTIME_UNAVAILABLE",
                      "reason": f"This interpreter cannot load {MISSING_RUNTIME}; the driver did not run.",
                      "retry_after": None,
                      "next_command": {"argv": list(recovery), "scope": "after_required_evidence"}}


def transactions(run_id):
    return {op: hash_bytes(canonical(["b5-desk", run_id, op]))[:32] for op in ("grant", "claim", "release")}


def command(config, run_id, *arguments):
    """The driver command for one run: its mode and options follow the run."""
    return [sys.executable, "-B", str(Path(__file__).resolve()),
            "--config", str(config), "--run-id", run_id, *arguments]


def options(args):
    """The options of this entry: its ledger and, for a replay, the one transaction to recover."""
    chosen = ["--live-lines", str(Path(args.live_lines).resolve())] if args.live_lines is not None else []
    if args.desk_transaction is not None:
        chosen += ["--desk-transaction", args.desk_transaction]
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


def check_guardian(scope, policy, recovery):
    """Read back the desk guardian limits before the desk takes guest work."""
    limits = {name: (scope / name).read_text(encoding="ascii").strip() for name in (*GUARDIAN, "cpu.max")}
    if (any(limits[name] != str(policy[field]) for name, field in GUARDIAN.items())
            or limits["cpu.max"] != f'{policy["cpu_quota_us"]} {policy["cpu_period_us"]}'):
        # The desk stays charged until the lane stops and retires it.
        raise DriverRefusal("DESK_GUARDIAN_MISMATCH",
                            "A desk scope limit differs from the pinned guardian policy.", recovery)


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
    terminal = attempt / "terminal-stop.json"
    if os.path.lexists(terminal):
        return read_record(terminal)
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


def open_desk(attempt, custody, config, adapter, ledger, run_id, recovery, retry):
    if os.path.lexists(attempt / "pregrant-refusal.json"):
        finish_refused_grant(attempt, ledger, read_record(attempt / "attempt.json")["resource"])
    refused = readiness_refusal(attempt)
    if refused is not None:
        if os.path.lexists(attempt / "withdrawn-grant.json"):
            retire_unclaimed(attempt, custody, ledger, run_id, recovery)
        raise DriverRefusal(refused["code"], refused["reason"], recovery, refused["retry_after"])
    if adapter is None:
        # Nothing could launch or observe this desk, so its debit could never be retired from here.
        raise DriverRefusal("DESK_ADAPTER_UNAVAILABLE",
                            "The pinned desk adapter is required to open a desk; nothing was reserved.",
                            retry, None, "after_required_evidence")
    profile, pin = load_profile(config["profile"])
    if pin != preflight.DESK_PROFILE_SHA256:
        raise DriverRefusal("DESK_PROFILE_UNQUALIFIED", "The configured profile differs from the desk READY pin.",
                            retry, None, "after_required_evidence")
    policy = decode(private_read(config["guardian"]["path"]))
    policy_pin = digest(policy)
    if policy_pin != config["guardian"]["sha256"] or profile["guardian_policy_sha256"] != policy_pin:
        raise ValueError("guardian policy differs from the desk profile or its pin")
    if os.path.lexists(attempt / "stop-request.json"):
        raise DriverRefusal("DESK_STOP_REQUESTED", "Retirement was requested for this desk.", recovery)
    tx = transactions(run_id)
    start = attempt / "attempt.json"
    grant_path, claim_intent = attempt / "grant.json", attempt / "claim-intent.json"
    if not os.path.lexists(grant_path):
        require_tools_ready(ledger.path, custody.path, retry=retry if start.exists() else None)
        body = custody.admission_body(profile, pin, tx["grant"])
        ledger_identity = ledger.checked(ledger.path.lstat())
        header = {"run": run_id, "transactions": tx, "admission_sha256": digest(body),
                  "owner_sha256": owner_identity(config), "tools_revision": preflight.TOOLS_REVISION,
                  "ledger": {"path": str(ledger.path), **ledger_identity},
                  "resource": f"vm-desk:{profile['profile_id']}"}
        record_once(start, header)
        ledger.identity = ledger_identity
        record_once(attempt / "live-lines.json", {"path": str(ledger.path), "identity": ledger_identity})
        may_have_sent = grant_may_have_been_sent(attempt, custody, tx["grant"])
        try:
            ledger.emit("START", resource=header["resource"], committed=may_have_sent,
                        admission_request_id=tx["grant"],
                        admission_sha256=header["admission_sha256"], profile_sha256=pin)
        except LedgerConflict as error:
            raise DriverRefusal("LIVE_LINES_CONFLICT", str(error), retry, preflight.RETRY_AFTER) from error
        refused = attempt / "pregrant-refusal.json"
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
            if not may_have_sent and error.reply["code"] in {"DESK_ADMISSION_HELD", "OWNERSHIP_REFUSED"}:
                record_once(refused, error.reply)
                finish_refused_grant(attempt, ledger, header["resource"])
            raise
        record_once(grant_path, grant)
    else:
        grant = read_record(grant_path)
        custody._verify_grant(grant, tx["grant"])
        if (grant["admission_request_id"], grant["profile_sha256"]) != (tx["grant"], pin):
            raise ValueError("desk grant journal differs from this run or profile")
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
            if not os.path.lexists(attempt / "launch-intent.json"):
                record_once(attempt / "launch.json",
                            {"inventory": None, "evidence_ref": None, "readiness_refusal": error.reply})
                stop_desk(attempt, custody, config, None, ledger, run_id, load_signers(config), recovery)
                raise DriverRefusal("GRANT_EXPIRED",
                                    "The desk admission grant expired before launch; its reservation was retired.",
                                    recovery) from error
        raise
    record_once(attempt / "create.json", create)
    claim = claim_body(grant, create)
    record_once(attempt / "claim.json", claim)
    desk = record_start(ledger, grant)
    launch_intent, launch_record = attempt / "launch-intent.json", attempt / "launch.json"
    try:
        require_tools_ready(ledger.path, custody.path)
    except DriverRefusal as error:
        refused = DriverRefusal(error.reply["code"], error.reply["reason"], recovery, error.reply["retry_after"])
        # Tools may already have charged the grant. Retire it through the usual
        # signed stop path. Only an attempt with no launch intent proves no spawn.
        if not os.path.lexists(launch_intent):
            record_once(launch_record, {"inventory": None, "evidence_ref": None,
                                        "readiness_refusal": error.reply})
        raise refused from error
    if os.path.lexists(launch_intent):
        raise DriverRefusal("DESK_LAUNCH_UNKNOWN", f"A previous launch intent is unresolved; {HELD}.",
                            recovery, None, "after_required_evidence")
    launch_ref = None
    record_once(launch_intent, {"claim": claim})
    inventory = adapter.launch(grant, claim, attempt)
    if inventory is not None:
        checked_launch(inventory, claim, config["cgroup_root"], grant["attempt_id"], recovery)
        launch_ref = publish(config["evidence_root"], f"desk-launch-{grant['attempt_id']}", inventory)
        record_once(launch_record, {"inventory": inventory, "evidence_ref": launch_ref})
        check_guardian(Path(inventory["scope"]["path"]), policy, recovery)
    else:
        record_once(launch_record, {"inventory": None, "evidence_ref": None})
    result = {"outcome": "opened", "desk": desk, "run": run_id, "profile_sha256": pin,
              "ram_reservation_bytes": grant["ram_reservation_bytes"], "admission_receipt": grant["receipt_ref"],
              "launch": launch_ref, "expires_mono_ns": grant["expires_mono_ns"]}
    record_once(attempt / "terminal-open.json", result)
    return result


def closed_desk(attempt, config, adapter, grant, claim, recovery):
    """Prove from an independent inventory that the desk is gone before any release."""
    runtime = Path(config["runtime_root"]) / grant["attempt_id"]
    launch = read_record(attempt / "launch.json") if os.path.lexists(attempt / "launch.json") else None
    if launch is None and os.path.lexists(attempt / "launch-intent.json"):
        raise DriverRefusal("DESK_LAUNCH_UNKNOWN",
                            f"A desk launch was attempted without a recorded outcome; {HELD}.",
                            recovery, None, "after_required_evidence")
    if launch is None or launch["inventory"] is None:
        scope = Path(config["cgroup_root"]) / f"{grant['attempt_id']}.scope"
        if os.path.lexists(scope) or os.path.lexists(runtime):
            raise DriverRefusal("DESK_CUSTODY_UNPROVED",
                                f"Desk runtime files exist without a launch inventory; {HELD}.",
                                recovery, None, "after_required_evidence")
        return {"kind": "never_started", "launch_fenced": True, "spawn_count": 0,
                "runtime_inventory_absent": True, "sockets_absent": True}, {"launch_sha256": None}, scope, runtime
    if adapter is None:
        raise DriverRefusal("DESK_ADAPTER_UNAVAILABLE",
                            f"The pinned desk adapter is required to stop and observe this desk; {HELD}.",
                            recovery, None, "after_required_evidence")
    inventory = launch["inventory"]
    checked_launch(inventory, claim, config["cgroup_root"], grant["attempt_id"], recovery)
    scope = Path(inventory["scope"]["path"])
    adapter.stop(inventory, attempt)
    proofs = []
    for sample in range(2):
        if sample:
            time.sleep(0.01)
        proofs.append(adapter.observe(inventory, attempt))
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


def stop_desk(attempt, custody, config, adapter, ledger, run_id, keys, recovery):
    terminal = attempt / "terminal-stop.json"
    if os.path.lexists(terminal):
        return read_record(terminal)
    if os.path.lexists(attempt / "release.json"):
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
    desk = record_start(ledger, grant)
    proof, closure, scope, runtime = closed_desk(attempt, config, adapter, grant, claim, recovery)
    sealed = settled(attempt / "closure.json", {"proof": proof, "closure": closure,
                                                "observed_mono_ns": str(time.monotonic_ns())})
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
        matches_id = transactions(run_id)[op] == transaction_id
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
            if p_op in {"grant", "claim", "release"}:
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
    ledger_pin = attempt / "live-lines.json"
    header_path = attempt / "attempt.json"
    replayed = None

    def authorize(request, args):
        nonlocal replayed
        op, pending_id = request["op"], request["transaction_id"]
        if op in tx:
            if pending_id != tx[op]:
                raise transaction_refusal(custody, run_id, pending_id, config_path, (op,))
        elif args[0]["admission_request_id"] != tx["grant"]:
            raise transaction_refusal(custody, run_id, pending_id, config_path, ("grant",),
                                      admission_id=args[0]["admission_request_id"])
        if ledger is None:
            raise DriverRefusal("LIVE_LINES_REQUIRED", "The private owner records do not establish the original ledger.",
                                command(config_path, run_id, "--replay", "--desk-transaction", pending_id),
                                None, "after_required_evidence")
        ledger.verify_identity()
        if op in {"grant", "claim"}:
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
    retry = command(config_path, args.run_id, mode, *options(args))
    tools_key, main_key, sign = load_signers(config)
    custody = DeskCustody(
        DeskContract(config["contract_root"]), config["socket_path"], host_id=config["host_id"],
        tools_key=tools_key, main_key=main_key, journal_root=journal_root, clock=lambda: time.monotonic_ns(),
        recovery=command(config_path, args.run_id, "--replay"),
    )
    try:
        attempt = prepare_attempt(journal_root, args.run_id, create=False)
    except PermissionError as error:
        raise transaction_refusal(custody, args.run_id, args.desk_transaction, config_path, ("grant", "claim", "release")) from error
    if attempt is None:
        if reconcile:
            return None
        if args.replay:
            raise transaction_refusal(custody, args.run_id, args.desk_transaction, config_path, ("grant", "claim", "release"))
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
    with owned(attempt):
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
        if args.replay:
            return replay(custody, args.desk_transaction, run_id=args.run_id, attempt=attempt,
                          ledger=ledger, config_path=config_path, retry=retry)
        if ledger is None:
            raise DriverRefusal("LIVE_LINES_REQUIRED", "The private owner records do not establish a LIVE_LINES ledger.",
                                command(config_path, args.run_id, mode), None, "after_required_evidence")
        ledger.verify_identity()
        if args.open and os.path.lexists(attempt / "terminal-open.json"):
            return read_record(attempt / "terminal-open.json")
        recovery = command(config_path, args.run_id, "--stop", "--live-lines", pinned)
        adapter = (load_desk_adapter(config["adapter"])
                   if config.get("adapter") and not os.path.lexists(attempt / "withdrawn-grant.json")
                   and not os.path.lexists(attempt / "release.json")
                   and not os.path.lexists(attempt / "pregrant-refusal.json") else None)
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
                for op, needed in (("release", "release.json"), ("grant", "grant.json"), ("claim", "claim.json")):
                    tx = transactions(args.run_id)[op]
                    if not os.path.lexists(attempt / needed) and custody.journaled_transaction(op, tx):
                        replay(custody, tx, run_id=args.run_id, attempt=attempt, ledger=ledger,
                               config_path=config_path, retry=retry)
                    if os.path.lexists(attempt / "terminal-stop.json"):
                        return read_record(attempt / "terminal-stop.json")
            return stop_desk(attempt, custody, config, adapter, ledger, args.run_id, (tools_key, main_key, sign),
                             recovery)
        return open_desk(attempt, custody, config, adapter, ledger, args.run_id, recovery,
                         command(config_path, args.run_id, "--open", "--live-lines", pinned))


def reconcile_once(config_path):
    """Run one complete reconciliation sweep across private owner attempts."""
    _, root = owner_config(config_path)
    for path in sorted(root.glob("desk-*")):
        run_id = path.name.removeprefix("desk-")
        if not RUN_ID.fullmatch(run_id):
            continue
        try:
            args = argparse.Namespace(config=config_path, run_id=run_id, live_lines=None, desk_transaction=None,
                                      open=True, stop=False, replay=False, watch=False, once=False)
            result = drive(args, reconcile=True)
        except (DriverRefusal, DeskRefusal, LedgerFull, BlockingIOError):
            continue
        except (OSError, ValueError, KeyError, ValidationError, InvalidSignature, RuntimeFailure) as error:
            print(f"{run_id}: {error}", file=sys.stderr, flush=True)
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--run-id", help="Stable 32 hex digit id of this live run; a replay reuses it")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--open", action="store_true", help="Reserve and claim one desk under Tools custody")
    mode.add_argument("--stop", action="store_true", help="Stop the desk and retire its signed debit")
    mode.add_argument("--replay", action="store_true", help="Recover the pending desk transaction from the journal")
    mode.add_argument("--watch", action="store_true", help="Reconcile the private owner at startup and as evidence changes")
    parser.add_argument("--once", action="store_true", help="With --watch: run one reconciliation pass and exit")
    parser.add_argument("--desk-transaction", help="With --replay: recover this one desk transaction")
    parser.add_argument("--live-lines", help="Existing operator-owned LIVE_LINES.jsonl")
    parser.add_argument("--inside-owner", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.once and not args.watch:
        parser.error("--once requires --watch")
    if args.watch and (args.run_id is not None or args.live_lines is not None):
        parser.error("--watch uses the private owner configuration and scans its attempts")
    if not args.watch and (args.run_id is None or not RUN_ID.fullmatch(args.run_id)):
        parser.error("--run-id must be 32 lowercase hex digits")
    selected_mode = next(name for name in MODES if getattr(args, name[2:]))
    if args.desk_transaction is not None and not args.replay:
        parser.error("--desk-transaction requires --replay")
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
    except (OSError, ValueError, KeyError, ValidationError, InvalidSignature, RuntimeFailure,
            subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
