"""Offline evidence predicates and synthetic grant reservation for PR1-DISPLAY."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess

GRANT_SCHEMA = "bvqa.managed-private-x11-stage2-grant/v2"
SIGNING_DOMAIN = b"BVQA PR1-DISPLAY Stage 2 grant v2\0"
OPENSSL = "/usr/bin/openssl"
SCHEMA_ID = re.compile(r"^(bvqa|vqa)\.[a-z][a-z0-9-]*/v[1-9][0-9]*$")
DATA_ID = re.compile(r"^[a-z][a-z0-9_.-]*$")
FORBIDDEN_AMBIENT_KEYS = {
    "DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "XAUTHORITY", "XDG_RUNTIME_DIR", "SESSION_MANAGER",
}


class ContractError(ValueError):
    """Required evidence is missing or disagrees with the contract."""


class ValidationError(ContractError):
    """An offline JSON or design artifact is invalid."""


def parse_strict_json_text(raw: str, label: str):
    def no_dups(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValidationError(f"{label}: duplicate key {k!r}")
            out[k] = v
        return out

    def reject_const(val):
        raise ValidationError(f"{label}: forbidden constant {val!r}")

    try:
        data = json.loads(raw, object_pairs_hook=no_dups, parse_constant=reject_const)
    except ValueError as exc:
        raise ValidationError(f"{label}: JSON parse error: {exc}") from exc

    if not isinstance(data, dict) or "schema" not in data or "id" not in data:
        raise ValidationError(f"{label}: root object must contain string 'schema' and 'id'")

    def check_tree(node, loc):
        if type(node) is float:
            raise ValidationError(f"{loc}: JSON float forbidden")
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "schema":
                    if type(v) is not str or not SCHEMA_ID.fullmatch(v):
                        raise ValidationError(f"{loc}.schema: invalid or non-string schema {v!r}")
                if k in ("id", "mutant_id"):
                    if type(v) is not str or not DATA_ID.fullmatch(v):
                        raise ValidationError(f"{loc}.{k}: invalid or non-string data id {v!r}")
                check_tree(v, f"{loc}.{k}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                check_tree(item, f"{loc}[{idx}]")

    check_tree(data, label)
    return data


def scope_client_environment(caller, uid, inspect):
    """Model nc-02 admission and the private environment for the scope client."""
    if any(key in FORBIDDEN_AMBIENT_KEYS or key.startswith(("DBUS_", "LD_")) for key in caller):
        raise ContractError("external_display_environment")
    runtime_dir = Path("/run/user") / str(uid)
    try:
        metadata = inspect(runtime_dir)
    except OSError as exc:
        raise ContractError("scope runtime directory unavailable") from exc
    if (not stat.S_ISDIR(metadata.st_mode) or stat.S_IMODE(metadata.st_mode) != 0o700
            or metadata.st_uid != uid):
        raise ContractError("scope runtime directory custody unproven")
    return {"XDG_RUNTIME_DIR": str(runtime_dir)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signing_bytes(grant):
    payload = json.dumps(grant, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return SIGNING_DOMAIN + payload.encode("ascii")


def ed25519(message, der_key, signature=None):
    """Use sealed-in-process inputs to OpenSSL. Signing is for synthetic tests."""
    from contextlib import ExitStack

    with ExitStack() as stack:
        operands = {"-inkey": der_key, "-in": message}
        if signature is not None:
            operands["-sigfile"] = signature
        args = [OPENSSL, "pkeyutl", "-rawin", "-keyform", "DER"]
        args += ["-verify", "-pubin"] if signature is not None else ["-sign"]
        fds = []
        for argument, contents in operands.items():
            fd = os.memfd_create("pr1-offline")
            stack.callback(os.close, fd)
            with os.fdopen(os.dup(fd), "wb") as stream:
                stream.write(contents)
            os.lseek(fd, 0, os.SEEK_SET)
            fds.append(fd)
            args.extend([argument, f"/proc/self/fd/{fd}"])
        result = subprocess.run(args, pass_fds=fds, capture_output=True, timeout=3, check=False,
                                env={"PATH": "/usr/bin"})
        if result.returncode != 0:
            raise ContractError("Ed25519 signature failed")
        return result.stdout


@dataclass(frozen=True)
class TrustedInputs:
    """Supplied independently of the grant and candidate by the trusted caller."""

    public_key_der: bytes
    issuer_key_sha256: str
    entrypoint: bytes
    quote: bytes
    manifest: bytes


def validate_grant(grant, signature, source, bindings, now):
    """Validate authenticated bytes. A successful check alone authorizes no launch."""
    if not isinstance(grant, dict) or not all((source.entrypoint, source.quote, source.manifest)):
        raise ContractError("grant or independently supplied bytes missing")
    if digest(source.public_key_der) != source.issuer_key_sha256 or len(signature) != 64:
        raise ContractError("operator trust anchor or signature mismatch")
    expected = {
        **bindings,
        "schema": GRANT_SCHEMA,
        "campaign": "VP-MAIN-1",
        "wave": "PR1-DISPLAY",
        "issuer_key_sha256": source.issuer_key_sha256,
        "action": "qualify-private-x11-software-and-physical",
        "candidate_entrypoint_sha256": digest(source.entrypoint),
        "operator_quote_sha256": digest(source.quote),
        "manifest_sha256": digest(source.manifest),
        "max_runs_authorized": 1,
    }
    variable = {"id", "not_before_utc", "expires_at_utc"}
    if grant.keys() != expected.keys() | variable:
        raise ContractError("grant field set mismatch")
    for field, value in expected.items():
        if type(grant[field]) is not type(value) or grant[field] != value:
            raise ContractError(f"grant {field} mismatch")
    grant_id = grant["id"]
    if not isinstance(grant_id, str) or not re.fullmatch(r"d-pr1-managed-x11-stage2-[a-f0-9]{32}", grant_id):
        raise ContractError("grant ID invalid")
    times = [grant[name] for name in ("not_before_utc", "expires_at_utc")]
    try:
        if now.utcoffset() != timezone.utc.utcoffset(now):
            raise ValueError("trusted clock must be UTC")
        dates = [datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                 for value in times]
        if [value.strftime("%Y-%m-%dT%H:%M:%SZ") for value in dates] != times:
            raise ValueError("time representation is not canonical")
    except (ValueError, TypeError) as exc:
        raise ContractError("grant validity timestamps invalid") from exc
    if not dates[0] <= now < dates[1] or (dates[1] - dates[0]).total_seconds() > 3600:
        raise ContractError("grant outside validity window")
    ed25519(signing_bytes(grant), source.public_key_der, signature)
    return grant_id, digest(signing_bytes(grant))


def reserve_grant(database, raw_grant, signature, source, bindings, clock):
    """Insert a durable one-shot reservation. Uses a pre-provisioned synthetic DB."""
    if not isinstance(raw_grant, str):
        raise ContractError("grant must be supplied as raw JSON text")
    grant = parse_strict_json_text(raw_grant, "Stage 2 grant")
    try:
        with closing(sqlite3.connect(Path(database).absolute().as_uri() + "?mode=rw", uri=True,
                                     timeout=0.25, isolation_level=None)) as db:
            db.execute("PRAGMA synchronous=FULL")
            if db.execute("PRAGMA journal_mode").fetchone() != ("delete",):
                raise ContractError("reservation ledger durability settings differ")
            db.execute("BEGIN IMMEDIATE")
            grant_id, grant_digest = validate_grant(grant, signature, source, bindings, clock())
            db.execute("INSERT INTO consumed_grants (id, issuer, payload) VALUES (?, ?, ?)",
                       (grant_id, source.issuer_key_sha256, grant_digest))
            db.execute("COMMIT")
    except (OSError, sqlite3.Error) as exc:
        raise ContractError("reservation unavailable or grant already consumed") from exc
    return grant_id, grant_digest


def storage_gate(server_writable_mounts, socket_entries, staging_views, writable_stage_holds,
                 snapshot_age_ms, file_modes_and_links):
    if server_writable_mounts or socket_entries != ("X<N>",):
        raise ContractError("server filesystem or socket write policy violated")
    if (not staging_views or writable_stage_holds
            or any(view != ("ro", "ro") for view in staging_views)
            or not 0 <= snapshot_age_ms <= 5000
            or not file_modes_and_links or any(item != (0o400, 1) for item in file_modes_and_links)):
        raise ContractError("staging source or its aliases are unproven")


def cgroup_empty(events):
    lines = [line.split() for line in events.splitlines() if line]
    if any(len(line) != 2 or not line[1].isascii() or not line[1].isdigit() for line in lines):
        raise ContractError("malformed cgroup.events")
    values = dict(lines)
    if len(values) != len(lines) or values.get("populated") not in {"0", "1"}:
        raise ContractError("missing or ambiguous cgroup populated state")
    return values["populated"] == "0"


def observed_mounts(mountinfo):
    mounts = {}
    for line in mountinfo.splitlines():
        left, sep, right = line.partition(" - ")
        fields = left.split()
        if not sep or len(fields) < 6 or len(right.split()) < 3:
            raise ContractError("invalid mountinfo")
        mount_id, device = fields[0], fields[2]
        if (not mount_id.isascii() or not mount_id.isdigit() or mount_id in mounts
                or not re.fullmatch(r"[0-9]+:[0-9]+", device)):
            raise ContractError("invalid mountinfo identity")
        mounts[mount_id] = device
    if not mounts:
        raise ContractError("mountinfo unavailable")
    return mounts


@dataclass(frozen=True)
class TeardownPlan:
    deadline: int
    cgroup_identity: str
    mount_namespace_identity: str
    mounts: tuple


@dataclass(frozen=True)
class TeardownResult:
    code: str
    rc: int
    supervisor_status: tuple | None


def finalize(plan, io):
    """Exercise the observer state machine against an offline evidence adapter."""
    status = None
    clean = False
    drain_started = False

    def before_deadline():
        if io.now() >= plan.deadline:
            raise ContractError("teardown deadline exhausted")

    try:
        before_deadline()
        # One absolute deadline flows to every adapter action.
        try:
            io.drain_workloads(plan.cgroup_identity, plan.deadline)
            drain_started = True
        finally:
            status = io.supervisor_status(plan.deadline)
        before_deadline()
        if (not isinstance(status, tuple) or len(status) != 2
                or status[0] not in {"exit", "signal"} or type(status[1]) is not int
                or not (0 <= status[1] <= 255 if status[0] == "exit" else 1 <= status[1] <= 64)):
            status = None
        cgroup_identity, events = io.cgroup_snapshot(plan.deadline)
        if cgroup_identity != plan.cgroup_identity or not cgroup_empty(events):
            raise ContractError("workload cgroup remains populated or identity changed")
        namespace, before = io.mount_snapshot(plan.deadline)
        expected = dict(plan.mounts)
        managed_before = {key: dev for key, dev in observed_mounts(before).items()
                          if key in expected or dev in expected.values()}
        if not expected or namespace != plan.mount_namespace_identity or managed_before != expected:
            raise ContractError("mount cleanup lacks a complete matching baseline")
        for mount_id, _ in plan.mounts:
            before_deadline()
            if io.unmount(mount_id, plan.deadline) is not True:
                raise ContractError("ordinary unmount failed")
        namespace, after = io.mount_snapshot(plan.deadline)
        mounts = observed_mounts(after)
        if (namespace != plan.mount_namespace_identity or mounts.keys() & expected.keys()
                or set(mounts.values()) & set(expected.values())):
            raise ContractError("mount or superblock alias survives")
        if io.namespace_and_paths_released(plan.deadline) is not True:
            raise ContractError("namespace, socket or workspace remains")
        cgroup_identity, events = io.cgroup_snapshot(plan.deadline)
        if cgroup_identity != plan.cgroup_identity or not cgroup_empty(events):
            raise ContractError("terminal cgroup witness unavailable")
        before_deadline()
        clean = drain_started and status is not None
    except (ContractError, OSError, TimeoutError):
        pass

    if not clean:
        return TeardownResult("managed_x11_cleanup_unproven", 5, status)
    if status[0] == "signal":
        return TeardownResult("managed_x11_supervisor_lost_cleaned_up", 5, status)
    if status != ("exit", 0):
        return TeardownResult("managed_x11_fault_closed_cleanly", 5, status)
    return TeardownResult("managed_x11_cleanup_verified", 0, status)
