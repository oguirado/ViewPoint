#!/usr/bin/env python3
"""Replay and enforce bounded host resource and writer-lease admission.

Implements the daemon-adapter admission order against captured or live Linux
telemetry (/proc/meminfo, /proc/pressure/*) and an owner-private reservation
ledger compatible with tools/mv_ram_admission.py and tools/ownership.py:

1. validate_request: check bounded reservation fields, canonical write-root
   syntax, and repository/component ownership boundaries.
2. lock_ledger: verify 0700 uid-owned private ledger custody and acquire an
   exclusive directory flock on ram-admission.
3. reconcile_ledger: transition expired or dead-owner active leases to unknown
   retirement (never discarding unverified capacity on PID death) and count all
   incumbent and foreign ram-admission markers.
4. pre_check_telemetry: enforce telemetry freshness, optional systemd memory
   scope limits, PSI stall ceilings, and MemAvailable >= floor + incumbents +
   requested reserve, where floor = min(20 GiB, MemTotal / 4) [TARGET].
5. check_competing_leases_and_writers: require usable root custody for all
   structured, legacy, and foreign incumbents (refusing when disjointness is
   unknown while preserving capacity), and reject competing profiles, stale
   lease generations, exact conflicts, symlink/bind/inode aliases, and
   ancestor/descendant nested writers across VFS and bind-mounted ancestry.
6. persist_reservation: durably write the 0600 0-byte ram-admission marker,
   structured lease sidecar, and generation fence before spawn/activation.
7. recheck_realpath_and_inode: re-open every requested write root with
   O_NOFOLLOW after acquisition and verify unchanged realpath, (st_dev, st_ino),
   ancestry, and 0700 uid-owned custody, verifying marker custody before any
   provisional rollback.
8. dispatch_create_and_observe + post_check_telemetry: dispatch create, observe
   created / initial-capture events in daemon order, require fresh non-reused
   post-capture telemetry validated against an independent post-event clock, and
   retain the reservation as unknown unless independent cleanup proves
   retirement and marker custody passes before removal.
"""

import argparse
import copy
from dataclasses import dataclass
import fcntl
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time
import uuid

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.check_contracts import MAX_SAFE_INTEGER, Validator, loads_strict
from tools import mv_ram_admission
from tools.ownership import root_owned_paths

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
SCHEMA_VALIDATOR = Validator(TOOLS_DIR)
LEDGER_SCHEMA = SCHEMA_VALIDATOR.load("admission_ledger.schema.json")

RAM_FLOOR_KB = 20 * 1024 * 1024  # 20 GiB [TARGET, matches ram_admission.go]
DEFAULT_RESERVE_KB = 512 * 1024  # 512 MiB [TARGET, matches ram_admission.go]
MAX_RESERVE_KB = 16 * 1024 * 1024  # 16 GiB [TARGET]
DEFAULT_MAX_TELEMETRY_AGE_NS = 5_000_000_000  # 5 s [TARGET]
DEFAULT_LEASE_TTL_NS = 300_000_000_000  # 300 s [TARGET]
MAX_LEASE_TTL_NS = 86_400_000_000_000  # 24 h [TARGET]
REQUIRED_MEMORY_HIGH_BYTES = 6 * (1024 ** 3)  # 6 GiB [TARGET]
REQUIRED_MEMORY_MAX_BYTES = 8 * (1024 ** 3)  # 8 GiB [TARGET]
REQUIRED_MEMORY_SWAP_MAX_BYTES = 0  # 0 B [TARGET]
PRE_DISPATCH_RESOURCES = ("helper_containers", "units", "cgroups", "processes", "taps", "mounts", "sockets")

PROFILE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}\Z")
ATTEMPT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}\Z")
MAX_RESERVE_PIDS = MAX_SAFE_INTEGER
TOKEN_RE = re.compile(r"^[0-9a-f]{32}\Z")
PSI_AVG_RE = re.compile(r"^(?:0|[1-9][0-9]*)\.[0-9]{2}\Z")
MOUNTINFO_ESC_RE = re.compile(r"\\([0-7]{3})")
# Archived GB10 capture digests are independent of the scenario's pin table.
GB10_SOURCE_SHA256 = {
    "fresh_gb10_pre": "f78ddcbc84889673428ed54d6ebf4747aaf3d569ce9265a6ea0924e4967bce6d",
    "fresh_gb10_post": "0c244c2ac004022bfeade362c190998fc4e369167be3ade0c33de68810431b65",
}


class AdmissionRefused(ValueError):
    """Structured admission refusal carrying a canonical reason_code."""

    def __init__(self, reason_code, detail):
        super().__init__(detail)
        self.reason_code = reason_code
        self.detail = detail


@dataclass(frozen=True)
class AdmissionPolicy:
    max_telemetry_age_ns: int = DEFAULT_MAX_TELEMETRY_AGE_NS
    max_reserve_kb: int = MAX_RESERVE_KB
    incumbent_default_reserve_kb: int = DEFAULT_RESERVE_KB
    max_memory_some_avg10: float = 25.0
    max_memory_full_avg10: float = 5.0
    max_memory_full_avg60: float = 10.0
    max_cpu_some_avg10: float = 95.0
    max_io_full_avg10: float = 25.0
    max_reserved_pids: int | None = None
    require_memory_scope: bool = False
    # Retained for callers with the earlier policy shape. Dispatch is mandatory.
    require_dispatch_event: bool = True


@dataclass(frozen=True)
class ReservationRequest:
    attempt_id: str
    profile_id: str
    generation: int
    write_roots: tuple
    reserve_kb: int = DEFAULT_RESERVE_KB
    lease_ttl_ns: int = DEFAULT_LEASE_TTL_NS
    owner_pid: int | None = None
    owner_token: str | None = None
    owner_start_ticks: int | None = None
    repo_root: str | None = None
    declared_surface: tuple = ()
    reserve_pids: int | None = None
    capsule_id: str | None = None
    surface_id: str | None = None
    reserve_memory_bytes: int | None = None


def validate_lease_record(record: dict) -> None:
    """Validate the additive v0.3 lease while keeping v0.2 receipts and leases readable."""
    if record.get("schema") == "admission_lease_record/v0.3":
        pids = record.get("reserve_pids")
        if type(pids) is not int or not 1 <= pids <= MAX_RESERVE_PIDS:
            raise AdmissionRefused("INVALID_REQUEST", "invalid lease reserve_pids")
        if "capsule_id" in record or "reserve_memory_bytes" in record or "owner_boot_id" in record:
            capsule = record.get("capsule_id")
            memory = record.get("reserve_memory_bytes")
            boot = record.get("owner_boot_id")
            if (not isinstance(capsule, str) or not re.fullmatch(r"capsule-[a-z0-9][a-z0-9._-]{0,63}", capsule)
                    or not isinstance(record.get("surface_id"), str)
                    or not re.fullmatch(r"surface-[a-z0-9][a-z0-9._-]{0,63}", record["surface_id"])
                    or type(memory) is not int or not 1 <= memory <= 8 << 30
                    or (memory + 1023) // 1024 != record.get("reserve_kb")
                    or not isinstance(boot, str)
                    or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", boot)
                    or type(record.get("owner_start_ticks")) is not int or record["owner_start_ticks"] <= 0):
                raise AdmissionRefused("INVALID_REQUEST", "invalid Docker capsule lease binding")
    elif record.get("schema") != "admission_lease_record/v0.2":
        raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "invalid lease schema")
    SCHEMA_VALIDATOR.validate(record, LEDGER_SCHEMA)


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical_json_bytes(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def proc_start_ticks(pid: int, proc_root: Path = Path("/proc")) -> int | None:
    if type(pid) is not int or pid <= 1:
        return None
    try:
        raw = (proc_root / str(pid) / "stat").read_text(encoding="utf-8")
        return int(raw.rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def owner_process_dead(pid: int, expected_start_ticks: int | None = None,
                       proc_root: Path = Path("/proc")) -> bool:
    """Return True only when the recorded PID is proven dead or PID-reused."""
    if type(pid) is not int or pid <= 1:
        return False
    if pid in (os.getpid(), os.getpgid(0)):
        return False
    stat_path = proc_root / str(pid) / "stat"
    if proc_root != Path("/proc"):
        if not stat_path.exists():
            return True
        try:
            fields = stat_path.read_text(encoding="utf-8").rsplit(")", 1)[1].split()
            state = fields[0]
            ticks = int(fields[19])
        except (OSError, ValueError, IndexError):
            return False
        if state == "Z":
            return True
        if expected_start_ticks is not None and ticks != expected_start_ticks:
            return True
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except (PermissionError, OverflowError, OSError):
        return False
    try:
        fields = stat_path.read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return True
        if expected_start_ticks is not None and int(fields[19]) != expected_start_ticks:
            return True
    except (OSError, ValueError, IndexError):
        return False
    return False


def sync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_private_dir(path: str | Path, *, create: bool = False,
                       error_code: str = "LEDGER_CUSTODY_REFUSED") -> Path:
    raw = str(path)
    if (not raw.startswith("/") or raw.startswith("//") or "\x00" in raw
            or "\r" in raw or "\n" in raw or str(Path(raw)) != raw
            or ".." in Path(raw).parts):
        raise AdmissionRefused(error_code, f"non-canonical directory path: {raw!r}")
    target = Path(raw)
    if create:
        missing = []
        cursor = target
        while not cursor.exists() and not cursor.is_symlink():
            missing.append(cursor)
            cursor = cursor.parent
        if cursor.is_symlink() or str(cursor.resolve(strict=True)) != str(cursor):
            raise AdmissionRefused(error_code, f"symlink ancestor refused: {cursor}")
        for item in reversed(missing):
            try:
                item.mkdir(mode=0o700)
            except FileExistsError:
                pass
        if missing:
            sync_dir(missing[-1].parent)
    try:
        info = target.lstat()
    except OSError as exc:
        raise AdmissionRefused(error_code, f"directory missing: {raw}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise AdmissionRefused(error_code, f"symlink directory refused: {raw}")
    try:
        resolved = str(target.resolve(strict=True))
    except OSError as exc:
        raise AdmissionRefused(error_code, f"cannot resolve directory: {raw}") from exc
    if resolved != raw:
        raise AdmissionRefused(error_code, f"aliased directory path refused: {raw} -> {resolved}")
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise AdmissionRefused(error_code, f"uid-owned 0700 directory required: {raw}")
    return target


def write_private_atomic(path: Path, data: bytes, *, allow_replace: bool = False) -> None:
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if allow_replace:
            os.replace(temp, path)
        else:
            os.link(temp, path, follow_symlinks=False)
            temp.unlink()
    finally:
        if temp.exists() or temp.is_symlink():
            temp.unlink()
    sync_dir(path.parent)


def read_private_json(path: Path, *, limit: int = 131072):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                or stat.S_IMODE(before.st_mode) != 0o600 or before.st_nlink != 1
                or not 0 < before.st_size <= limit):
            raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"unsafe private file: {path.name}")
        raw = os.read(fd, limit + 1)
        after = os.fstat(fd)
        if len(raw) != before.st_size or (before.st_dev, before.st_ino, before.st_mtime_ns) != (
                after.st_dev, after.st_ino, after.st_mtime_ns):
            raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"private file changed during read: {path.name}")
        return loads_strict(raw.decode("utf-8", errors="strict"))
    finally:
        os.close(fd)


def parse_meminfo_kb(raw: str) -> dict:
    """Parse Linux /proc/meminfo matching daemon-adapter parseMemoryKB."""
    if not isinstance(raw, str) or not raw:
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", "meminfo text missing")
    found = {}
    for line in raw.split("\n"):
        fields = line.split()
        if not fields or fields[0] not in ("MemTotal:", "MemAvailable:"):
            continue
        key = fields[0]
        if key in found or len(fields) != 3 or fields[2] != "kB" or not fields[1].isdecimal():
            raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"invalid meminfo field {key}")
        value = int(fields[1])
        if value > MAX_SAFE_INTEGER:
            raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"meminfo {key} exceeds safe integer bound")
        found[key] = value
    total = found.get("MemTotal:")
    available = found.get("MemAvailable:")
    if total is None or available is None or total <= 0 or available > total:
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", "missing or inconsistent host memory")
    return {"mem_total_kb": total, "mem_available_kb": available}


def parse_psi(raw: str, *, require_full: bool = True, label: str = "memory") -> dict:
    """Parse Linux /proc/pressure/<resource> stall metrics fail-closed."""
    if not isinstance(raw, str) or not raw.strip():
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"PSI {label} missing")
    rows = {}
    for line in raw.strip().splitlines():
        tokens = line.strip().split()
        if len(tokens) != 5 or tokens[0] not in ("some", "full") or tokens[0] in rows:
            raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"malformed PSI {label} line")
        kind = tokens[0]
        metrics = {}
        for item in tokens[1:]:
            key, sep, val = item.partition("=")
            if not sep or key in metrics or key not in ("avg10", "avg60", "avg300", "total"):
                raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"malformed PSI {label} token")
            if key == "total":
                if not val.isdecimal():
                    raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"invalid PSI {label} total")
                total_val = int(val)
                if total_val > MAX_SAFE_INTEGER:
                    raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"PSI {label} total overflow")
                metrics[key] = total_val
            else:
                if not PSI_AVG_RE.fullmatch(val):
                    raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"invalid PSI {label} {key}")
                avg_val = float(val)
                if not math.isfinite(avg_val) or not 0.0 <= avg_val <= 100.0:
                    raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"PSI {label} {key} out of range")
                metrics[key] = avg_val
        if set(metrics) != {"avg10", "avg60", "avg300", "total"}:
            raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"incomplete PSI {label} metrics")
        rows[kind] = metrics
    if "some" not in rows or (require_full and "full" not in rows):
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"missing required PSI {label} stall row")
    return rows


def evaluate_telemetry(snapshot: dict, *, now_mono_ns: int, policy: AdmissionPolicy,
                       previous: dict | None = None,
                       min_captured_mono_ns: int | None = None) -> tuple[dict, dict, str]:
    """Validate snapshot schema, freshness against independent clock, reuse, monotonicity, scope and PSI."""
    if not isinstance(snapshot, dict) or type(now_mono_ns) is not int or not 0 <= now_mono_ns <= MAX_SAFE_INTEGER:
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", "telemetry snapshot or assessment clock missing")
    try:
        SCHEMA_VALIDATOR.validate(snapshot, LEDGER_SCHEMA)
    except Exception as exc:
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"invalid telemetry snapshot: {exc}") from exc
    if snapshot.get("schema") != "admission_telemetry_snapshot/v0.2":
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", "unexpected telemetry schema")

    captured = snapshot["captured_mono_ns"]
    if captured > now_mono_ns:
        raise AdmissionRefused("TELEMETRY_CLOCK_SKEW", "telemetry timestamp lies ahead of assessment clock")
    if now_mono_ns - captured > policy.max_telemetry_age_ns:
        raise AdmissionRefused("TELEMETRY_STALE", "telemetry age exceeds admission freshness window")

    snap_sha = sha256_hex(canonical_json_bytes(snapshot))
    if previous is not None:
        prev_captured = previous["captured_mono_ns"]
        if captured < prev_captured:
            raise AdmissionRefused("TELEMETRY_NON_MONOTONIC", "post-acquisition telemetry timestamp regressed")
        if captured == prev_captured or snap_sha == sha256_hex(canonical_json_bytes(previous)):
            raise AdmissionRefused("TELEMETRY_REUSED", "post-acquisition telemetry reused pre-acquisition reading")
        if min_captured_mono_ns is not None and captured < min_captured_mono_ns:
            raise AdmissionRefused(
                "TELEMETRY_REUSED",
                "post-acquisition telemetry predates reservation or created event timestamp",
            )

    if policy.require_memory_scope:
        scope = snapshot.get("scope")
        if (not isinstance(scope, dict)
                or scope.get("memory_high_bytes") != REQUIRED_MEMORY_HIGH_BYTES
                or scope.get("memory_max_bytes") != REQUIRED_MEMORY_MAX_BYTES
                or scope.get("memory_swap_max_bytes") != REQUIRED_MEMORY_SWAP_MAX_BYTES):
            raise AdmissionRefused("SCOPE_LIMITS_MISSING", "required 6G/8G/0 swap systemd scope properties missing")

    mem = parse_meminfo_kb(snapshot["meminfo_raw"])
    psi_mem = parse_psi(snapshot["psi_memory_raw"], require_full=True, label="memory")
    psi_cpu = (parse_psi(snapshot["psi_cpu_raw"], require_full=False, label="cpu")
               if snapshot.get("psi_cpu_raw") else None)
    psi_io = (parse_psi(snapshot["psi_io_raw"], require_full=True, label="io")
              if snapshot.get("psi_io_raw") else None)

    if previous is not None:
        prev_psi = parse_psi(previous["psi_memory_raw"], require_full=True, label="memory")
        if (psi_mem["some"]["total"] < prev_psi["some"]["total"]
                or psi_mem["full"]["total"] < prev_psi["full"]["total"]):
            raise AdmissionRefused("TELEMETRY_NON_MONOTONIC", "post-acquisition PSI total counter regressed")

    if (psi_mem["some"]["avg10"] > policy.max_memory_some_avg10
            or psi_mem["full"]["avg10"] > policy.max_memory_full_avg10
            or psi_mem["full"]["avg60"] > policy.max_memory_full_avg60):
        raise AdmissionRefused("PSI_PRESSURE_EXCEEDED", "host memory PSI exceeds admission ceiling")
    if psi_cpu is not None and psi_cpu["some"]["avg10"] > policy.max_cpu_some_avg10:
        raise AdmissionRefused("PSI_PRESSURE_EXCEEDED", "host CPU PSI exceeds admission ceiling")
    if psi_io is not None and psi_io["full"]["avg10"] > policy.max_io_full_avg10:
        raise AdmissionRefused("PSI_PRESSURE_EXCEEDED", "host I/O PSI exceeds admission ceiling")

    psi_summary = {
        "memory_some_avg10": psi_mem["some"]["avg10"],
        "memory_full_avg10": psi_mem["full"]["avg10"],
        "memory_full_avg60": psi_mem["full"]["avg60"],
        "memory_some_total": psi_mem["some"]["total"],
        "memory_full_total": psi_mem["full"]["total"],
    }
    return mem, psi_summary, snap_sha


def _unescape_mountinfo(token: str) -> str:
    return MOUNTINFO_ESC_RE.sub(lambda m: chr(int(m.group(1), 8)), token)


def resolve_mount_source(realpath_str: str, st_dev: int, *,
                         mountinfo_path: Path = Path("/proc/self/mountinfo")) -> dict:
    """Resolve the backing superblock path for realpath_str from /proc/self/mountinfo."""
    try:
        raw = mountinfo_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AdmissionRefused(
            "WRITE_ROOT_ALIAS", f"cannot read mountinfo to verify bind-mount ancestry: {exc}"
        ) from exc

    best_mp = None
    best_root = None
    for line in raw.splitlines():
        if not line.strip():
            continue
        lhs, sep, _rhs = line.partition(" - ")
        if not sep:
            raise AdmissionRefused("WRITE_ROOT_ALIAS", "malformed mountinfo entry")
        fields = lhs.split()
        if len(fields) < 5:
            raise AdmissionRefused("WRITE_ROOT_ALIAS", "short mountinfo entry")
        m_root = _unescape_mountinfo(fields[3])
        m_point = _unescape_mountinfo(fields[4])
        if m_point == "/" or realpath_str == m_point or realpath_str.startswith(m_point.rstrip("/") + "/"):
            if best_mp is None or len(m_point) >= len(best_mp):
                best_mp = m_point
                best_root = m_root

    if best_mp is None or best_root is None:
        raise AdmissionRefused("WRITE_ROOT_ALIAS", f"no mountinfo cover for {realpath_str}")

    if best_mp == "/":
        rel_suffix = realpath_str.lstrip("/")
    elif realpath_str == best_mp:
        rel_suffix = ""
    else:
        rel_suffix = realpath_str[len(best_mp.rstrip("/")) + 1:]

    base_root = "/" if best_root == "/" else "/" + best_root.strip("/")
    fs_path = base_root if not rel_suffix else (base_root.rstrip("/") + "/" + rel_suffix)
    if not fs_path.startswith("/") or any(c in fs_path for c in ("\x00", "\r", "\n")):
        raise AdmissionRefused("WRITE_ROOT_ALIAS", f"non-canonical mount source path for {realpath_str}")
    return {"st_dev": int(st_dev), "fs_path": fs_path}


def _inspect_directory_binding(path_str: str, *, require_private_0700: bool,
                               missing_code: str = "WRITE_ROOT_MISSING",
                               alias_code: str = "WRITE_ROOT_ALIAS",
                               ownership_code: str = "OWNERSHIP_REFUSED",
                               mountinfo_path: Path = Path("/proc/self/mountinfo")) -> dict:
    """Open directory component-by-component with O_NOFOLLOW, recording ancestor inodes and mount source."""
    if not isinstance(path_str, str) or not path_str:
        raise AdmissionRefused("INVALID_REQUEST", "directory path must be a non-empty string")
    if (not path_str.startswith("/") or path_str.startswith("//")
            or "\x00" in path_str or "\r" in path_str or "\n" in path_str
            or ".." in Path(path_str).parts or str(Path(path_str)) != path_str):
        if Path(path_str).is_symlink():
            raise AdmissionRefused(alias_code, f"symlink path refused: {path_str}")
        raise AdmissionRefused(alias_code if path_str.endswith("/") else "INVALID_REQUEST",
                               f"non-canonical directory path: {path_str}")

    candidate = Path(path_str)
    parts = candidate.parts[1:]
    if not parts:
        raise AdmissionRefused("INVALID_REQUEST", "root filesystem '/' cannot be a write root")

    cur_fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        root_st = os.fstat(cur_fd)
        ancestry_inodes = [{"st_dev": int(root_st.st_dev), "st_ino": int(root_st.st_ino)}]
        if len(parts) > 127:
            raise AdmissionRefused("INVALID_REQUEST", f"directory nesting exceeds ceiling: {path_str}")

        prefix = Path("/")
        for idx, part in enumerate(parts):
            prefix = prefix / part
            is_leaf = idx == len(parts) - 1
            try:
                l_st = os.stat(part, dir_fd=cur_fd, follow_symlinks=False)
            except FileNotFoundError as exc:
                msg = (f"write root does not exist: {path_str}" if is_leaf
                       else f"write root parent missing: {prefix}")
                raise AdmissionRefused(missing_code, msg) from exc
            except OSError as exc:
                raise AdmissionRefused(alias_code, f"cannot stat path component {prefix}: {exc}") from exc

            if stat.S_ISLNK(l_st.st_mode):
                raise AdmissionRefused(alias_code, f"symlink component in path refused: {prefix}")
            if not stat.S_ISDIR(l_st.st_mode):
                raise AdmissionRefused(alias_code, f"non-directory component refused: {prefix}")

            try:
                next_fd = os.open(
                    part,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                    dir_fd=cur_fd,
                )
            except FileNotFoundError as exc:
                raise AdmissionRefused(missing_code, f"directory disappeared during inspection: {prefix}") from exc
            except OSError as exc:
                raise AdmissionRefused(alias_code, f"O_NOFOLLOW directory open failed at {prefix}") from exc

            os.close(cur_fd)
            cur_fd = next_fd
            f_st = os.fstat(cur_fd)
            if not stat.S_ISDIR(f_st.st_mode) or (f_st.st_dev, f_st.st_ino) != (l_st.st_dev, l_st.st_ino):
                raise AdmissionRefused(alias_code, f"directory identity changed during open at {prefix}")

            if not is_leaf:
                ancestry_inodes.append({"st_dev": int(f_st.st_dev), "st_ino": int(f_st.st_ino)})
            else:
                try:
                    resolved = str(candidate.resolve(strict=True))
                    leaf_lstat = candidate.lstat()
                except FileNotFoundError as exc:
                    raise AdmissionRefused(missing_code, f"write root disappeared: {path_str}") from exc
                except OSError as exc:
                    raise AdmissionRefused(alias_code, f"cannot canonicalize write root: {path_str}") from exc
                if (resolved != path_str
                        or not stat.S_ISDIR(leaf_lstat.st_mode)
                        or (f_st.st_dev, f_st.st_ino) != (leaf_lstat.st_dev, leaf_lstat.st_ino)):
                    raise AdmissionRefused(alias_code, f"aliased or racing write root refused: {path_str}")
                if require_private_0700:
                    if f_st.st_uid != os.getuid() or stat.S_IMODE(f_st.st_mode) != 0o700:
                        raise AdmissionRefused(ownership_code, f"uid-owned 0700 write root required: {path_str}")
                mount_src = resolve_mount_source(resolved, int(f_st.st_dev), mountinfo_path=mountinfo_path)
                return {
                    "requested_path": path_str,
                    "realpath": resolved,
                    "st_dev": int(f_st.st_dev),
                    "st_ino": int(f_st.st_ino),
                    "ancestry_inodes": ancestry_inodes,
                    "mount_source": mount_src,
                }
    finally:
        os.close(cur_fd)
    raise AdmissionRefused("INVALID_REQUEST", f"unreachable empty path inspection: {path_str}")


def inspect_write_root(path_str: str, *,
                       mountinfo_path: Path = Path("/proc/self/mountinfo")) -> dict:
    """Inspect a candidate write root, refusing missing, symlink, aliased, or non-0700 paths."""
    return _inspect_directory_binding(
        path_str,
        require_private_0700=True,
        mountinfo_path=mountinfo_path,
    )


def paths_nest(path_a: str, path_b: str) -> bool:
    pa, pb = Path(path_a), Path(path_b)
    return pa != pb and (pa in pb.parents or pb in pa.parents)


def paths_overlap(path_a: str, path_b: str) -> bool:
    pa, pb = Path(path_a), Path(path_b)
    return pa == pb or pa in pb.parents or pb in pa.parents


def _bindings_relation(bind_a: dict, bind_b: dict) -> str | None:
    """Classify two directory bindings as same_inode, same_realpath, nested, or None (disjoint)."""
    term_a = (bind_a["st_dev"], bind_a["st_ino"])
    term_b = (bind_b["st_dev"], bind_b["st_ino"])
    if term_a == term_b:
        return "same_inode"
    if bind_a["realpath"] == bind_b["realpath"]:
        return "same_realpath"

    anc_a = {(item["st_dev"], item["st_ino"]) for item in bind_a.get("ancestry_inodes", ())}
    anc_b = {(item["st_dev"], item["st_ino"]) for item in bind_b.get("ancestry_inodes", ())}
    if term_a in anc_b or term_b in anc_a:
        return "nested"

    ms_a = bind_a.get("mount_source")
    ms_b = bind_b.get("mount_source")
    if isinstance(ms_a, dict) and isinstance(ms_b, dict) and ms_a["st_dev"] == ms_b["st_dev"]:
        if ms_a["fs_path"] == ms_b["fs_path"]:
            return "same_inode"
        if paths_nest(ms_a["fs_path"], ms_b["fs_path"]):
            return "nested"

    if paths_nest(bind_a["realpath"], bind_b["realpath"]):
        return "nested"
    return None


def check_bindings_disjoint(candidates: list[dict], incumbents: list[dict], *,
                            ledger_realpath: str, repo_realpath: str | None,
                            ledger_binding: dict | None = None,
                            repo_binding: dict | None = None,
                            mountinfo_path: Path = Path("/proc/self/mountinfo")) -> None:
    """Reject self-overlap, repo/ledger overlap, realpath/inode aliases and bind-mounted ancestry nesting."""
    resolved_ledger_bind = (
        ledger_binding
        if ledger_binding is not None
        else _inspect_directory_binding(ledger_realpath, require_private_0700=True, mountinfo_path=mountinfo_path)
    )
    resolved_repo_bind = (
        repo_binding
        if (repo_binding is not None or repo_realpath is None)
        else _inspect_directory_binding(
            repo_realpath,
            require_private_0700=False,
            missing_code="OWNERSHIP_REFUSED",
            alias_code="OWNERSHIP_REFUSED",
            mountinfo_path=mountinfo_path,
        )
    )

    for idx, cand in enumerate(candidates):
        if (_bindings_relation(cand, resolved_ledger_bind) is not None
                or paths_overlap(cand["realpath"], ledger_realpath)):
            raise AdmissionRefused("WRITE_ROOT_NESTED", "write root overlaps private admission ledger")
        if resolved_repo_bind is not None and (
            _bindings_relation(cand, resolved_repo_bind) is not None
            or paths_overlap(cand["realpath"], repo_realpath)
        ):
            raise AdmissionRefused("WRITE_ROOT_OVERLAPS_REPO", "write root overlaps repository checkout")

        for earlier in candidates[:idx]:
            rel = _bindings_relation(cand, earlier)
            if rel in ("same_inode", "same_realpath"):
                raise AdmissionRefused("WRITE_ROOT_ALIAS", "request contains aliased or duplicate write roots")
            if rel == "nested":
                raise AdmissionRefused("WRITE_ROOT_NESTED", "request contains nested write roots")

    for cand in candidates:
        for inc in incumbents:
            rel = _bindings_relation(cand, inc)
            if rel == "same_inode":
                if cand["requested_path"] != inc["requested_path"] or cand["realpath"] != inc["realpath"]:
                    raise AdmissionRefused(
                        "WRITE_ROOT_ALIAS",
                        f"write root aliases held device/inode ({cand['st_dev']}:{cand['st_ino']})",
                    )
                raise AdmissionRefused("WRITE_ROOT_CONFLICT", f"write root already held: {cand['realpath']}")
            if rel == "same_realpath":
                raise AdmissionRefused("WRITE_ROOT_CONFLICT", f"write root already held: {cand['realpath']}")
            if rel == "nested":
                raise AdmissionRefused(
                    "WRITE_ROOT_NESTED",
                    f"write root {cand['realpath']} nests with held {inc['realpath']}",
                )


def reservation_filename(owner_pid: int, owner_token: str, profile_id: str) -> str:
    profile_hash = sha256_hex(profile_id.encode("utf-8"))
    return f"{owner_pid}-{owner_token}-{profile_hash}--{profile_id}"


def ram_floor_kb(mem_total_kb: int) -> int:
    return min(RAM_FLOOR_KB, mem_total_kb // 4)


def _invoke_hook(hook, context_payload: dict):
    """Invoke a callback passing context_payload when accepted, or zero args for 0-arity callables."""
    sig = inspect.signature(hook)
    params = list(sig.parameters.values())
    if not params:
        return hook()
    return hook(context_payload)


def _cleanup_binding(lease: dict) -> dict:
    return {
        "attempt_id": lease["attempt_id"],
        "reservation_name": lease["reservation_name"],
        "surface_id": lease.get("surface_id"),
    }


def _verified_cleanup(proof, binding: dict) -> bool:
    state = "destroyed" if binding["surface_id"] is not None else "absent"
    return (
        isinstance(proof, dict)
        and proof.get("retirement_proven") is True
        and proof.get("state") == state
        and all(key in proof and proof[key] == value for key, value in binding.items())
    )


def _read_cleanup(hook, context: dict):
    if hook is None:
        return None
    try:
        return _invoke_hook(hook, context)
    except Exception:
        return None


def _observe_cleanup(hook, binding: dict, profile_id: str) -> bool:
    return _verified_cleanup(_read_cleanup(hook, {**binding, "profile_id": profile_id}), binding)


def _boot_id():
    try:
        value = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value):
        return value
    return None


def _pre_dispatch_context(lease, boot):
    # Before launch the outer attempt is the only run identity. A sealed run
    # ID is allocated by the downstream launcher after this boundary.
    return {
        **_cleanup_binding(lease),
        "run_id": lease["attempt_id"],
        "boot_id": boot,
        "profile_id": lease["profile_id"],
        "generation": lease["generation"],
        "owner_pid": lease["owner_pid"],
        "owner_start_ticks": lease["owner_start_ticks"],
    }


def _verified_pre_dispatch(proof, context) -> bool:
    expected = {
        **context,
        "state": "absent",
        "retirement_proven": True,
        "outcome": "released_never_allocated",
        "absence": {resource: [] for resource in PRE_DISPATCH_RESOURCES},
    }
    return (isinstance(proof, dict) and proof.get("retirement_proven") is True
            and proof == expected)


def _verified_post_helper(proof, context) -> bool:
    if not isinstance(proof, dict):
        return False
    proof = dict(proof)
    sealed = proof.pop("sealed_helper_cleanup", None)
    if not isinstance(sealed, dict) or sealed.keys() != {
        "run_id", "container_id", "inventory_sha256", "archive_sha256",
    }:
        return False
    return _verified_pre_dispatch(proof, context) and all(
        isinstance(sealed[key], str) and re.fullmatch(pattern, sealed[key])
        for key, pattern in (
            ("run_id", r"[0-9a-f]{24}"),
            ("container_id", r"[0-9a-f]{64}"),
            ("inventory_sha256", r"[0-9a-f]{64}"),
            ("archive_sha256", r"[0-9a-f]{64}"),
        )
    )


def _observe_create(events, binding: dict, now_mono_ns: int) -> tuple[str, int]:
    """Validate the create response and its initial-frame observation as one pair."""
    if isinstance(events, list) and len(events) == 2:
        created, capture = events
        if isinstance(created, dict) and isinstance(capture, dict):
            surface_id = created.get("surface_id")
            created_ns = created.get("observed_mono_ns")
            capture_ns = capture.get("observed_mono_ns")
            if (
                created.get("event") == "created"
                and capture.get("event") == "initial_capture"
                and isinstance(surface_id, str) and 0 < len(surface_id) <= 256
                and capture.get("surface_id") == surface_id
                and all(event.get(key) == binding[key]
                        for event in events for key in ("attempt_id", "reservation_name"))
                and type(created_ns) is int and type(capture_ns) is int
                and now_mono_ns <= created_ns <= capture_ns <= MAX_SAFE_INTEGER
            ):
                return surface_id, capture_ns
    raise AdmissionRefused(
        "CREATE_DISPATCH_UNVERIFIED",
        "expected one ordered, bound created response and initial capture for the same surface",
    )


class PrivateAdmissionLedger:
    """Private reservation ledger compatible with tools/mv_ram_admission.py."""

    def __init__(self, root: str | Path, *, policy: AdmissionPolicy | None = None,
                 proc_root: Path = Path("/proc"),
                 mountinfo_path: Path = Path("/proc/self/mountinfo"),
                 known_profile_roots: dict[str, tuple | list] | None = None,
                 dead_probe=None):
        self.root = ensure_private_dir(root, create=True)
        self.ram_dir = ensure_private_dir(self.root / "ram-admission", create=True)
        self.leases_dir = ensure_private_dir(self.root / "leases", create=True)
        self.fences_path = self.root / "fences.json"
        self.decisions_path = self.root / "decisions.jsonl"
        self.policy = AdmissionPolicy() if policy is None else policy
        self.proc_root = Path(proc_root)
        self.mountinfo_path = Path(mountinfo_path)
        self.known_profile_roots = (
            {str(k): tuple(v) for k, v in known_profile_roots.items()}
            if known_profile_roots is not None else {}
        )
        self.dead_probe = dead_probe

    def _lock_ram_dir(self) -> int:
        ensure_private_dir(self.root, create=False)
        ensure_private_dir(self.ram_dir, create=False)
        ensure_private_dir(self.leases_dir, create=False)
        fd = os.open(self.ram_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            st = os.fstat(fd)
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "uid-owned 0700 ram-admission directory required")
            fcntl.flock(fd, fcntl.LOCK_EX)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _load_fences(self) -> dict:
        if not self.fences_path.exists() and not self.fences_path.is_symlink():
            return {"profiles": {}}
        if self.fences_path.is_symlink():
            raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "symlink fences file refused")
        data = read_private_json(self.fences_path)
        if not isinstance(data, dict) or set(data) != {"profiles"} or not isinstance(data["profiles"], dict):
            raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "corrupt fences table")
        for key, gen in data["profiles"].items():
            if not PROFILE_RE.fullmatch(key) or type(gen) is not int or gen < 1:
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "invalid generation fence entry")
        return data

    def _save_fences(self, fences: dict) -> None:
        write_private_atomic(self.fences_path, canonical_json_bytes(fences), allow_replace=True)

    def _ledger_digest(self, ram_fd: int) -> str:
        ram_names = sorted(os.listdir(ram_fd))
        lease_hashes = {}
        for entry in sorted(self.leases_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith("."):
                continue
            if entry.is_symlink() or not entry.is_file():
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"unsafe lease entry: {entry.name}")
            lease_hashes[entry.name] = sha256_hex(entry.read_bytes())
        return sha256_hex(canonical_json_bytes({"ram_admission": ram_names, "leases": lease_hashes}))

    def _append_decision(self, receipt: dict) -> dict:
        SCHEMA_VALIDATOR.validate(receipt, LEDGER_SCHEMA)
        line = canonical_json_bytes(receipt)
        fd = os.open(self.decisions_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            st = os.fstat(fd)
            if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600 or st.st_nlink != 1:
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "unsafe decisions log custody")
            with os.fdopen(fd, "ab") as stream:
                stream.write(line)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        sync_dir(self.root)
        return receipt

    def _verify_marker_custody_locked(self, ram_fd: int, reservation_name: str, *,
                                      expected_dev: int | None = None,
                                      expected_ino: int | None = None) -> os.stat_result:
        """Verify 0700 dir custody and 0600 0-byte single-link marker custody before removal."""
        ensure_private_dir(self.root, create=False, error_code="MARKER_CUSTODY_REFUSED")
        ensure_private_dir(self.ram_dir, create=False, error_code="MARKER_CUSTODY_REFUSED")
        ensure_private_dir(self.leases_dir, create=False, error_code="MARKER_CUSTODY_REFUSED")
        dir_st = os.fstat(ram_fd)
        visible_dir = self.ram_dir.lstat()
        if (not stat.S_ISDIR(dir_st.st_mode) or dir_st.st_uid != os.getuid()
                or stat.S_IMODE(dir_st.st_mode) != 0o700
                or (dir_st.st_dev, dir_st.st_ino) != (visible_dir.st_dev, visible_dir.st_ino)):
            raise AdmissionRefused("MARKER_CUSTODY_REFUSED", "ram-admission directory identity or custody changed")
        match = mv_ram_admission.RECORD.fullmatch(reservation_name)
        if match is None or (match[3] and sha256_hex(match[3].encode("utf-8")) != match[2]):
            raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"invalid reservation marker name: {reservation_name}")
        try:
            st = os.stat(reservation_name, dir_fd=ram_fd, follow_symlinks=False)
        except OSError as exc:
            raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"reservation marker missing or unreadable: {reservation_name}") from exc
        if not mv_ram_admission.reservation(st):
            raise AdmissionRefused(
                "MARKER_CUSTODY_REFUSED",
                f"reservation marker failed 0600 zero-byte single-link custody: {reservation_name}",
            )
        if expected_dev is not None and int(st.st_dev) != expected_dev:
            raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"reservation marker device changed: {reservation_name}")
        if expected_ino is not None and int(st.st_ino) != expected_ino:
            raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"reservation marker inode changed: {reservation_name}")
        return st

    def _restore_retirement_locked(self, ram_fd: int, lease_path: Path, lease: dict) -> None:
        """Reinstate the original marker and its fences before discarding the undo link."""
        name = lease["reservation_name"]
        undo = lease_path.with_name(f".retiring-{name}")
        try:
            backup = undo.lstat()
        except FileNotFoundError:
            return
        if (
            not stat.S_ISREG(backup.st_mode) or stat.S_IMODE(backup.st_mode) != 0o600
            or backup.st_uid != os.getuid() or backup.st_size != 0
            or (backup.st_dev, backup.st_ino) != (lease.get("marker_dev"), lease.get("marker_ino"))
        ):
            raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"invalid retirement undo link: {name}")
        try:
            public = os.stat(name, dir_fd=ram_fd, follow_symlinks=False)
        except FileNotFoundError:
            if backup.st_nlink != 1:
                raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"unexpected links to retiring marker: {name}")
            os.link(undo, name, dst_dir_fd=ram_fd, follow_symlinks=False)
        else:
            if (public.st_dev, public.st_ino) != (backup.st_dev, backup.st_ino) or backup.st_nlink != 2:
                raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"retiring marker replaced: {name}")
        os.fsync(ram_fd)
        unknown = {
            **lease,
            "retirement_state": "unknown",
            "retirement_reason": "interrupted_marker_retirement",
        }
        write_private_atomic(lease_path, canonical_json_bytes(unknown), allow_replace=True)
        undo.unlink()
        sync_dir(self.leases_dir)

    def _retire_verified_locked(self, ram_fd: int, reservation_name: str, lease_record: dict,
                                lease_path: Path, *, retirement_reason: str) -> None:
        """Keep an undo link until both public marker removal and retirement are durable."""
        try:
            marker = self._verify_marker_custody_locked(
                ram_fd, reservation_name,
                expected_dev=lease_record.get("marker_dev"), expected_ino=lease_record.get("marker_ino"),
            )
            if read_private_json(lease_path) != lease_record:
                raise AdmissionRefused("MARKER_CUSTODY_REFUSED", f"lease changed before retirement: {reservation_name}")
            bound_lease = {**lease_record, "marker_dev": marker.st_dev, "marker_ino": marker.st_ino}
            if bound_lease != lease_record:
                write_private_atomic(lease_path, canonical_json_bytes(bound_lease), allow_replace=True)
            retired = {**bound_lease, "retirement_state": "retired", "retirement_reason": retirement_reason}
            validate_lease_record(retired)
            undo = lease_path.with_name(f".retiring-{reservation_name}")
            committed = lease_path.with_name(f".retired-{uuid.uuid4().hex}.tmp")
            moved_undo = False
            try:
                os.link(reservation_name, undo, src_dir_fd=ram_fd, follow_symlinks=False)
                sync_dir(self.leases_dir)
                os.unlink(reservation_name, dir_fd=ram_fd)
                os.fsync(ram_fd)
                write_private_atomic(lease_path, canonical_json_bytes(retired), allow_replace=True)
                undo.rename(committed)
                moved_undo = True
                sync_dir(self.leases_dir)
            except OSError:
                # A failed lease write can have replaced the JSON already.
                # Recovery follows the undo link and restores both sides.
                try:
                    if moved_undo:
                        committed.rename(undo)
                    self._restore_retirement_locked(ram_fd, lease_path, bound_lease)
                except (AdmissionRefused, OSError):
                    # Reconciliation retries pending undo links under the same flock.
                    pass
                raise
            try:
                committed.unlink()
            except OSError:
                # Committed undo links are outside admission accounting.
                pass
        except OSError as exc:
            raise AdmissionRefused(
                "MARKER_CUSTODY_REFUSED", f"retirement I/O failed for {reservation_name}: {exc}"
            ) from exc

    def _retain_unknown_locked(self, lease_record: dict, lease_path: Path, *,
                               retirement_reason: str, capacity_info: dict | None,
                               base_state: dict) -> None:
        """Keep reservation marker in place and update lease + capacity accounting consistently."""
        try:
            current = read_private_json(lease_path)
            if (current["reservation_name"] == lease_record["reservation_name"]
                    and current["attempt_id"] == lease_record["attempt_id"]
                    and current["generation"] == lease_record["generation"]
                    and current["retirement_state"] != "retired"):
                unknown = {
                    **current,
                    "retirement_state": "unknown",
                    "retirement_reason": retirement_reason[:512],
                }
                validate_lease_record(unknown)
                write_private_atomic(lease_path, canonical_json_bytes(unknown), allow_replace=True)
        except OSError:
            # The original lease or pending undo link still holds the reservation.
            pass
        if capacity_info is not None:
            retained_reserve = max(lease_record["reserve_kb"], self.policy.incumbent_default_reserve_kb)
            capacity_info["incumbent_count"] = base_state["incumbent_count"] + 1
            capacity_info["unknown_retirement_count"] = base_state["unknown_retirement_count"] + 1
            capacity_info["incumbent_reserved_kb"] = base_state["incumbent_reserved_kb"] + retained_reserve

    def _reconcile_locked(self, ram_fd: int, *, now_mono_ns: int, caller_owner: str | None = None) -> dict:
        """Reconcile ledger under flock; dead/expired active leases become unknown, never released."""
        for undo in sorted(self.leases_dir.glob(".retiring-*")):
            name = undo.name.removeprefix(".retiring-")
            if not mv_ram_admission.RECORD.fullmatch(name):
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"invalid retirement undo name: {undo.name}")
            lease_path = self.leases_dir / (name + ".json")
            try:
                lease = read_private_json(lease_path)
                validate_lease_record(lease)
                if lease["reservation_name"] != name:
                    raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"misbound retirement undo link: {name}")
                self._restore_retirement_locked(ram_fd, lease_path, lease)
            except (OSError, ValueError) as exc:
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"unable to recover retirement for {name}: {exc}") from exc
        ram_entries = sorted(os.listdir(ram_fd))
        ram_set = set(ram_entries)
        leases = {}
        for entry in sorted(self.leases_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith("."):
                continue
            if entry.is_symlink() or not entry.name.endswith(".json"):
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"unexpected lease file: {entry.name}")
            record = read_private_json(entry)
            try:
                validate_lease_record(record)
            except Exception as exc:
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"invalid lease record {entry.name}: {exc}") from exc
            name = record["reservation_name"]
            if entry.name != name + ".json":
                raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"lease filename mismatch: {entry.name}")

            if record["retirement_state"] == "active":
                expired = now_mono_ns > record["expires_mono_ns"]
                dead = (self.dead_probe(record["owner_pid"], record["owner_start_ticks"])
                        if self.dead_probe is not None
                        else owner_process_dead(record["owner_pid"], record["owner_start_ticks"], self.proc_root))
                if name not in ram_set:
                    raise AdmissionRefused("LEDGER_CUSTODY_REFUSED",
                                           f"active lease missing ram-admission marker: {name}")
                if dead or expired:
                    reason = "owner_dead_retirement_unverified" if dead else "lease_expired_retirement_unverified"
                    record = {**record, "retirement_state": "unknown", "retirement_reason": reason}
                    write_private_atomic(entry, canonical_json_bytes(record), allow_replace=True)
            elif record["retirement_state"] == "unknown":
                if name not in ram_set:
                    raise AdmissionRefused("LEDGER_CUSTODY_REFUSED",
                                           f"unknown-retirement lease missing ram-admission marker: {name}")
            leases[name] = record

        incumbents = []
        foreign_count = 0
        unknown_count = 0
        incumbent_reserved_kb = 0

        for name in ram_entries:
            st = os.stat(name, dir_fd=ram_fd, follow_symlinks=False)
            match = mv_ram_admission.RECORD.fullmatch(name)
            profile_digest_ok = bool(
                match is not None
                and (not match[3] or sha256_hex(match[3].encode("utf-8")) == match[2])
            )
            lease = leases.get(name)
            owner_prefix = name.split("-", 2)
            record_owner = f"{owner_prefix[0]}-{owner_prefix[1]}" if len(owner_prefix) >= 2 else ""
            if caller_owner is None or record_owner != caller_owner:
                foreign_count += 1

            if lease is not None:
                if lease["retirement_state"] == "retired":
                    raise AdmissionRefused("LEDGER_CUSTODY_REFUSED",
                                           f"retired lease still has marker in ram-admission: {name}")
                if not profile_digest_ok or not mv_ram_admission.reservation(st):
                    raise AdmissionRefused("LEDGER_CUSTODY_REFUSED",
                                           f"structured lease marker failed custody check: {name}")
                if lease.get("marker_dev") is not None and int(st.st_dev) != lease["marker_dev"]:
                    raise AdmissionRefused("LEDGER_CUSTODY_REFUSED",
                                           f"structured lease marker device changed: {name}")
                if lease.get("marker_ino") is not None and int(st.st_ino) != lease["marker_ino"]:
                    raise AdmissionRefused("LEDGER_CUSTODY_REFUSED",
                                           f"structured lease marker inode changed: {name}")
                if lease["retirement_state"] == "unknown":
                    unknown_count += 1
                reserve = max(lease["reserve_kb"], self.policy.incumbent_default_reserve_kb)
                incumbent_reserved_kb += reserve
                incumbents.append({
                    "reservation_name": name,
                    "structured": True,
                    "safe_marker": True,
                    "profile_id": lease["profile_id"],
                    "generation": lease["generation"],
                    "reserve_kb": reserve,
                    "retirement_state": lease["retirement_state"],
                    "write_roots": lease["write_roots"],
                    "owner": f"{lease['owner_pid']}-{lease['owner_token']}",
                })
            else:
                unknown_count += 1
                incumbent_reserved_kb += self.policy.incumbent_default_reserve_kb
                inferred_profile = match[3] if (profile_digest_ok and match and match[3]) else None
                incumbents.append({
                    "reservation_name": name,
                    "structured": False,
                    "safe_marker": bool(profile_digest_ok and mv_ram_admission.reservation(st)),
                    "profile_id": inferred_profile,
                    "generation": None,
                    "reserve_kb": self.policy.incumbent_default_reserve_kb,
                    "retirement_state": "unknown",
                    "write_roots": [],
                    "owner": record_owner,
                })

        return {
            "incumbents": incumbents,
            "leases": leases,
            "incumbent_count": len(incumbents),
            "foreign_incumbent_count": foreign_count,
            "unknown_retirement_count": unknown_count,
            "incumbent_reserved_kb": incumbent_reserved_kb,
        }

    def _collect_verified_incumbent_roots(self, incumbents: list[dict]) -> list[dict]:
        """Require usable 0700 root custody for every incumbent; refuse when disjointness is unknown."""
        verified = []
        for inc in incumbents:
            if not inc["structured"]:
                if not inc["safe_marker"] or not inc["profile_id"]:
                    raise AdmissionRefused(
                        "INCUMBENT_ROOT_UNKNOWN",
                        f"legacy or foreign incumbent {inc['reservation_name']} lacks verifiable profile and write-root custody",
                    )
                configured = self.known_profile_roots.get(inc["profile_id"])
                if not configured:
                    raise AdmissionRefused(
                        "INCUMBENT_ROOT_UNKNOWN",
                        f"legacy or foreign incumbent {inc['reservation_name']} (profile {inc['profile_id']}) has no write-root custody evidence",
                    )
                for raw_root in configured:
                    try:
                        live_bind = inspect_write_root(raw_root, mountinfo_path=self.mountinfo_path)
                    except AdmissionRefused as exc:
                        raise AdmissionRefused(
                            "INCUMBENT_ROOT_UNKNOWN",
                            f"legacy or foreign incumbent {inc['reservation_name']} write root {raw_root} lacks usable custody: {exc.detail}",
                        ) from exc
                    verified.append(live_bind)
            else:
                if not inc["write_roots"]:
                    raise AdmissionRefused(
                        "INCUMBENT_ROOT_UNKNOWN",
                        f"incumbent {inc['reservation_name']} has no recorded write roots",
                    )
                for stored_bind in inc["write_roots"]:
                    try:
                        live_bind = inspect_write_root(stored_bind["realpath"], mountinfo_path=self.mountinfo_path)
                    except AdmissionRefused as exc:
                        raise AdmissionRefused(
                            "INCUMBENT_ROOT_UNKNOWN",
                            f"incumbent {inc['reservation_name']} write root {stored_bind['realpath']} lost usable custody: {exc.detail}",
                        ) from exc
                    if ((live_bind["st_dev"], live_bind["st_ino"]) != (stored_bind["st_dev"], stored_bind["st_ino"])
                            or live_bind["realpath"] != stored_bind["realpath"]):
                        raise AdmissionRefused(
                            "INCUMBENT_ROOT_UNKNOWN",
                            f"incumbent {inc['reservation_name']} write root {stored_bind['realpath']} changed device/inode while held",
                        )
                    verified.append(stored_bind)
                    if live_bind != stored_bind:
                        verified.append(live_bind)
        return verified

    def admit(self, request: ReservationRequest, telemetry: dict | None = None, *,
              now_mono_ns: int, telemetry_reader=None, create_dispatch=None,
              post_telemetry: dict | None = None, post_now_mono_ns: int | None = None,
              post_telemetry_reader=None, after_acquire_hook=None, rollback_hook=None) -> dict:
        """Execute the real daemon admission order against telemetry and private ledger."""
        capsule_reserve = any(value is not None for value in (
            request.capsule_id, request.surface_id, request.reserve_memory_bytes))
        order_trace = ["validate_request"]
        attempt_id = str(request.attempt_id) if request.attempt_id else "invalid"
        profile_id = str(request.profile_id) if request.profile_id else "invalid"
        gen_for_receipt = request.generation if (type(request.generation) is int and request.generation >= 0) else 0
        capacity_info = None
        psi_info = None
        reservation_name = None
        ram_fd = None

        try:
            # Stage 1: validate_request + write-surface preflight + repo ownership check
            if not isinstance(request.attempt_id, str) or not ATTEMPT_RE.fullmatch(request.attempt_id):
                raise AdmissionRefused("INVALID_REQUEST", "invalid attempt_id")
            if not isinstance(request.profile_id, str) or not PROFILE_RE.fullmatch(request.profile_id):
                raise AdmissionRefused("INVALID_REQUEST", "invalid profile_id")
            if type(request.generation) is not int or not 1 <= request.generation <= MAX_SAFE_INTEGER:
                raise AdmissionRefused("INVALID_REQUEST", "invalid generation")
            if type(request.reserve_kb) is not int or not 1 <= request.reserve_kb <= self.policy.max_reserve_kb:
                raise AdmissionRefused("INVALID_REQUEST", "reserve_kb outside bounded reservation limits")
            if request.reserve_pids is not None and (
                type(request.reserve_pids) is not int or not 1 <= request.reserve_pids <= MAX_RESERVE_PIDS
            ):
                raise AdmissionRefused("INVALID_REQUEST", "reserve_pids outside bounded reservation limits")
            if capsule_reserve and (
                not re.fullmatch(r"[0-9a-f]{32}", attempt_id)
                or not re.fullmatch(r"capsule-[a-z0-9][a-z0-9._-]{0,63}", request.capsule_id or "")
                or not re.fullmatch(r"surface-[a-z0-9][a-z0-9._-]{0,63}", request.surface_id or "")
                or request.reserve_pids is None or type(request.reserve_memory_bytes) is not int
                or not 1 <= request.reserve_memory_bytes <= 8 << 30
                or (request.reserve_memory_bytes + 1023) // 1024 != request.reserve_kb
                or create_dispatch is not None
                or type(self.policy.max_reserved_pids) is not int or self.policy.max_reserved_pids <= 0
            ):
                raise AdmissionRefused("INVALID_REQUEST", "invalid Docker capsule admission binding or PID budget")
            if type(request.lease_ttl_ns) is not int or not 1 <= request.lease_ttl_ns <= MAX_LEASE_TTL_NS:
                raise AdmissionRefused("INVALID_REQUEST", "lease_ttl_ns outside bounded lease limits")
            if type(now_mono_ns) is not int or not 0 <= now_mono_ns <= MAX_SAFE_INTEGER:
                raise AdmissionRefused("INVALID_REQUEST", "invalid admission clock")
            if now_mono_ns + request.lease_ttl_ns > MAX_SAFE_INTEGER:
                raise AdmissionRefused("INVALID_REQUEST", "lease expiry exceeds safe integer bound")
            if telemetry is not None and telemetry_reader is not None:
                raise AdmissionRefused("INVALID_REQUEST", "supply at most one of telemetry or telemetry_reader")
            if post_telemetry is not None and post_telemetry_reader is not None:
                raise AdmissionRefused("INVALID_REQUEST", "supply at most one of post_telemetry or post_telemetry_reader")

            owner_pid = os.getpid() if request.owner_pid is None else request.owner_pid
            if type(owner_pid) is not int or owner_pid <= 1:
                raise AdmissionRefused("INVALID_REQUEST", "owner_pid must be an ordinary PID above 1")
            owner_token = secrets.token_hex(16) if request.owner_token is None else request.owner_token
            if not isinstance(owner_token, str) or not TOKEN_RE.fullmatch(owner_token):
                raise AdmissionRefused("INVALID_REQUEST", "owner_token must be 32 lowercase hex chars")
            start_ticks = (proc_start_ticks(owner_pid, self.proc_root)
                           if request.owner_start_ticks is None else request.owner_start_ticks)
            if start_ticks is not None and (type(start_ticks) is not int or start_ticks < 0):
                raise AdmissionRefused("INVALID_REQUEST", "invalid owner_start_ticks")

            owner_boot = _boot_id() if capsule_reserve else None
            if capsule_reserve and (owner_boot is None or not start_ticks
                                    or proc_start_ticks(owner_pid, self.proc_root) != start_ticks):
                raise AdmissionRefused("INVALID_REQUEST", "Docker capsule owner identity is unavailable")

            if not isinstance(request.write_roots, (tuple, list)) or not 1 <= len(request.write_roots) <= 32:
                raise AdmissionRefused("INVALID_REQUEST", "at least one bounded write_root is required")

            repo_realpath = None
            repo_binding = None
            declared_surface = list(request.declared_surface or ())
            if request.repo_root is not None:
                repo_path = Path(request.repo_root)
                if not repo_path.is_absolute() or repo_path.is_symlink():
                    raise AdmissionRefused("OWNERSHIP_REFUSED", "canonical repository root required")
                try:
                    repo_realpath = str(repo_path.resolve(strict=True))
                except OSError as exc:
                    raise AdmissionRefused("OWNERSHIP_REFUSED", "repository root missing") from exc
                if repo_realpath != str(repo_path):
                    raise AdmissionRefused("OWNERSHIP_REFUSED", "symlink repository root refused")
                repo_binding = _inspect_directory_binding(
                    repo_realpath,
                    require_private_0700=False,
                    missing_code="OWNERSHIP_REFUSED",
                    alias_code="OWNERSHIP_REFUSED",
                    mountinfo_path=self.mountinfo_path,
                )
                try:
                    declared_surface = root_owned_paths(repo_path, declared_surface)
                except (OSError, ValueError) as exc:
                    raise AdmissionRefused("OWNERSHIP_REFUSED", f"ownership boundary refused: {exc}") from exc
            elif declared_surface:
                raise AdmissionRefused("INVALID_REQUEST", "declared_surface requires repo_root")

            ledger_binding = _inspect_directory_binding(
                str(self.root), require_private_0700=True, mountinfo_path=self.mountinfo_path
            )
            pre_bindings = [inspect_write_root(p, mountinfo_path=self.mountinfo_path) for p in request.write_roots]
            check_bindings_disjoint(
                pre_bindings,
                [],
                ledger_realpath=str(self.root),
                repo_realpath=repo_realpath,
                ledger_binding=ledger_binding,
                repo_binding=repo_binding,
                mountinfo_path=self.mountinfo_path,
            )

            # Stage 2: lock_ledger
            order_trace.append("lock_ledger")
            ram_fd = self._lock_ram_dir()
            caller_owner = f"{owner_pid}-{owner_token}"

            # Stage 3: reconcile_ledger
            order_trace.append("reconcile_ledger")
            state = self._reconcile_locked(ram_fd, now_mono_ns=now_mono_ns, caller_owner=caller_owner)
            fences = self._load_fences()

            # Stage 4: pre_check_telemetry
            order_trace.append("pre_check_telemetry")
            pre_raw = telemetry_reader() if telemetry_reader is not None else telemetry
            pre_snapshot = copy.deepcopy(pre_raw) if isinstance(pre_raw, dict) else pre_raw
            mem, psi_info, telemetry_sha = evaluate_telemetry(
                pre_snapshot, now_mono_ns=now_mono_ns, policy=self.policy
            )
            floor = ram_floor_kb(mem["mem_total_kb"])
            capacity_info = {
                "mem_total_kb": mem["mem_total_kb"],
                "mem_available_kb": mem["mem_available_kb"],
                "floor_kb": floor,
                "incumbent_count": state["incumbent_count"],
                "foreign_incumbent_count": state["foreign_incumbent_count"],
                "unknown_retirement_count": state["unknown_retirement_count"],
                "incumbent_reserved_kb": state["incumbent_reserved_kb"],
                "requested_reserve_kb": request.reserve_kb,
                "post_mem_available_kb": None,
            }
            required_pre_kb = floor + state["incumbent_reserved_kb"] + request.reserve_kb
            if mem["mem_available_kb"] < required_pre_kb:
                raise AdmissionRefused(
                    "CAPACITY_BELOW_FLOOR",
                    f"MemAvailable {mem['mem_available_kb']} kB below required {required_pre_kb} kB "
                    f"(floor={floor} kB, incumbents={state['incumbent_count']}, "
                    f"unknown_retired={state['unknown_retirement_count']})",
                )

            if request.reserve_pids is not None and self.policy.max_reserved_pids is not None:
                reserved = sum(state["leases"].get(inc["reservation_name"], {}).get("reserve_pids", 0)
                               for inc in state["incumbents"])
                if capsule_reserve:
                    policy_path = self.root / "docker-pid-budget.json"
                    try:
                        pinned = read_private_json(policy_path)
                    except FileNotFoundError:
                        pinned = None
                    if pinned is not None and (type(pinned) is not int or not 1 <= pinned <= MAX_SAFE_INTEGER):
                        raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "invalid shared Docker PID budget")
                    if pinned != self.policy.max_reserved_pids:
                        if pinned is not None and reserved:
                            raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", "shared Docker PID budget differs during active reservations")
                        write_private_atomic(policy_path, canonical_json_bytes(self.policy.max_reserved_pids),
                                             allow_replace=pinned is not None)
                if reserved + request.reserve_pids > self.policy.max_reserved_pids:
                    raise AdmissionRefused("PID_CAPACITY_EXCEEDED", "PID-accounted reservations exceed ledger capacity")
            if any(lease.get("capsule_id") is not None and lease["attempt_id"] == attempt_id
                   for lease in state["leases"].values()):
                raise AdmissionRefused("COMPETING_LEASE_ACTIVE", "Docker attempt ID already has a lease")

            # Stage 5: check_competing_leases_and_writers
            order_trace.append("check_competing_leases_and_writers")
            max_gen = fences["profiles"].get(request.profile_id, 0)
            for inc in state["incumbents"]:
                if inc["profile_id"] == request.profile_id and inc["generation"] is not None:
                    max_gen = max(max_gen, inc["generation"])
            if request.generation <= max_gen:
                raise AdmissionRefused(
                    "STALE_LEASE_GENERATION",
                    f"generation {request.generation} is not newer than fenced generation {max_gen}",
                )
            for inc in state["incumbents"]:
                if inc["profile_id"] == request.profile_id:
                    if inc["retirement_state"] == "unknown":
                        raise AdmissionRefused(
                            "UNKNOWN_RETIREMENT_HELD",
                            f"profile {request.profile_id} retained due to unknown retirement ({inc['reservation_name']})",
                        )
                    raise AdmissionRefused(
                        "COMPETING_LEASE_ACTIVE",
                        f"profile {request.profile_id} already leased by {inc['reservation_name']}",
                    )

            incumbent_roots = self._collect_verified_incumbent_roots(state["incumbents"])
            check_bindings_disjoint(
                pre_bindings,
                incumbent_roots,
                ledger_realpath=str(self.root),
                repo_realpath=repo_realpath,
                ledger_binding=ledger_binding,
                repo_binding=repo_binding,
                mountinfo_path=self.mountinfo_path,
            )

            # Stage 6: persist_reservation (durable before activation/spawn)
            order_trace.append("persist_reservation")
            candidate_name = reservation_filename(owner_pid, owner_token, request.profile_id)
            marker_fd = os.open(
                candidate_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                0o600,
                dir_fd=ram_fd,
            )
            try:
                os.fsync(marker_fd)
                marker_before = os.fstat(marker_fd)
            finally:
                os.close(marker_fd)
            os.fsync(ram_fd)

            expected_marker_dev = int(marker_before.st_dev)
            expected_marker_ino = int(marker_before.st_ino)
            lease_record = {
                "schema": "admission_lease_record/v0.2",
                "reservation_name": candidate_name,
                "attempt_id": request.attempt_id,
                "owner_pid": owner_pid,
                "owner_token": owner_token,
                "owner_start_ticks": start_ticks,
                "profile_id": request.profile_id,
                "generation": request.generation,
                "reserve_kb": request.reserve_kb,
                "created_mono_ns": now_mono_ns,
                "lease_ttl_ns": request.lease_ttl_ns,
                "expires_mono_ns": now_mono_ns + request.lease_ttl_ns,
                "write_roots": pre_bindings,
                "declared_surface": declared_surface,
                "telemetry_sha256": telemetry_sha,
                "marker_dev": expected_marker_dev,
                "marker_ino": expected_marker_ino,
                "retirement_state": "active",
                "retirement_reason": "",
            }
            if request.reserve_pids is not None:
                lease_record["schema"] = "admission_lease_record/v0.3"
                lease_record["reserve_pids"] = request.reserve_pids
            if capsule_reserve:
                lease_record.update(capsule_id=request.capsule_id, surface_id=request.surface_id,
                                    reserve_memory_bytes=request.reserve_memory_bytes, owner_boot_id=owner_boot)
            validate_lease_record(lease_record)
            lease_path = self.leases_dir / (candidate_name + ".json")
            prior_lease = state["leases"].get(candidate_name)
            replace_retired_lease = False
            if prior_lease is not None:
                if prior_lease["retirement_state"] != "retired":
                    raise AdmissionRefused(
                        "LEDGER_CUSTODY_REFUSED",
                        f"unexpected non-retired lease at persist_reservation: {candidate_name}",
                    )
                _ = read_private_json(lease_path)
                replace_retired_lease = True
            write_private_atomic(
                lease_path,
                canonical_json_bytes(lease_record),
                allow_replace=replace_retired_lease,
            )
            fences["profiles"][request.profile_id] = request.generation
            self._save_fences(fences)
            reservation_name = candidate_name

            # Stage 7: recheck_realpath_and_inode after acquisition
            order_trace.append("recheck_realpath_and_inode")
            if after_acquire_hook is not None:
                after_acquire_hook()
            try:
                self._verify_marker_custody_locked(
                    ram_fd,
                    candidate_name,
                    expected_dev=expected_marker_dev,
                    expected_ino=expected_marker_ino,
                )
                post_bindings = [inspect_write_root(p, mountinfo_path=self.mountinfo_path) for p in request.write_roots]
                if post_bindings != pre_bindings:
                    raise AdmissionRefused(
                        "POST_ACQUISITION_IDENTITY_CHANGED",
                        "write root realpath, ancestry, or device/inode changed after acquisition",
                    )
                check_bindings_disjoint(
                    post_bindings,
                    incumbent_roots,
                    ledger_realpath=str(self.root),
                    repo_realpath=repo_realpath,
                    ledger_binding=ledger_binding,
                    repo_binding=repo_binding,
                    mountinfo_path=self.mountinfo_path,
                )
            except AdmissionRefused as recheck_err:
                # Pre-dispatch rollback: remove provisional marker ONLY if marker custody is verified.
                try:
                    self._retire_verified_locked(
                        ram_fd,
                        candidate_name,
                        lease_record,
                        lease_path,
                        retirement_reason="rolled_back_post_acquisition_identity_mismatch",
                    )
                    reservation_name = None
                except AdmissionRefused as custody_err:
                    self._retain_unknown_locked(
                        lease_record,
                        lease_path,
                        retirement_reason=f"post_acquisition_marker_custody_failed:{custody_err.reason_code.lower()}",
                        capacity_info=capacity_info,
                        base_state=state,
                    )
                    raise AdmissionRefused(
                        "MARKER_CUSTODY_REFUSED",
                        f"{recheck_err.detail}; marker custody failed ({custody_err.detail}), reservation retained as unknown",
                    ) from custody_err
                raise AdmissionRefused("POST_ACQUISITION_IDENTITY_CHANGED", recheck_err.detail) from recheck_err

            if capsule_reserve:
                order_trace.append("handoff_fenced_docker_reservation")
                return self._admitted(request, candidate_name, order_trace, capacity_info, psi_info, ram_fd)

            # ram_admission.go persists before dispatch and reads RAM after the
            # wire response. The agent create emits created then frame_ready
            # (the replay adapter normalizes frame_ready to initial_capture).
            dispatch_ctx = {
                **_cleanup_binding(lease_record),
                "profile_id": request.profile_id,
                "generation": request.generation,
                "write_roots": tuple(b["realpath"] for b in post_bindings),
            }
            try:
                if create_dispatch is None:
                    raise AdmissionRefused("CREATE_DISPATCH_UNVERIFIED", "create_dispatch is required")
                order_trace.append("dispatch_create_and_observe")
                try:
                    result = _invoke_hook(create_dispatch, dispatch_ctx)
                except Exception as exc:
                    raise AdmissionRefused(
                        "CREATE_DISPATCH_UNVERIFIED", f"create dispatch raised {type(exc).__name__}"
                    ) from exc
                events = result.get("events") if isinstance(result, dict) else result
                absence = result.get("absence_proof") if isinstance(result, dict) else None
                if events == [] and _verified_cleanup(absence, _cleanup_binding(lease_record)):
                    self._retire_verified_locked(
                        ram_fd, candidate_name, lease_record, lease_path,
                        retirement_reason="create_dispatch_aborted_surface_absent_proven",
                    )
                    reservation_name = None
                    raise AdmissionRefused(
                        "CREATE_DISPATCH_FAILED", "create dispatch proved attempt-bound native absence"
                    )
                surface_id, min_post_capture_ns = _observe_create(events, dispatch_ctx, now_mono_ns)
                bound_lease = {**lease_record, "surface_id": surface_id}
                validate_lease_record(bound_lease)
                try:
                    write_private_atomic(lease_path, canonical_json_bytes(bound_lease), allow_replace=True)
                except OSError as exc:
                    raise AdmissionRefused(
                        "MARKER_CUSTODY_REFUSED", "could not persist the observed surface binding"
                    ) from exc
                lease_record = bound_lease
            except AdmissionRefused as dispatch_err:
                if reservation_name is not None:
                    self._retain_unknown_locked(
                        lease_record, lease_path,
                        retirement_reason=f"create_dispatch_unverified:{dispatch_err.reason_code.lower()}",
                        capacity_info=capacity_info, base_state=state,
                    )
                raise

            # Stage 8b: post_check_telemetry (mandatory for final admission)
            order_trace.append("post_check_telemetry")
            try:
                if post_telemetry_reader is not None:
                    try:
                        reader_res = post_telemetry_reader()
                    except Exception as exc:
                        raise AdmissionRefused(
                            "TELEMETRY_MISSING_OR_INVALID", f"post telemetry read raised {type(exc).__name__}"
                        ) from exc
                    if isinstance(reader_res, tuple) and len(reader_res) == 2:
                        raw_post_snap, resolved_post_clock = reader_res
                    else:
                        raw_post_snap, resolved_post_clock = reader_res, post_now_mono_ns
                else:
                    raw_post_snap = post_telemetry
                    resolved_post_clock = post_now_mono_ns

                if raw_post_snap is None:
                    raise AdmissionRefused(
                        "TELEMETRY_MISSING_OR_INVALID",
                        "post-capture telemetry snapshot is required for final admission",
                    )
                if type(resolved_post_clock) is not int or not 0 <= resolved_post_clock <= MAX_SAFE_INTEGER:
                    raise AdmissionRefused(
                        "TELEMETRY_MISSING_OR_INVALID",
                        "independent post-event assessment clock post_now_mono_ns is required",
                    )
                if resolved_post_clock < min_post_capture_ns:
                    raise AdmissionRefused(
                        "TELEMETRY_CLOCK_SKEW",
                        "independent post-event assessment clock precedes pre-admission or initial-capture event",
                    )

                post_snapshot = copy.deepcopy(raw_post_snap) if isinstance(raw_post_snap, dict) else raw_post_snap
                post_mem, post_psi, _ = evaluate_telemetry(
                    post_snapshot,
                    now_mono_ns=resolved_post_clock,
                    policy=self.policy,
                    previous=pre_snapshot,
                    min_captured_mono_ns=min_post_capture_ns,
                )
                capacity_info["post_mem_available_kb"] = post_mem["mem_available_kb"]
                psi_info = post_psi
                required_post_kb = floor + state["incumbent_reserved_kb"]
                if post_mem["mem_available_kb"] < required_post_kb:
                    raise AdmissionRefused(
                        "POST_CAPTURE_CAPACITY_REFUSED",
                        f"post-capture MemAvailable {post_mem['mem_available_kb']} kB below floor+incumbents {required_post_kb} kB",
                    )
            except AdmissionRefused as post_err:
                if _observe_cleanup(rollback_hook, _cleanup_binding(lease_record), request.profile_id):
                    try:
                        self._retire_verified_locked(
                            ram_fd,
                            candidate_name,
                            lease_record,
                            lease_path,
                            retirement_reason=f"rolled_back_{post_err.reason_code.lower()}",
                        )
                        reservation_name = None
                    except AdmissionRefused as custody_err:
                        self._retain_unknown_locked(
                            lease_record,
                            lease_path,
                            retirement_reason=f"post_capture_marker_custody_failed:{custody_err.reason_code.lower()}",
                            capacity_info=capacity_info,
                            base_state=state,
                        )
                        raise AdmissionRefused(
                            "MARKER_CUSTODY_REFUSED",
                            f"{post_err.reason_code}: {post_err.detail}; marker custody failed ({custody_err.detail}), reservation retained as unknown",
                        ) from custody_err

                    code = (
                        "POST_CAPTURE_CAPACITY_REFUSED"
                        if post_err.reason_code == "POST_CAPTURE_CAPACITY_REFUSED"
                        else "POST_CAPTURE_TELEMETRY_REFUSED"
                    )
                    detail_msg = (
                        post_err.detail
                        if code == "POST_CAPTURE_CAPACITY_REFUSED"
                        else f"{post_err.reason_code}: {post_err.detail}"
                    )
                    raise AdmissionRefused(code, detail_msg) from post_err

                self._retain_unknown_locked(
                    lease_record,
                    lease_path,
                    retirement_reason=f"post_capture_rollback_unverified:{post_err.reason_code.lower()}",
                    capacity_info=capacity_info,
                    base_state=state,
                )
                raise AdmissionRefused(
                    "POST_CAPTURE_ROLLBACK_UNVERIFIED",
                    f"{post_err.reason_code}: {post_err.detail}; cleanup unverified, reservation retained as unknown",
                ) from post_err

            return self._admitted(request, candidate_name, order_trace, capacity_info, psi_info, ram_fd)

        except AdmissionRefused as refused:
            if ram_fd is not None:
                ledger_sha = self._ledger_digest(ram_fd)
            else:
                try:
                    tmp_fd = self._lock_ram_dir()
                    try:
                        ledger_sha = self._ledger_digest(tmp_fd)
                    finally:
                        fcntl.flock(tmp_fd, fcntl.LOCK_UN)
                        os.close(tmp_fd)
                except Exception:
                    ledger_sha = "0" * 64
            receipt = {
                "schema": "admission_decision_receipt/v0.2",
                "decision": "rejected",
                "reason_code": refused.reason_code,
                "detail": refused.detail,
                "attempt_id": attempt_id if ATTEMPT_RE.fullmatch(attempt_id) else "invalid-attempt",
                "profile_id": profile_id if PROFILE_RE.fullmatch(profile_id) else "invalid-profile",
                "generation": gen_for_receipt,
                "reservation_name": reservation_name,
                "order_trace": order_trace,
                "capacity": capacity_info,
                "psi": psi_info,
                "ledger_sha256": ledger_sha,
            }
            if ram_fd is not None:
                self._append_decision(receipt)
            else:
                SCHEMA_VALIDATOR.validate(receipt, LEDGER_SCHEMA)
            return receipt
        finally:
            if ram_fd is not None:
                try:
                    fcntl.flock(ram_fd, fcntl.LOCK_UN)
                finally:
                    os.close(ram_fd)

    def _admitted(self, request, candidate_name, order_trace, capacity_info, psi_info, ram_fd):
        return self._append_decision({
            "schema": "admission_decision_receipt/v0.2",
            "decision": "admitted",
            "reason_code": "OK",
            "detail": f"admitted {candidate_name}",
            "attempt_id": request.attempt_id,
            "profile_id": request.profile_id,
            "generation": request.generation,
            "reservation_name": candidate_name,
            "order_trace": order_trace,
            "capacity": capacity_info,
            "psi": psi_info,
            "ledger_sha256": self._ledger_digest(ram_fd),
        })

    def retire(self, reservation_name: str, *, retirement_proven: bool | None,
               cleanup_proof=None, reason: str = "", now_mono_ns: int = 0) -> dict:
        """Release capacity only when cleanup evidence matches the persisted attempt."""
        ram_fd = self._lock_ram_dir()
        try:
            lease = self._reconcile_locked(ram_fd, now_mono_ns=now_mono_ns)["leases"].get(reservation_name)
            if lease is None:
                raise AdmissionRefused("INVALID_REQUEST", f"unknown reservation: {reservation_name}")
            if lease.get("capsule_id") is not None:
                raise AdmissionRefused("INVALID_REQUEST", "Docker capsule retirement requires the fenced W0 port")
            lease_path = self.leases_dir / (reservation_name + ".json")
            if lease["retirement_state"] == "retired":
                decision, code, detail = "retired", "RETIRED_CLEAN", f"already retired {reservation_name}"
            elif (retirement_proven is True and lease.get("surface_id") is not None
                  and _verified_cleanup(cleanup_proof, _cleanup_binding(lease))):
                try:
                    self._retire_verified_locked(
                        ram_fd, reservation_name, lease, lease_path,
                        retirement_reason=reason or "verified_native_retirement",
                    )
                except AdmissionRefused as exc:
                    self._retain_unknown_locked(
                        lease, lease_path, retirement_reason="retire_marker_custody_failed",
                        capacity_info=None, base_state={},
                    )
                    decision, code, detail = "rejected", exc.reason_code, exc.detail
                else:
                    decision, code, detail = "retired", "RETIRED_CLEAN", f"retired {reservation_name}"
            else:
                self._retain_unknown_locked(
                    lease, lease_path, retirement_reason=reason or "retirement_unproven_capacity_retained",
                    capacity_info=None, base_state={},
                )
                decision, code = "retained_unknown", "RETIREMENT_UNKNOWN_RETAINED"
                detail = f"cleanup proof unbound or unproven for {reservation_name}; capacity retained"

            receipt = {
                "schema": "admission_decision_receipt/v0.2",
                "decision": decision,
                "reason_code": code,
                "detail": detail,
                "attempt_id": lease["attempt_id"],
                "profile_id": lease["profile_id"],
                "generation": lease["generation"],
                "reservation_name": reservation_name,
                "order_trace": ["lock_ledger", "reconcile_ledger", "retire_reservation"],
                "capacity": None,
                "psi": None,
                "ledger_sha256": self._ledger_digest(ram_fd),
            }
            return self._append_decision(receipt)
        finally:
            os.close(ram_fd)

    def reclaim_dead(self, *, apply: bool = False, inventory=None, dead=None, cleanup_reader=None) -> list[dict]:
        """Reclaim structured reservations under the ledger lock with exact cleanup evidence."""
        def owner_dead(lease):
            if lease.get("surface_id") is None:
                start = lease["owner_start_ticks"]
                return (type(start) is int and start > 0
                        and owner_process_dead(lease["owner_pid"], start, self.proc_root))
            if dead is not None:
                return dead(lease["owner_pid"])
            return owner_process_dead(lease["owner_pid"], lease["owner_start_ticks"], self.proc_root)

        ram_fd = self._lock_ram_dir()
        try:
            results = []
            state = self._reconcile_locked(ram_fd, now_mono_ns=0)
            for incumbent in state["incumbents"]:
                name = incumbent["reservation_name"]
                lease = state["leases"].get(name)
                item = {"reservation": name, "action": "keep"}
                results.append(item)
                if lease is None:
                    item["reason"] = "legacy_reservation_lacks_attempt_binding"
                elif lease.get("capsule_id") is not None:
                    item["reason"] = "docker_capsule_requires_fenced_recovery"
                elif not owner_dead(lease):
                    item["reason"] = "owner_alive_or_unknown"
                elif inventory is not None and inventory.absent(lease["profile_id"]) is not True:
                    item["reason"] = "native_present_or_inventory_unknown"
                else:
                    never_allocated = lease.get("surface_id") is None
                    if never_allocated:
                        boot = _boot_id()
                        context = _pre_dispatch_context(lease, boot)
                        proof = _read_cleanup(cleanup_reader, context) if boot is not None else None
                        verified = boot is not None and (
                            _verified_pre_dispatch(proof, context) or _verified_post_helper(proof, context)
                        )
                        unchanged = verified and _boot_id() == boot
                        reason = retirement_reason = "released_never_allocated"
                    else:
                        verified = _observe_cleanup(cleanup_reader, _cleanup_binding(lease), lease["profile_id"])
                        unchanged = verified
                        reason = "owner_dead_and_matching_native_absent"
                        retirement_reason = "reclaimed_after_owner_dead_and_native_absent"
                    if not verified:
                        item["reason"] = "native_cleanup_unbound_or_unproven"
                        continue
                    if not unchanged or not owner_dead(lease):
                        item["reason"] = "reservation_or_owner_changed"
                        continue
                    item.update(action="would_remove", reason=reason)
                    if not apply:
                        continue
                    lease_path = self.leases_dir / (name + ".json")
                    try:
                        self._retire_verified_locked(
                            ram_fd, name, lease, lease_path, retirement_reason=retirement_reason,
                        )
                    except AdmissionRefused as exc:
                        item.update(action="keep", reason=exc.reason_code)
                    else:
                        item["action"] = "removed"
            return results
        finally:
            os.close(ram_fd)


def capture_host_telemetry(*, include_scope: bool = False) -> dict:
    """Capture a snapshot of current host /proc/meminfo and /proc/pressure/*."""
    arch = os.uname().machine
    if arch not in ("aarch64", "x86_64"):
        raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"unsupported host architecture: {arch}")
    meminfo_raw = Path("/proc/meminfo").read_text(encoding="utf-8")
    psi_mem_raw = Path("/proc/pressure/memory").read_text(encoding="utf-8")
    psi_cpu_path = Path("/proc/pressure/cpu")
    psi_io_path = Path("/proc/pressure/io")
    scope = None
    if include_scope:
        cg_lines = Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines()
        rel = next((line[3:] for line in cg_lines if line.startswith("0::")), None)
        if rel:
            cg = Path("/sys/fs/cgroup") / rel.lstrip("/")

            def _cg_int(name):
                val = (cg / name).read_text(encoding="utf-8").strip()
                return 0 if val == "0" else (int(val) if val.isdecimal() else -1)

            high = _cg_int("memory.high")
            maximum = _cg_int("memory.max")
            swap = _cg_int("memory.swap.max")
            if high > 0 and maximum > 0 and swap >= 0:
                scope = {
                    "memory_high_bytes": high,
                    "memory_max_bytes": maximum,
                    "memory_swap_max_bytes": swap,
                }
    snapshot = {
        "schema": "admission_telemetry_snapshot/v0.2",
        "captured_mono_ns": time.monotonic_ns() % MAX_SAFE_INTEGER,
        "host_arch": arch,
        "meminfo_raw": meminfo_raw,
        "psi_memory_raw": psi_mem_raw,
        "psi_cpu_raw": psi_cpu_path.read_text(encoding="utf-8") if psi_cpu_path.exists() else "",
        "psi_io_raw": psi_io_path.read_text(encoding="utf-8") if psi_io_path.exists() else "",
        "scope": scope,
    }
    SCHEMA_VALIDATOR.validate(snapshot, LEDGER_SCHEMA)
    return snapshot


def _verify_source_pins(scenario: dict, telemetry_map: dict, pin_base_dir: Path) -> dict[str, str]:
    """Verify immutable captured telemetry source files against pinned SHA-256 digests."""
    source_pins = scenario.get("source_pins")
    if not isinstance(source_pins, dict) or not source_pins:
        raise AdmissionRefused("INVALID_REQUEST", "replay scenario requires non-empty source_pins")
    missing = GB10_SOURCE_SHA256.keys() - source_pins.keys()
    if missing:
        raise AdmissionRefused("INVALID_REQUEST", f"missing nominal telemetry source pins: {', '.join(sorted(missing))}")
    verified_digests = {}
    base_resolved = pin_base_dir.resolve(strict=True)
    for snap_id, pin in sorted(source_pins.items()):
        if not isinstance(pin, dict) or set(pin) != {"path", "sha256"}:
            raise AdmissionRefused("INVALID_REQUEST", f"invalid source_pin entry for {snap_id}")
        rel_str = pin["path"]
        expected_sha = pin["sha256"]
        if (not isinstance(rel_str, str) or not rel_str or rel_str.startswith("/")
                or ".." in Path(rel_str).parts or not isinstance(expected_sha, str)
                or len(expected_sha) != 64):
            raise AdmissionRefused("INVALID_REQUEST", f"malformed source_pin path or sha256 for {snap_id}")
        if snap_id in GB10_SOURCE_SHA256 and expected_sha != GB10_SOURCE_SHA256[snap_id]:
            raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"source pin differs from archived capture: {snap_id}")
        if snap_id not in telemetry_map:
            raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"pinned snapshot {snap_id} missing from scenario")
        cursor = base_resolved
        for part in Path(rel_str).parts:
            cursor = cursor / part
            try:
                st = cursor.lstat()
            except OSError as exc:
                raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"missing pinned capture {rel_str}") from exc
            if stat.S_ISLNK(st.st_mode):
                raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"symlink pinned capture refused: {rel_str}")
        if not cursor.is_file():
            raise AdmissionRefused("TELEMETRY_MISSING_OR_INVALID", f"pinned capture not a regular file: {rel_str}")
        raw_bytes = cursor.read_bytes()
        raw_sha = sha256_hex(raw_bytes)
        pinned_obj = loads_strict(raw_bytes.decode("utf-8", errors="strict"))
        canon_sha = sha256_hex(canonical_json_bytes(pinned_obj))
        inline_sha = sha256_hex(canonical_json_bytes(telemetry_map[snap_id]))
        if raw_sha != expected_sha or canon_sha != expected_sha or inline_sha != expected_sha:
            raise AdmissionRefused(
                "TELEMETRY_MISSING_OR_INVALID",
                f"source pin SHA-256 mismatch for {snap_id} (expected {expected_sha}, raw={raw_sha}, inline={inline_sha})",
            )
        verified_digests[snap_id] = expected_sha
    return verified_digests


def _inspect_ledger_disk_effects(ledger: PrivateAdmissionLedger) -> dict:
    """Independently inspect on-disk markers, lease states, and decision log count."""
    markers = sorted(p.name for p in ledger.ram_dir.iterdir())
    for m_name in markers:
        st = (ledger.ram_dir / m_name).lstat()
        if not mv_ram_admission.reservation(st):
            raise AdmissionRefused("LEDGER_CUSTODY_REFUSED", f"on-disk marker failed custody check: {m_name}")
    lease_states = {}
    for entry in sorted(ledger.leases_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith("."):
            continue
        rec = read_private_json(entry)
        lease_states[rec["reservation_name"]] = rec["retirement_state"]
    decisions_count = (
        len(ledger.decisions_path.read_bytes().splitlines())
        if ledger.decisions_path.is_file() else 0
    )
    active_count = sum(1 for s in lease_states.values() if s == "active")
    unknown_leases = sum(1 for s in lease_states.values() if s == "unknown")
    return {
        "marker_count": len(markers),
        "markers": markers,
        "active_lease_count": active_count,
        "unknown_lease_count": unknown_leases,
        "lease_states": lease_states,
        "decisions_count": decisions_count,
    }


def replay_scenario(scenario: dict, ledger_root: str | Path, work_root: str | Path, *,
                    pin_base_dir: str | Path = REPO_ROOT) -> dict:
    """Replay an ordered event-driven admission/retirement sequence against source-pinned captures."""
    if not isinstance(scenario, dict):
        raise AdmissionRefused("INVALID_REQUEST", "scenario must be a JSON object")
    steps_spec = scenario.get("steps")
    if not isinstance(steps_spec, list) or not steps_spec:
        raise AdmissionRefused("INVALID_REQUEST", "scenario must contain at least one step")

    for step in steps_spec:
        if not isinstance(step, dict) or not isinstance(step.get("id"), str) or not step["id"]:
            raise AdmissionRefused("INVALID_REQUEST", "every replay step requires a non-empty id")
        if (not isinstance(step.get("expect_decision"), str) or not step["expect_decision"]
                or not isinstance(step.get("expect_reason"), str) or not step["expect_reason"]):
            raise AdmissionRefused(
                "INVALID_REQUEST",
                f"replay step {step.get('id')!r} missing required expect_decision or expect_reason oracle",
            )

    telemetry_map = scenario.get("telemetry_snapshots")
    if not isinstance(telemetry_map, dict) or not telemetry_map:
        raise AdmissionRefused("INVALID_REQUEST", "scenario requires telemetry_snapshots")
    verified_pins = _verify_source_pins(scenario, telemetry_map, Path(pin_base_dir))
    if not any(
        step.get("op") == "admit" and step["expect_decision"] == "admitted"
        and step.get("telemetry") == "fresh_gb10_pre" and step.get("post_telemetry") == "fresh_gb10_post"
        for step in steps_spec
    ):
        raise AdmissionRefused("INVALID_REQUEST", "nominal admission must replay the pinned GB10 pre/post pair")

    ledger_dir = ensure_private_dir(ledger_root, create=True)
    ws_base = ensure_private_dir(work_root, create=True)
    policy_cfg = dict(scenario.get("policy", {}))
    policy = AdmissionPolicy(**policy_cfg)
    dead_pids = set(scenario.get("dead_pids", []))

    path_vars = {"WORK_ROOT": str(ws_base), "LEDGER_ROOT": str(ledger_dir)}
    if "repo_root" in scenario and scenario["repo_root"] is not None:
        path_vars["REPO_ROOT"] = str(scenario["repo_root"])

    def _expand(template: str) -> str:
        out = template
        for k, v in path_vars.items():
            out = out.replace("${" + k + "}", v)
        return out

    known_roots = {
        prof: tuple(_expand(p) for p in paths)
        for prof, paths in scenario.get("known_profile_roots", {}).items()
    }
    ledger = PrivateAdmissionLedger(
        ledger_dir,
        policy=policy,
        known_profile_roots=known_roots,
        dead_probe=lambda pid, _ticks: pid in dead_pids,
    )

    for rel in scenario.get("directories", []):
        ensure_private_dir(ws_base / rel, create=True)
    for alias in scenario.get("symlinks", []):
        link_path = ws_base / alias["link"]
        link_path.parent.mkdir(parents=True, exist_ok=True)
        link_path.symlink_to(ws_base / alias["target"])
    for foreign in scenario.get("foreign_markers", []):
        marker_path = ledger.ram_dir / foreign
        fd = os.open(marker_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        os.close(fd)
    if scenario.get("foreign_markers"):
        sync_dir(ledger.ram_dir)

    results = []
    named_reservations = {}
    active_surfaces = {}
    all_expected_matched = True

    for step in steps_spec:
        op = step["op"]
        before_disk = _inspect_ledger_disk_effects(ledger)
        observed_events = []

        if op == "admit":
            req = ReservationRequest(
                attempt_id=step["attempt_id"],
                profile_id=step["profile_id"],
                generation=step["generation"],
                write_roots=tuple(_expand(p) for p in step["write_roots"]),
                reserve_kb=step.get("reserve_kb", DEFAULT_RESERVE_KB),
                reserve_pids=step.get("reserve_pids"),
                lease_ttl_ns=step.get("lease_ttl_ns", DEFAULT_LEASE_TTL_NS),
                owner_pid=step.get("owner_pid", 4242),
                owner_token=step.get("owner_token", "a" * 32),
                owner_start_ticks=step.get("owner_start_ticks", 100),
                repo_root=_expand(step["repo_root"]) if step.get("repo_root") else None,
                declared_surface=tuple(step.get("declared_surface", ())),
            )

            def _pre_reader(snap_key=step["telemetry"]):
                observed_events.append("pre_telemetry_read")
                return copy.deepcopy(telemetry_map[snap_key])

            dispatch_spec = step.get("dispatch")
            dispatch_times = dispatch_spec or {}
            surface_id = dispatch_times.get("surface_id", f"srf-{step['attempt_id']}")
            created_ns = dispatch_times.get("created_mono_ns", step["now_mono_ns"] + 10_000_000)
            capture_ns = dispatch_times.get("initial_capture_mono_ns", created_ns + 10_000_000)

            def _dispatch_cb(ctx, sid=surface_id, c_ns=created_ns, i_ns=capture_ns, spec=dispatch_spec):
                res_marker = ledger.ram_dir / ctx["reservation_name"]
                if not res_marker.is_file() or not mv_ram_admission.reservation(res_marker.lstat()):
                    raise RuntimeError("reservation marker missing on disk at create_dispatch")
                if "post_telemetry_read" in observed_events:
                    raise RuntimeError("post_telemetry_read occurred before create_dispatch")
                observed_events.append("create_dispatched_with_marker_on_disk")
                binding = {key: ctx[key] for key in ("attempt_id", "reservation_name")}
                if spec.get("mode") == "abort_absent_proven":
                    observed_events.append("create_aborted_absent_proven")
                    return {"events": [], "absence_proof": {
                        **binding, "surface_id": None, "state": "absent", "retirement_proven": True,
                    }}
                if spec.get("mode") == "missing_created":
                    observed_events.append("create_unverified_missing_event")
                    return []
                active_surfaces[ctx["reservation_name"]] = {**binding, "surface_id": sid}
                observed_events.append("created_event_observed")
                observed_events.append("initial_capture_observed")
                return [
                    {**binding, "event": "created", "surface_id": sid, "observed_mono_ns": c_ns},
                    {**binding, "event": "initial_capture", "surface_id": sid, "observed_mono_ns": i_ns},
                ]


            def _post_reader(post_key=step.get("post_telemetry"), post_clock=step.get("post_now_mono_ns")):
                if ("created_event_observed" not in observed_events
                        or "initial_capture_observed" not in observed_events):
                    raise RuntimeError("post_telemetry_reader invoked before created and initial_capture events")
                observed_events.append("post_telemetry_read")
                snap_obj = copy.deepcopy(telemetry_map[post_key]) if post_key is not None else None
                return snap_obj, post_clock

            cleanup_mode = step.get("cleanup_outcome", "absent")
            rollback_cb = None
            if cleanup_mode == "destroyed":
                def _rollback_ok(ctx):
                    if "post_telemetry_read" not in observed_events:
                        raise RuntimeError("rollback invoked before post_telemetry_read")
                    binding = active_surfaces[ctx["reservation_name"]]
                    if any(ctx[key] != value for key, value in binding.items()):
                        raise RuntimeError("rollback binding does not match the observed surface")
                    del active_surfaces[ctx["reservation_name"]]
                    observed_events.append("rollback_destroy_verified")
                    return {
                        **binding,
                        "state": "destroyed",
                        "retirement_proven": True,
                    }
                rollback_cb = _rollback_ok
            elif cleanup_mode == "unverified":
                def _rollback_fail(ctx):
                    observed_events.append("rollback_destroy_unverified")
                    return {"surface_id": ctx["surface_id"], "state": "unknown", "retirement_proven": False}
                rollback_cb = _rollback_fail

            receipt = ledger.admit(
                req,
                now_mono_ns=step["now_mono_ns"],
                telemetry_reader=_pre_reader,
                create_dispatch=_dispatch_cb if dispatch_spec is not None else None,
                post_telemetry_reader=_post_reader,
                rollback_hook=rollback_cb,
            )
            if step.get("save_as") and receipt["reservation_name"]:
                named_reservations[step["save_as"]] = receipt["reservation_name"]

        elif op == "retire":
            res_name = named_reservations.get(step["reservation"], step["reservation"])
            observed_events.append("retire_invoked")
            binding = active_surfaces.get(res_name)
            proof = None
            if step["retirement_proven"] is True and binding is not None:
                proof = {**binding, "state": "destroyed", "retirement_proven": True}
                del active_surfaces[res_name]
            receipt = ledger.retire(
                res_name,
                retirement_proven=step["retirement_proven"],
                cleanup_proof=proof,
                reason=step.get("reason", ""),
                now_mono_ns=step.get("now_mono_ns", 0),
            )
        else:
            raise ValueError(f"unsupported replay step op: {op}")

        after_disk = _inspect_ledger_disk_effects(ledger)

        # Verify observable effects independently of receipt["order_trace"].
        effects_ok = True
        if receipt["decision"] == "admitted":
            if (receipt["reservation_name"] not in after_disk["markers"]
                    or after_disk["lease_states"].get(receipt["reservation_name"]) != "active"
                    or after_disk["marker_count"] != before_disk["marker_count"] + 1
                    or observed_events != [
                        "pre_telemetry_read",
                        "create_dispatched_with_marker_on_disk",
                        "created_event_observed",
                        "initial_capture_observed",
                        "post_telemetry_read",
                    ]):
                effects_ok = False
        elif op == "admit" and receipt["decision"] == "rejected":
            if receipt["reason_code"] in ("POST_CAPTURE_ROLLBACK_UNVERIFIED", "CREATE_DISPATCH_UNVERIFIED", "MARKER_CUSTODY_REFUSED"):
                if (receipt["reservation_name"] is None
                        or receipt["reservation_name"] not in after_disk["markers"]
                        or after_disk["lease_states"].get(receipt["reservation_name"]) != "unknown"
                        or after_disk["marker_count"] != before_disk["marker_count"] + 1):
                    effects_ok = False
            elif receipt["reason_code"] in ("POST_CAPTURE_CAPACITY_REFUSED", "POST_CAPTURE_TELEMETRY_REFUSED", "CREATE_DISPATCH_FAILED"):
                if (receipt["reservation_name"] is not None
                        or after_disk["marker_count"] != before_disk["marker_count"]):
                    effects_ok = False
            else:
                if (receipt["reservation_name"] is not None
                        or after_disk["markers"] != before_disk["markers"]
                        or "create_dispatched_with_marker_on_disk" in observed_events):
                    effects_ok = False
        elif op == "retire":
            target_res = named_reservations.get(step["reservation"], step["reservation"])
            if receipt["decision"] == "retired":
                if (target_res in after_disk["markers"]
                        or after_disk["lease_states"].get(target_res) != "retired"):
                    effects_ok = False
            elif receipt["decision"] == "retained_unknown":
                if (target_res not in after_disk["markers"]
                        or after_disk["lease_states"].get(target_res) != "unknown"):
                    effects_ok = False

        matched = (
            effects_ok
            and receipt["decision"] == step["expect_decision"]
            and receipt["reason_code"] == step["expect_reason"]
        )
        if "expect_detail_contains" in step and step["expect_detail_contains"] not in receipt["detail"]:
            matched = False
        if "expect_active_markers" in step and after_disk["marker_count"] != step["expect_active_markers"]:
            matched = False
        if "expect_unknown_leases" in step and after_disk["unknown_lease_count"] != step["expect_unknown_leases"]:
            matched = False
        if "expect_observed_events" in step and observed_events != step["expect_observed_events"]:
            matched = False

        all_expected_matched = all_expected_matched and matched
        results.append({
            "step_id": step["id"],
            "matched_expectation": matched,
            "effects_verified": effects_ok,
            "observed_events": observed_events,
            "marker_count": after_disk["marker_count"],
            "unknown_lease_count": after_disk["unknown_lease_count"],
            "receipt": receipt,
        })

    return {
        "all_expectations_met": all_expected_matched,
        "verified_source_pins": verified_pins,
        "step_count": len(results),
        "steps": results,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)

    cap_p = sub.add_parser("capture-telemetry")
    cap_p.add_argument("--include-scope", action="store_true")

    rep_p = sub.add_parser("replay")
    rep_p.add_argument("--scenario", type=Path, required=True)
    rep_p.add_argument("--ledger", type=Path, required=True)
    rep_p.add_argument("--work-root", type=Path, required=True)
    rep_p.add_argument("--pin-base-dir", type=Path, default=REPO_ROOT)

    args = parser.parse_args(argv)
    try:
        if args.command == "capture-telemetry":
            snap = capture_host_telemetry(include_scope=args.include_scope)
            print(json.dumps(snap, sort_keys=True))
            return 0
        scenario = loads_strict(args.scenario.read_text(encoding="utf-8"))
        summary = replay_scenario(
            scenario, args.ledger, args.work_root, pin_base_dir=args.pin_base_dir
        )
        print(json.dumps(summary, sort_keys=True))
        return 0 if summary["all_expectations_met"] else 1
    except (AdmissionRefused, OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
