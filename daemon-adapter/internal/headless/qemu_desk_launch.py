"""Production Tier-1 direct-QEMU desk launch adapter for Scaler B5 (notepad-vm).

Launches the enrolled ARM64 Linux VM directly under the same-user scoped
custodian (no Docker births, no root payload helpers) per
FC_BOOT_CONTRACT.CUSTODY_OPTION_A.md and B5_DOCKER_CUSTODY_ASTRA.md:
  - Custodian daemon born inside attempt.scope via clone3(CLONE_INTO_CGROUP)
    with PR_SET_CHILD_SUBREAPER=1 and O_CLOEXEC handles.
  - Exclusive private.qcow2 writable disk formatted with ext4 label srf-profile,
    bound by path, size_bytes, (st_dev, st_ino), and header_sha256 in
    vp.srf_vm_resolved_plan/v1, verified open by QEMU in /proc/<qemu_pid>/fd.
  - Scoped native opener (srf-identity-surface -> srf-vm-entry -> ld-linux +
    qemu-system-aarch64) serialized under SpawnGate with stop-fence, grant
    expiry, and intent-receipt expiry checks before actual VM birth.
  - Native xpra 'P'-framed bencoded hello + clean disconnect probe across
    guest /run/srfview/xpra.sock -> host view/xpra.sock -> runtime xpra.sock,
    rejecting plain HTTP, stale sockets, wrong peer credentials, and severed bridges.
  - Peer-verified Custodian control socket (SO_PEERCRED + boot_id + start_ticks +
    scope inode membership) before STATUS or RETIRE, persisted populated=0 kernel
    evidence before scope removal, and honest WaitStatus vs unobserved reporting.
"""

from contextlib import ExitStack, contextmanager
import ctypes
import errno
import fcntl
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import select
import selectors
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
import zlib


def _safe_is_dir(path):
    try:
        return bool(path) and os.path.isdir(path)
    except OSError:
        return False


def _scoped_python_env(path):
    env = {"PATH": path, "PYTHONSAFEPATH": "1"}
    dependencies = os.environ.get("VP_PYDEPS")
    if dependencies:
        env["VP_PYDEPS"] = dependencies
    return env


def _real_user_home():
    try:
        cand = Path(pwd.getpwuid(os.getuid()).pw_dir)
        if os.access(cand, os.R_OK | os.X_OK):
            return cand
    except (KeyError, OSError):
        pass
    fallback = os.environ.get("HOME")
    if fallback and _safe_is_dir(fallback) and os.access(fallback, os.R_OK | os.X_OK):
        return Path(fallback)
    return Path.home()


_HEADLESS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _HEADLESS_DIR.parents[2]
_TOOLS_DIR = _HEADLESS_DIR.parent.parent / "tools"
_USER_HOME = _real_user_home()
for _local_entry in (str(_HEADLESS_DIR), str(_TOOLS_DIR)):
    if _local_entry not in sys.path:
        sys.path.insert(0, _local_entry)
for _dep_entry in (
    os.environ.get("VP_PYDEPS"),
    str(_USER_HOME / f".local/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"),
):
    if _safe_is_dir(_dep_entry) and _dep_entry not in sys.path:
        sys.path.append(_dep_entry)

_CUSTODIAN_STARTUP_STAGES = frozenset({
    "imports", "subreaper", "read_plan", "boot", "scope", "runtime", "proc_identity", "telemetry",
    "telemetry_written",
})
_CUSTODIAN_DEPENDENCIES = frozenset({"rfc8785", "cryptography", "jsonschema", "referencing"})
_CUSTODIAN_FAILURES = frozenset({"dependency", "permission", "os_error", "invalid_evidence", "unexpected"})


def _custodian_import_dependency(error):
    if not isinstance(error.name, str):
        return None
    name = error.name.partition(".")[0]
    return name if name in _CUSTODIAN_DEPENDENCIES else None


def _publish_custodian_startup(attempt_dir, stage, *, error=None, exit_status=None):
    # This record must work before the custodian can import the journal writer.
    record = {"stage": stage}
    if error is not None:
        if isinstance(error, ImportError):
            record["failure"] = "dependency"
            dependency = _custodian_import_dependency(error)
            if dependency is not None:
                record["dependency"] = dependency
        elif isinstance(error, OSError):
            record["failure"] = "permission" if isinstance(error, PermissionError) else "os_error"
            if type(error.errno) is int and 0 < error.errno <= 4095:
                record["errno"] = error.errno
        else:
            record["failure"] = "invalid_evidence" if isinstance(error, (ValueError, KeyError)) else "unexpected"
        record["reported_exit_status"] = exit_status
    try:
        with tempfile.NamedTemporaryFile(dir=attempt_dir, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(json.dumps(record, sort_keys=True).encode("ascii") + b"\n")
                stream.flush()
                os.fsync(stream.fileno())
                temporary.replace(attempt_dir / "custodian-startup.json")
            finally:
                temporary.unlink(missing_ok=True)
    except OSError:
        # Diagnostics are independent of every admission and custody decision.
        pass


_CUSTODIAN_CLI = __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--custodian-daemon"
_CUSTODIAN_IMPORT_CHECK = __name__ == "__main__" and sys.argv[1:] == ["--check-custodian-imports"]
if _CUSTODIAN_CLI:
    _publish_custodian_startup(Path(sys.argv[2]), "imports")
try:
    from fc_boot import (
        BOOT_ID,
        GuardianPolicyMismatch,
        canonical,
        decode,
        digest,
        hash_bytes,
        parse_guardian_policy,
        sync_directory,
        verify_signature,
        write_record,
    )
    from fc_boot_owner import (
        GUEST_READINESS_REASONS, load_pem_public_key, load_public_signer, load_signers,
        open_guest_readiness_log, private_read, read_guest_readiness_refusal, read_record, record_once,
    )
    from qemu_desk import TRANSACTION_ID, DeskRefusal
except Exception as error:
    if not (_CUSTODIAN_CLI or _CUSTODIAN_IMPORT_CHECK):
        raise
    if _CUSTODIAN_CLI:
        _publish_custodian_startup(Path(sys.argv[2]), "imports", error=error, exit_status=1)
    dependency = _custodian_import_dependency(error) if isinstance(error, ImportError) else None
    print(f"[CUSTODIAN_STARTUP_REFUSAL] stage=imports dependency={dependency or 'unknown'}",
          file=sys.stderr, flush=True)
    raise SystemExit(1) from None

GIB = 1024 ** 3
MIB = 1024 ** 2
MEM_AVAILABLE_FLOOR_BYTES = 20 * GIB
ALLOWED_CPUS = frozenset(range(16))
ALLOWED_CPU_SPEC = "0-15"
PROGRAM_ID = "notepad-vm"
IMAGE_NAME = "opensuperficies-vm-arm64:0.1.0"
GUEST_KERNEL_IN_IMAGE = "/usr/local/share/srf-vm/Image"
GUEST_ROOTFS_IN_IMAGE = "/usr/local/share/srf-vm/root.raw"
GUEST_MANIFEST_IN_IMAGE = "/usr/local/share/srf-vm/MANIFEST.sha256"
ENTRYPOINT_IN_IMAGE = "/usr/local/bin/identity-entrypoint.sh"
GUEST_XPRA_ENDPOINT = "/run/srfview/xpra.sock"
CAPSULE_VIEW_MOUNT = "/srfview"
CAPSULE_XPRA_ENDPOINT = "/srfview/xpra.sock"
KERNEL_CMDLINE = "console=ttyAMA0 root=PARTUUID=c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001 ro init=/init"
OVERLAY_LEAF = "private.qcow2"
DIRECT_VM_PLAN_LEAF = "direct-vm-plan.json"
CLOSURE_MANIFEST_LEAF = "closure-manifest.json"
CLOSURE_SCHEMA = "vp.qemu_desk_vm_closure/v1"
RESOLVED_PLAN_SCHEMA = "vp.srf_vm_resolved_plan/v1"
SPAWN_OUTCOME_SCHEMA = "vp.srf_vm_spawn_gate_outcome/v1"
VM_EXIT_SCHEMA = "vp.srf_vm_exit/v1"

SOCKETS_SPEC = {
    "control": "control.sock",
    "guest_ready": "ready.sock",
    "xpra": "xpra.sock",
    "helpers": ["helper.sock"],
}
CGROUP2_SUPER_MAGIC = 0x63677270
PROC_SUPER_MAGIC = 0x9FA0
SYS_CLONE3 = 435
CLONE_PIDFD = 0x00001000
CLONE_INTO_CGROUP = 0x200000000
PR_SET_CHILD_SUBREAPER = 36

XPRA_HEADER_STRUCT = struct.Struct("!BBBBL")
XPRA_MAGIC = ord("P")
XPRA_FLAGS_NO_ALT_ENCODER = 0x17
XPRA_MAX_PACKET_BYTES = 4 * MIB
UCRED_STRUCT = struct.Struct("=iII")

SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")
IMAGE_ID_RE = re.compile(r"^sha256:([0-9a-f]{64})\Z")
LEAF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
SAFE_MOUNT_RE = re.compile(r"^/[A-Za-z0-9_./-]+\Z")
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC

DEFAULT_SETUP_PATH = _USER_HOME / ".local/share/metaviewer/capsules/arm64/setup.json"
DEFAULT_PROFILE_PATH = Path(
    os.environ.get("VP_B5_PROFILE")
    or _USER_HOME / ".local/state/viewpoint-main/livedrv-B5/desk-notepad-vm.json"
)
DEFAULT_GUARDIAN_PATH = Path(
    os.environ.get("VP_B5_GUARDIAN")
    or _USER_HOME / ".local/state/viewpoint-main/livedrv-B5/guardian.json"
)
DEFAULT_OPENSUPERFICIES_ROOT = _REPO_ROOT / "components/OpenSuperficies"
DEFAULT_CONTRACTS_DIR = _REPO_ROOT / "contracts/v0.2"
DEFAULT_DRIVER_PATH = _TOOLS_DIR / "b5_desk_driver.py"
DEFAULT_CLOSURE_CACHE_ROOT = _USER_HOME / ".cache/viewpoint-b5-vm-closure"

_BOUND_OWNER = {}


class _CloneArgs(ctypes.Structure):
    _fields_ = [
        ("flags", ctypes.c_uint64),
        ("pidfd", ctypes.c_uint64),
        ("child_tid", ctypes.c_uint64),
        ("parent_tid", ctypes.c_uint64),
        ("exit_signal", ctypes.c_uint64),
        ("stack", ctypes.c_uint64),
        ("stack_size", ctypes.c_uint64),
        ("tls", ctypes.c_uint64),
        ("set_tid", ctypes.c_uint64),
        ("set_tid_size", ctypes.c_uint64),
        ("cgroup", ctypes.c_uint64),
    ]


class _StatFsBuf(ctypes.Structure):
    _fields_ = [("f_type", ctypes.c_long), ("f_pad", ctypes.c_long * 31)]


_LIBC = ctypes.CDLL(None, use_errno=True)


def _fallback_owner_argv(run_id=None, mode="--stop"):
    bound_cfg = _BOUND_OWNER.get("config_path")
    cfg_arg = str(
        bound_cfg or os.environ.get("MV_DESK_OWNER_CONFIG")
        or _USER_HOME / ".local/state/viewpoint-main/livedrv-B5/owner.json"
    )
    rid = run_id if isinstance(run_id, str) and re.fullmatch(r"[0-9a-f]{32}", run_id) else ("0" * 32)
    argv = [sys.executable, "-B", str(DEFAULT_DRIVER_PATH), "--config", cfg_arg, "--run-id", rid, mode]
    bound_cfg_obj = _BOUND_OWNER.get("config")
    if isinstance(bound_cfg_obj, dict) and isinstance(bound_cfg_obj.get("live_lines"), str) and mode != "--replay":
        argv.extend(["--live-lines", bound_cfg_obj["live_lines"]])
    return argv


class LaunchRefusal(DeskRefusal):
    """Typed B5 launch/custody refusal preserving r34 recovery fields."""

    def __init__(self, code, reason, recovery=None, retry_after=None, scope="after_required_evidence", *, run_id=None):
        effective_recovery = (
            list(recovery)
            if recovery is not None
            else list(_BOUND_OWNER.get("recovery") or _BOUND_OWNER.get("retry") or _fallback_owner_argv(run_id))
        )
        super().__init__(code, None, effective_recovery)
        self.reply = {
            "code": code,
            "reason": reason,
            "retry_after": retry_after,
            "retry_on": "owner_or_tools_evidence_changed" if scope == "after_required_evidence" and retry_after is None else None,
            "next_command": {"argv": effective_recovery, "scope": scope},
        }


def bind_owner(config, policy_limits=None, *, config_path=None, recovery=None, retry=None, env=None):
    _BOUND_OWNER.clear()
    _BOUND_OWNER["config"] = config
    if config_path is not None:
        _BOUND_OWNER["config_path"] = str(config_path)
    if policy_limits is not None:
        _BOUND_OWNER["policy_limits"] = policy_limits
    if recovery is not None:
        _BOUND_OWNER["recovery"] = list(recovery)
    if retry is not None:
        _BOUND_OWNER["retry"] = list(retry)
    if env is not None:
        _BOUND_OWNER["env"] = env


def reset_bound_owner():
    _BOUND_OWNER.clear()


@contextmanager
def _exclusive_file_lock(lock_path):
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield fd
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _desk_delivery_fence(incarnation_path):
    return incarnation_path.with_name(incarnation_path.name + ".lock")


def _fs_magic(path_or_fd):
    buf = _StatFsBuf()
    if isinstance(path_or_fd, int):
        rc = _LIBC.fstatfs(int(path_or_fd), ctypes.byref(buf))
    else:
        raw = os.fsencode(Path(path_or_fd))
        rc = _LIBC.statfs(ctypes.c_char_p(raw), ctypes.byref(buf))
    if rc != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))
    return buf.f_type & 0xFFFFFFFFFFFFFFFF


def _parse_byte_limit(value):
    if type(value) is int and value >= 0:
        return value
    if not isinstance(value, str):
        return None
    s = value.strip()
    if s in ("0",):
        return 0
    m = re.fullmatch(r"([1-9][0-9]*)\s*([KMGTP]?)(?:i?B)?", s)
    if not m:
        return None
    num = int(m.group(1))
    unit = m.group(2)
    scale = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4, "P": 1024 ** 5}[unit]
    return num * scale


def _parse_cpu_set(value):
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    cpus = set()
    for part in s.split(","):
        part = part.strip()
        if not part:
            return None
        if "-" in part:
            bounds = part.split("-")
            if len(bounds) != 2 or not bounds[0].isdigit() or not bounds[1].isdigit():
                return None
            lo, hi = int(bounds[0]), int(bounds[1])
            if lo > hi or hi > 4096:
                return None
            cpus.update(range(lo, hi + 1))
        elif part.isdigit():
            cpus.add(int(part))
        else:
            return None
    return cpus if cpus else None


def parse_desk_guardian(guardian):
    """Normalize either normalized policy keys or systemd cell guardian properties."""
    if not isinstance(guardian, dict):
        return None
    normalized_keys = {"memory_high", "memory_max", "memory_swap_max", "cpu_quota_us", "cpu_period_us", "pids_max"}
    if normalized_keys <= set(guardian):
        vals = {k: guardian[k] for k in normalized_keys}
        if any(type(v) is not int for v in vals.values()):
            return None
        if (vals["memory_high"] <= 0 or vals["memory_max"] < vals["memory_high"]
                or vals["memory_swap_max"] != 0 or vals["cpu_quota_us"] <= 0
                or vals["cpu_period_us"] <= 0 or vals["pids_max"] < 1):
            return None
        return dict(vals)

    props = guardian.get("properties") if isinstance(guardian.get("properties"), dict) else guardian
    mem_high = _parse_byte_limit(props.get("MemoryHigh", props.get("memory_high")))
    mem_max = _parse_byte_limit(props.get("MemoryMax", props.get("memory_max")))
    swap_raw = props.get("MemorySwapMax", props.get("memory_swap_max", 0))
    swap_max = _parse_byte_limit(swap_raw)
    tasks_raw = props.get("TasksMax", props.get("pids_max"))
    tasks_max = int(tasks_raw) if (type(tasks_raw) is int or (isinstance(tasks_raw, str) and tasks_raw.isdigit())) else None
    cpus_raw = props.get("AllowedCPUs", props.get("cpuset_cpus", ALLOWED_CPU_SPEC))
    cpus = _parse_cpu_set(cpus_raw) if isinstance(cpus_raw, str) else None
    if (mem_high is None or mem_high <= 0 or mem_max is None or mem_max < mem_high
            or swap_max != 0 or tasks_max is None or tasks_max < 1
            or cpus is None or not (cpus <= ALLOWED_CPUS)):
        return None
    return {
        "memory_high": mem_high,
        "memory_max": mem_max,
        "memory_swap_max": 0,
        "cpu_quota_us": len(cpus) * 100_000,
        "cpu_period_us": 100_000,
        "pids_max": tasks_max,
    }


def _ac10_kill_target_allowed(pid, self_pid, self_pgid):
    if type(pid) is not int or type(self_pid) is not int or type(self_pgid) is not int:
        return False
    if pid <= 1:
        return False
    return pid != self_pid and pid != self_pgid


def _parse_stat_identity(raw_bytes, expected_pid):
    try:
        text = raw_bytes.decode("latin1")
        rparen = text.rindex(") ")
        pid_str = text[:text.index(" (")]
        if int(pid_str) != expected_pid:
            return None
        fields = text[rparen + 2:].split()
        if len(fields) < 20:
            return None
        state = fields[0].encode("ascii")
        start_ticks = fields[19]
        if not re.fullmatch(r"[1-9][0-9]{0,19}", start_ticks):
            return None
        return state, start_ticks
    except (ValueError, IndexError):
        return None


def _safe_read_stat(proc_root, expected_pid):
    stat_file = Path(proc_root) / str(expected_pid) / "stat"
    try:
        raw_bytes = stat_file.read_bytes()
    except (FileNotFoundError, ProcessLookupError):
        return "ABSENT"
    return _parse_stat_identity(raw_bytes, int(expected_pid))


def _pidfd_kernel_pid(proc_root, pidfd):
    fdinfo = Path(proc_root) / "self" / "fdinfo" / str(pidfd)
    try:
        raw = fdinfo.read_text(encoding="ascii")
    except OSError:
        return None
    for line in raw.splitlines():
        if line.startswith("Pid:"):
            val = line.split(":", 1)[1].strip()
            if val == "-1":
                return -1
            if val.isdigit():
                return int(val)
    return None


def ac10_pidfd_signal_scoped(
    *,
    pid,
    expected_ticks,
    expected_boot_id,
    pidfd,
    scope_fd,
    scope_identity,
    proc_root=Path("/proc"),
    sig=signal.SIGKILL,
    send_pidfd=None,
):
    """AC-10 + Option A ownership signal gate: verified pidfd + boot + start_ticks + live scope membership."""
    self_pid = os.getpid()
    self_pgid = os.getpgid(0)
    if not _ac10_kill_target_allowed(pid, self_pid, self_pgid):
        raise PermissionError(f"AC-10 refused target pid={pid!r} (self={self_pid}, pgid={self_pgid})")
    if type(pidfd) is not int or pidfd < 0:
        raise PermissionError("AC-10 requires a live verified pidfd before signalling")
    current_boot = BOOT_ID.read_text(encoding="ascii").strip()
    if expected_boot_id != current_boot:
        raise PermissionError("AC-10 refused signal across host boot mismatch")
    if type(scope_fd) is not int or scope_fd < 0:
        raise PermissionError("AC-10 requires an open verified scope directory descriptor")
    st_scope = os.fstat(scope_fd)
    if (str(st_scope.st_dev), str(st_scope.st_ino)) != (str(scope_identity[0]), str(scope_identity[1])):
        raise PermissionError("AC-10 refused signal because scope directory inode changed")

    proc_root = Path(proc_root)
    if _fs_magic(proc_root) == PROC_SUPER_MAGIC:
        kpid = _pidfd_kernel_pid(proc_root, pidfd)
        if kpid == -1:
            return False
        if kpid != pid:
            raise PermissionError(f"AC-10 pidfd kernel target {kpid} disagrees with pid {pid}")

    parsed = _safe_read_stat(proc_root, pid)
    if parsed == "ABSENT":
        return False
    if parsed is None:
        raise PermissionError(f"AC-10 malformed /proc/{pid}/stat")
    state_b, actual_ticks = parsed
    if str(actual_ticks) != str(expected_ticks):
        raise PermissionError(f"AC-10 start_ticks mismatch for pid {pid}: {actual_ticks} != {expected_ticks}")
    if state_b in (b"Z", b"X", b"x"):
        return False

    procs_fd = os.open("cgroup.procs", os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=scope_fd)
    try:
        procs_raw = os.read(procs_fd, 65536).decode("ascii")
    finally:
        os.close(procs_fd)
    scoped_pids = {int(tok) for tok in procs_raw.split() if tok.isdigit()}
    if pid not in scoped_pids:
        raise PermissionError(f"AC-10 refused signal: pid {pid} is not a current member of the owned scope")

    sender = signal.pidfd_send_signal if send_pidfd is None else send_pidfd
    try:
        sender(pidfd, sig)
    except ProcessLookupError:
        return False
    return True


def ac10_checked_kill(pid, sig, *, pidfd, expected_ticks, expected_boot_id, scope_fd, scope_identity,
                      proc_root=Path("/proc"), send=None):
    """Backwards-compatible entry enforcing full pidfd + scope + ticks + boot predicates."""
    return ac10_pidfd_signal_scoped(
        pid=pid,
        expected_ticks=expected_ticks,
        expected_boot_id=expected_boot_id,
        pidfd=pidfd,
        scope_fd=scope_fd,
        scope_identity=scope_identity,
        proc_root=proc_root,
        sig=sig,
        send_pidfd=send,
    )


class LaunchEnv:
    """Injectable host paths and boundaries; production defaults strictly enforce kernel invariants."""

    def __init__(
        self,
        *,
        setup_path=DEFAULT_SETUP_PATH,
        contracts_dir=DEFAULT_CONTRACTS_DIR,
        launcher_path=Path(__file__).resolve(),
        closure_dir=None,
        opensuperficies_root=DEFAULT_OPENSUPERFICIES_ROOT,
        docker_path=Path("/usr/bin/docker"),
        go_path=Path("/usr/local/go/bin/go"),
        qemu_img_path=Path("/usr/bin/qemu-img"),
        mke2fs_path=Path("/usr/sbin/mke2fs"),
        xpra_path=Path("/usr/bin/xpra"),
        kvm_path=Path("/dev/kvm"),
        cgroup_root=None,
        cgroup_mount_root=Path("/sys/fs/cgroup"),
        runtime_root=None,
        shm_base=Path("/dev/shm"),
        proc_root=Path("/proc"),
        meminfo_path=Path("/proc/meminfo"),
        core_bin_path=None,
        daemon_adapter_bin_path=None,
        docker_inspect=None,
        clock_ns=time.monotonic_ns,
        retire_timeout_s=35.0,
        startup_timeout_s=60.0,
        poll_interval_s=0.02,
        allow_synthetic_cgroup_for_tests=False,
        require_unset_display=True,
        pause_at_spawn=False,
    ):
        self.setup_path = Path(setup_path)
        self.contracts_dir = Path(contracts_dir)
        self.launcher_path = Path(launcher_path)
        self.closure_dir = Path(closure_dir) if closure_dir is not None else None
        self.opensuperficies_root = Path(opensuperficies_root)
        self.docker_path = Path(docker_path)
        self.go_path = Path(go_path)
        self.qemu_img_path = Path(qemu_img_path)
        self.mke2fs_path = Path(mke2fs_path)
        self.xpra_path = Path(xpra_path)
        self.kvm_path = Path(kvm_path)
        self.cgroup_root = Path(cgroup_root) if cgroup_root is not None else None
        self.cgroup_mount_root = Path(cgroup_mount_root)
        self.runtime_root = Path(runtime_root) if runtime_root is not None else None
        self.shm_base = Path(shm_base)
        self.proc_root = Path(proc_root)
        self.meminfo_path = Path(meminfo_path)
        self.core_bin_path = Path(core_bin_path) if core_bin_path is not None else None
        self.daemon_adapter_bin_path = Path(daemon_adapter_bin_path) if daemon_adapter_bin_path is not None else None
        self.docker_inspect = docker_inspect
        self.clock_ns = clock_ns
        self.retire_timeout_s = retire_timeout_s
        self.startup_timeout_s = startup_timeout_s
        self.poll_interval_s = poll_interval_s
        self.allow_synthetic_cgroup_for_tests = bool(allow_synthetic_cgroup_for_tests)
        self.require_unset_display = bool(require_unset_display)
        self.pause_at_spawn = bool(pause_at_spawn)


def _canonical_path(raw_path, what, recovery, *, code="DESK_RUNTIME_UNVERIFIED"):
    if not isinstance(raw_path, (str, Path)):
        raise LaunchRefusal(code, f"Missing path for {what}.", recovery)
    s = str(raw_path)
    if not s.startswith("/") or s.startswith("//") or "\x00" in s or ".." in Path(s).parts:
        raise LaunchRefusal(code, f"Non-canonical path for {what}: {s}.", recovery)
    p = Path(s)
    try:
        resolved = p.resolve(strict=True)
    except OSError as error:
        raise LaunchRefusal(code, f"Cannot resolve {what} at {s}: {error}.", recovery) from error
    if str(resolved) != s:
        raise LaunchRefusal(code, f"Symlink path refused for {what}: {s}.", recovery)
    return resolved


def _open_verified_file(raw_path, what, recovery, *, executable=False, private=False, max_bytes=128 * MIB,
                        keep_fd=False, code="DESK_RUNTIME_UNVERIFIED"):
    p = _canonical_path(raw_path, what, recovery, code=code)
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as error:
        raise LaunchRefusal(code, f"Cannot open {what} ({p}): {error}.", recovery) from error
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise LaunchRefusal(code, f"{what} ({p}) is not a regular file.", recovery)
        fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) & ~os.O_NONBLOCK)
        if info.st_mode & 0o002:
            raise LaunchRefusal(code, f"{what} ({p}) is world-writable.", recovery)
        if private and (info.st_uid != os.getuid() or (info.st_mode & 0o022)):
            raise LaunchRefusal(code, f"{what} ({p}) lacks private owner permissions.", recovery)
        if executable and not (info.st_mode & 0o111):
            raise LaunchRefusal(code, f"{what} ({p}) is not executable.", recovery)
        if info.st_size > max_bytes:
            raise LaunchRefusal(code, f"{what} ({p}) exceeds size bound.", recovery)
        h = hashlib.sha256()
        chunks = [] if max_bytes <= 4 * MIB else None
        os.lseek(fd, 0, os.SEEK_SET)
        total = 0
        while True:
            buf = os.read(fd, 262144)
            if not buf:
                break
            total += len(buf)
            if total > max_bytes:
                raise LaunchRefusal(code, f"{what} ({p}) grew past size bound.", recovery)
            h.update(buf)
            if chunks is not None:
                chunks.append(buf)
        os.lseek(fd, 0, os.SEEK_SET)
        after = os.fstat(fd)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
        ):
            raise LaunchRefusal(code, f"{what} ({p}) changed during verification.", recovery)
        raw_bytes = b"".join(chunks) if chunks is not None else b""
        sha = h.hexdigest()
        if keep_fd:
            ret_fd = fd
            fd = -1
            return p, raw_bytes, sha, ret_fd, (info.st_dev, info.st_ino)
        return p, raw_bytes, sha, -1, (info.st_dev, info.st_ino)
    finally:
        if fd >= 0:
            os.close(fd)


def _read_stream_bounded(stream, max_bytes, what, recovery, *, code="DESK_IMAGE_UNVERIFIED"):
    chunks = []
    total = 0
    while True:
        buf = stream.read(min(262144, max_bytes - total + 1))
        if not buf:
            break
        total += len(buf)
        if total > max_bytes:
            raise LaunchRefusal(code, f"{what} exceeded size bound ({max_bytes} bytes).", recovery)
        chunks.append(buf)
    return b"".join(chunks)


def _copy_stream_bounded(src, dst, max_bytes, what, recovery, *, code="DESK_IMAGE_UNVERIFIED"):
    total = 0
    while True:
        buf = src.read(min(1048576, max_bytes - total + 1))
        if not buf:
            break
        total += len(buf)
        if total > max_bytes:
            raise LaunchRefusal(code, f"{what} exceeded size bound ({max_bytes} bytes).", recovery)
        dst.write(buf)
    return total


def _default_docker_inspect(docker_path, image_ref, recovery):
    try:
        proc = subprocess.Popen(
            [str(docker_path), "image", "inspect", image_ref],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={"PATH": "/usr/bin:/bin"},
        )
        try:
            stdout_raw = _read_stream_bounded(proc.stdout, MIB, "Docker inspect stdout", recovery)
            _ = _read_stream_bounded(proc.stderr, 65536, "Docker inspect stderr", recovery)
            rc = proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    except LaunchRefusal:
        raise
    except (OSError, subprocess.SubprocessError) as error:
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Docker image inspection unavailable during closure enrollment.", recovery) from error
    if rc != 0:
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"Docker image {image_ref} is unavailable (rc={rc}).", recovery)
    try:
        rows = decode(stdout_raw)
    except ValueError as error:
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Docker inspect JSON invalid.", recovery) from error
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Docker inspect did not return one image object.", recovery)
    return rows[0]


def _lookup_kvm_group_gid():
    try:
        raw = Path("/etc/group").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in raw.splitlines():
        parts = line.split(":")
        if len(parts) == 4 and parts[0] == "kvm" and parts[2].isdigit():
            val = int(parts[2])
            if 0 < val < 65534:
                return val
    return None


def _verify_kvm_device(kvm_path, recovery, *, check_rw=True):
    p = Path(kvm_path)
    try:
        info = p.lstat()
    except OSError as error:
        raise LaunchRefusal("DESK_KVM_UNAVAILABLE", f"/dev/kvm unavailable at {p}: {error}.", recovery) from error
    if stat.S_ISLNK(info.st_mode):
        raise LaunchRefusal("DESK_KVM_UNAVAILABLE", f"/dev/kvm path {p} must not be a symlink.", recovery)
    if not stat.S_ISCHR(info.st_mode):
        raise LaunchRefusal("DESK_KVM_UNAVAILABLE", f"{p} is not a character device.", recovery)
    if check_rw and not os.access(p, os.R_OK | os.W_OK):
        raise LaunchRefusal("DESK_KVM_UNAVAILABLE", f"{p} is not read/write accessible to this user.", recovery)
    gid = _lookup_kvm_group_gid()
    if gid is None:
        gid = int(info.st_gid) if 0 < int(info.st_gid) < 65534 else 109
    return {"path": str(p), "rdev": int(info.st_rdev), "gid": gid}


def _parse_guest_manifest_sha256(raw_bytes, recovery):
    try:
        lines = raw_bytes.decode("ascii").splitlines()
    except UnicodeDecodeError as error:
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"Guest MANIFEST.sha256 is not ASCII: {error}.", recovery) from error
    entries = {}
    for line in lines:
        if not line.strip():
            continue
        m = re.fullmatch(r"([0-9a-f]{64})  (Image|root\.raw)", line)
        if m is None or m.group(2) in entries:
            raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Malformed guest MANIFEST.sha256 entry.", recovery)
        entries[m.group(2)] = m.group(1)
    if set(entries) != {"Image", "root.raw"}:
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Guest MANIFEST.sha256 must pin both Image and root.raw.", recovery)
    return entries


def verify_vm_closure(closure_dir, *, expected_image_id=None, expected_manifest_sha256=None, keep_fds=False, recovery=None):
    """Verify the extracted direct-QEMU VM closure and its SHA-256 digests."""
    root = _canonical_path(closure_dir, "VM closure directory", recovery, code="DESK_IMAGE_UNVERIFIED")
    manifest_p, manifest_raw, manifest_sha, _, _ = _open_verified_file(
        root / CLOSURE_MANIFEST_LEAF,
        "VM closure manifest",
        recovery,
        max_bytes=4 * MIB,
        code="DESK_IMAGE_UNVERIFIED",
    )
    if expected_manifest_sha256 is not None and manifest_sha != expected_manifest_sha256:
        raise LaunchRefusal(
            "DESK_IMAGE_UNVERIFIED",
            f"VM closure manifest digest {manifest_sha} differs from pinned {expected_manifest_sha256}.",
            recovery,
        )
    try:
        doc = decode(manifest_raw)
    except ValueError as error:
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"VM closure manifest JSON invalid: {error}.", recovery) from error
    if (not isinstance(doc, dict)
            or doc.get("schema") != CLOSURE_SCHEMA
            or doc.get("arch") != "aarch64"
            or doc.get("image_name") != IMAGE_NAME
            or not isinstance(doc.get("files"), dict)):
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"Invalid VM closure manifest at {manifest_p}.", recovery)
    image_id = doc.get("image_id")
    m_img = IMAGE_ID_RE.fullmatch(image_id) if isinstance(image_id, str) else None
    if m_img is None or doc.get("image_sha256") != m_img.group(1):
        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "VM closure manifest image_id is invalid.", recovery)
    if expected_image_id is not None and image_id != expected_image_id:
        raise LaunchRefusal(
            "DESK_IMAGE_UNVERIFIED",
            f"VM closure image_id ({image_id}) differs from expected ({expected_image_id}).",
            recovery,
        )

    files_map = doc["files"]
    required_rels = (
        "guest/Image",
        "guest/root.raw",
        "guest/MANIFEST.sha256",
        "qemu/bin/qemu-system-aarch64",
        "qemu/lib/ld-linux-aarch64.so.1",
        "bin/srf-vm-entry",
        "bin/srf-identity-surface",
        "bin/srf-identity-admin",
    )
    for rel in required_rels:
        if not SHA256_RE.fullmatch(str(files_map.get(rel, ""))):
            raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"VM closure missing required artifact pin {rel}.", recovery)

    retained_fds = {}
    try:
        def _pin_dict(p_obj, sha_hex, dev_ino, sz):
            return {
                "path": str(p_obj),
                "sha256": sha_hex,
                "device": str(dev_ino[0]),
                "inode": str(dev_ino[1]),
                "size_bytes": int(sz),
            }

        g_man_p, g_man_raw, g_man_sha, _, g_man_id = _open_verified_file(
            root / "guest/MANIFEST.sha256", "guest MANIFEST.sha256", recovery, max_bytes=65536, code="DESK_IMAGE_UNVERIFIED"
        )
        if g_man_sha != files_map["guest/MANIFEST.sha256"]:
            raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "guest/MANIFEST.sha256 digest mismatch.", recovery)
        parsed_guest = _parse_guest_manifest_sha256(g_man_raw, recovery)
        if parsed_guest["Image"] != files_map["guest/Image"] or parsed_guest["root.raw"] != files_map["guest/root.raw"]:
            raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "guest/MANIFEST.sha256 disagrees with closure manifest.", recovery)

        k_p, _, k_sha, _, k_id = _open_verified_file(
            root / "guest/Image", "guest kernel Image", recovery, max_bytes=256 * MIB, code="DESK_IMAGE_UNVERIFIED"
        )
        if k_sha != parsed_guest["Image"]:
            raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "guest/Image digest mismatch against MANIFEST.sha256.", recovery)

        # Verify root.raw size/inode/stat and digest against MANIFEST.sha256 (streaming for 3.2 GiB image).
        r_p, _, r_sha, _, r_id = _open_verified_file(
            root / "guest/root.raw", "guest root.raw", recovery, max_bytes=8 * GIB, code="DESK_IMAGE_UNVERIFIED"
        )
        if r_sha != parsed_guest["root.raw"]:
            raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "guest/root.raw digest mismatch against MANIFEST.sha256.", recovery)

        guest_files = {
            "Image": _pin_dict(k_p, k_sha, k_id, k_p.lstat().st_size),
            "root.raw": _pin_dict(r_p, r_sha, r_id, r_p.lstat().st_size),
            "MANIFEST.sha256": _pin_dict(g_man_p, g_man_sha, g_man_id, len(g_man_raw)),
        }

        exec_roles = {
            "qemu_binary": ("qemu/bin/qemu-system-aarch64", True),
            "qemu_loader": ("qemu/lib/ld-linux-aarch64.so.1", True),
            "srf_vm_entry": ("bin/srf-vm-entry", True),
            "srf_identity_surface": ("bin/srf-identity-surface", True),
            "srf_identity_admin": ("bin/srf-identity-admin", True),
        }
        resolved_paths = {}
        exec_identities = {}
        for role_key, (rel_path, is_exec) in exec_roles.items():
            p_res, _, sha_actual, fd_k, e_id = _open_verified_file(
                root / rel_path,
                rel_path,
                recovery,
                executable=is_exec,
                max_bytes=128 * MIB,
                keep_fd=keep_fds,
                code="DESK_RUNTIME_UNVERIFIED" if role_key.startswith("srf_") else "DESK_IMAGE_UNVERIFIED",
            )
            retained_fds[role_key] = fd_k
            if sha_actual != files_map[rel_path]:
                err_code = "DESK_RUNTIME_UNVERIFIED" if role_key.startswith("srf_") else "DESK_IMAGE_UNVERIFIED"
                raise LaunchRefusal(err_code, f"Closure executable {rel_path} digest mismatch.", recovery)
            resolved_paths[role_key] = p_res
            exec_identities[role_key] = _pin_dict(p_res, sha_actual, e_id, p_res.lstat().st_size)

        lib_items = {}
        data_items = {}
        for rel_path, expected_sha in sorted(files_map.items()):
            if not SHA256_RE.fullmatch(str(expected_sha)):
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"Invalid sha256 for {rel_path} in closure manifest.", recovery)
            if rel_path.startswith("qemu/lib/"):
                _, _, got_sha, _, _ = _open_verified_file(
                    root / rel_path, rel_path, recovery, max_bytes=128 * MIB, code="DESK_IMAGE_UNVERIFIED"
                )
                if got_sha != expected_sha:
                    raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"QEMU library {rel_path} digest mismatch.", recovery)
                lib_items[rel_path] = got_sha
            elif rel_path.startswith("qemu/share/"):
                _, _, got_sha, _, _ = _open_verified_file(
                    root / rel_path, rel_path, recovery, max_bytes=64 * MIB, code="DESK_IMAGE_UNVERIFIED"
                )
                if got_sha != expected_sha:
                    raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"QEMU data file {rel_path} digest mismatch.", recovery)
                data_items[rel_path] = got_sha

        out = {
            "closure_root": root,
            "manifest_sha256": manifest_sha,
            "image_id": image_id,
            "image_sha256": m_img.group(1),
            "guest_dir": root / "guest",
            "guest_digests": {
                "Image": parsed_guest["Image"],
                "root.raw": parsed_guest["root.raw"],
                "MANIFEST.sha256": g_man_sha,
            },
            "guest_files": guest_files,
            "exec_identities": exec_identities,
            "qemu_lib_dir": root / "qemu/lib",
            "qemu_data_dir": root / "qemu/share/qemu",
            "qemu_libs_sha256": digest(lib_items),
            "qemu_data_sha256": digest(data_items),
            "files": dict(files_map),
            "paths": resolved_paths,
            "open_fds": dict(retained_fds),
        }
        retained_fds.clear()
        return out
    finally:
        for fd_c in retained_fds.values():
            if isinstance(fd_c, int) and fd_c >= 0:
                try:
                    os.close(fd_c)
                except OSError:
                    pass


def _build_opensuperficies_binaries(opensuperficies_root, go_path, out_bin_dir, recovery):
    go_cand = Path(go_path) if (go_path and Path(go_path).is_file()) else Path(shutil.which("go") or "/usr/local/go/bin/go")
    if not go_cand.is_file():
        raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"Go compiler unavailable at {go_cand}.", recovery)
    src_root = _canonical_path(opensuperficies_root, "OpenSuperficies source tree", recovery)
    out_bin_dir = Path(out_bin_dir)
    out_bin_dir.mkdir(parents=True, mode=0o755, exist_ok=True)
    build_env = {
        "PATH": f"{go_cand.parent}:/usr/bin:/bin",
        "HOME": str(_USER_HOME),
        "CGO_ENABLED": "0",
        "GOOS": "linux",
        "GOARCH": "arm64",
        "GOPROXY": "off",
        "GOSUMDB": "off",
        "GOTOOLCHAIN": "local",
    }
    for env_k in ("GOCACHE", "GOMODCACHE"):
        if os.environ.get(env_k):
            build_env[env_k] = os.environ[env_k]
    built = {}
    for name in ("srf-vm-entry", "srf-identity-surface", "srf-identity-admin"):
        dest = out_bin_dir / name
        res = subprocess.run(
            [str(go_cand), "build", "-trimpath", "-buildvcs=false", "-ldflags=-buildid=", "-o", str(dest), f"./cmd/{name}"],
            cwd=str(src_root),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            env=build_env,
        )
        if res.returncode != 0:
            raise LaunchRefusal(
                "DESK_RUNTIME_UNVERIFIED",
                f"Failed to build {name} during closure enrollment (rc={res.returncode}).",
                recovery,
            )
        os.chmod(dest, 0o755)
        built[f"bin/{name}"] = hash_bytes(dest.read_bytes())
    return built


def extract_vm_closure(
    closure_dir,
    *,
    image_ref=IMAGE_NAME,
    docker_path=Path("/usr/bin/docker"),
    go_path=Path("/usr/local/go/bin/go"),
    opensuperficies_root=DEFAULT_OPENSUPERFICIES_ROOT,
    docker_inspect=None,
    recovery=None,
):
    """Extract and digest-verify the direct-QEMU closure from the enrolled VM image with zero container births."""
    closure_dir = Path(closure_dir)
    closure_dir.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    inspected = _default_docker_inspect(docker_path, image_ref, recovery) if docker_inspect is None else docker_inspect(image_ref)
    img_cfg = inspected.get("Config") if isinstance(inspected, dict) and isinstance(inspected.get("Config"), dict) else {}
    image_id = inspected.get("Id") if isinstance(inspected, dict) else None
    m_img = IMAGE_ID_RE.fullmatch(image_id) if isinstance(image_id, str) else None
    if (m_img is None
            or inspected.get("Os") != "linux"
            or inspected.get("Architecture") != "arm64"
            or img_cfg.get("Entrypoint") != [ENTRYPOINT_IN_IMAGE]
            or img_cfg.get("User") != "10001:10001"):
        raise LaunchRefusal(
            "DESK_IMAGE_UNVERIFIED",
            f"Enrolled image {image_ref} ({image_id}) failed linux/arm64 entrypoint or user verification.",
            recovery,
        )
    image_hex = m_img.group(1)

    with _exclusive_file_lock(closure_dir.parent / f".{closure_dir.name}.extract.lock"):
        # If an intact closure already exists for this exact image_id, refresh Go binaries & re-verify!
        if (closure_dir / CLOSURE_MANIFEST_LEAF).is_file():
            try:
                existing_doc = read_record(closure_dir / CLOSURE_MANIFEST_LEAF)
                if existing_doc.get("image_id") == image_id:
                    rebuilt = _build_opensuperficies_binaries(opensuperficies_root, go_path, closure_dir / "bin", recovery)
                    if any(existing_doc.get("files", {}).get(k) != v for k, v in rebuilt.items()):
                        existing_doc["files"].update(rebuilt)
                        write_record(closure_dir / CLOSURE_MANIFEST_LEAF, existing_doc, replace=True)
                    return verify_vm_closure(closure_dir, expected_image_id=image_id, recovery=recovery)
            except (OSError, ValueError, LaunchRefusal):
                pass

        stage_dir = Path(tempfile.mkdtemp(prefix=f".stage-{closure_dir.name}-", dir=str(closure_dir.parent)))
        try:
            os.chmod(stage_dir, 0o755)
            for sub in ("guest", "qemu/bin", "qemu/lib/qemu", "qemu/share/qemu", "bin"):
                (stage_dir / sub).mkdir(parents=True, mode=0o755, exist_ok=True)

            # Stream `docker image save <image_id>`: save metadata & small libs/roms in memory, stream large guest files to disk!
            small_entries = {}
            symlinks = {}
            layer_blobs = {}
            manifest_obj = None

            proc = subprocess.Popen(
                [str(docker_path), "image", "save", image_id],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env={"PATH": "/usr/bin:/bin"},
            )
            try:
                with tarfile.open(fileobj=proc.stdout, mode="r|*") as outer:
                    for member in outer:
                        if member.name == "manifest.json":
                            fobj = outer.extractfile(member)
                            if fobj is not None:
                                manifest_obj = decode(_read_stream_bounded(fobj, MIB, "Image archive manifest.json", recovery))
                        elif member.isfile() and (
                            member.name.endswith(".tar")
                            or "/layer.tar" in member.name
                            or member.name.startswith("blobs/sha256/")
                        ):
                            if len(layer_blobs) >= 32:
                                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Image archive exceeded layer count bound.", recovery)
                            fobj = outer.extractfile(member)
                            if fobj is None:
                                continue
                            blob_tmp = stage_dir / f".layer-{len(layer_blobs)}.tar"
                            with open(blob_tmp, "wb") as out_b:
                                _copy_stream_bounded(fobj, out_b, 8 * GIB, "Image archive layer tar", recovery)
                            layer_blobs[member.name] = blob_tmp
                _ = _read_stream_bounded(proc.stderr, 65536, "Docker save stderr", recovery)
                rc = proc.wait(timeout=30)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

            if rc != 0 or not isinstance(manifest_obj, list) or not manifest_obj:
                raise LaunchRefusal(
                    "DESK_IMAGE_UNVERIFIED",
                    f"Docker image archive export failed during enrollment (rc={rc}).",
                    recovery,
                )

            wanted_prefixes = (
                "usr/local/share/srf-vm/",
                "usr/bin/qemu-system-aarch64",
                "lib/ld-linux-aarch64.so.1",
                "usr/lib/ld-linux-aarch64.so.1",
                "lib/aarch64-linux-gnu/",
                "usr/lib/aarch64-linux-gnu/",
                "usr/share/qemu/",
                "usr/share/seabios/",
                "usr/share/ipxe/qemu/",
                "usr/share/AAVMF/",
            )

            guest_disk_paths = {
                "usr/local/share/srf-vm/Image": (stage_dir / "guest/Image", 256 * MIB),
                "usr/local/share/srf-vm/root.raw": (stage_dir / "guest/root.raw", 8 * GIB),
                "usr/local/share/srf-vm/MANIFEST.sha256": (stage_dir / "guest/MANIFEST.sha256", 65536),
            }
            small_total_bytes = 0

            for layer_rel in manifest_obj[0].get("Layers", ()):
                blob_file = layer_blobs.get(layer_rel)
                if blob_file is None:
                    raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Missing referenced layer blob in image archive.", recovery)
                with tarfile.open(blob_file, mode="r:*") as ltar:
                    for tm in ltar:
                        norm = tm.name.lstrip("./").rstrip("/")
                        if not norm:
                            continue
                        parent_p, _, base_n = norm.rpartition("/")
                        if base_n == ".wh..wh..opq":
                            prefix_rm = (parent_p + "/") if parent_p else ""
                            for d_map in (small_entries, symlinks):
                                for k in [k for k in d_map if k.startswith(prefix_rm)]:
                                    del d_map[k]
                            continue
                        if base_n.startswith(".wh."):
                            target_rm = (f"{parent_p}/{base_n[4:]}" if parent_p else base_n[4:])
                            small_entries.pop(target_rm, None)
                            symlinks.pop(target_rm, None)
                            for k in [k for k in list(small_entries) if k.startswith(target_rm + "/")]:
                                del small_entries[k]
                            for k in [k for k in list(symlinks) if k.startswith(target_rm + "/")]:
                                del symlinks[k]
                            continue
                        if not norm.startswith(wanted_prefixes):
                            continue
                        if norm in guest_disk_paths and tm.isfile():
                            fobj = ltar.extractfile(tm)
                            if fobj is None:
                                continue
                            dest_g, max_g = guest_disk_paths[norm]
                            with open(dest_g, "wb") as gf:
                                _copy_stream_bounded(fobj, gf, max_g, "Guest closure artifact", recovery)
                            os.chmod(dest_g, 0o600)
                        elif tm.isfile():
                            if (
                                norm == "usr/bin/qemu-system-aarch64"
                                or ".so" in base_n
                                or norm.startswith(("usr/share/qemu/", "usr/share/seabios/", "usr/share/ipxe/qemu/", "usr/share/AAVMF/"))
                            ):
                                fobj = ltar.extractfile(tm)
                                if fobj is not None:
                                    entry_bytes = _read_stream_bounded(fobj, 64 * MIB, "Closure runtime file", recovery)
                                    small_total_bytes += len(entry_bytes)
                                    if small_total_bytes > 512 * MIB:
                                        raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Closure runtime archive exceeded 512 MiB bound.", recovery)
                                    small_entries[norm] = entry_bytes
                                    symlinks.pop(norm, None)
                        elif tm.issym() or tm.islnk():
                            if tm.islnk():
                                link_dest = tm.linkname.lstrip("./")
                            else:
                                joined = os.path.normpath(os.path.join("/", parent_p, tm.linkname)).lstrip("/")
                                link_dest = joined
                            symlinks[norm] = link_dest
                            small_entries.pop(norm, None)

            for blob_tmp in layer_blobs.values():
                blob_tmp.unlink(missing_ok=True)

            def _resolve_tar_bytes(path_key):
                cur = path_key
                for _ in range(16):
                    if cur in small_entries:
                        return small_entries[cur]
                    if cur in symlinks:
                        cand = symlinks[cur]
                        if cand not in small_entries and cand not in symlinks and cand.startswith("lib/"):
                            cand_usr = "usr/" + cand
                            if cand_usr in small_entries or cand_usr in symlinks:
                                cand = cand_usr
                        cur = cand
                        continue
                    if cur.startswith("lib/") and ("usr/" + cur) in small_entries:
                        return small_entries["usr/" + cur]
                    break
                return None

            files_manifest = {}
            for g_rel in ("guest/Image", "guest/root.raw", "guest/MANIFEST.sha256"):
                gp = stage_dir / g_rel
                if not gp.is_file():
                    raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"Enrolled VM image lacked {g_rel}.", recovery)
                _, _, g_sha, _, _ = _open_verified_file(gp, g_rel, recovery, max_bytes=8 * GIB, code="DESK_IMAGE_UNVERIFIED")
                files_manifest[g_rel] = g_sha

            parsed_g = _parse_guest_manifest_sha256((stage_dir / "guest/MANIFEST.sha256").read_bytes(), recovery)
            if parsed_g["Image"] != files_manifest["guest/Image"] or parsed_g["root.raw"] != files_manifest["guest/root.raw"]:
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Extracted guest artifacts failed MANIFEST.sha256 check.", recovery)

            qemu_bytes = _resolve_tar_bytes("usr/bin/qemu-system-aarch64")
            if not qemu_bytes:
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Enrolled VM image lacked /usr/bin/qemu-system-aarch64.", recovery)
            qbin_out = stage_dir / "qemu/bin/qemu-system-aarch64"
            qbin_out.write_bytes(qemu_bytes)
            os.chmod(qbin_out, 0o755)
            files_manifest["qemu/bin/qemu-system-aarch64"] = hash_bytes(qemu_bytes)

            all_lib_keys = {
                k for k in (*small_entries.keys(), *symlinks.keys())
                if k.startswith(("lib/aarch64-linux-gnu/", "usr/lib/aarch64-linux-gnu/"))
                or k in ("lib/ld-linux-aarch64.so.1", "usr/lib/ld-linux-aarch64.so.1")
            }
            for lib_key in sorted(all_lib_keys):
                if lib_key in ("lib/ld-linux-aarch64.so.1", "usr/lib/ld-linux-aarch64.so.1"):
                    rel_sub = "ld-linux-aarch64.so.1"
                elif lib_key.startswith("lib/aarch64-linux-gnu/"):
                    rel_sub = lib_key[len("lib/aarch64-linux-gnu/"):]
                else:
                    rel_sub = lib_key[len("usr/lib/aarch64-linux-gnu/"):]
                if not rel_sub or "/" in rel_sub and not rel_sub.startswith("qemu/"):
                    continue
                if ".so" not in Path(rel_sub).name:
                    continue
                resolved_b = _resolve_tar_bytes(lib_key)
                if resolved_b is None:
                    continue
                dest_lib = stage_dir / "qemu/lib" / rel_sub
                dest_lib.parent.mkdir(parents=True, mode=0o755, exist_ok=True)
                dest_lib.write_bytes(resolved_b)
                os.chmod(dest_lib, 0o755)
                files_manifest[f"qemu/lib/{rel_sub}"] = hash_bytes(resolved_b)

            if "qemu/lib/ld-linux-aarch64.so.1" not in files_manifest:
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Enrolled VM image lacked ld-linux-aarch64.so.1.", recovery)

            all_share_keys = {
                k for k in (*small_entries.keys(), *symlinks.keys())
                if k.startswith(("usr/share/qemu/", "usr/share/seabios/", "usr/share/ipxe/qemu/", "usr/share/AAVMF/"))
            }
            for sh_key in sorted(all_share_keys):
                for pref in ("usr/share/qemu/", "usr/share/seabios/", "usr/share/ipxe/qemu/", "usr/share/AAVMF/"):
                    if sh_key.startswith(pref):
                        leaf = sh_key[len(pref):]
                        break
                if not leaf or "/" in leaf:
                    continue
                resolved_b = _resolve_tar_bytes(sh_key)
                if resolved_b is None:
                    continue
                dest_sh = stage_dir / "qemu/share/qemu" / leaf
                dest_sh.write_bytes(resolved_b)
                os.chmod(dest_sh, 0o644)
                files_manifest[f"qemu/share/qemu/{leaf}"] = hash_bytes(resolved_b)

            built_bins = _build_opensuperficies_binaries(opensuperficies_root, go_path, stage_dir / "bin", recovery)
            files_manifest.update(built_bins)

            # Self-test extracted dynamic loader + library closure + qemu-system-aarch64 binary!
            ver_res = subprocess.run(
                [
                    str(stage_dir / "qemu/lib/ld-linux-aarch64.so.1"),
                    "--inhibit-cache",
                    "--library-path",
                    str(stage_dir / "qemu/lib"),
                    "--argv0",
                    "qemu-system-aarch64",
                    str(stage_dir / "qemu/bin/qemu-system-aarch64"),
                    "-L",
                    str(stage_dir / "qemu/share/qemu"),
                    "--version",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                env={"PATH": "/usr/bin:/bin"},
            )
            if ver_res.returncode != 0 or "QEMU emulator version" not in ver_res.stdout:
                raise LaunchRefusal(
                    "DESK_IMAGE_UNVERIFIED",
                    f"Extracted QEMU closure failed self-test (rc={ver_res.returncode}).",
                    recovery,
                )

            closure_doc = {
                "schema": CLOSURE_SCHEMA,
                "arch": "aarch64",
                "program_id": PROGRAM_ID,
                "image_name": IMAGE_NAME,
                "image_id": image_id,
                "image_sha256": image_hex,
                "guest_digests": {
                    "Image": files_manifest["guest/Image"],
                    "root.raw": files_manifest["guest/root.raw"],
                    "MANIFEST.sha256": files_manifest["guest/MANIFEST.sha256"],
                },
                "files": dict(sorted(files_manifest.items())),
            }
            write_record(stage_dir / CLOSURE_MANIFEST_LEAF, closure_doc, replace=True)

            if closure_dir.exists():
                shutil.rmtree(closure_dir)
            stage_dir.rename(closure_dir)
            sync_directory(closure_dir.parent)
        except BaseException:
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
            raise

        return verify_vm_closure(closure_dir, expected_image_id=image_id, recovery=recovery)


class ResolvedLaunchSpec:
    """Immutable verified direct-QEMU launch plan with retained O_CLOEXEC executable descriptors."""

    def __init__(
        self,
        *,
        runtime_closure,
        canonical_config,
        runtime_sha256,
        config_sha256,
        image_id,
        image_sha256,
        closure_info,
        executables,
        exec_identities,
        open_fds,
        kvm_device,
        guardian_limits,
        core_version,
        source_commit,
        contracts_dir,
    ):
        self.runtime_closure = runtime_closure
        self.canonical_config = canonical_config
        self.runtime_sha256 = runtime_sha256
        self.config_sha256 = config_sha256
        self.image_id = image_id
        self.image_sha256 = image_sha256
        self.closure_info = closure_info
        self.executables = executables
        self.exec_identities = exec_identities
        self.open_fds = open_fds
        self.kvm_device = kvm_device
        self.guardian_limits = guardian_limits
        self.core_version = core_version
        self.source_commit = source_commit
        self.contracts_dir = contracts_dir

    def close(self):
        for key, fd in list(self.open_fds.items()):
            if isinstance(fd, int) and fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            self.open_fds[key] = -1

    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc, _tb):
        self.close()
        return False

    def to_record(self):
        return {
            "runtime_sha256": self.runtime_sha256,
            "config_sha256": self.config_sha256,
            "image_id": self.image_id,
            "image_sha256": self.image_sha256,
            "runtime_closure": self.runtime_closure,
            "canonical_config": self.canonical_config,
        }

    def expand_attempt(self, *, attempt_id, slot_id, incarnation, scope_path, runtime_dir, attempt_dir, shm_dir, recovery=None):
        if not LEAF_RE.fullmatch(attempt_id) or not LEAF_RE.fullmatch(incarnation):
            raise LaunchRefusal("DESK_INVENTORY_INVALID", "Invalid attempt_id or incarnation token.", recovery)
        capsule_suffix = hashlib.sha256(f"{attempt_id}:{incarnation}".encode("ascii")).hexdigest()[:10]
        capsule_name = f"srf-vm-{capsule_suffix}"
        identity_id = f"mv-arm64-{capsule_suffix}"
        capsule_root = Path(runtime_dir).parent / f"c-{capsule_suffix}"
        store_root = capsule_root / "st"
        srf_state_dir = capsule_root / "v"
        vm_runtime_dir = capsule_root / "vmrt"
        payload_dir = store_root / "profiles" / identity_id
        host_view_dir = srf_state_dir / "view" / capsule_name / "s"
        overlay_path = f"{runtime_dir}/{OVERLAY_LEAF}"
        for check_p in (str(runtime_dir), str(capsule_root), str(vm_runtime_dir), str(payload_dir), str(host_view_dir), str(shm_dir)):
            if not SAFE_MOUNT_RE.fullmatch(check_p) or len(os.fsencode(check_p)) > 200:
                raise LaunchRefusal("DESK_INVENTORY_INVALID", f"Unsafe mount or socket path: {check_p}.", recovery)
        for sock_cand in (
            f"{runtime_dir}/{SOCKETS_SPEC['xpra']}",
            f"{host_view_dir}/xpra.sock",
            f"{vm_runtime_dir}/vm-agent.sock",
            f"{vm_runtime_dir}/control.sock",
            f"{capsule_root}/r/metaviewer/core.sock",
            f"{capsule_root}/ctl.sock",
        ):
            if len(os.fsencode(sock_cand)) > 104:
                raise LaunchRefusal("DESK_INVENTORY_INVALID", f"AF_UNIX socket path exceeds sun_path bound: {sock_cand}.", recovery)
        mapping = {
            "attempt_dir": str(attempt_dir),
            "attempt_id": attempt_id,
            "capsule_name": capsule_name,
            "capsule_root": str(capsule_root),
            "capsule_suffix": capsule_suffix,
            "closure_dir": str(self.closure_info["closure_root"]),
            "host_view_dir": str(host_view_dir),
            "identity_id": identity_id,
            "incarnation": incarnation,
            "launcher_path": str(self.executables["launcher"]),
            "overlay_path": overlay_path,
            "payload_dir": str(payload_dir),
            "runtime_dir": str(runtime_dir),
            "scope_path": str(scope_path),
            "shm_dir": str(shm_dir),
            "slot_id": str(slot_id),
            "srf_identity_admin_path": str(self.executables["srf_identity_admin"]),
            "srf_identity_surface_path": str(self.executables["srf_identity_surface"]),
            "srf_state_dir": str(srf_state_dir),
            "srf_vm_entry_path": str(self.executables["srf_vm_entry"]),
            "store_root": str(store_root),
            "vm_runtime_dir": str(vm_runtime_dir),
        }

        def sub(val):
            out = val
            for k, v in mapping.items():
                out = out.replace("{" + k + "}", v)
            return out

        return {
            **mapping,
            "custodian_argv": [sub(x) for x in self.canonical_config["custodian_argv_template"]],
            "xpra_relay_argv": [sub(x) for x in self.canonical_config["xpra_relay_argv_template"]],
            "identity_create_argv": [sub(x) for x in self.canonical_config["capsule_launch"]["identity_create_argv"]],
            "surface_start_argv": [sub(x) for x in self.canonical_config["capsule_launch"]["surface_start_argv"]],
            "native_entry_argv": [sub(x) for x in self.canonical_config["capsule_launch"]["native_entry_argv"]],
            "direct_qemu_argv": [sub(x) for x in self.canonical_config["capsule_launch"]["direct_qemu_argv"]],
        }


def resolve_launch_spec(
    profile,
    config=None,
    guardian_limits=None,
    *,
    verify_profile_pins=True,
    keep_fds=False,
    env=None,
    recovery=None,
):
    """Resolve and validate the complete direct-QEMU VM launch plan with zero container births."""
    env = LaunchEnv() if env is None else env
    if not isinstance(profile, dict) or profile.get("schema") != "vp.capsule_profile/v1":
        raise LaunchRefusal("DESK_PROFILE_INVALID", "A valid vp.capsule_profile/v1 object is required.", recovery)
    if (profile.get("profile_id") != PROGRAM_ID
            or profile.get("backend") != "qemu"
            or profile.get("class") != "desk"
            or profile.get("required_isolation") != "vm"
            or profile.get("trust_class") != "operator_owned"
            or profile.get("credential_free") is not True
            or profile.get("web_input") is not False
            or profile.get("untrusted_input") is not False
            or profile.get("speculative") is not False):
        raise LaunchRefusal("DESK_PROFILE_INVALID", "Profile does not match Tier-1 operator-owned notepad-vm desk rules.", recovery)

    net_policy = profile.get("network_policy")
    persistence = profile.get("persistence")
    resources = profile.get("resources")
    image_meta = profile.get("image")
    if (not isinstance(net_policy, dict) or net_policy.get("mode") != "none"
            or not isinstance(persistence, dict) or persistence.get("mode") != "ephemeral"
            or persistence.get("fork") is not False or persistence.get("export") is not False
            or not isinstance(resources, dict) or not isinstance(image_meta, dict)):
        raise LaunchRefusal("DESK_PROFILE_INVALID", "Profile network, persistence, resources or image block is invalid.", recovery)

    vcpu = resources.get("vcpu")
    guest_mem_mib = resources.get("guest_memory_mib", 6144)
    mem_max_bytes = resources.get("memory_max_bytes")
    swap_max_bytes = resources.get("swap_max_bytes")
    pids_max = resources.get("pids_max")
    disk_bytes = resources.get("disk_bytes")
    if (type(vcpu) is not int or not (1 <= vcpu <= 5)
            or type(guest_mem_mib) is not int or not (512 <= guest_mem_mib <= 7168)
            or type(mem_max_bytes) is not int or mem_max_bytes < guest_mem_mib * MIB
            or type(swap_max_bytes) is not int or swap_max_bytes != 0
            or type(pids_max) is not int or pids_max < 1
            or type(disk_bytes) is not int or disk_bytes % MIB != 0
            or not (64 <= disk_bytes // MIB <= 4096)):
        raise LaunchRefusal("DESK_PROFILE_INVALID", "Profile VM resource bounds are invalid for QEMU notepad-vm.", recovery)

    if image_meta.get("name") != IMAGE_NAME:
        raise LaunchRefusal("DESK_PROFILE_INVALID", f"Profile image name must be {IMAGE_NAME}.", recovery)

    extra_devices = (config or {}).get("extra_devices") if isinstance(config, dict) else None
    if extra_devices:
        raise LaunchRefusal("DESK_KVM_UNAVAILABLE", "Undeclared host devices are forbidden for Tier-1 QEMU desks.", recovery)

    if guardian_limits is None and isinstance(config, dict) and isinstance(config.get("guardian"), dict):
        _, g_raw, _, _, _ = _open_verified_file(
            config["guardian"].get("path"),
            "guardian policy",
            recovery,
            private=True,
            max_bytes=MIB,
            code="DESK_GUARDIAN_POLICY_MISMATCH",
        )
        try:
            guardian_obj, _ = parse_guardian_policy(g_raw, recovery=recovery)
        except GuardianPolicyMismatch as error:
            raise LaunchRefusal("DESK_GUARDIAN_POLICY_MISMATCH", error.reason, recovery) from error
        guardian_limits = parse_desk_guardian(guardian_obj)
    elif guardian_limits is not None:
        guardian_limits = parse_desk_guardian(guardian_limits)

    if (guardian_limits is None
            or guardian_limits["memory_swap_max"] != 0
            or guardian_limits["memory_max"] < mem_max_bytes
            or guardian_limits["pids_max"] < pids_max
            or guardian_limits["cpu_quota_us"] < vcpu * guardian_limits["cpu_period_us"]):
        raise LaunchRefusal(
            "DESK_GUARDIAN_POLICY_MISMATCH",
            "Explicit verified guardian policy limits are required and must cover the notepad-vm desk profile.",
            recovery,
        )

    open_fds = {}
    try:
        _, setup_bytes, _, _, _ = _open_verified_file(env.setup_path, "ARM64 setup registry", recovery, private=True, max_bytes=MIB)
        try:
            setup_doc = decode(setup_bytes)
        except ValueError as error:
            raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"ARM64 setup registry is invalid JSON: {error}.", recovery) from error
        if not isinstance(setup_doc, dict) or setup_doc.get("schema") != "metaviewer-arm64-setup/v1":
            raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "ARM64 setup registry schema mismatch.", recovery)

        py_entry = setup_doc.get("python")
        if not isinstance(py_entry, dict) or not SHA256_RE.fullmatch(str(py_entry.get("sha256", ""))):
            raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "setup.json lacks a pinned Python interpreter.", recovery)
        py_p, _, py_sha, py_fd, py_id = _open_verified_file(
            py_entry.get("path"), "Python interpreter", recovery, executable=True, keep_fd=keep_fds
        )
        open_fds["python"] = py_fd
        if py_sha != py_entry["sha256"]:
            raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "Python interpreter bytes differ from setup.json pin.", recovery)

        pkg_block = setup_doc.get("package")
        source_commit = setup_doc.get("source_commit")
        source_root_raw = setup_doc.get("source_root")
        if env.core_bin_path is not None and env.daemon_adapter_bin_path is not None:
            core_cand = env.core_bin_path
            adap_cand = env.daemon_adapter_bin_path
            ver_cand = Path(source_root_raw) / "VERSION" if isinstance(source_root_raw, str) else (_REPO_ROOT / "VERSION")
            if not ver_cand.exists():
                ver_cand = _REPO_ROOT / "VERSION"
        else:
            if not isinstance(pkg_block, dict) or not isinstance(pkg_block.get("app"), dict) or not isinstance(pkg_block["app"].get("path"), str):
                raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "setup.json lacks package.app.path for Core receiver resolution.", recovery)
            pkg_dir = _canonical_path(Path(pkg_block["app"]["path"]).parent, "MetaViewer package root", recovery)
            core_cand = pkg_dir / "resources" / "bin" / "metaviewer-core"
            adap_cand = pkg_dir / "resources" / "bin" / "mv-daemon-adapter"
            ver_cand = (Path(source_root_raw) / "VERSION") if isinstance(source_root_raw, str) else (_REPO_ROOT / "VERSION")
        if not isinstance(source_commit, str) or not re.fullmatch(r"[0-9a-f]{40}", source_commit):
            source_commit = "0" * 40

        core_p, _, core_sha, core_fd, core_id = _open_verified_file(core_cand, "metaviewer-core receiver", recovery, executable=True, keep_fd=keep_fds)
        open_fds["metaviewer_core"] = core_fd
        adap_p, _, adap_sha, adap_fd, adap_id = _open_verified_file(adap_cand, "mv-daemon-adapter runtime", recovery, executable=True, keep_fd=keep_fds)
        open_fds["mv_daemon_adapter"] = adap_fd
        _, ver_bytes, _, _, _ = _open_verified_file(ver_cand, "package VERSION", recovery, max_bytes=4096)
        core_version = ver_bytes.decode("utf-8").strip()
        if not core_version:
            raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "Empty package VERSION for metaviewer-core.", recovery)

        contracts_p = _canonical_path(env.contracts_dir, "contracts/v0.2 directory", recovery)
        if not contracts_p.is_dir():
            raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"contracts/v0.2 directory missing at {contracts_p}.", recovery)

        launcher_p, launcher_raw, launcher_sha, _, launcher_id = _open_verified_file(env.launcher_path, "desk launch adapter", recovery, max_bytes=4 * MIB)
        qemu_img_p, _, qemu_img_sha, qimg_fd, qimg_id = _open_verified_file(env.qemu_img_path, "qemu-img helper", recovery, executable=True, keep_fd=keep_fds)
        open_fds["qemu_img"] = qimg_fd
        mke2fs_p, _, mke2fs_sha, mke_fd, mke_id = _open_verified_file(env.mke2fs_path, "mke2fs helper", recovery, executable=True, keep_fd=keep_fds)
        open_fds["mke2fs"] = mke_fd
        xpra_p, _, xpra_sha, xpra_fd, xpra_id = _open_verified_file(env.xpra_path, "xpra executable", recovery, executable=True, keep_fd=keep_fds)
        open_fds["xpra"] = xpra_fd

        # Inside an unprivileged user namespace (test fixture), /dev/kvm is owned by nogroup; check_rw is enforced unless synthetic/userns test.
        check_kvm_rw = os.getuid() != 0 or Path("/proc/self/uid_map").read_text(encoding="ascii").split()[1] == "0"
        kvm_info = _verify_kvm_device(env.kvm_path, recovery, check_rw=check_kvm_rw)

        setup_closure_meta = setup_doc.get("vm_closure")
        inspector = env.docker_inspect
        if inspector is not None:
            if isinstance(setup_closure_meta, dict):
                vm_image_id = setup_doc.get("vm_image")
                match_img = IMAGE_ID_RE.fullmatch(vm_image_id) if isinstance(vm_image_id, str) else None
                if match_img is None:
                    raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "setup.json vm_image must be a sha256:<64hex> image ID.", recovery)
                inspected = inspector(vm_image_id)
            else:
                inspected = inspector(IMAGE_NAME)
                vm_image_id = inspected.get("Id") if isinstance(inspected, dict) else None
                match_img = IMAGE_ID_RE.fullmatch(vm_image_id) if isinstance(vm_image_id, str) else None
                if match_img is None:
                    raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"Inspected {IMAGE_NAME} lacked sha256:<64hex> Id.", recovery)
            if not isinstance(inspected, dict):
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "Image inspection callback returned a non-object.", recovery)
            img_cfg = inspected.get("Config") if isinstance(inspected.get("Config"), dict) else {}
            if (inspected.get("Id") != vm_image_id
                    or inspected.get("Os") != "linux"
                    or inspected.get("Architecture") != "arm64"
                    or img_cfg.get("Entrypoint") != [ENTRYPOINT_IN_IMAGE]
                    or img_cfg.get("User") != "10001:10001"):
                raise LaunchRefusal(
                    "DESK_IMAGE_UNVERIFIED",
                    f"Enrolled VM image {vm_image_id} failed linux/arm64 entrypoint or user verification.",
                    recovery,
                )

        # Runtime/admission resolution NEVER calls Docker or Go build: verify the signed/pinned local closure directly.
        if env.closure_dir is not None:
            expected_id = setup_doc.get("vm_image") if isinstance(setup_closure_meta, dict) else None
            if expected_id is not None and not IMAGE_ID_RE.fullmatch(str(expected_id)):
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "setup.json vm_image must be a sha256:<64hex> image ID.", recovery)
            closure_info = verify_vm_closure(env.closure_dir, expected_image_id=expected_id, keep_fds=keep_fds, recovery=recovery)
        elif isinstance(setup_closure_meta, dict):
            vm_image_id = setup_doc.get("vm_image")
            if not isinstance(vm_image_id, str) or IMAGE_ID_RE.fullmatch(vm_image_id) is None:
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "setup.json vm_image must be a sha256:<64hex> image ID.", recovery)
            c_path = setup_closure_meta.get("path")
            c_sha = setup_closure_meta.get("manifest_sha256")
            if not isinstance(c_path, str) or not SHA256_RE.fullmatch(str(c_sha or "")):
                raise LaunchRefusal("DESK_IMAGE_UNVERIFIED", "setup.json vm_closure must pin path and 64-hex manifest_sha256.", recovery)
            closure_info = verify_vm_closure(
                c_path, expected_image_id=vm_image_id, expected_manifest_sha256=c_sha, keep_fds=keep_fds, recovery=recovery
            )
        else:
            env_closure = os.environ.get("VP_QEMU_CLOSURE_DIR")
            if env_closure:
                cand_closure = Path(env_closure)
                expected_id = None
            elif verify_profile_pins and SHA256_RE.fullmatch(str(image_meta.get("image_sha256", ""))):
                img_hex_pin = str(image_meta["image_sha256"])
                cand_closure = DEFAULT_CLOSURE_CACHE_ROOT / img_hex_pin[:16]
                expected_id = f"sha256:{img_hex_pin}"
            else:
                candidates = (
                    sorted(
                        p for p in DEFAULT_CLOSURE_CACHE_ROOT.iterdir()
                        if p.is_dir() and not p.name.startswith(".") and (p / CLOSURE_MANIFEST_LEAF).is_file()
                    )
                    if DEFAULT_CLOSURE_CACHE_ROOT.is_dir()
                    else []
                )
                if len(candidates) != 1:
                    raise LaunchRefusal(
                        "DESK_IMAGE_UNVERIFIED",
                        "No unique verified local VM closure is enrolled; run --extract-closure during enrollment.",
                        recovery,
                    )
                cand_closure = candidates[0]
                expected_id = None
            if not cand_closure.is_dir():
                raise LaunchRefusal(
                    "DESK_IMAGE_UNVERIFIED",
                    "Local VM closure directory is absent; run --extract-closure during enrollment.",
                    recovery,
                )
            closure_info = verify_vm_closure(cand_closure, expected_image_id=expected_id, keep_fds=keep_fds, recovery=recovery)

        vm_image_id = closure_info["image_id"]
        image_hex = closure_info["image_sha256"]
        if verify_profile_pins:
            profile_img_hex = image_meta.get("image_sha256")
            if profile_img_hex != image_hex:
                raise LaunchRefusal(
                    "DESK_IMAGE_UNVERIFIED",
                    f"Profile image_sha256 ({profile_img_hex}) differs from enrolled vm_image ({image_hex}).",
                    recovery,
                )

        for k_fd, v_fd in closure_info["open_fds"].items():
            open_fds[k_fd] = v_fd
        closure_info["open_fds"].clear()

        # Verify native helper pins in setup.json when setup.json declares vm_closure (or explicit fixture);
        # otherwise use the closure's verified direct-QEMU native binaries.
        native_block = setup_doc.get("native")
        if not isinstance(native_block, dict):
            raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "ARM64 setup registry lacks native bridge helpers.", recovery)

        def _make_exec_id(p_obj, sha_hex, dev_ino, fd_opt=-1, known_len=None):
            sz = (
                int(known_len)
                if known_len is not None
                else (os.fstat(fd_opt).st_size if (isinstance(fd_opt, int) and fd_opt >= 0) else p_obj.lstat().st_size)
            )
            return {
                "path": str(p_obj),
                "sha256": sha_hex,
                "device": str(dev_ino[0]),
                "inode": str(dev_ino[1]),
                "size_bytes": int(sz),
            }

        resolved_exec_identities = dict(closure_info["exec_identities"])
        resolved_exec_identities.update({
            "launcher": _make_exec_id(launcher_p, launcher_sha, launcher_id, -1, len(launcher_raw)),
            "metaviewer_core": _make_exec_id(core_p, core_sha, core_id, core_fd),
            "mke2fs": _make_exec_id(mke2fs_p, mke2fs_sha, mke_id, mke_fd),
            "mv_daemon_adapter": _make_exec_id(adap_p, adap_sha, adap_id, adap_fd),
            "python": _make_exec_id(py_p, py_sha, py_id, py_fd),
            "qemu_img": _make_exec_id(qemu_img_p, qemu_img_sha, qimg_id, qimg_fd),
            "xpra": _make_exec_id(xpra_p, xpra_sha, xpra_id, xpra_fd),
        })

        native_pins = {}
        native_paths = {}
        if isinstance(setup_closure_meta, dict) or inspector is not None:
            for helper_key, role_key in (("srf-identity-admin", "srf_identity_admin"), ("srf-identity-surface", "srf_identity_surface")):
                entry = native_block.get(helper_key)
                if not isinstance(entry, dict) or not SHA256_RE.fullmatch(str(entry.get("sha256", ""))):
                    raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"Missing native helper pin {helper_key} in setup.json.", recovery)
                if isinstance(open_fds.get(role_key), int) and open_fds[role_key] >= 0:
                    os.close(open_fds[role_key])
                    open_fds[role_key] = -1
                resolved_p, _, actual_sha, h_fd, h_id = _open_verified_file(
                    entry.get("path"), helper_key, recovery, executable=True, keep_fd=keep_fds
                )
                open_fds[role_key] = h_fd
                if actual_sha != entry["sha256"]:
                    raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"Native helper {helper_key} bytes differ from setup.json pin.", recovery)
                native_pins[role_key] = {"relative": f"native/{helper_key}", "sha256": actual_sha}
                native_paths[role_key] = resolved_p
                resolved_exec_identities[role_key] = _make_exec_id(resolved_p, actual_sha, h_id, h_fd)
        else:
            for helper_key, role_key in (("srf-identity-admin", "srf_identity_admin"), ("srf-identity-surface", "srf_identity_surface")):
                sha_h = closure_info["files"][f"bin/{helper_key}"]
                native_pins[role_key] = {"relative": f"native/{helper_key}", "sha256": sha_h}
                native_paths[role_key] = closure_info["paths"][role_key]

        entry_sha = closure_info["files"]["bin/srf-vm-entry"]
        entry_path = closure_info["paths"]["srf_vm_entry"]
        qemu_bin_sha = closure_info["files"]["qemu/bin/qemu-system-aarch64"]
        qemu_loader_sha = closure_info["files"]["qemu/lib/ld-linux-aarch64.so.1"]

        executables = {
            "launcher": {"relative": "daemon-adapter/internal/headless/qemu_desk_launch.py", "sha256": launcher_sha},
            "metaviewer_core": {"relative": "resources/bin/metaviewer-core", "sha256": core_sha},
            "mke2fs": {"path": str(mke2fs_p), "sha256": mke2fs_sha},
            "mv_daemon_adapter": {"relative": "resources/bin/mv-daemon-adapter", "sha256": adap_sha},
            "python": {"path": str(py_p), "sha256": py_sha},
            "qemu_binary": {"relative": "closure/qemu/bin/qemu-system-aarch64", "sha256": qemu_bin_sha},
            "qemu_img": {"path": str(qemu_img_p), "sha256": qemu_img_sha},
            "qemu_loader": {"relative": "closure/qemu/lib/ld-linux-aarch64.so.1", "sha256": qemu_loader_sha},
            "srf_identity_admin": native_pins["srf_identity_admin"],
            "srf_identity_surface": native_pins["srf_identity_surface"],
            "srf_vm_entry": {"relative": "closure/bin/srf-vm-entry", "sha256": entry_sha},
            "xpra": {"path": str(xpra_p), "sha256": xpra_sha},
        }
        vm_guest_inputs = {
            "srf_vm_entry_sha256": entry_sha,
            "qemu_binary_sha256": qemu_bin_sha,
            "qemu_loader_sha256": qemu_loader_sha,
            "qemu_libs_sha256": closure_info["qemu_libs_sha256"],
            "qemu_data_sha256": closure_info["qemu_data_sha256"],
            "kernel_in_closure": {"relative": "closure/guest/Image", "sha256": closure_info["guest_digests"]["Image"]},
            "rootfs_in_closure": {"relative": "closure/guest/root.raw", "sha256": closure_info["guest_digests"]["root.raw"]},
            "manifest_in_closure": {"relative": "closure/guest/MANIFEST.sha256", "sha256": closure_info["guest_digests"]["MANIFEST.sha256"]},
        }
        resolved_exec_paths = {
            "launcher": launcher_p,
            "metaviewer_core": core_p,
            "mke2fs": mke2fs_p,
            "mv_daemon_adapter": adap_p,
            "python": py_p,
            "qemu_binary": closure_info["paths"]["qemu_binary"],
            "qemu_img": qemu_img_p,
            "qemu_loader": closure_info["paths"]["qemu_loader"],
            "srf_identity_admin": native_paths["srf_identity_admin"],
            "srf_identity_surface": native_paths["srf_identity_surface"],
            "srf_vm_entry": entry_path,
            "xpra": xpra_p,
        }
        runtime_closure = {
            "schema": "vp.qemu_desk_runtime_closure/v2",
            "arch": "aarch64",
            "program_id": PROGRAM_ID,
            "launch_mode": "direct_qemu_scoped_custodian",
            "executables": executables,
            "vm_guest_inputs": vm_guest_inputs,
        }
        runtime_sha256 = digest(runtime_closure)

        disk_mib = disk_bytes // MIB
        kvm_gid_str = str(kvm_info["gid"])
        tiles_json = '[{"id":"w1","x":0,"y":0,"w":1280,"h":900}]'

        custodian_argv_template = [
            str(py_p), "-I", "-B", "{launcher_path}", "--custodian-daemon", "{attempt_dir}",
        ]
        xpra_relay_argv_template = [
            str(py_p), "-I", "-B", "{launcher_path}", "--xpra-relay-daemon", "{attempt_dir}",
        ]
        identity_create_argv = [
            "{srf_identity_admin_path}", "create", "--store-root", "{store_root}",
            "--id", "{identity_id}", "--label", "ARM64 vm", "--browser", "program",
            "--domains", "notepad-vm.invalid",
        ]
        surface_start_argv = [
            "{srf_identity_surface_path}", "start", "--kind", "vm",
            "--identity", "{identity_id}", "--windows", "1", "--program", PROGRAM_ID,
            "--state-dir", "{srf_state_dir}",
        ]
        native_entry_argv = [
            "{srf_vm_entry_path}",
            "--native-vm-capsule", "{capsule_name}",
            "--resolved-plan", f"{{srf_state_dir}}/{DIRECT_VM_PLAN_LEAF}",
            "--scope", "{scope_path}",
            "--writable-disk", "{overlay_path}",
            "--profile-dir", "{payload_dir}",
            "--view-dir", "{host_view_dir}",
            "--kvm-gid", kvm_gid_str,
            "--env", f"SRF_PROGRAM={PROGRAM_ID}",
            "--env", "SRF_WINDOWS=1",
            "--env", f"SRF_TILES={tiles_json}",
            "--env", f"SRF_GUEST_CPUS={vcpu}",
            "--env", f"SRF_GUEST_MEM_MIB={guest_mem_mib}",
            "--env", f"SRF_PROFILE_DISK_MIB={disk_mib}",
            "--env", "NO_AT_BRIDGE=0",
        ]
        direct_qemu_argv = [
            "{closure_dir}/qemu/lib/ld-linux-aarch64.so.1",
            "--inhibit-cache",
            "--library-path", "{closure_dir}/qemu/lib",
            "--argv0", "qemu-system-aarch64",
            "{closure_dir}/qemu/bin/qemu-system-aarch64",
            "-machine", "virt-8.2,accel=kvm,gic-version=host",
            "-cpu", "host,pmu=off",
            "-smp", str(vcpu),
            "-m", str(guest_mem_mib),
            "-nodefaults",
            "-no-user-config",
            "-display", "none",
            "-monitor", "none",
            "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny",
            "-L", "{closure_dir}/qemu/share/qemu",
            "-kernel", "/proc/self/fd/5",
            "-append", KERNEL_CMDLINE,
            "-add-fd", "fd=6,set=1,opaque={overlay_path}",
            "-add-fd", "fd=7,set=1,opaque={overlay_path}",
            "-drive", "file=/dev/fdset/1,if=none,format=qcow2,id=profile",
            "-device", "virtio-blk-device,drive=profile",
            "-add-fd", "fd=8,set=2,opaque={closure_dir}/guest/root.raw",
            "-drive", "file=/dev/fdset/2,if=none,format=raw,readonly=on,id=root",
            "-device", "virtio-blk-device,drive=root",
            "-device", "virtio-serial-device",
            "-chardev", "socket,id=control,path={vm_runtime_dir}/control.sock,server=on,wait=off",
            "-device", "virtserialport,chardev=control,name=opensuperficies.control",
            "-chardev", "socket,id=agent,path={vm_runtime_dir}/agent.sock,server=on,wait=off",
            "-device", "virtserialport,chardev=agent,name=opensuperficies.agent",
            "-chardev", "socket,id=view,path={vm_runtime_dir}/view.sock,server=on,wait=off",
            "-device", "virtserialport,chardev=view,name=opensuperficies.view",
        ]

        canonical_config = {
            "schema": "vp.qemu_desk_launch_config/v2",
            "program_id": PROGRAM_ID,
            "backend": "qemu",
            "launch_mode": "direct_qemu_scoped_custodian",
            "docker_births": 0,
            "class": "desk",
            "required_isolation": "vm",
            "network_mode": "none",
            "source_image_name": IMAGE_NAME,
            "interpreter": str(py_p),
            "machine": {
                "arch": "aarch64",
                "type": "virt-8.2",
                "accel": "kvm",
                "gic_version": "host",
                "cpu": "host,pmu=off",
                "vcpu": vcpu,
                "guest_memory_mib": guest_mem_mib,
                "kernel_in_closure": "{closure_dir}/guest/Image",
                "kernel_cmdline": KERNEL_CMDLINE,
                "base_rootfs_in_closure": "{closure_dir}/guest/root.raw",
                "base_rootfs_readonly": True,
                "guest_manifest_in_closure": "{closure_dir}/guest/MANIFEST.sha256",
            },
            "private_overlay": {
                "path_template": "{overlay_path}",
                "leaf_name": OVERLAY_LEAF,
                "format": "qcow2",
                "size_bytes": disk_bytes,
                "exclusive_per_attempt": True,
                "open_flags": ["O_RDWR", "O_CREAT", "O_EXCL", "O_NOFOLLOW", "O_CLOEXEC"],
                "mode_octal": "0600",
                "filesystem_label": "srf-profile",
                "qualified_by": "qemu-img check -f qcow2 + opened-fd (st_dev, st_ino, header_sha256)",
            },
            "transport": {
                "guest_endpoint": GUEST_XPRA_ENDPOINT,
                "capsule_mount_target": CAPSULE_VIEW_MOUNT,
                "capsule_endpoint": CAPSULE_XPRA_ENDPOINT,
                "host_view_socket_template": "{host_view_dir}/xpra.sock",
                "host_view_dir_mode_octal": "0700",
                "runtime_xpra_endpoint": f"{{runtime_dir}}/{SOCKETS_SPEC['xpra']}",
                "sockets": SOCKETS_SPEC,
                "socket_owners": {
                    "control": "supervisor",
                    "guest_ready": "supervisor",
                    "xpra": "helper",
                    "helper.sock": "helper",
                },
                "xpra_executable": str(xpra_p),
                "bridge_helpers": {
                    "srf_identity_admin": native_pins["srf_identity_admin"],
                    "srf_identity_surface": native_pins["srf_identity_surface"],
                    "srf_vm_entry": {"relative": "closure/bin/srf-vm-entry", "sha256": entry_sha},
                },
                "readiness_probe": "native_xpra_bencode_hello_and_clean_disconnect",
                "agent_route": "metaviewer_core_receiver_lease_epoch_focus_option_a",
                "host_display_exposed": False,
                "public_listener": False,
                "direct_agent_socket": False,
            },
            "privileges": {
                "auth_mode": "same_user",
                "tier": 1,
                "use_sudo": False,
                "use_docker": False,
                "use_jailer": False,
                "custody": "option_a_clone3_into_cgroup_subreaper_pidfd_fexecve",
            },
            "devices": [{"path": kvm_info["path"], "mode": "rw", "kvm_gid": kvm_info["gid"]}],
            "limits": {
                "cpuset_cpus": ALLOWED_CPU_SPEC,
                "memory_high_bytes": guardian_limits["memory_high"],
                "memory_max_bytes": guardian_limits["memory_max"],
                "memory_swap_max_bytes": 0,
                "cpu_quota_us": guardian_limits["cpu_quota_us"],
                "cpu_period_us": guardian_limits["cpu_period_us"],
                "pids_max": guardian_limits["pids_max"],
                "guest_pids_max": pids_max,
                "post_reservation_mem_available_floor_bytes": MEM_AVAILABLE_FLOOR_BYTES,
            },
            "custodian_argv_template": custodian_argv_template,
            "xpra_relay_argv_template": xpra_relay_argv_template,
            "capsule_launch": {
                "identity_create_argv": identity_create_argv,
                "surface_start_argv": surface_start_argv,
                "native_entry_argv": native_entry_argv,
                "direct_qemu_argv": direct_qemu_argv,
            },
            "env_template": {
                "HOME": "{runtime_dir}/home",
                "LANG": "C.UTF-8",
                "MV_CONTRACT_DIR": str(contracts_p),
                "NO_AT_BRIDGE": "0",
                "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                "PYTHONSAFEPATH": "1",
                "SRF_GUEST_CPUS": str(vcpu),
                "SRF_GUEST_MEM_MIB": str(guest_mem_mib),
                "SRF_KVM_GID": kvm_gid_str,
                "SRF_PROFILE_DISK_MIB": str(disk_mib),
                "SRF_PROGRAM": PROGRAM_ID,
                "SRF_TILES": tiles_json,
                "SRF_VM_RESOLVED_PLAN": f"{{srf_state_dir}}/{DIRECT_VM_PLAN_LEAF}",
                "SRF_WINDOWS": "1",
            },
            "unset_env": ["DISPLAY", "WAYLAND_DISPLAY"],
            "substitutions": [
                "attempt_dir",
                "attempt_id",
                "capsule_name",
                "capsule_root",
                "closure_dir",
                "host_view_dir",
                "identity_id",
                "incarnation",
                "launcher_path",
                "overlay_path",
                "payload_dir",
                "runtime_dir",
                "scope_path",
                "shm_dir",
                "slot_id",
                "srf_identity_admin_path",
                "srf_identity_surface_path",
                "srf_state_dir",
                "srf_vm_entry_path",
                "store_root",
                "vm_runtime_dir",
            ],
        }
        config_sha256 = digest(canonical_config)

        if verify_profile_pins:
            if image_meta.get("runtime_sha256") != runtime_sha256:
                raise LaunchRefusal(
                    "DESK_DIGEST_MISMATCH",
                    f"Profile runtime_sha256 ({image_meta.get('runtime_sha256')}) differs from measured runtime closure ({runtime_sha256}).",
                    recovery,
                )
            if image_meta.get("config_sha256") != config_sha256:
                raise LaunchRefusal(
                    "DESK_DIGEST_MISMATCH",
                    f"Profile config_sha256 ({image_meta.get('config_sha256')}) differs from measured launch config ({config_sha256}).",
                    recovery,
                )

        spec = ResolvedLaunchSpec(
            runtime_closure=runtime_closure,
            canonical_config=canonical_config,
            runtime_sha256=runtime_sha256,
            config_sha256=config_sha256,
            image_id=vm_image_id,
            image_sha256=image_hex,
            closure_info=closure_info,
            executables=resolved_exec_paths,
            exec_identities=resolved_exec_identities,
            open_fds=dict(open_fds),
            kvm_device=kvm_info,
            guardian_limits=guardian_limits,
            core_version=core_version,
            source_commit=source_commit,
            contracts_dir=contracts_p,
        )
        open_fds.clear()
        return spec
    finally:
        for fd in open_fds.values():
            if isinstance(fd, int) and fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass


def validate_before_admission(profile, config, policy_limits, *, env=None, recovery=None):
    """Validate the complete executable direct-QEMU launch plan and digests before Tools admission."""
    effective_env = (_BOUND_OWNER.get("env") if env is None else env) or LaunchEnv()
    if effective_env.require_unset_display and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise LaunchRefusal(
            "DESK_HOST_DISPLAY_FORBIDDEN",
            "DISPLAY and WAYLAND_DISPLAY must be unset on the launch host.",
            recovery,
        )
    verify_pins = bool(isinstance(config, dict) and config.get("verify_runtime_pins", True))
    with resolve_launch_spec(
        profile,
        config,
        guardian_limits=policy_limits,
        verify_profile_pins=verify_pins,
        keep_fds=False,
        env=effective_env,
        recovery=recovery,
    ) as spec:
        _check_mem_available(effective_env.meminfo_path, recovery)
        return spec.to_record()


def measure_notepad_vm_profile(
    *,
    profile_path=DEFAULT_PROFILE_PATH,
    guardian_path=DEFAULT_GUARDIAN_PATH,
    setup_path=DEFAULT_SETUP_PATH,
    closure_dir=None,
    env=None,
):
    """Offline measurement of notepad-vm direct-QEMU runtime/config/guardian digests."""
    effective_env = LaunchEnv(setup_path=setup_path, closure_dir=closure_dir) if env is None else env
    _, prof_bytes, _, _, _ = _open_verified_file(profile_path, "notepad-vm profile", None, private=False, max_bytes=MIB)
    try:
        profile = decode(prof_bytes)
    except ValueError as error:
        raise LaunchRefusal("DESK_PROFILE_INVALID", f"Profile JSON invalid: {error}.", None) from error
    _, guard_bytes, guard_raw_sha, _, _ = _open_verified_file(
        guardian_path, "guardian policy", None, private=True, max_bytes=MIB, code="DESK_GUARDIAN_POLICY_MISMATCH"
    )
    try:
        guardian_obj, guardian_jcs_sha = parse_guardian_policy(guard_bytes)
    except GuardianPolicyMismatch as error:
        raise LaunchRefusal("DESK_GUARDIAN_POLICY_MISMATCH", error.reason, None) from error
    guardian_limits = parse_desk_guardian(guardian_obj)
    with resolve_launch_spec(
        profile,
        guardian_limits=guardian_limits,
        verify_profile_pins=False,
        keep_fds=False,
        env=effective_env,
    ) as spec:
        candidate_profile = {
            **profile,
            "guardian_policy_sha256": guardian_jcs_sha,
            "image": {
                **profile["image"],
                "image_sha256": spec.image_sha256,
                "runtime_sha256": spec.runtime_sha256,
                "config_sha256": spec.config_sha256,
            },
        }
        return {
            "adapter_path": str(effective_env.launcher_path),
            "adapter_sha256": spec.runtime_closure["executables"]["launcher"]["sha256"],
            "closure_dir": str(spec.closure_info["closure_root"]),
            "closure_manifest_sha256": spec.closure_info["manifest_sha256"],
            "image_id": spec.image_id,
            "image_sha256": spec.image_sha256,
            "runtime_sha256": spec.runtime_sha256,
            "config_sha256": spec.config_sha256,
            "guardian_raw_sha256": guard_raw_sha,
            "guardian_jcs_sha256": guardian_jcs_sha,
            "baseline_profile_jcs_sha256": digest(profile),
            "candidate_profile_jcs_sha256": digest(candidate_profile),
            "candidate_profile": candidate_profile,
            "resolved_spec": spec.to_record(),
        }


def _parse_cgroup_events(raw):
    out = {}
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            out[parts[0]] = int(parts[1])
    return out if "populated" in out else None


def _cg_has_leaf(scope_fd, leaf):
    try:
        st = os.stat(leaf, dir_fd=scope_fd, follow_symlinks=False)
        return stat.S_ISREG(st.st_mode)
    except OSError:
        return False


def _cg_read_bytes_at(scope_fd, leaf, max_bytes=262144):
    fd = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=scope_fd)
    try:
        chunks = []
        rem = max_bytes + 1
        while rem > 0:
            chunk = os.read(fd, min(65536, rem))
            if not chunk:
                break
            chunks.append(chunk)
            rem -= len(chunk)
        data = b"".join(chunks)
        if len(data) > max_bytes:
            raise ValueError(f"cgroup leaf {leaf} exceeded {max_bytes} bytes")
        return data
    finally:
        os.close(fd)


def _cg_read_text_at(scope_fd, leaf, max_bytes=262144):
    return _cg_read_bytes_at(scope_fd, leaf, max_bytes=max_bytes).decode("ascii")


def _cg_write_ascii_at(scope_fd, leaf, text, *, create=False):
    flags = os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    if create:
        flags |= os.O_CREAT | os.O_TRUNC
    fd = os.open(leaf, flags, 0o600, dir_fd=scope_fd)
    try:
        payload = text.encode("ascii") if isinstance(text, str) else bytes(text)
        written = os.write(fd, payload)
        if written != len(payload):
            raise OSError(errno.EIO, f"short write to cgroup leaf {leaf}")
    finally:
        os.close(fd)


def _cg_has_subdirs(scope_fd):
    dup_fd = os.dup(scope_fd)
    with os.scandir(dup_fd) as it:
        return any(entry.is_dir(follow_symlinks=False) for entry in it)


def _cg_unlink_synthetic_leaves(scope_fd):
    dup_fd = os.dup(scope_fd)
    names = []
    with os.scandir(dup_fd) as it:
        for entry in it:
            if not entry.is_dir(follow_symlinks=False):
                names.append(entry.name)
    for name in names:
        try:
            os.unlink(name, dir_fd=scope_fd)
        except FileNotFoundError:
            pass


def _cg_rmdir_verified(scope_path, scope_meta, recovery):
    scope_path = Path(scope_path)
    parent_fd = os.open(scope_path.parent, DIRECTORY_FLAGS)
    try:
        rm_deadline = time.monotonic() + 1.0
        while True:
            try:
                chk = os.stat(scope_path.name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                return
            if (str(chk.st_dev), str(chk.st_ino)) != (str(scope_meta["device"]), str(scope_meta["inode"])):
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    f"Owned scope pathname {scope_path} was replaced before rmdir; refusing to remove substituted directory.",
                    recovery,
                )
            try:
                os.rmdir(scope_path.name, dir_fd=parent_fd)
                return
            except OSError as rm_err:
                if rm_err.errno != errno.EBUSY or time.monotonic() >= rm_deadline:
                    raise
                time.sleep(0.01)
    finally:
        os.close(parent_fd)


def _persist_scope_populated_zero(attempt_dir, scope_meta, events_raw, control_secret=None, *, persisted=None):
    ev = _parse_cgroup_events(events_raw)
    if ev is None or ev.get("populated") != 0:
        raise ValueError("scope cgroup.events did not report populated 0")
    if (not isinstance(persisted, dict)
            or not isinstance(persisted.get("attempt_id"), str) or not persisted["attempt_id"]
            or not isinstance(persisted.get("boot_id"), str) or not persisted["boot_id"]
            or not isinstance(persisted.get("incarnation"), str) or not persisted["incarnation"]
            or not isinstance(scope_meta, dict)
            or not isinstance(scope_meta.get("invocation_id"), str) or not scope_meta["invocation_id"]
            or not isinstance(control_secret, str) or not SHA256_RE.fullmatch(control_secret)):
        raise ValueError("scope-populated-zero.json requires authenticated custody bindings and control_secret")
    doc = {
        "schema": "vp.qemu_desk_scope_populated_zero/v1",
        "attempt_id": persisted["attempt_id"],
        "boot_id": persisted["boot_id"],
        "incarnation": persisted["incarnation"],
        "scope": dict(scope_meta),
        "populated": 0,
        "frozen": int(ev.get("frozen", 0)),
        "events_sha256": hash_bytes(events_raw),
        "observed_mono_ns": str(time.monotonic_ns()),
    }
    doc["custody_hmac"] = _custody_seal(control_secret, doc)
    write_record(Path(attempt_dir) / "scope-populated-zero.json", doc, replace=True)
    return doc


def _verify_bound_populated_zero(attempt_dir, persisted):
    attempt_dir = Path(attempt_dir)
    pop_path = attempt_dir / "scope-populated-zero.json"
    if not os.path.lexists(pop_path) or not isinstance(persisted, dict):
        return False
    try:
        doc = read_record(pop_path)
    except (OSError, ValueError):
        return False
    if (not isinstance(doc, dict)
            or doc.get("schema") != "vp.qemu_desk_scope_populated_zero/v1"
            or doc.get("populated") != 0):
        return False
    secret = persisted.get("control_secret")
    if not isinstance(secret, str) or not SHA256_RE.fullmatch(secret):
        return False
    mac = doc.get("custody_hmac")
    if not isinstance(mac, str) or not hmac.compare_digest(mac, _custody_seal(secret, doc)):
        return False
    scope_meta = persisted.get("scope")
    if (not isinstance(scope_meta, dict)
            or not isinstance(scope_meta.get("invocation_id"), str)
            or not scope_meta["invocation_id"]
            or doc.get("scope") != scope_meta):
        return False
    for key in ("attempt_id", "boot_id", "incarnation"):
        want = persisted.get(key)
        if not isinstance(want, str) or not want or doc.get(key) != want:
            return False
    return True


def _absent_child(parent, name, expected_identity=None):
    parent = Path(parent)
    try:
        dir_fd = os.open(parent, DIRECTORY_FLAGS)
    except FileNotFoundError:
        return False
    try:
        info = os.fstat(dir_fd)
        if expected_identity is not None and (str(info.st_dev), str(info.st_ino)) != (
            str(expected_identity[0]), str(expected_identity[1])
        ):
            return False
        try:
            os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
            return False
        except FileNotFoundError:
            return True
    finally:
        os.close(dir_fd)


def _check_mem_available(meminfo_path, recovery):
    try:
        raw = Path(meminfo_path).read_text(encoding="ascii")
    except OSError as error:
        raise LaunchRefusal("DESK_HEADROOM_UNAVAILABLE", f"Cannot read {meminfo_path}: {error}.", recovery) from error
    rows = re.findall(r"^MemAvailable:[ \t]+([0-9]+) kB$", raw, re.M)
    if len(rows) != 1:
        raise LaunchRefusal("DESK_HEADROOM_UNAVAILABLE", "MemAvailable absent in meminfo.", recovery)
    avail_bytes = int(rows[0]) * 1024
    if avail_bytes < MEM_AVAILABLE_FLOOR_BYTES:
        raise LaunchRefusal(
            "DESK_HEADROOM_INSUFFICIENT",
            f"MemAvailable ({avail_bytes}) is below the 20 GiB post-reservation floor.",
            recovery,
            retry_after=5,
            scope="current_lane",
        )
    return avail_bytes


def _verify_cgroup_hierarchy(scope_path, cgroup_root, mount_root, limits, real_cgroupfs, recovery, *, scope_fd=None):
    """Verify leaf limits, effective cpuset, and full ancestor cgroup chain up to mount_root."""
    scope_path = Path(scope_path)
    cgroup_root = Path(cgroup_root)
    mount_root = Path(mount_root)
    if real_cgroupfs:
        if _fs_magic(cgroup_root) != CGROUP2_SUPER_MAGIC or _fs_magic(scope_path) != CGROUP2_SUPER_MAGIC:
            raise LaunchRefusal("DESK_CGROUP_INVALID", "Kernel cgroup v2 filesystem is required.", recovery)

    expected_leaf = {
        "memory.high": str(limits["memory_high"]),
        "memory.max": str(limits["memory_max"]),
        "memory.swap.max": str(limits["memory_swap_max"]),
        "pids.max": str(limits["pids_max"]),
        "cpu.max": f"{limits['cpu_quota_us']} {limits['cpu_period_us']}",
    }
    own_fd = scope_fd is None
    sfd = os.open(scope_path, DIRECTORY_FLAGS) if own_fd else scope_fd
    has_eff_cpus = False
    try:
        for key, want in expected_leaf.items():
            if not _cg_has_leaf(sfd, key):
                raise LaunchRefusal("DESK_GUARDIAN_MISMATCH", f"Missing cgroup control {key} in {scope_path}.", recovery)
            got = _cg_read_text_at(sfd, key).strip()
            if got != want:
                raise LaunchRefusal(
                    "DESK_GUARDIAN_MISMATCH",
                    f"Leaf cgroup control {key}={got!r} differs from guardian {want!r}.",
                    recovery,
                )

        if _cg_has_subdirs(sfd):
            raise LaunchRefusal("DESK_CGROUP_INVALID", "Owned attempt scope must not contain child cgroups.", recovery)
        if _cg_has_leaf(sfd, "cgroup.subtree_control") and _cg_read_text_at(sfd, "cgroup.subtree_control").strip():
            raise LaunchRefusal("DESK_CGROUP_INVALID", "Owned attempt scope must not enable subtree_control.", recovery)

        has_eff_cpus = _cg_has_leaf(sfd, "cpuset.cpus.effective")
        if has_eff_cpus:
            eff_text = _cg_read_text_at(sfd, "cpuset.cpus.effective")
            eff_cpus = _parse_cpu_set(eff_text)
            if eff_cpus is None or not (eff_cpus <= ALLOWED_CPUS):
                raise LaunchRefusal(
                    "DESK_CGROUP_AFFINITY_MISMATCH",
                    f"Effective cpuset {eff_text.strip()!r} exceeds allowed 0-15.",
                    recovery,
                )
    finally:
        if own_fd:
            os.close(sfd)

    stop_root = mount_root.resolve() if mount_root.exists() and scope_path.resolve().is_relative_to(mount_root.resolve()) else cgroup_root.resolve()
    cur = scope_path.resolve().parent
    while True:
        if real_cgroupfs and _fs_magic(cur) != CGROUP2_SUPER_MAGIC:
            break
        sub = cur / "cgroup.subtree_control"
        if real_cgroupfs and sub.exists():
            controllers = set(sub.read_text(encoding="ascii").split())
            if not ({"memory", "pids"} <= controllers):
                raise LaunchRefusal(
                    "DESK_CGROUP_INVALID",
                    f"Ancestor cgroup {cur} does not delegate memory and pids controllers.",
                    recovery,
                )
        for cap_file, min_needed in (("memory.max", limits["memory_max"]), ("pids.max", limits["pids_max"])):
            p = cur / cap_file
            if p.exists():
                raw_v = p.read_text(encoding="ascii").strip()
                if raw_v != "max" and raw_v.isdigit() and int(raw_v) < min_needed:
                    raise LaunchRefusal(
                        "DESK_GUARDIAN_MISMATCH",
                        f"Ancestor cgroup {cur} {cap_file}={raw_v} caps below required {min_needed}.",
                        recovery,
                    )
        anc_eff = cur / "cpuset.cpus.effective"
        if anc_eff.exists() and not has_eff_cpus:
            cpus = _parse_cpu_set(anc_eff.read_text(encoding="ascii"))
            if cpus is None or not (cpus <= ALLOWED_CPUS):
                raise LaunchRefusal("DESK_CGROUP_AFFINITY_MISMATCH", f"Ancestor cpuset invalid at {cur}.", recovery)
        if cur == stop_root or cur.parent == cur:
            break
        cur = cur.parent


def build_valid_qcow2_v3(virtual_size_bytes):
    """Construct a valid 4-cluster QCOW2 v3 image passing qemu-img check -f qcow2."""
    cluster_bits = 16
    cluster_size = 1 << cluster_bits
    l2_entries = cluster_size // 8
    l1_entries = (virtual_size_bytes + (cluster_size * l2_entries) - 1) // (cluster_size * l2_entries)
    l1_bytes = max(cluster_size, ((l1_entries * 8 + cluster_size - 1) // cluster_size) * cluster_size)
    l1_clusters = l1_bytes // cluster_size
    total_clusters = 3 + l1_clusters
    buf = bytearray(total_clusters * cluster_size)
    struct.pack_into(
        ">4sIQIIQIIQQIIQQQQII",
        buf,
        0,
        b"QFI\xfb",
        3,
        0,
        0,
        cluster_bits,
        int(virtual_size_bytes),
        0,
        l1_entries,
        3 * cluster_size,
        1 * cluster_size,
        1,
        0,
        0,
        0,
        0,
        0,
        4,
        112,
    )
    struct.pack_into(">Q", buf, 1 * cluster_size, 2 * cluster_size)
    for idx in range(total_clusters):
        struct.pack_into(">H", buf, 2 * cluster_size + idx * 2, 1)
    return bytes(buf)


def create_verified_private_overlay(runtime_fd, runtime_dir, size_bytes, mke2fs_path, qemu_img_path, recovery):
    """Create private.qcow2 exclusively via runtime_fd with exact virtual size_bytes and srf-profile ext4."""
    runtime_info = os.fstat(runtime_fd)
    if not _absent_child(runtime_dir, OVERLAY_LEAF, (runtime_info.st_dev, runtime_info.st_ino)):
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Overlay file already existed before birth.", recovery)
    fd = os.open(
        OVERLAY_LEAF,
        os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
        0o600,
        dir_fd=runtime_fd,
    )
    try:
        if os.get_inheritable(fd):
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Overlay descriptor must be O_CLOEXEC.", recovery)
        before_st = os.fstat(fd)
        published_ok = False
        stage_dir = Path(tempfile.mkdtemp(prefix=".ovl-stage-", dir=str(runtime_dir)))
        try:
            raw_stage = stage_dir / "stage.raw"
            qcow_stage = stage_dir / "stage.qcow2"
            with open(raw_stage, "wb") as rf:
                rf.truncate(int(size_bytes))
            try:
                r_mk = subprocess.run(
                    [
                        str(mke2fs_path), "-q", "-t", "ext4", "-L", "srf-profile",
                        "-E", "lazy_itable_init=1,lazy_journal_init=1", "-F", str(raw_stage),
                    ],
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=False,
                    env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
                )
            except (OSError, subprocess.SubprocessError) as mk_err:
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    "Failed to invoke mke2fs for private.qcow2 srf-profile ext4 creation.",
                    recovery,
                ) from mk_err
            if r_mk.returncode != 0:
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    f"mke2fs failed creating srf-profile ext4 filesystem (rc={r_mk.returncode}).",
                    recovery,
                )
            with open(raw_stage, "rb") as rf_chk:
                ext4_hdr = rf_chk.read(4104)
            want_label = b"srf-profile" + (b"\x00" * 5)
            if len(ext4_hdr) < 4104 or ext4_hdr[1080:1082] != b"\x53\xef" or ext4_hdr[1144:1160] != want_label:
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    "Formatted raw overlay failed bare srf-profile ext4 superblock verification.",
                    recovery,
                )
            try:
                r_cv = subprocess.run(
                    [str(qemu_img_path), "convert", "-f", "raw", "-O", "qcow2", str(raw_stage), str(qcow_stage)],
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=False,
                    env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
                )
            except (OSError, subprocess.SubprocessError) as cv_err:
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    "Failed to invoke qemu-img convert for private.qcow2.",
                    recovery,
                ) from cv_err
            if r_cv.returncode != 0 or not qcow_stage.is_file():
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    f"qemu-img convert failed producing private.qcow2 (rc={r_cv.returncode}).",
                    recovery,
                )
            qcow_size = qcow_stage.stat().st_size
            if qcow_size < 196608 or qcow_size > int(size_bytes) + 64 * MIB:
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Converted private.qcow2 size is out of bounds.", recovery)
            with open(qcow_stage, "rb") as qf:
                qcow_bytes = _read_stream_bounded(
                    qf, int(size_bytes) + 64 * MIB, "Converted private.qcow2", recovery, code="DESK_CUSTODY_UNPROVED"
                )
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)

        header_sha256 = hashlib.sha256(qcow_bytes[: min(65536, len(qcow_bytes))]).hexdigest()
        immutable_prefix_sha256 = hashlib.sha256(qcow_bytes[:36]).hexdigest()
        offset = 0
        while offset < len(qcow_bytes):
            wrote = os.write(fd, qcow_bytes[offset:])
            if wrote <= 0:
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Short write initializing private.qcow2.", recovery)
            offset += wrote
        os.fsync(fd)
        sync_directory(runtime_dir)

        try:
            chk = subprocess.run(
                [str(qemu_img_path), "check", "-f", "qcow2", str(Path(runtime_dir) / OVERLAY_LEAF)],
                stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False,
                env={"PATH": "/usr/bin:/bin"},
            )
        except (OSError, subprocess.SubprocessError) as chk_err:
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "qemu-img check invocation failed on private.qcow2.", recovery) from chk_err
        if chk.returncode != 0:
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                f"qemu-img check rejected private.qcow2 (rc={chk.returncode}).",
                recovery,
            )

        after_st = os.fstat(fd)
        link_st = os.stat(OVERLAY_LEAF, dir_fd=runtime_fd, follow_symlinks=False)
        if (not stat.S_ISREG(after_st.st_mode)
                or after_st.st_nlink != 1
                or after_st.st_uid != os.getuid()
                or stat.S_IMODE(after_st.st_mode) != 0o600
                or (after_st.st_dev, after_st.st_ino) != (before_st.st_dev, before_st.st_ino)
                or (link_st.st_dev, link_st.st_ino) != (before_st.st_dev, before_st.st_ino)):
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Overlay inode custody changed during creation.", recovery)
        published_ok = True
        ret_fd = fd
        fd = -1
        return ret_fd, {
            "name": OVERLAY_LEAF,
            "device": str(after_st.st_dev),
            "inode": str(after_st.st_ino),
            "size_bytes": int(size_bytes),
            "header_sha256": header_sha256,
            "immutable_prefix_sha256": immutable_prefix_sha256,
        }
    finally:
        if fd >= 0:
            os.close(fd)
        if not published_ok:
            try:
                os.unlink(OVERLAY_LEAF, dir_fd=runtime_fd)
                sync_directory(runtime_dir)
            except OSError:
                pass


def _spawn_scoped_fexecve(
    *,
    exe_fd,
    argv,
    env_map,
    scope_fd,
    scope_path,
    scope_identity,
    proc_root,
    real_cgroupfs,
    pass_fds=(),
    detach_daemon=False,
    recovery=None,
):
    """Spawn a child born inside scope_fd via clone3(CLONE_INTO_CGROUP|CLONE_PIDFD) + fexecve(exe_fd)."""
    if type(exe_fd) is not int or exe_fd < 0:
        raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "Verified executable descriptor required for fexecve.", recovery)
    clean_env = {k: str(v) for k, v in env_map.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    c_argv = (ctypes.c_char_p * (len(argv) + 1))(*(os.fsencode(str(a)) for a in argv), None)
    env_bytes = [os.fsencode(f"{k}={v}") for k, v in sorted(clean_env.items())]
    c_envp = (ctypes.c_char_p * (len(env_bytes) + 1))(*env_bytes, None)

    enter_r, enter_w = os.pipe2(os.O_CLOEXEC)
    ready_r, ready_w = os.pipe2(os.O_CLOEXEC)
    keep_in_child = sorted({int(f) for f in pass_fds})

    pid = -1
    pidfd = -1
    try:
        if real_cgroupfs:
            pidfd_c = ctypes.c_int(-1)
            clone_flags = CLONE_INTO_CGROUP if detach_daemon else (CLONE_PIDFD | CLONE_INTO_CGROUP)
            c_args = _CloneArgs(
                flags=clone_flags,
                pidfd=0 if detach_daemon else ctypes.addressof(pidfd_c),
                exit_signal=signal.SIGCHLD,
                cgroup=int(scope_fd),
            )
            # Raw fork(2) equivalent for the detached daemon: no flags, SIGCHLD on exit, same cgroup and session.
            detach_args = _CloneArgs(flags=0, exit_signal=signal.SIGCHLD)
            c_args_sz = ctypes.sizeof(_CloneArgs)
            rc = _LIBC.syscall(SYS_CLONE3, ctypes.byref(c_args), c_args_sz)
            if rc < 0:
                err = ctypes.get_errno()
                raise OSError(err, os.strerror(err))
            if rc == 0:
                try:
                    os.close(enter_w)
                    os.close(ready_r)
                    if detach_daemon:
                        os.setsid()
                        gpid = int(_LIBC.syscall(SYS_CLONE3, ctypes.byref(detach_args), c_args_sz))
                        if gpid < 0:
                            os._exit(125)
                        if gpid > 0:
                            os.write(ready_w, struct.pack("<i", gpid))
                            os.close(ready_w)
                            os.close(enter_r)
                            os._exit(0)
                    tok = os.read(enter_r, 1)
                    os.close(enter_r)
                    if tok != b"G":
                        os._exit(126)
                    devnull_fd = os.open("/dev/null", os.O_RDWR | os.O_CLOEXEC)
                    for std_fd in (0, 1, 2):
                        if std_fd not in keep_in_child and std_fd != int(exe_fd):
                            os.dup2(devnull_fd, std_fd)
                    if devnull_fd > 2:
                        os.close(devnull_fd)
                    for pfd in keep_in_child:
                        os.set_inheritable(pfd, True)
                    os.write(ready_w, b"R")
                    os.close(ready_w)
                    _LIBC.fexecve(int(exe_fd), c_argv, c_envp)
                except BaseException:
                    pass
                os._exit(127)
            if detach_daemon:
                os.waitpid(int(rc), 0)
                gpid_bytes = os.read(ready_r, 4)
                if len(gpid_bytes) != 4:
                    raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Detached custodian fork failed inside scope.", recovery)
                pid = struct.unpack("<i", gpid_bytes)[0]
                if _fs_magic(proc_root) == PROC_SUPER_MAGIC:
                    pidfd = os.pidfd_open(pid, 0)
            else:
                pid = int(rc)
                pidfd = int(pidfd_c.value)
                if pidfd >= 0:
                    os.set_inheritable(pidfd, False)
        else:
            first_pid = os.fork()
            if first_pid == 0:
                try:
                    os.close(enter_w)
                    os.close(ready_r)
                    if detach_daemon:
                        os.setsid()
                        gpid = os.fork()
                        if gpid > 0:
                            os.write(ready_w, struct.pack("<i", gpid))
                            os.close(ready_w)
                            os.close(enter_r)
                            os._exit(0)
                    tok = os.read(enter_r, 1)
                    os.close(enter_r)
                    if tok != b"G":
                        os._exit(126)
                    devnull_fd = os.open("/dev/null", os.O_RDWR | os.O_CLOEXEC)
                    for std_fd in (0, 1, 2):
                        if std_fd not in keep_in_child and std_fd != int(exe_fd):
                            os.dup2(devnull_fd, std_fd)
                    if devnull_fd > 2:
                        os.close(devnull_fd)
                    for pfd in keep_in_child:
                        os.set_inheritable(pfd, True)
                    os.write(ready_w, b"R")
                    os.close(ready_w)
                    _LIBC.fexecve(int(exe_fd), c_argv, c_envp)
                except BaseException:
                    pass
                os._exit(127)
            if detach_daemon:
                os.waitpid(first_pid, 0)
                gpid_bytes = os.read(ready_r, 4)
                if len(gpid_bytes) != 4:
                    raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Detached synthetic fork failed.", recovery)
                pid = struct.unpack("<i", gpid_bytes)[0]
            else:
                pid = first_pid
            existing = _cg_read_text_at(scope_fd, "cgroup.procs").split() if _cg_has_leaf(scope_fd, "cgroup.procs") else []
            if str(pid) not in existing:
                existing.append(str(pid))
            _cg_write_ascii_at(scope_fd, "cgroup.procs", "\n".join(existing) + "\n", create=True)
            if _cg_has_leaf(scope_fd, "cgroup.events"):
                _cg_write_ascii_at(scope_fd, "cgroup.events", "populated 1\nfrozen 0\n")
            if _fs_magic(proc_root) == PROC_SUPER_MAGIC:
                pidfd = os.pidfd_open(pid, 0)

        os.close(enter_r)
        enter_r = -1
        os.close(ready_w)
        ready_w = -1

        stat_raw = (Path(proc_root) / str(pid) / "stat").read_bytes()
        parsed = _parse_stat_identity(stat_raw, pid)
        if parsed is None:
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Cannot parse /proc/{pid}/stat at birth.", recovery)
        _, ticks_str = parsed
        if pidfd < 0 and _fs_magic(proc_root) == PROC_SUPER_MAGIC:
            pidfd = os.pidfd_open(pid, 0)
            re_parsed = _parse_stat_identity((Path(proc_root) / str(pid) / "stat").read_bytes(), pid)
            if re_parsed is None or re_parsed[1] != ticks_str:
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"PID {pid} changed start_ticks during pidfd bind.", recovery)

        scoped_now = {int(x) for x in _cg_read_text_at(scope_fd, "cgroup.procs").split() if x.isdigit()}
        if pid not in scoped_now:
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Spawned child {pid} is outside owned scope {scope_path}.", recovery)

        os.write(enter_w, b"G")
        os.close(enter_w)
        enter_w = -1

        rlist, _, _ = select.select([ready_r], [], [], 5.0)
        if not rlist or os.read(ready_r, 1) != b"R":
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Scoped child {pid} failed bootstrap before fexecve.", recovery)
        os.close(ready_r)
        ready_r = -1
        return pid, ticks_str, pidfd
    except BaseException as exc:
        for fd_c in (enter_r, enter_w, ready_r, ready_w):
            if fd_c >= 0:
                try:
                    os.close(fd_c)
                except OSError:
                    pass
        if pid > 1:
            boot_now = BOOT_ID.read_text(encoding="ascii").strip()
            if pidfd >= 0:
                try:
                    stat_p = Path(proc_root) / str(pid) / "stat"
                    if stat_p.exists():
                        p_info = _parse_stat_identity(stat_p.read_bytes(), pid)
                        if p_info is not None:
                            ac10_pidfd_signal_scoped(
                                pid=pid,
                                expected_ticks=p_info[1],
                                expected_boot_id=boot_now,
                                pidfd=pidfd,
                                scope_fd=scope_fd,
                                scope_identity=scope_identity,
                                proc_root=proc_root,
                                sig=signal.SIGKILL,
                            )
                except (OSError, PermissionError):
                    pass
            reaped = False
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                try:
                    wpid, _ = os.waitpid(pid, os.WNOHANG)
                    if wpid == pid:
                        reaped = True
                        break
                except ChildProcessError:
                    reaped = True
                    break
                time.sleep(0.01)
            if pidfd >= 0:
                try:
                    os.close(pidfd)
                except OSError:
                    pass
            if not reaped and (Path(proc_root) / str(pid)).exists():
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    f"Bootstrap failure left unproved child pid={pid}: {exc}",
                    recovery,
                ) from exc
        if isinstance(exc, LaunchRefusal):
            raise
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Scoped spawn failed: {exc}.", recovery) from exc


def _custody_seal(secret_hex, payload):
    body = {k: v for k, v in payload.items() if k != "custody_hmac"}
    return hmac.new(bytes.fromhex(secret_hex), canonical(body), hashlib.sha256).hexdigest()


def _verify_custody_record(record, *, expected_attempt_id=None, expected_boot_id=None, expected_claim=None):
    if not isinstance(record, dict) or record.get("schema") != "vp.qemu_desk_custody/v2":
        return False
    secret_hex = record.get("control_secret")
    if not isinstance(secret_hex, str) or not SHA256_RE.fullmatch(secret_hex):
        return False
    if record.get("custody_hmac") != _custody_seal(secret_hex, record):
        return False
    if expected_attempt_id is not None and record.get("attempt_id") != expected_attempt_id:
        return False
    if expected_boot_id is not None and record.get("boot_id") != expected_boot_id:
        return False
    if expected_claim is not None and canonical(record.get("claim")) != canonical(expected_claim):
        return False
    return True


def bencode_encode(value):
    """Deterministic bencode serializer compatible with xpra v3/v5 wire framing."""
    if isinstance(value, bool):
        return b"i1e" if value else b"i0e"
    if type(value) is int:
        return f"i{value}e".encode("ascii")
    if isinstance(value, bytes):
        return f"{len(value)}:".encode("ascii") + value
    if isinstance(value, str):
        raw = value.encode("utf-8")
        return f"{len(raw)}:".encode("ascii") + raw
    if isinstance(value, (list, tuple)):
        return b"l" + b"".join(bencode_encode(item) for item in value) + b"e"
    if isinstance(value, dict):
        items = []
        for k, v in value.items():
            kb = k if isinstance(k, bytes) else str(k).encode("utf-8")
            items.append((kb, bencode_encode(kb) + bencode_encode(v)))
        items.sort(key=lambda pair: pair[0])
        return b"d" + b"".join(encoded for _, encoded in items) + b"e"
    raise TypeError(f"Unsupported bencode value type: {type(value)!r}")


def bencode_decode(buf, idx=0, depth=0):
    """Bounded bencode parser returning (value, next_idx)."""
    if depth > 32 or idx >= len(buf):
        raise ValueError("bencode truncated or nesting depth exceeded")
    ch = buf[idx : idx + 1]
    if ch == b"i":
        end = buf.find(b"e", idx + 1)
        if end < 0 or end - (idx + 1) > 64:
            raise ValueError("invalid bencode integer")
        num_s = buf[idx + 1 : end].decode("ascii")
        if not re.fullmatch(r"0|-?[1-9][0-9]*", num_s):
            raise ValueError("non-canonical bencode integer")
        return int(num_s), end + 1
    if ch == b"l":
        idx += 1
        out = []
        while idx < len(buf) and buf[idx : idx + 1] != b"e":
            val, idx = bencode_decode(buf, idx, depth + 1)
            out.append(val)
        if idx >= len(buf):
            raise ValueError("unterminated bencode list")
        return out, idx + 1
    if ch == b"d":
        idx += 1
        out = {}
        while idx < len(buf) and buf[idx : idx + 1] != b"e":
            k, idx = bencode_decode(buf, idx, depth + 1)
            if not isinstance(k, bytes):
                raise ValueError("bencode dict key must be byte string")
            v, idx = bencode_decode(buf, idx, depth + 1)
            out[k] = v
        if idx >= len(buf):
            raise ValueError("unterminated bencode dict")
        return out, idx + 1
    if b"0" <= ch <= b"9":
        colon = buf.find(b":", idx)
        if colon < 0 or colon - idx > 10:
            raise ValueError("invalid bencode string length")
        ln_s = buf[idx:colon].decode("ascii")
        if not ln_s.isdigit() or (len(ln_s) > 1 and ln_s.startswith("0")):
            raise ValueError("non-canonical bencode string length")
        ln = int(ln_s)
        end = colon + 1 + ln
        if end > len(buf):
            raise ValueError("truncated bencode string")
        return bytes(buf[colon + 1 : end]), end
    raise ValueError(f"unexpected bencode token {ch!r}")


def pack_xpra_packet(packet):
    payload = bencode_encode(packet)
    return XPRA_HEADER_STRUCT.pack(XPRA_MAGIC, 0, 0, 0, len(payload)) + payload


def _recv_exact(sock, n):
    chunks = bytearray()
    while len(chunks) < n:
        part = sock.recv(n - len(chunks))
        if not part:
            raise EOFError("unexpected EOF reading xpra frame")
        chunks.extend(part)
    return bytes(chunks)


def recv_xpra_packet(sock):
    """Read one native 'P'-framed xpra bencoded packet (handling optional chunk attachments and zlib)."""
    attachments = {}
    for _ in range(16):
        hdr = _recv_exact(sock, XPRA_HEADER_STRUCT.size)
        magic, proto_flags, level, index, payload_size = XPRA_HEADER_STRUCT.unpack(hdr)
        if magic != XPRA_MAGIC:
            raise ValueError(f"non-xpra frame magic 0x{magic:02x}")
        if (proto_flags & XPRA_FLAGS_NO_ALT_ENCODER) != 0:
            raise ValueError(f"unexpected xpra encoder flags 0x{proto_flags:02x}")
        if payload_size <= 0 or payload_size > XPRA_MAX_PACKET_BYTES:
            raise ValueError(f"xpra payload size out of bounds: {payload_size}")
        payload = _recv_exact(sock, payload_size)
        comp_level = level & 0x0F
        comp_algo = level & 0xF0
        if comp_level > 0:
            if comp_algo != 0:
                raise ValueError(f"unsupported xpra compression flag 0x{comp_algo:02x}")
            payload = zlib.decompress(payload, zlib.MAX_WBITS, XPRA_MAX_PACKET_BYTES)
        if index > 0:
            attachments[index] = payload
            continue
        decoded, end = bencode_decode(payload, 0, 0)
        if end != len(payload) or not isinstance(decoded, list) or not decoded:
            raise ValueError("malformed xpra bencode packet")
        for att_idx, att_bytes in attachments.items():
            if att_idx < len(decoded):
                decoded[att_idx] = att_bytes
        return decoded
    raise ValueError("too many xpra packet chunks")


def probe_xpra_socket(socket_path, *, probe_token=None, expected_peer_pid=None, timeout_s=3.0):
    """Verify native xpra 'P'-framed bencode hello + clean disconnect across the bridge; reject plain HTTP/stale/severed."""
    socket_path = Path(socket_path)
    try:
        info = socket_path.lstat()
    except OSError:
        return False
    if not stat.S_ISSOCK(info.st_mode):
        return False

    caps = {
        "version": "3.1.5",
        "bencode": True,
        "rencode": False,
        "rencodeplus": False,
        "yaml": False,
        "zlib": True,
        "lz4": False,
        "lzo": False,
        "brotli": False,
        "request": "version",
        "version_request": True,
    }
    if probe_token:
        caps["vp_desk_probe"] = str(probe_token)

    hello_frame = pack_xpra_packet(["hello", caps])
    disconnect_frame = pack_xpra_packet(["disconnect", "vp desk probe complete"])

    # Execute two consecutive native hello + clean disconnect rounds to prove persistent bridge survival!
    for _round in range(2):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC) as client:
                client.settimeout(timeout_s)
                client.connect(str(socket_path))
                if expected_peer_pid is not None:
                    raw_cred = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, UCRED_STRUCT.size)
                    peer_pid, peer_uid, _ = UCRED_STRUCT.unpack(raw_cred)
                    if peer_uid != os.getuid() or peer_pid != int(expected_peer_pid):
                        return False
                client.sendall(hello_frame)
                pkt = recv_xpra_packet(client)
                if len(pkt) < 2 or pkt[0] != b"hello" or not isinstance(pkt[1], dict):
                    return False
                ver = pkt[1].get(b"version")
                if not isinstance(ver, bytes) or not ver or len(ver) > 64:
                    return False
                client.sendall(disconnect_frame)
                try:
                    client.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                # Drain clean EOF or server disconnect frame within timeout.
                while True:
                    tail = client.recv(4096)
                    if not tail:
                        break
        except (OSError, EOFError, ValueError, zlib.error):
            return False
    return True


def _verify_custodian_peer(sock, cust_meta, scope_meta, expected_boot_id, proc_root):
    """Verify SO_PEERCRED (pid, uid), boot_id, start_ticks, and live scope inode membership BEFORE sending control messages."""
    if BOOT_ID.read_text(encoding="ascii").strip() != expected_boot_id:
        return False
    try:
        raw_cred = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, UCRED_STRUCT.size)
    except OSError:
        return False
    peer_pid, peer_uid, _ = UCRED_STRUCT.unpack(raw_cred)
    if type(peer_pid) is not int or peer_pid <= 1 or peer_uid != os.getuid():
        return False
    if peer_pid != int(cust_meta["pid"]):
        return False
    parsed = _safe_read_stat(proc_root, peer_pid)
    if parsed in ("ABSENT", None) or str(parsed[1]) != str(cust_meta["start_ticks"]) or parsed[0] in (b"Z", b"X", b"x"):
        return False
    try:
        scope_fd = os.open(scope_meta["path"], DIRECTORY_FLAGS)
    except OSError:
        return False
    try:
        st = os.fstat(scope_fd)
        if (str(st.st_dev), str(st.st_ino)) != (str(scope_meta["device"]), str(scope_meta["inode"])):
            return False
        pfd = os.open("cgroup.procs", os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=scope_fd)
        try:
            procs_txt = os.read(pfd, 65536).decode("ascii")
        finally:
            os.close(pfd)
        if peer_pid not in {int(x) for x in procs_txt.split() if x.isdigit()}:
            return False
    finally:
        os.close(scope_fd)
    return True


def _verify_qemu_process_bindings(proc_root, qemu_pid, expected_overlay, expected_qemu_bin=None, expected_guest_files=None):
    """Verify /proc/<qemu_pid>/fd and /proc/<qemu_pid>/maps against identities recorded at verification."""
    fd_dir = Path(proc_root) / str(qemu_pid) / "fd"
    if not fd_dir.is_dir():
        return False, "qemu_fd_dir_absent"
    want_ovl = (str(expected_overlay["device"]), str(expected_overlay["inode"]))
    holds_overlay = False
    holds_root = False
    want_root = None
    if isinstance(expected_guest_files, dict) and isinstance(expected_guest_files.get("root.raw"), dict):
        rf = expected_guest_files["root.raw"]
        want_root = (str(rf["device"]), str(rf["inode"]), int(rf["size_bytes"]))
    try:
        fd_names = os.listdir(fd_dir)
    except OSError:
        return False, "qemu_fd_unreadable"
    for name in fd_names:
        fd_link = fd_dir / name
        try:
            st = os.stat(fd_link)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        try:
            target = os.readlink(fd_link)
        except OSError:
            return False, "qemu_fd_readlink_failed"
        if target.endswith(" (deleted)"):
            return False, "qemu_fd_target_deleted"
        dev_ino = (str(st.st_dev), str(st.st_ino))
        if dev_ino == want_ovl:
            if st.st_nlink != 1:
                return False, "qemu_writable_disk_hardlinked"
            try:
                with open(fd_link, "rb") as df:
                    hdr = df.read(min(65536, max(104, int(st.st_size))))
            except OSError:
                return False, "qemu_writable_disk_header_unreadable"
            if len(hdr) < 104 or hdr[:4] != b"QFI\xfb":
                return False, "qemu_writable_disk_not_qcow2"
            backing_off = struct.unpack(">Q", hdr[8:16])[0]
            backing_sz = struct.unpack(">I", hdr[16:20])[0]
            virt_sz = struct.unpack(">Q", hdr[24:32])[0]
            if (backing_off != 0 or backing_sz != 0
                    or ("size_bytes" in expected_overlay and virt_sz != int(expected_overlay["size_bytes"]))
                    or ("immutable_prefix_sha256" in expected_overlay
                        and hashlib.sha256(hdr[:36]).hexdigest() != expected_overlay["immutable_prefix_sha256"])):
                return False, "qemu_writable_disk_qcow2_header_mismatch"
            holds_overlay = True
        elif want_root is not None and (str(st.st_dev), str(st.st_ino), int(st.st_size)) == want_root:
            holds_root = True
    if not holds_overlay:
        return False, "qemu_missing_registered_writable_disk_fd"
    if want_root is not None and not holds_root:
        return False, "qemu_missing_verified_guest_rootfs_fd"

    if expected_qemu_bin is not None:
        if isinstance(expected_qemu_bin, dict):
            want_q = (int(expected_qemu_bin["device"]), int(expected_qemu_bin["inode"]))
            want_q_size = int(expected_qemu_bin["size_bytes"])
        else:
            return False, "qemu_binary_recorded_identity_required"
        mapped_ok = False
        try:
            exe_st = os.stat(Path(proc_root) / str(qemu_pid) / "exe")
            if (exe_st.st_dev, exe_st.st_ino) == want_q and exe_st.st_size == want_q_size:
                mapped_ok = True
        except OSError:
            pass
        if not mapped_ok:
            maps_p = Path(proc_root) / str(qemu_pid) / "maps"
            try:
                with open(maps_p, "rb") as mf:
                    maps_raw = _read_stream_bounded(mf, 2 * MIB, "QEMU proc maps", None, code="DESK_CUSTODY_UNPROVED")
                maps_txt = maps_raw.decode("utf-8", errors="replace")
            except (OSError, LaunchRefusal):
                return False, "qemu_maps_unreadable"
            for mline in maps_txt.splitlines():
                if mline.endswith(" (deleted)"):
                    continue
                parts = mline.split(None, 5)
                if len(parts) < 5 or ":" not in parts[3]:
                    continue
                try:
                    maj_s, min_s = parts[3].split(":", 1)
                    m_dev = os.makedev(int(maj_s, 16), int(min_s, 16))
                    m_ino = int(parts[4], 10)
                except ValueError:
                    continue
                if (m_dev, m_ino) == want_q:
                    mapped_ok = True
                    break
        if not mapped_ok:
            return False, "qemu_binary_not_mapped"
    return True, None


def _core_send_envelope(sock, session_id, from_ep, to_ep, seq, body):
    switch = body.get("schema") == "metaviewer.role_switch/v0.3"
    msg = {
        "schema": "role_switch_envelope/v0.3" if switch else "envelope/v0.2",
        "msg_id": body["request_id"] if switch else f"b5-{seq}-{uuid.uuid4().hex[:12]}",
        "session_id": session_id,
        "seq": seq,
        "ts_ns": (time.monotonic_ns() % ((1 << 50) - 1)),
        "nonce": secrets.token_hex(16),
        "from": from_ep,
        "to": to_ep,
        "body": body,
    }
    sock.sendall(json.dumps(msg, separators=(",", ":")).encode("utf-8") + b"\n")
    return seq + 1


def _next_core_role_seq(core_socket_path, role_reg, block_size=16):
    sock_p = Path(core_socket_path)
    lock_p = sock_p.with_name(".role-seq.lock")
    seq_p = sock_p.with_name(".role-seq.json")
    ep = role_reg.get("endpoint") or {}
    key = f"{ep.get('component', 'role')}:{ep.get('instance', 'default')}"
    with _exclusive_file_lock(lock_p):
        seq_map = {}
        if os.path.lexists(seq_p):
            try:
                loaded = decode(seq_p.read_bytes())
                if isinstance(loaded, dict):
                    seq_map = loaded
            except (OSError, ValueError):
                seq_map = {}
        start_seq = int(seq_map.get(key, 0)) + 1
        seq_map[key] = start_seq + int(block_size)
        write_record(seq_p, seq_map, replace=True)
    return start_seq


def _core_connect_role(core_socket_path, session_id, role_reg, core_reg, timeout_s=5.0):
    start_seq = _next_core_role_seq(core_socket_path, role_reg)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
    sock.settimeout(timeout_s)
    sock.connect(str(core_socket_path))
    reader = sock.makefile("rb")
    seq = _core_send_envelope(sock, session_id, role_reg["endpoint"], core_reg["endpoint"], start_seq, role_reg["hello"])
    line = reader.readline((1 << 20) + 1)
    if not line:
        reader.close()
        sock.close()
        raise ValueError("Core closed socket during hello handshake")
    reply = decode(line)
    if reply.get("body") != core_reg["hello"]:
        reader.close()
        sock.close()
        raise ValueError("Core hello reply pin mismatch")
    return sock, reader, seq


def _count_core_human_events(core_state_dir, session_id):
    session_dir = Path(core_state_dir) / "metaviewer" / "sessions" / str(session_id)
    events_dir = session_dir / "events"
    if not events_dir.is_dir():
        return 0
    count = 0
    for ev_file in sorted(events_dir.iterdir()):
        if not ev_file.is_file() or not ev_file.name.endswith(".json"):
            continue
        try:
            doc = decode(private_read(ev_file, limit=4 * MIB))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or doc.get("schema") != "metaviewer.event/v1":
            continue
        inp = doc.get("input") if isinstance(doc.get("input"), dict) else {}
        st = doc.get("state") if isinstance(doc.get("state"), dict) else {}
        ev_kind = inp.get("event")
        if ev_kind in ("TakeControl", "HumanInput"):
            count += 1
            continue
        if ev_kind == "BeginRoleSwitch" and inp.get("human") is True:
            count += 1
            continue
        surfaces = st.get("surfaces") if isinstance(st.get("surfaces"), dict) else {}
        role_switches = st.get("role_switches") if isinstance(st.get("role_switches"), dict) else {}
        human_roles = st.get("human_roles") if isinstance(st.get("human_roles"), list) else []
        if (
            bool(human_roles)
            or any(isinstance(rs, dict) and rs.get("human") is True for rs in role_switches.values())
            or any(isinstance(sf, dict) and sf.get("live") is True and sf.get("agent_controlled") is False for sf in surfaces.values())
        ):
            count += 1
    return count


def _run_xpra_relay_daemon(attempt_dir):
    """Scoped helper daemon: single owner of xpra.sock and helper.sock with persistent bidirectional relay."""
    attempt_dir = Path(attempt_dir)
    plan = read_record(attempt_dir / "custodian-plan.json")
    runtime_dir = Path(plan["runtime_dir"])
    upstream_sock_path = Path(plan["view_socket_path"])
    probe_token = plan["probe_token"]
    bencode_probe_needle = b"13:vp_desk_probe" + f"{len(probe_token)}:{probe_token}".encode("ascii")
    telemetry_path = attempt_dir / "relay-telemetry.json"

    runtime_fd = os.open(runtime_dir, DIRECTORY_FLAGS)
    xpra_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
    helper_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
    xpra_srv.setblocking(False)
    helper_srv.setblocking(False)
    xpra_path = runtime_dir / SOCKETS_SPEC["xpra"]
    helper_path = runtime_dir / SOCKETS_SPEC["helpers"][0]
    xpra_srv.bind(str(xpra_path))
    os.chmod(xpra_path, 0o600)
    xpra_srv.listen(32)
    helper_srv.bind(str(helper_path))
    os.chmod(helper_path, 0o600)
    helper_srv.listen(16)
    sync_directory(runtime_dir)

    sel = selectors.DefaultSelector()
    sel.register(xpra_srv, selectors.EVENT_READ, ("accept_xpra", None))
    sel.register(helper_srv, selectors.EVENT_READ, ("accept_helper", None))

    peers = {}
    buffers = {}
    first_chunk_checked = set()
    stats = {"probe_sessions": 0, "operator_client_sessions": 0, "operator_bytes": 0}

    def flush_telemetry():
        try:
            write_record(
                telemetry_path,
                {**stats, "updated_mono_ns": str(time.monotonic_ns())},
                replace=True,
            )
        except OSError:
            pass

    flush_telemetry()
    write_record(attempt_dir / "xpra-relay-ready.json", {"pid": os.getpid(), "ready": True}, replace=True)

    stopping = False

    def _on_sig(_s, _f):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    def _close_pair(s):
        other = peers.pop(s, None)
        buffers.pop(s, None)
        first_chunk_checked.discard(s)
        try:
            sel.unregister(s)
        except (KeyError, ValueError):
            pass
        try:
            s.close()
        except OSError:
            pass
        if other is not None:
            peers.pop(other, None)
            buffers.pop(other, None)
            first_chunk_checked.discard(other)
            try:
                sel.unregister(other)
            except (KeyError, ValueError):
                pass
            try:
                other.close()
            except OSError:
                pass

    try:
        while not stopping:
            events = sel.select(timeout=0.1)
            for key, mask in events:
                kind, _ = key.data
                sock = key.fileobj
                if kind == "accept_helper":
                    try:
                        conn, _ = sock.accept()
                        conn.close()
                    except OSError:
                        pass
                elif kind == "accept_xpra":
                    try:
                        client_conn, _ = sock.accept()
                    except OSError:
                        continue
                    try:
                        up_conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
                        up_conn.settimeout(2.0)
                        up_conn.connect(str(upstream_sock_path))
                        client_conn.setblocking(False)
                        up_conn.setblocking(False)
                        peers[client_conn] = up_conn
                        peers[up_conn] = client_conn
                        buffers[client_conn] = bytearray()
                        buffers[up_conn] = bytearray()
                        sel.register(client_conn, selectors.EVENT_READ, ("relay_client", None))
                        sel.register(up_conn, selectors.EVENT_READ, ("relay_up", None))
                    except OSError:
                        try:
                            client_conn.close()
                        except OSError:
                            pass
                elif kind in ("relay_client", "relay_up"):
                    other = peers.get(sock)
                    if other is None:
                        _close_pair(sock)
                        continue
                    if mask & selectors.EVENT_READ:
                        try:
                            data = sock.recv(16384)
                        except BlockingIOError:
                            data = None
                        except OSError:
                            _close_pair(sock)
                            continue
                        if data == b"":
                            if not buffers.get(other):
                                _close_pair(sock)
                            else:
                                try:
                                    sel.modify(other, selectors.EVENT_WRITE, ("relay_up" if kind == "relay_client" else "relay_client", None))
                                except (KeyError, ValueError, OSError):
                                    _close_pair(sock)
                            continue
                        if data:
                            if kind == "relay_client" and sock not in first_chunk_checked:
                                first_chunk_checked.add(sock)
                                if data.startswith(b"P") and bencode_probe_needle in data:
                                    stats["probe_sessions"] += 1
                                else:
                                    stats["operator_client_sessions"] += 1
                                    stats["operator_bytes"] += len(data)
                                flush_telemetry()
                            elif kind == "relay_client":
                                stats["operator_bytes"] += len(data)
                            out_buf = buffers[other]
                            if len(out_buf) + len(data) > 4 * MIB:
                                _close_pair(sock)
                                continue
                            out_buf.extend(data)
                            try:
                                sel.modify(other, selectors.EVENT_READ | selectors.EVENT_WRITE, ("relay_up" if kind == "relay_client" else "relay_client", None))
                            except (KeyError, ValueError, OSError):
                                _close_pair(sock)
                                continue
                    if mask & selectors.EVENT_WRITE:
                        my_buf = buffers.get(sock)
                        if my_buf:
                            try:
                                sent = sock.send(my_buf)
                                del my_buf[:sent]
                            except BlockingIOError:
                                pass
                            except OSError:
                                _close_pair(sock)
                                continue
                        if not my_buf:
                            try:
                                sel.modify(sock, selectors.EVENT_READ, key.data)
                            except (KeyError, ValueError, OSError):
                                _close_pair(sock)
    finally:
        flush_telemetry()
        for s in list(peers):
            _close_pair(s)
        for srv, p in ((xpra_srv, xpra_path), (helper_srv, helper_path)):
            try:
                sel.unregister(srv)
            except Exception:
                pass
            try:
                srv.close()
            except OSError:
                pass
            try:
                p.unlink()
            except OSError:
                pass
        sel.close()
        os.close(runtime_fd)
    return 0


def _read_vm_exit_record(exit_path, expected_qemu_pid, expected_qemu_ticks):
    exit_path = Path(exit_path)
    if not os.path.lexists(exit_path):
        return None
    try:
        doc = read_record(exit_path)
    except (OSError, ValueError):
        return None
    if (not isinstance(doc, dict)
            or doc.get("schema") != VM_EXIT_SCHEMA
            or doc.get("qemu_pid") != int(expected_qemu_pid)
            or str(doc.get("qemu_start_ticks")) != str(expected_qemu_ticks)):
        return None
    if doc.get("kind") == "exit" and type(doc.get("code")) is int:
        return {"kind": "exit", "code": int(doc["code"])}
    if doc.get("kind") == "signal" and type(doc.get("signal")) is int:
        return {"kind": "signal", "signal": int(doc["signal"])}
    if doc.get("observed") is True:
        if type(doc.get("exit_code")) is int:
            return {"kind": "exit", "code": int(doc["exit_code"])}
        if type(doc.get("term_signal")) is int and int(doc["term_signal"]) > 0:
            return {"kind": "signal", "signal": int(doc["term_signal"])}
    return None


_NATIVE_VM_REFUSAL_STAGES = frozenset({
    "capsule_name_reserved", "identity_lookup", "identity_kind", "identity_lease",
    "vm_profile", "private_state", "state_save", "stale_ram_frames", "vm_runtime_setup",
    "view_socket", "native_exec_unavailable", "readiness_unavailable", "readiness_timeout",
    "readiness_refused", "unclassified",
})
_NATIVE_VM_REFUSAL_DETAIL = re.compile(
    r"(?:identity_unavailable: )?native start reported the identity unavailable "
    r"\(exit status 4\)(?:: the identity may be exclusively held by a live capsule or by a "
    r"lease abandoned by an earlier session; the adapter has no authority to reclaim a lease and no "
    r"shipped native CLI reclaims it \(ABSENT, do not invent\); close the holder, or recover the "
    r"lease out of band, before retrying)? \[vm_start_refusal=([a-z_]{1,32})\]"
)
_CUSTODIAN_REFUSAL_CODE = re.compile(r"[A-Z][A-Z0-9_]{1,63}")


def _native_vm_refusal_stage(body):
    if not isinstance(body, dict):
        return None
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    if (body.get("reason_code") or data.get("code")) != "IDENTITY_UNAVAILABLE":
        return None
    detail = body.get("detail") or data.get("detail")
    match = _NATIVE_VM_REFUSAL_DETAIL.fullmatch(detail) if isinstance(detail, str) and len(detail) <= 512 else None
    return match[1] if match and match[1] in _NATIVE_VM_REFUSAL_STAGES else None


def _read_custodian_spawn_outcome(attempt_dir, plan):
    try:
        outcome = decode(private_read(attempt_dir / "spawn-gate-outcome.json", limit=4096))
        invocation_id = plan.get("invocation_id")
        if isinstance(invocation_id, str) and invocation_id and _verify_spawn_gate_record(outcome, plan, invocation_id):
            return outcome
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def _custodian_refusal_record(attempt_dir, plan, elapsed_ns, error, native_stage, *, vm_runtime_fd=None):
    code = error.reply["code"] if isinstance(error, LaunchRefusal) else "DESK_CUSTODY_UNPROVED"
    reason = error.reply["reason"] if isinstance(error, LaunchRefusal) else "VM custodian refused startup."
    token = plan.get("launch_token")
    if (not isinstance(reason, str) or not 1 <= len(reason) <= 256 or not reason.isprintable()
            or "/" in reason or "\\" in reason or (token and token in reason)):
        reason = "VM custodian refused startup."
    outcome = _read_custodian_spawn_outcome(attempt_dir, plan)
    qemu_pid = outcome.get("qemu_pid")
    if (outcome.get("gate_closed") is False and outcome.get("spawned") is True
            and outcome.get("spawn_in_progress") is False
            and type(qemu_pid) is int and qemu_pid > 1):
        spawn_state = "spawned"
    elif (outcome.get("gate_closed") is True and outcome.get("spawned") is False
            and outcome.get("spawn_in_progress") is False and type(qemu_pid) is int and qemu_pid == 0):
        spawn_state = "closed_unspawned"
    elif (outcome.get("gate_closed") is False and outcome.get("spawned") is False
            and outcome.get("spawn_in_progress") is True):
        spawn_state = "spawn_in_progress"
    else:
        spawn_state = "unverified"
    evidence = {
        "attempt_id": plan["attempt_id"],
        "elapsed_monotonic_ns": elapsed_ns,
        "spawn_state": spawn_state,
    }
    if not isinstance(code, str) or not _CUSTODIAN_REFUSAL_CODE.fullmatch(code):
        code, reason = "DESK_CUSTODY_UNPROVED", "VM custodian refused startup."
    if code == "DESK_CAPSULE_START_FAILED" and native_stage in _NATIVE_VM_REFUSAL_STAGES:
        reason = f"Core refused VM startup (native exit status 4, stage {native_stage})."
        evidence.update(native_exit_status=4, native_stage=native_stage)
        if native_stage == "readiness_refused":
            readiness = {}
            if vm_runtime_fd is not None:
                try:
                    with open_guest_readiness_log(vm_runtime_fd) as stream:
                        readiness = read_guest_readiness_refusal(stream)
                except OSError:
                    pass
            evidence.update(readiness or {"guest_readiness_unavailable": True})
    return {"code": code, "reason": reason, **evidence}


def read_custodian_refusal_evidence(attempt_dir):
    """Project bounded, attempt-bound fields for display."""
    try:
        error = decode(private_read(attempt_dir / "custodian-error.json", limit=4096))
        grant = decode(private_read(attempt_dir / "grant.json", limit=32768))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(error, dict) or not isinstance(grant, dict):
        return {}
    attempt_id = grant.get("attempt_id")
    elapsed = error.get("elapsed_monotonic_ns")
    state = error.get("spawn_state")
    stage = error.get("native_stage")
    code = error.get("code")
    if (not isinstance(attempt_id, str) or not LEAF_RE.fullmatch(attempt_id)
            or error.get("attempt_id") != attempt_id
            or type(elapsed) is not int or elapsed < 0
            or not isinstance(code, str) or not _CUSTODIAN_REFUSAL_CODE.fullmatch(code)
            or state not in ("spawned", "closed_unspawned", "spawn_in_progress", "unverified")):
        return {}
    evidence = {"attempt_id": attempt_id, "elapsed_monotonic_ns": elapsed, "spawn_state": state, "code": code}
    if (code == "DESK_CAPSULE_START_FAILED" and isinstance(stage, str)
            and stage in _NATIVE_VM_REFUSAL_STAGES and error.get("native_exit_status") == 4):
        evidence.update(native_exit_status=4, native_stage=stage)
        if stage == "readiness_refused":
            reason = error.get("guest_readiness_reason")
            digest = error.get("guest_readiness_sha256")
            if isinstance(reason, str) and reason in GUEST_READINESS_REASONS:
                evidence["guest_readiness_reason"] = reason
            elif isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest):
                evidence["guest_readiness_sha256"] = digest
            else:
                evidence["guest_readiness_unavailable"] = True
    return evidence


def _custodian_exit_status(proc_root, pid, ticks, pidfd):
    observed = {"exit_status": None, "signal": None}
    if pidfd < 0:
        return observed
    try:
        status = os.waitid(os.P_PIDFD, pidfd, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError:
        # A detached custodian normally belongs to another reaper. For a
        # still-bound zombie, Linux exposes its wait status in proc stat.
        try:
            with (Path(proc_root) / str(pid) / "stat").open("rb") as stream:
                raw = stream.read(4096)
            if (_parse_stat_identity(raw, pid) != (b"Z", ticks)
                    or _pidfd_kernel_pid(proc_root, pidfd) != pid):
                return observed
            encoded = int(raw.rsplit(b") ", 1)[1].split()[49])
            # A zero in this proc field can also mean access was denied.
            if 0 < encoded <= 0xffff and os.WIFEXITED(encoded):
                observed["exit_status"] = os.WEXITSTATUS(encoded)
            elif 0 < encoded <= 0xffff and os.WIFSIGNALED(encoded):
                observed["signal"] = os.WTERMSIG(encoded)
        except (OSError, ValueError, IndexError):
            pass
    except OSError:
        pass
    else:
        if status is not None and status.si_code == os.CLD_EXITED:
            observed["exit_status"] = status.si_status
        elif status is not None and status.si_code in (os.CLD_KILLED, os.CLD_DUMPED):
            observed["signal"] = status.si_status
    return observed


def _record_custodian_exit(attempt_dir, scope_path, scope_fd, proc_root, pid, ticks, pidfd):
    observed = _custodian_exit_status(proc_root, pid, ticks, pidfd)
    observed["scope_searchable"] = os.access(scope_path, os.X_OK)
    observed["scope_procs_writable"] = os.access(scope_path / "cgroup.procs", os.W_OK)
    observed["delegation_procs_writable"] = os.access(scope_path.parent / "cgroup.procs", os.W_OK)
    try:
        observed["cgroup_v2"] = _fs_magic(scope_fd) == CGROUP2_SUPER_MAGIC
        controllers = _cg_read_text_at(scope_fd, "cgroup.controllers", max_bytes=1024).split()
    except (OSError, ValueError, LaunchRefusal):
        observed["controllers"] = None
    else:
        observed["controllers"] = sorted(set(controllers) & {"cpu", "cpuset", "memory", "pids"})
    try:
        write_record(attempt_dir / "custodian-startup-exit.json", observed, replace=True)
    except OSError:
        pass


def read_custodian_startup_evidence(attempt_dir):
    """Return only bounded startup stages, exit observations and cgroup facts."""
    evidence = {}
    for leaf in ("custodian-startup.json", "custodian-startup-exit.json"):
        try:
            source = decode(private_read(attempt_dir / leaf, limit=1024))
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(source, dict):
            continue
        for key, allowed in (
            ("stage", _CUSTODIAN_STARTUP_STAGES),
            ("failure", _CUSTODIAN_FAILURES),
            ("dependency", _CUSTODIAN_DEPENDENCIES),
        ):
            value = source.get(key)
            if isinstance(value, str) and value in allowed:
                evidence[key] = value
        for key, maximum in (("errno", 4095), ("exit_status", 255), ("reported_exit_status", 255), ("signal", 64)):
            value = source.get(key)
            if (value is None and key in source) or (type(value) is int and 0 <= value <= maximum):
                evidence[key] = value
        for key in ("cgroup_v2", "scope_searchable", "scope_procs_writable", "delegation_procs_writable"):
            if type(source.get(key)) is bool:
                evidence[key] = source[key]
        controllers = source.get("controllers")
        allowed = {"cpu", "cpuset", "memory", "pids"}
        if isinstance(controllers, list) and all(isinstance(item, str) and item in allowed for item in controllers):
            evidence["controllers"] = sorted(set(controllers))
        elif controllers is None and "controllers" in source:
            evidence["controllers"] = None
    return evidence


def _run_custodian_daemon(attempt_dir):
    """Durable attempt custodian daemon (role=supervisor), born inside scope_path with PR_SET_CHILD_SUBREAPER."""
    attempt_dir = Path(attempt_dir)
    scope_fd = runtime_fd = -1

    def checkpoint(stage):
        nonlocal startup_stage
        startup_stage = stage
        _publish_custodian_startup(attempt_dir, stage)

    startup_stage = "subreaper"
    try:
        checkpoint("subreaper")
        if _LIBC.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0):
            raise OSError(ctypes.get_errno(), "prctl")
        checkpoint("read_plan")
        plan = read_record(attempt_dir / "custodian-plan.json")
        attempt_id = plan["attempt_id"]
        scope_path = Path(plan["scope_path"])
        runtime_dir = Path(plan["runtime_dir"])
        proc_root = Path(plan["proc_root"])
        real_cgroupfs = bool(plan["real_cgroupfs"])
        control_secret = plan["control_secret"]
        probe_token = plan["probe_token"]
        incarnation = plan["incarnation"]
        execs = plan["executables"]

        checkpoint("boot")
        boot_id = BOOT_ID.read_text(encoding="ascii").strip()
        if boot_id != plan["boot_id"]:
            raise LaunchRefusal("GRANT_MISMATCH", "Boot ID changed during custodian birth.")

        checkpoint("scope")
        scope_fd = os.open(scope_path, DIRECTORY_FLAGS)
        scope_st = os.fstat(scope_fd)
        if (str(scope_st.st_dev), str(scope_st.st_ino)) != (plan["scope_device"], plan["scope_inode"]):
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Scope inode changed.")
        checkpoint("runtime")
        runtime_fd = os.open(runtime_dir, DIRECTORY_FLAGS)
        runtime_st = os.fstat(runtime_fd)
        if (str(runtime_st.st_dev), str(runtime_st.st_ino)) != (plan["runtime_device"], plan["runtime_inode"]):
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Runtime inode changed.")

        checkpoint("proc_identity")
        self_pid = os.getpid()
        parsed_self = _parse_stat_identity((proc_root / str(self_pid) / "stat").read_bytes(), self_pid)
        if parsed_self is None:
            raise ValueError("Invalid custodian proc identity")
        self_ticks = parsed_self[1]

        checkpoint("telemetry")
        write_record(
            attempt_dir / "custodian-telemetry.json",
            {
                "schema": "vp.qemu_desk_touch_telemetry/v1",
                "attempt_id": attempt_id,
                "boot_id": boot_id,
                "incarnation": incarnation,
                "born_mono_ns": str(time.monotonic_ns()),
                "seq": 0,
                "operator_touches": 0,
                "retired_sampled": False,
                "retired_mono_ns": None,
            },
            replace=True,
        )
        checkpoint("telemetry_written")
    except Exception as error:
        _publish_custodian_startup(attempt_dir, startup_stage, error=error, exit_status=2)
        for fd in (runtime_fd, scope_fd):
            if fd >= 0:
                os.close(fd)
        if isinstance(error, LaunchRefusal):
            write_record(attempt_dir / "custodian-error.json", {
                "code": error.reply["code"], "reason": error.reply["reason"],
            }, replace=True)
        return 2

    overlay_fd = -1
    ctrl_sock = None
    ready_sock = None
    ctl_srv = None
    child_handles = {}
    exe_fds = {}
    capsule_info = {"container_name": None, "surface_id": None}
    started_ns = time.monotonic_ns()
    native_stage = None
    vm_runtime_fd = None

    def _cleanup_on_error():
        nonlocal overlay_fd
        if capsule_info["container_name"]:
            try:
                subprocess.run(
                    [
                        execs["srf_identity_surface"], "stop",
                        "--container", capsule_info["container_name"],
                        "--state-dir", plan["srf_state_dir"],
                    ],
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False,
                    env={
                        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                        "HOME": plan["capsule_root"],
                        "SRF_IDENTITY_STORE_ROOT": plan["store_root"],
                        "SRF_PROXY_REGISTRY": str(Path(plan["store_root"]) / "proxies.json"),
                        "SRF_CAPSULE_REGISTRY": str(Path(plan["capsule_root"]) / "registry"),
                    },
                )
            except (OSError, subprocess.SubprocessError):
                pass
        for h_pid, (h_ticks, h_pfd) in list(child_handles.items()):
            if h_pfd >= 0:
                try:
                    ac10_pidfd_signal_scoped(
                        pid=h_pid,
                        expected_ticks=h_ticks,
                        expected_boot_id=boot_id,
                        pidfd=h_pfd,
                        scope_fd=scope_fd,
                        scope_identity=(scope_st.st_dev, scope_st.st_ino),
                        proc_root=proc_root,
                        sig=signal.SIGKILL,
                    )
                except (OSError, PermissionError):
                    pass
                try:
                    os.waitpid(h_pid, os.WNOHANG)
                except OSError:
                    pass
                try:
                    os.close(h_pfd)
                except OSError:
                    pass
        for s in (ctrl_sock, ready_sock, ctl_srv):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass
        if overlay_fd >= 0:
            try:
                os.close(overlay_fd)
            except OSError:
                pass
            overlay_fd = -1
        for f in exe_fds.values():
            if f >= 0:
                try:
                    os.close(f)
                except OSError:
                    pass

    try:
        exec_ids = plan["exec_identities"]
        for role_name, path_str in execs.items():
            fd_e = os.open(path_str, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
            exe_fds[role_name] = fd_e
            st_e = os.fstat(fd_e)
            pin_e = exec_ids.get(role_name)
            if isinstance(pin_e, dict):
                if (str(st_e.st_dev), str(st_e.st_ino), int(st_e.st_size)) != (
                    str(pin_e["device"]), str(pin_e["inode"]), int(pin_e["size_bytes"])
                ):
                    raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"Executable {role_name} identity changed before exec.")
            actual_h = hashlib.file_digest(os.fdopen(os.dup(fd_e), "rb"), "sha256").hexdigest()
            os.lseek(fd_e, 0, os.SEEK_SET)
            if actual_h != plan["executable_sha256"][role_name]:
                raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", f"Executable {role_name} digest changed before exec.")

        overlay_fd, overlay_meta = create_verified_private_overlay(
            runtime_fd,
            runtime_dir,
            plan["disk_bytes"],
            execs["mke2fs"],
            execs["qemu_img"],
            None,
        )

        ctrl_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        ctrl_sock.bind(str(runtime_dir / SOCKETS_SPEC["control"]))
        os.chmod(runtime_dir / SOCKETS_SPEC["control"], 0o600)
        ctrl_sock.listen(8)

        ready_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        ready_sock.bind(str(runtime_dir / SOCKETS_SPEC["guest_ready"]))
        os.chmod(runtime_dir / SOCKETS_SPEC["guest_ready"], 0o600)
        ready_sock.listen(8)

        capsule_root = Path(plan["capsule_root"])
        store_root = Path(plan["store_root"])
        srf_state_dir = Path(plan["srf_state_dir"])
        vm_runtime_dir = Path(plan["vm_runtime_dir"])
        reg_dir = capsule_root / "registry"
        for d in (capsule_root, store_root, srf_state_dir, vm_runtime_dir, reg_dir):
            d.mkdir(parents=True, mode=0o700, exist_ok=True)
        # Retain this directory before native startup. A failed launch can be
        # diagnosed without following any replacement path during retirement.
        with ExitStack() as readiness_dirs:
            capsule_fd = os.open(capsule_root, DIRECTORY_FLAGS)
            readiness_dirs.callback(os.close, capsule_fd)
            vm_runtime_fd = os.open("vmrt", DIRECTORY_FLAGS, dir_fd=capsule_fd)

        ctl_sock_path = capsule_root / "ctl.sock"
        if os.path.lexists(ctl_sock_path):
            ctl_sock_path.unlink()
        ctl_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        ctl_srv.bind(str(ctl_sock_path))
        os.chmod(ctl_sock_path, 0o600)
        ctl_srv.listen(8)
        sync_directory(runtime_dir)
        sync_directory(capsule_root)
        sync_directory(attempt_dir)

        # Stage verified native helper binaries from retained verified FDs BEFORE running srf-identity-admin/surface!
        srf_bin_dir = capsule_root / "srf-bin"
        srf_bin_dir.mkdir(mode=0o700, exist_ok=True)
        for link_leaf, role_k in (("srf-identity-surface", "srf_identity_surface"), ("srf-identity-admin", "srf_identity_admin")):
            dst_b = srf_bin_dir / link_leaf
            os.lseek(exe_fds[role_k], 0, os.SEEK_SET)
            with os.fdopen(os.dup(exe_fds[role_k]), "rb") as src_f, open(dst_b, "wb") as dst_f:
                _copy_stream_bounded(src_f, dst_f, 128 * MIB, link_leaf, None, code="DESK_RUNTIME_UNVERIFIED")
                dst_f.flush()
                os.fsync(dst_f.fileno())
            os.lseek(exe_fds[role_k], 0, os.SEEK_SET)
            os.chmod(dst_b, 0o700)
        sync_directory(srf_bin_dir)

        # Provision private same-user identity directory (zero Docker chown helper births!).
        payload_dir = store_root / "profiles" / plan["identity_id"]
        native_env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": str(capsule_root),
            "SRF_IDENTITY_STORE_ROOT": str(store_root),
            "SRF_PROXY_REGISTRY": str(store_root / "proxies.json"),
            "SRF_CAPSULE_REGISTRY": str(reg_dir),
            "SRF_KVM_GID": str(plan["kvm_gid"]),
        }
        r_adm = subprocess.run(
            [
                str(srf_bin_dir / "srf-identity-admin"), "create", "--store-root", str(store_root),
                "--id", plan["identity_id"], "--label", "ARM64 vm", "--browser", "program",
                "--domains", "notepad-vm.invalid",
            ],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False, env=native_env,
        )
        if r_adm.returncode != 0:
            raise LaunchRefusal("DESK_CAPSULE_PROVISION_FAILED", f"srf-identity-admin create failed (rc={r_adm.returncode}).")
        r_show = subprocess.run(
            [str(srf_bin_dir / "srf-identity-admin"), "show", "--store-root", str(store_root), "--id", plan["identity_id"]],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False, env=native_env,
        )
        if r_show.returncode != 0:
            raise LaunchRefusal("DESK_CAPSULE_PROVISION_FAILED", "srf-identity-admin show failed.")
        shown = decode(r_show.stdout)
        if shown.get("profile_id") != plan["identity_id"] or shown.get("browser") != "program":
            raise LaunchRefusal("DESK_CAPSULE_PROVISION_FAILED", "Provisioned identity mismatch.")
        payload_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        os.chmod(payload_dir, 0o700)

        suffix = plan["capsule_suffix"]
        core_commit = plan["source_commit"]
        core_version = plan["core_version"]

        def _reg(comp):
            ver = core_version if comp == "core" else "0.1.1"
            return {
                "endpoint": {"component": comp, "instance": f"{comp}-{suffix}"},
                "hello": {
                    "schema": "hello/v0.2",
                    "contract_version": "v0.2",
                    "component": comp,
                    "component_version": ver,
                    "component_commit": core_commit,
                    "dependencies": [],
                },
            }

        regs = {c: _reg(c) for c in ("core", "ui", "agent", "daemon")}
        core_session_id = f"b5-{suffix}"
        core_cfg = {
            "session_id": core_session_id,
            "core": regs["core"],
            "peers": [regs["ui"], regs["agent"], regs["daemon"]],
        }
        core_cfg_path = attempt_dir / "core-config.json"
        write_record(core_cfg_path, core_cfg, replace=True)
        core_rt_dir = capsule_root / "r"
        core_st_dir = attempt_dir / "core-state"
        core_rt_dir.mkdir(mode=0o700, exist_ok=True)
        core_st_dir.mkdir(mode=0o700, exist_ok=True)
        shm_dir = Path(plan["shm_dir"])
        srf_ram_root = shm_dir.parent / "vqa-ramws" / "opensuperficies" / "os-cu-0"
        for ancestor in (
            shm_dir.parent / "vqa-ramws",
            shm_dir.parent / "vqa-ramws" / "opensuperficies",
            srf_ram_root,
        ):
            ancestor.mkdir(mode=0o700, exist_ok=True)

        profiles_map = {
            plan["identity_id"]: {
                "Kind": "vm",
                "NativeKind": "vm",
                "Program": PROGRAM_ID,
                "RAMRoot": str(srf_ram_root),
                "Display": ":100",
                "Width": 1280,
                "Height": 900,
                "NestedDepth": 0,
                "default_mode": "agent",
                "text_input": "type",
            }
        }
        active_inc_path = Path(plan["active_incarnation_path"])
        delivery_fence = _desk_delivery_fence(active_inc_path)
        with _exclusive_file_lock(delivery_fence) as fd:
            fence_stat = os.fstat(fd)
            if not stat.S_ISREG(fence_stat.st_mode) or fence_stat.st_uid != os.geteuid() or fence_stat.st_mode & 0o077:
                raise LaunchRefusal("DESK_CORE_UNREADY", "Invalid slot delivery fence.")

        stack_env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": str(capsule_root),
            "LANG": "C.UTF-8",
            "PYTHONSAFEPATH": "1",
            "MV_CORE_CONFIG": str(core_cfg_path),
            "MV_DESK_DELIVERY_FENCE": str(delivery_fence),
            "XDG_RUNTIME_DIR": str(core_rt_dir),
            "XDG_STATE_HOME": str(core_st_dir),
            "MV_SESSION_ID": core_session_id,
            "MV_CORE_INSTANCE": regs["core"]["endpoint"]["instance"],
            "MV_DAEMON_INSTANCE": regs["daemon"]["endpoint"]["instance"],
            "MV_COMPONENT_COMMIT": core_commit,
            "MV_CONTRACT_DIR": plan["contracts_dir"],
            "MV_SRF_BIN_DIR": str(srf_bin_dir),
            "MV_SRF_STATE_DIR": str(srf_state_dir),
            "MV_SRF_PROFILES": json.dumps(profiles_map, separators=(",", ":")),
            "MV_SRF_LIVE_RAM_ROOT": str(srf_ram_root),
            "MV_SRF_LIVE_PROFILE": plan["identity_id"],
            "SRF_IDENTITY_STORE_ROOT": str(store_root),
            "SRF_CAPSULE_REGISTRY": str(reg_dir),
            "SRF_PROXY_REGISTRY": str(store_root / "proxies.json"),
        }

        core_pid, core_ticks, core_pfd = _spawn_scoped_fexecve(
            exe_fd=exe_fds["metaviewer_core"],
            argv=[execs["metaviewer_core"]],
            env_map=stack_env,
            scope_fd=scope_fd,
            scope_path=scope_path,
            scope_identity=(scope_st.st_dev, scope_st.st_ino),
            proc_root=proc_root,
            real_cgroupfs=real_cgroupfs,
        )
        child_handles[core_pid] = (core_ticks, core_pfd)

        core_sock_path = core_rt_dir / "metaviewer" / "core.sock"
        deadline = time.monotonic() + float(plan["startup_timeout_s"])
        while not core_sock_path.exists():
            cp_s = _safe_read_stat(proc_root, core_pid)
            if cp_s == "ABSENT" or cp_s is None or cp_s[0] in (b"Z", b"X", b"x"):
                raise LaunchRefusal("DESK_CORE_UNREADY", "metaviewer-core exited before creating socket.")
            if time.monotonic() >= deadline:
                raise LaunchRefusal("DESK_CORE_UNREADY", "metaviewer-core socket did not appear.")
            time.sleep(0.02)

        adap_pid, adap_ticks, adap_pfd = _spawn_scoped_fexecve(
            exe_fd=exe_fds["mv_daemon_adapter"],
            argv=[execs["mv_daemon_adapter"]],
            env_map=stack_env,
            scope_fd=scope_fd,
            scope_path=scope_path,
            scope_identity=(scope_st.st_dev, scope_st.st_ino),
            proc_root=proc_root,
            real_cgroupfs=real_cgroupfs,
        )
        child_handles[adap_pid] = (adap_ticks, adap_pfd)

        ev1_path = core_st_dir / "metaviewer" / "sessions" / core_session_id / "events" / "1.json"
        while not ev1_path.exists():
            ap_s = _safe_read_stat(proc_root, adap_pid)
            if ap_s == "ABSENT" or ap_s is None or ap_s[0] in (b"Z", b"X", b"x"):
                raise LaunchRefusal("DESK_CORE_UNREADY", "mv-daemon-adapter exited before connecting to metaviewer-core.")
            if time.monotonic() >= deadline:
                raise LaunchRefusal("DESK_CORE_UNREADY", "mv-daemon-adapter did not connect to metaviewer-core.")
            time.sleep(0.02)

        # Write vp.srf_vm_resolved_plan/v1 to <srf_state_dir>/direct-vm-plan.json binding exact allowed_scope_pids
        # and the opened writable private.qcow2 (device, inode, size_bytes, header_sha256) BEFORE Core surface create!
        holders_path = vm_runtime_dir / "vm-holders.json"
        vm_exit_path = vm_runtime_dir / "vm-exit.json"
        ready_log_path = vm_runtime_dir / "ready.log"
        spawn_outcome_path = attempt_dir / "spawn-gate-outcome.json"
        pause_enabled = plan.get("pause_at_spawn") is True
        after_start_pause = os.path.lexists(attempt_dir / "pause-after-qemu-start.json")
        exec_ids = plan["exec_identities"]
        ldr_id = exec_ids["qemu_loader"]
        qbin_id = exec_ids["qemu_binary"]
        entry_id = exec_ids["srf_vm_entry"]
        core_session_dir = core_st_dir / "metaviewer" / "sessions" / core_session_id
        direct_vm_plan = {
            "schema": RESOLVED_PLAN_SCHEMA,
            "program_id": PROGRAM_ID,
            "capsule_name": plan["capsule_name"],
            "arch": "aarch64",
            "source_image_id": plan["image_id"],
            "boot_id": boot_id,
            "attempt_id": attempt_id,
            "incarnation": incarnation,
            "kvm_gid": str(plan["kvm_gid"]),
            "guest_cpus": int(plan["guest_cpus"]),
            "guest_mem_mib": int(plan["guest_mem_mib"]),
            "profile_disk_mib": int(plan["disk_bytes"]) // MIB,
            "scope": {
                "path": str(scope_path),
                "device": str(scope_st.st_dev),
                "inode": str(scope_st.st_ino),
                "invocation_id": plan["invocation_id"],
            },
            "guest_dir": plan["guest_dir"],
            "guest_digests": plan["guest_digests"],
            "guest_files": plan["guest_files"],
            "qemu": {
                "loader_path": ldr_id["path"],
                "loader_sha256": ldr_id["sha256"],
                "loader_device": ldr_id["device"],
                "loader_inode": ldr_id["inode"],
                "loader_size_bytes": int(ldr_id["size_bytes"]),
                "library_path": plan["qemu_lib_dir"],
                "binary_path": qbin_id["path"],
                "binary_sha256": qbin_id["sha256"],
                "binary_device": qbin_id["device"],
                "binary_inode": qbin_id["inode"],
                "binary_size_bytes": int(qbin_id["size_bytes"]),
                "data_dir": plan["qemu_data_dir"],
            },
            "entry_binary": entry_id,
            "writable_disk": {
                "path": str(runtime_dir / OVERLAY_LEAF),
                "format": "qcow2",
                "size_bytes": int(plan["disk_bytes"]),
                "device": overlay_meta["device"],
                "inode": overlay_meta["inode"],
                "header_sha256": overlay_meta["header_sha256"],
            },
            "runtime_dir": str(vm_runtime_dir),
            "view_socket": plan["view_socket_path"],
            "ready_log": str(ready_log_path),
            "holders_path": str(holders_path),
            "exit_path": str(vm_exit_path),
            "spawn_gate": {
                "lock_path": str(attempt_dir / "spawn-gate.lock"),
                "outcome_path": str(spawn_outcome_path),
                "stop_fences": [
                    str(attempt_dir / "stop-request.json"),
                    str(attempt_dir / "desk-stop-fenced.json"),
                ],
                "grant_expires_mono_ns": str(plan["grant_expires_mono_ns"]),
                "intent_expires_mono_ns": str(plan["intent_expires_mono_ns"]),
                "intent_journal_path": plan["intent_journal_path"],
                "intent_transaction_id": plan["intent_transaction_id"],
                "intent_receipt_sha256": plan["intent_receipt_sha256"],
                "launch_token": plan["launch_token"],
                "gate_hmac_key": plan["gate_hmac_key"],
                "pause_ready_path": str(attempt_dir / "spawn-gate-paused.json") if pause_enabled else "",
                "pause_release_path": str(attempt_dir / "spawn-gate-release.json") if pause_enabled else "",
                "after_start_ready_path": str(attempt_dir / "after-qemu-start-paused.json") if after_start_pause else "",
                "after_start_release_path": str(attempt_dir / "after-qemu-start-release.json") if after_start_pause else "",
            },
            "input_gate": {
                "lock_path": str(attempt_dir / "input-gate.lock"),
                "evidence_path": str(attempt_dir / "guest-input-gate.json"),
                "active_incarnation_path": str(active_inc_path),
                "core_session_dir": str(core_session_dir),
                "pause_arm_path": str(attempt_dir / "input-pause-at-delivery.json"),
                "pause_ready_path": str(attempt_dir / "input-delivery-paused.json"),
                "pause_release_path": str(attempt_dir / "input-delivery-release.json"),
            },
            "expected_entry_argv": plan["expected_entry_argv"],
            "expected_qemu_argv": plan["expected_qemu_argv"],
            "allowed_scope_pids": [self_pid, core_pid, adap_pid],
        }
        plan_file_path = srf_state_dir / DIRECT_VM_PLAN_LEAF
        write_record(plan_file_path, direct_vm_plan, replace=True)
        os.chmod(plan_file_path, 0o600)

        ui_timeout = min(55.0, max(10.0, float(plan["startup_timeout_s"]) * 0.85))
        ui_sock, ui_reader, ui_seq = _core_connect_role(
            core_sock_path, core_session_id, regs["ui"], regs["core"], timeout_s=ui_timeout
        )
        try:
            started_ns = time.monotonic_ns()
            ui_seq = _core_send_envelope(
                ui_sock,
                core_session_id,
                regs["ui"]["endpoint"],
                regs["core"]["endpoint"],
                ui_seq,
                {
                    "schema": "surface_request/v0.2",
                    "op": "create",
                    "params": {"kind": "vm", "profile_id": plan["identity_id"], "geometry": {"w": 1280, "h": 900}},
                },
            )
            created_surface = None
            initial_frame = None
            ui_buf = bytearray()
            while created_surface is None or initial_frame is None:
                nl_pos = ui_buf.find(b"\n")
                if nl_pos < 0:
                    if time.monotonic() >= deadline:
                        raise LaunchRefusal("DESK_LAUNCH_TIMEOUT", "Timed out waiting for VM surface creation.")
                    r_ui, _, _ = select.select([ui_sock], [], [], 10.0)
                    if not r_ui:
                        ui_seq = _core_send_envelope(
                            ui_sock,
                            core_session_id,
                            regs["ui"]["endpoint"],
                            regs["core"]["endpoint"],
                            ui_seq,
                            {"schema": "surface_request/v0.2", "op": "list", "params": {}},
                        )
                        continue
                    chunk = ui_sock.recv(65536)
                    if not chunk:
                        raise LaunchRefusal("DESK_CAPSULE_START_FAILED", "Core closed stream before VM surface creation completed.")
                    ui_buf.extend(chunk)
                    if len(ui_buf) > (1 << 20) + 1:
                        raise LaunchRefusal("DESK_CAPSULE_START_FAILED", "Core stream frame exceeded limit.")
                    continue
                line = bytes(ui_buf[: nl_pos + 1])
                del ui_buf[: nl_pos + 1]
                body = decode(line).get("body", {})
                if body.get("event") in ("error", "refused"):
                    if spawn_outcome_path.is_file():
                        outcome = _read_custodian_spawn_outcome(attempt_dir, plan)
                        if outcome.get("gate_closed") is True and outcome.get("spawned") is False:
                            reason_tok = outcome.get("reason")
                            if reason_tok in ("stop_fence", "stop_fenced"):
                                raise LaunchRefusal("DESK_STOP_REQUESTED", "VM spawn gate fenced by concurrent stop request.")
                            if reason_tok == "grant_expired":
                                raise LaunchRefusal("GRANT_EXPIRED", "Desk grant expired at the serialized VM spawn gate.")
                            if reason_tok == "intent_expired":
                                raise LaunchRefusal("DESK_LAUNCH_INTENT_EXPIRED", "Launch intent expired at the serialized VM spawn gate.")
                            if reason_tok == "artifact_substituted":
                                raise LaunchRefusal("DESK_RUNTIME_UNVERIFIED", "Verified executable, guest artifact, or writable disk was substituted before VM spawn.")
                            if reason_tok == "authority_mismatch":
                                raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", "Launch intent authority record failed verification at the native VM spawn gate.")
                    native_stage = _native_vm_refusal_stage(body)
                    raise LaunchRefusal(
                        "DESK_CAPSULE_START_FAILED",
                        "Core refused direct VM capsule creation.",
                    )
                if body.get("event") == "created":
                    created_surface = body["data"]["surface"]
                elif body.get("event") == "frame_ready":
                    initial_frame = body["data"]["frame_ref"]
        finally:
            ui_reader.close()
            ui_sock.close()

        actual_container = plan["capsule_name"]
        capsule_info.update(container_name=actual_container, surface_id=created_surface["surface_id"])

        if not holders_path.is_file():
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "srf-vm-entry did not publish vm-holders.json.")
        holders_doc = read_record(holders_path)
        entry_pid = int(holders_doc["entry_pid"])
        entry_ticks = str(holders_doc["entry_start_ticks"])
        qemu_pid = int(holders_doc["qemu_pid"])
        qemu_ticks = str(holders_doc["qemu_start_ticks"])

        entry_pfd = os.pidfd_open(entry_pid, 0) if _fs_magic(proc_root) == PROC_SUPER_MAGIC else -1
        entry_parsed = _safe_read_stat(proc_root, entry_pid)
        if entry_parsed in ("ABSENT", None) or str(entry_parsed[1]) != entry_ticks:
            if entry_pfd >= 0:
                os.close(entry_pfd)
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "srf-vm-entry PID or start_ticks changed during birth.")
        child_handles[entry_pid] = (entry_ticks, entry_pfd)

        qemu_parsed = _safe_read_stat(proc_root, qemu_pid)
        if qemu_parsed in ("ABSENT", None) or str(qemu_parsed[1]) != qemu_ticks or qemu_parsed[0] in (b"Z", b"X", b"x"):
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "qemu-system-aarch64 exited or changed identity during birth.")

        ok_q, q_err = _verify_qemu_process_bindings(
            proc_root,
            qemu_pid,
            overlay_meta,
            qbin_id,
            plan["guest_files"] if plan.get("real_guest_rootfs_open", True) else None,
        )
        if not ok_q:
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"QEMU process failed writable-disk/binary binding check: {q_err}.")

        actual_view_sock = Path(plan["view_socket_path"])
        if not actual_view_sock.exists():
            raise LaunchRefusal(
                "DESK_TRANSPORT_UNREADY",
                "Direct VM did not expose the guest-to-host xpra socket.",
            )

        relay_pid, relay_ticks, relay_pfd = _spawn_scoped_fexecve(
            exe_fd=exe_fds["python"],
            argv=[execs["python"], "-I", "-B", execs["launcher"], "--xpra-relay-daemon", str(attempt_dir)],
            env_map=_scoped_python_env("/usr/bin:/bin"),
            scope_fd=scope_fd,
            scope_path=scope_path,
            scope_identity=(scope_st.st_dev, scope_st.st_ino),
            proc_root=proc_root,
            real_cgroupfs=real_cgroupfs,
        )
        child_handles[relay_pid] = (relay_ticks, relay_pfd)

        while not (attempt_dir / "xpra-relay-ready.json").exists():
            if time.monotonic() >= deadline:
                raise LaunchRefusal("DESK_TRANSPORT_UNREADY", "Scoped xpra relay helper did not become ready.")
            time.sleep(0.01)

        if not probe_xpra_socket(
            runtime_dir / SOCKETS_SPEC["xpra"],
            probe_token=probe_token,
            expected_peer_pid=relay_pid,
            timeout_s=5.0,
        ):
            raise LaunchRefusal("DESK_TRANSPORT_UNREADY", "Native xpra hello/disconnect probe across guest bridge failed.")

        expected_member_pids = {qemu_pid, self_pid, entry_pid, core_pid, adap_pid, relay_pid}
        settle_deadline = time.monotonic() + 1.0
        while time.monotonic() < settle_deadline:
            scoped_now = {int(x) for x in _cg_read_text_at(scope_fd, "cgroup.procs").split() if x.isdigit()}
            if scoped_now == expected_member_pids:
                break
            time.sleep(0.02)
        scoped_final = {int(x) for x in _cg_read_text_at(scope_fd, "cgroup.procs").split() if x.isdigit()}
        if scoped_final != expected_member_pids:
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Unaccounted or missing scoped tasks at publication.",
            )

        members = [
            {"pid": qemu_pid, "role": "runtime", "start_ticks": str(qemu_ticks)},
            {"pid": self_pid, "role": "supervisor", "start_ticks": str(self_ticks)},
            {"pid": entry_pid, "role": "helper", "start_ticks": str(entry_ticks)},
            {"pid": core_pid, "role": "helper", "start_ticks": str(core_ticks)},
            {"pid": adap_pid, "role": "helper", "start_ticks": str(adap_ticks)},
            {"pid": relay_pid, "role": "helper", "start_ticks": str(relay_ticks)},
        ]
        inventory = {
            "schema": "vp.qemu_desk_launch/v1",
            "claim": plan["claim"],
            "incarnation": incarnation,
            "scope": {
                "path": str(scope_path),
                "device": str(scope_st.st_dev),
                "inode": str(scope_st.st_ino),
                "invocation_id": plan["invocation_id"],
            },
            "members": members,
            "sockets": SOCKETS_SPEC,
            "overlay_path": OVERLAY_LEAF,
        }
        custody_record = {
            "schema": "vp.qemu_desk_custody/v2",
            "phase": "ready",
            "run_id": plan.get("run_id"),
            "tools_invocation_id": plan.get("tools_invocation_id"),
            "logical_desk_id": plan.get("logical_desk_id"),
            "active_incarnation_path": str(active_inc_path),
            "boot_id": boot_id,
            "attempt_id": attempt_id,
            "claim": plan["claim"],
            "incarnation": incarnation,
            "intent_transaction_id": plan["intent_transaction_id"],
            "intent_receipt_sha256": plan["intent_receipt_sha256"],
            "launch_token": plan.get("launch_token"),
            "gate_hmac_key": plan["gate_hmac_key"],
            "control_secret": control_secret,
            "probe_token": probe_token,
            "cgroup_root": plan["cgroup_root"],
            "cgroup_mount_root": plan["cgroup_mount_root"],
            "runtime_root": plan["runtime_root"],
            "proc_root": str(proc_root),
            "real_cgroupfs": real_cgroupfs,
            "real_guest_rootfs_open": bool(plan.get("real_guest_rootfs_open", True)),
            "guardian_limits": plan["guardian_limits"],
            "scope": inventory["scope"],
            "runtime": {"path": str(runtime_dir), "device": str(runtime_st.st_dev), "inode": str(runtime_st.st_ino)},
            "shm": {"path": str(shm_dir), "device": plan["shm_device"], "inode": plan["shm_inode"]},
            "capsule_dir": {"path": str(capsule_root), "device": plan["capsule_device"], "inode": plan["capsule_inode"]},
            "overlay": overlay_meta,
            "custodian": {"pid": self_pid, "start_ticks": str(self_ticks), "ctl_socket": str(ctl_sock_path)},
            "vm_holders": {
                "entry_pid": entry_pid,
                "entry_start_ticks": str(entry_ticks),
                "qemu_pid": qemu_pid,
                "qemu_start_ticks": str(qemu_ticks),
                "relay_pid": relay_pid,
                "relay_start_ticks": str(relay_ticks),
                "qemu_binary_path": execs["qemu_binary"],
                "qemu_binary": qbin_id,
                "qemu_loader": ldr_id,
                "srf_surface_binary": exec_ids.get("srf_identity_surface"),
                "guest_files": plan["guest_files"],
                "holders_path": str(holders_path),
                "exit_path": str(vm_exit_path),
            },
            "capsule": {
                "identity_id": plan["identity_id"],
                "container_name": actual_container,
                "image_id": plan["image_id"],
                "capsule_root": str(capsule_root),
                "store_root": str(store_root),
                "srf_state_dir": str(srf_state_dir),
                "vm_runtime_dir": str(vm_runtime_dir),
                "plan_path": str(plan_file_path),
                "view_socket_path": str(actual_view_sock),
                "core_socket_path": str(core_sock_path),
                "core_state_dir": str(core_st_dir),
                "core_session_id": core_session_id,
                "core_regs": regs,
                "surface_id": created_surface["surface_id"],
                "initial_frame": initial_frame,
                "srf_surface_path": str(srf_bin_dir / "srf-identity-surface"),
            },
            "inventory": inventory,
        }
        custody_record["custody_hmac"] = _custody_seal(control_secret, custody_record)
        write_record(attempt_dir / "desk-custody.json", custody_record, replace=True)
        write_record(attempt_dir / "custodian-ready.json", {"ready": True, "pid": self_pid}, replace=True)
    except BaseException as exc:
        record = _custodian_refusal_record(attempt_dir, plan, time.monotonic_ns() - started_ns, exc, native_stage,
                                           vm_runtime_fd=vm_runtime_fd)
        # Snapshot before cleanup. Publish the completion marker after cleanup so
        # the parent cannot race this custodian when it starts retirement.
        _cleanup_on_error()
        write_record(attempt_dir / "custodian-error.json", record, replace=True)
        os.close(runtime_fd)
        os.close(scope_fd)
        return 3 if isinstance(exc, LaunchRefusal) else 4
    finally:
        if vm_runtime_fd is not None:
            os.close(vm_runtime_fd)

    for f in exe_fds.values():
        if f >= 0:
            try:
                os.close(f)
            except OSError:
                pass
    exe_fds.clear()

    sel = selectors.DefaultSelector()
    sel.register(ctl_srv, selectors.EVENT_READ, "ctl")
    sel.register(ctrl_sock, selectors.EVENT_READ, "RuntimeCtrl")
    sel.register(ready_sock, selectors.EVENT_READ, "RuntimeReady")

    retiring = False
    exits = {}

    def _reap_children_nonblock():
        while True:
            try:
                wpid, wst = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                break
            if wpid <= 0:
                break
            exits[str(wpid)] = (
                {"kind": "signal", "signal": os.WTERMSIG(wst)}
                if os.WIFSIGNALED(wst)
                else {"kind": "exit", "code": os.WEXITSTATUS(wst) if os.WIFEXITED(wst) else 0}
            )

    try:
        while not retiring:
            _reap_children_nonblock()
            for key, _ in sel.select(timeout=0.1):
                if key.data in ("RuntimeCtrl", "RuntimeReady"):
                    try:
                        c, _ = key.fileobj.accept()
                        c.close()
                    except OSError:
                        pass
                elif key.data == "ctl":
                    try:
                        conn, _ = ctl_srv.accept()
                    except OSError:
                        continue
                    with conn:
                        conn.settimeout(5.0)
                        try:
                            raw_cred = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, UCRED_STRUCT.size)
                            _, peer_uid, _ = UCRED_STRUCT.unpack(raw_cred)
                        except OSError:
                            continue
                        if peer_uid != os.getuid():
                            conn.sendall(b'{"ok":false,"error":"foreign_uid"}\n')
                            continue
                        raw_cmd = conn.recv(8192)
                        try:
                            req = decode(raw_cmd)
                        except ValueError:
                            conn.sendall(b'{"ok":false,"error":"invalid_json"}\n')
                            continue
                        if not isinstance(req, dict) or not hmac.compare_digest(str(req.get("secret", "")), control_secret):
                            conn.sendall(b'{"ok":false,"error":"unauthorized"}\n')
                            continue
                        op = req.get("op")
                        if op == "STATUS":
                            conn.sendall(canonical({"ok": True, "pid": self_pid, "start_ticks": self_ticks}) + b"\n")
                        elif op == "RETIRE":
                            cap = custody_record["capsule"]
                            vm_h = custody_record["vm_holders"]
                            stop_ok = True
                            try:
                                ui_s, ui_r, u_seq = _core_connect_role(
                                    cap["core_socket_path"], cap["core_session_id"],
                                    cap["core_regs"]["ui"], cap["core_regs"]["core"], timeout_s=18.0
                                )
                                try:
                                    _core_send_envelope(
                                        ui_s, cap["core_session_id"],
                                        cap["core_regs"]["ui"]["endpoint"], cap["core_regs"]["core"]["endpoint"],
                                        u_seq,
                                        {"schema": "surface_request/v0.2", "op": "destroy", "params": {"surface_id": cap["surface_id"]}},
                                    )
                                    ui_r.readline(65536)
                                finally:
                                    ui_r.close()
                                    ui_s.close()
                            except BaseException:
                                pass

                            _reap_children_nonblock()
                            vm_inst_file = Path(cap["srf_state_dir"]) / f"{cap['container_name']}.vm-instance.json"
                            cap_state_file = Path(cap["srf_state_dir"]) / f"{cap['container_name']}.json"
                            r_stop = None
                            if os.path.lexists(vm_inst_file) or os.path.lexists(cap_state_file):
                                try:
                                    r_stop = subprocess.run(
                                        [cap["srf_surface_path"], "stop", "--container", cap["container_name"], "--state-dir", cap["srf_state_dir"]],
                                        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=25, check=False,
                                        env=native_env,
                                    )
                                except (OSError, subprocess.SubprocessError):
                                    r_stop = None
                                    stop_ok = False
                                _reap_children_nonblock()
                            if r_stop is not None and r_stop.returncode == 0 and r_stop.stdout.strip():
                                try:
                                    stop_doc = decode(r_stop.stdout.encode("utf-8"))
                                    if stop_doc.get("removed_verified") is not True:
                                        stop_ok = False
                                except ValueError:
                                    stop_ok = False
                            elif not os.path.lexists(vm_inst_file) and not os.path.lexists(cap_state_file):
                                # Core's destroy request already completed verified srf-identity-surface stop; verify holders exited!
                                for h_pid, h_ticks in ((vm_h.get("entry_pid"), vm_h.get("entry_start_ticks")),
                                                       (vm_h.get("qemu_pid"), vm_h.get("qemu_start_ticks"))):
                                    if type(h_pid) is int and h_pid > 1:
                                        h_st = _safe_read_stat(proc_root, h_pid)
                                        if h_st not in ("ABSENT", None) and str(h_st[1]) == str(h_ticks) and h_st[0] not in (b"Z", b"X", b"x"):
                                            stop_ok = False
                            else:
                                stop_ok = False
                            if not stop_ok:
                                conn.sendall(b'{"ok":false,"error":"direct_vm_stop_unverified"}\n')
                                continue

                            # Sample final touch telemetry through retirement BEFORE stopping Core/relay!
                            human_ev = _count_core_human_events(cap["core_state_dir"], cap["core_session_id"])
                            relay_tel = read_record(attempt_dir / "relay-telemetry.json") if (attempt_dir / "relay-telemetry.json").exists() else {}
                            op_sessions = int(relay_tel.get("operator_client_sessions", 0))
                            tel_doc = read_record(attempt_dir / "custodian-telemetry.json")
                            tel_doc["operator_touches"] = max(int(tel_doc.get("operator_touches", 0)), human_ev + op_sessions)
                            tel_doc["retired_sampled"] = True
                            tel_doc["retired_mono_ns"] = str(time.monotonic_ns())
                            write_record(attempt_dir / "custodian-telemetry.json", tel_doc, replace=True)

                            for c_pid, (c_ticks, c_pfd) in list(child_handles.items()):
                                if c_pfd >= 0:
                                    try:
                                        ac10_pidfd_signal_scoped(
                                            pid=c_pid,
                                            expected_ticks=c_ticks,
                                            expected_boot_id=boot_id,
                                            pidfd=c_pfd,
                                            scope_fd=scope_fd,
                                            scope_identity=(scope_st.st_dev, scope_st.st_ino),
                                            proc_root=proc_root,
                                            sig=signal.SIGTERM,
                                        )
                                    except (OSError, PermissionError):
                                        pass
                            deadline_r = time.monotonic() + 3.0
                            while time.monotonic() < deadline_r:
                                _reap_children_nonblock()
                                if all(str(c_pid) in exits for c_pid in child_handles):
                                    break
                                time.sleep(0.02)

                            used_kill_backstop = False
                            for c_pid, (c_ticks, c_pfd) in list(child_handles.items()):
                                if str(c_pid) not in exits and c_pfd >= 0:
                                    try:
                                        if ac10_pidfd_signal_scoped(
                                            pid=c_pid,
                                            expected_ticks=c_ticks,
                                            expected_boot_id=boot_id,
                                            pidfd=c_pfd,
                                            scope_fd=scope_fd,
                                            scope_identity=(scope_st.st_dev, scope_st.st_ino),
                                            proc_root=proc_root,
                                            sig=signal.SIGKILL,
                                        ):
                                            used_kill_backstop = True
                                    except (OSError, PermissionError):
                                        pass
                            deadline_k = time.monotonic() + 2.0
                            while time.monotonic() < deadline_k:
                                _reap_children_nonblock()
                                if all(str(c_pid) in exits for c_pid in child_handles):
                                    break
                                time.sleep(0.02)
                            for _, (_, c_pfd) in list(child_handles.items()):
                                if c_pfd >= 0:
                                    try:
                                        os.close(c_pfd)
                                    except OSError:
                                        pass
                            child_handles.clear()

                            # Collect genuine observed WaitStatus of QEMU from srf-vm-entry's vm-exit.json!
                            if str(vm_h["qemu_pid"]) not in exits:
                                vm_exit_rec = _read_vm_exit_record(
                                    vm_h["exit_path"], vm_h["qemu_pid"], vm_h["qemu_start_ticks"]
                                )
                                if vm_exit_rec is not None:
                                    exits[str(vm_h["qemu_pid"])] = vm_exit_rec

                            for s, p in ((ctrl_sock, runtime_dir / SOCKETS_SPEC["control"]),
                                         (ready_sock, runtime_dir / SOCKETS_SPEC["guest_ready"])):
                                try:
                                    sel.unregister(s)
                                except Exception:
                                    pass
                                s.close()
                                try:
                                    p.unlink()
                                except OSError:
                                    pass
                            ctrl_sock = None
                            ready_sock = None
                            if overlay_fd >= 0:
                                os.close(overlay_fd)
                                overlay_fd = -1

                            exits[str(self_pid)] = {"kind": "exit", "code": 0}
                            retired_receipt = {
                                "schema": "vp.qemu_desk_custodian_retired/v1",
                                "attempt_id": attempt_id,
                                "boot_id": boot_id,
                                "incarnation": incarnation,
                                "custodian_pid": self_pid,
                                "custodian_start_ticks": str(self_ticks),
                                "backstop": "reconciled" if used_kill_backstop else "none",
                                "custodian_handles_closed": True,
                                "exits": exits,
                            }
                            retired_receipt["custody_hmac"] = _custody_seal(control_secret, retired_receipt)
                            write_record(attempt_dir / "custodian-retired.json", retired_receipt, replace=True)
                            conn.sendall(canonical({"ok": True, "retired": True}) + b"\n")
                            retiring = True
                            break
    finally:
        sel.close()
        for s in (ctrl_sock, ready_sock, ctl_srv):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass
        try:
            (Path(plan["capsule_root"]) / "ctl.sock").unlink()
        except OSError:
            pass
        if overlay_fd >= 0:
            try:
                os.close(overlay_fd)
            except OSError:
                pass
        os.close(runtime_fd)
        os.close(scope_fd)
    return 0


def _resolve_context(attempt_dir, *, env=None):
    bound_cfg = _BOUND_OWNER.get("config")
    bound_limits = _BOUND_OWNER.get("policy_limits")
    bound_env = _BOUND_OWNER.get("env") if env is None else env
    persisted_path = Path(attempt_dir) / "desk-custody.json"
    persisted = None
    if os.path.lexists(persisted_path):
        try:
            persisted = read_record(persisted_path)
        except (OSError, ValueError):
            persisted = "CORRUPT"
    p_dict = persisted if isinstance(persisted, dict) else None
    cgroup_root = (
        bound_env.cgroup_root if (bound_env and bound_env.cgroup_root is not None)
        else Path(bound_cfg["cgroup_root"]) if (bound_cfg and "cgroup_root" in bound_cfg)
        else Path(p_dict["cgroup_root"]) if (p_dict and "cgroup_root" in p_dict)
        else None
    )
    runtime_root = (
        bound_env.runtime_root if (bound_env and bound_env.runtime_root is not None)
        else Path(bound_cfg["runtime_root"]) if (bound_cfg and "runtime_root" in bound_cfg)
        else Path(p_dict["runtime_root"]) if (p_dict and "runtime_root" in p_dict)
        else None
    )
    proc_root = (
        bound_env.proc_root if bound_env is not None
        else Path(bound_cfg.get("proc_root", "/proc")) if bound_cfg is not None
        else Path(p_dict.get("proc_root", "/proc")) if p_dict is not None
        else Path("/proc")
    )
    if bound_env is None:
        effective_env = LaunchEnv(
            cgroup_root=cgroup_root,
            runtime_root=runtime_root,
            proc_root=proc_root,
            cgroup_mount_root=Path(p_dict["cgroup_mount_root"]) if (p_dict and "cgroup_mount_root" in p_dict) else Path("/sys/fs/cgroup"),
        )
    else:
        effective_env = bound_env
        if effective_env.cgroup_root is None and cgroup_root is not None:
            effective_env.cgroup_root = cgroup_root
        if effective_env.runtime_root is None and runtime_root is not None:
            effective_env.runtime_root = runtime_root
    return effective_env, bound_cfg, bound_limits, persisted


def _remove_verified_tree(target_path, expected_identity, recovery):
    """Remove a directory tree ONLY after proving its (st_dev, st_ino) via O_NOFOLLOW dir_fd."""
    target_path = Path(target_path)
    if not os.path.lexists(target_path):
        return
    try:
        top_fd = os.open(target_path, DIRECTORY_FLAGS)
    except OSError as error:
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Cannot open owned directory {target_path} for cleanup: {error}.", recovery) from error

    def _clear_dir_fd(dfd):
        for entry in os.scandir(dfd):
            if entry.is_dir(follow_symlinks=False):
                sub_fd = os.open(entry.name, DIRECTORY_FLAGS, dir_fd=dfd)
                try:
                    _clear_dir_fd(sub_fd)
                finally:
                    os.close(sub_fd)
                os.rmdir(entry.name, dir_fd=dfd)
            else:
                os.unlink(entry.name, dir_fd=dfd)

    try:
        st = os.fstat(top_fd)
        if expected_identity is not None and (str(st.st_dev), str(st.st_ino)) != (
            str(expected_identity[0]), str(expected_identity[1])
        ):
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                f"Refusing to delete {target_path}: recorded inode {expected_identity} != actual {(st.st_dev, st.st_ino)}.",
                recovery,
            )
        _clear_dir_fd(top_fd)
    finally:
        os.close(top_fd)
    parent_fd = os.open(target_path.parent, DIRECTORY_FLAGS)
    try:
        chk = os.stat(target_path.name, dir_fd=parent_fd, follow_symlinks=False)
        if expected_identity is not None and (str(chk.st_dev), str(chk.st_ino)) != (
            str(expected_identity[0]), str(expected_identity[1])
        ):
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Directory {target_path} replaced before rmdir.", recovery)
        os.rmdir(target_path.name, dir_fd=parent_fd)
        os.fsync(parent_fd)
    finally:
        os.close(parent_fd)


def _resolve_attempt_run_and_invocation(attempt_dir, attempt_id, bound_cfg=None, persisted=None, outcome_doc=None):
    attempt_dir = Path(attempt_dir)
    run_id = None
    tools_inv = None
    header_p = attempt_dir / "attempt.json"
    if os.path.lexists(header_p):
        try:
            hdr = read_record(header_p)
            if isinstance(hdr, dict):
                if isinstance(hdr.get("run"), str) and hdr["run"]:
                    run_id = hdr["run"]
                if isinstance(hdr.get("tools_invocation_id"), str) and hdr["tools_invocation_id"]:
                    tools_inv = hdr["tools_invocation_id"]
        except (OSError, ValueError):
            pass
    if run_id is None:
        leaf = attempt_dir.name
        if leaf.startswith("desk-") and len(leaf) == 37 and re.fullmatch(r"[0-9a-f]{32}", leaf[5:]):
            run_id = leaf[5:]
        elif isinstance(attempt_id, str) and attempt_id:
            run_id = attempt_id
    scope_inv = None
    if isinstance(persisted, dict) and isinstance(persisted.get("scope"), dict):
        cand_sinv = persisted["scope"].get("invocation_id")
        if isinstance(cand_sinv, str) and cand_sinv:
            scope_inv = cand_sinv
    if scope_inv is None and isinstance(outcome_doc, dict):
        cand_oinv = outcome_doc.get("scope_invocation_id")
        if isinstance(cand_oinv, str) and cand_oinv:
            scope_inv = cand_oinv
    if tools_inv is None and isinstance(bound_cfg, dict):
        ll_p = bound_cfg.get("live_lines")
        sk_p = bound_cfg.get("socket_path")
        if isinstance(ll_p, str) and ll_p and isinstance(sk_p, str) and sk_p:
            try:
                import b5_desk_preflight as _pf
                pub, prob = _pf.ledger_publication(Path(ll_p), Path(sk_p))
                if not prob and isinstance(pub, dict) and isinstance(pub.get("invocation_id"), str) and pub["invocation_id"]:
                    tools_inv = pub["invocation_id"]
            except Exception:
                pass
    invocation_id = scope_inv or tools_inv or (f"pre-custodian:{attempt_id}" if attempt_id else (f"pre-custodian:{run_id}" if run_id else None))
    return run_id, invocation_id, scope_inv, tools_inv


def _record_never_spawned(
    attempt_dir,
    launch_token=None,
    reason="gate_closed_before_birth",
    *,
    run_id=None,
    attempt_id=None,
    boot_id=None,
    intent_receipt=None,
    persisted=None,
    outcome_doc=None,
    custody_stage=None,
):
    attempt_dir = Path(attempt_dir)
    bound_cfg = _BOUND_OWNER.get("config")
    if intent_receipt is None and os.path.lexists(attempt_dir / "launch-intent.json"):
        try:
            j_doc = read_record(attempt_dir / "launch-intent.json")
            if isinstance(j_doc, dict) and isinstance(j_doc.get("intent_receipt"), dict):
                intent_receipt = j_doc["intent_receipt"]
        except (OSError, ValueError):
            intent_receipt = None
    if launch_token is None and isinstance(intent_receipt, dict):
        launch_token = intent_receipt.get("launch_token")
    if attempt_id is None and isinstance(intent_receipt, dict):
        attempt_id = intent_receipt.get("attempt_id")
    if attempt_id is None and isinstance(persisted, dict):
        attempt_id = persisted.get("attempt_id")
    if boot_id is None:
        boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    resolved_run, invocation_id, scope_inv, tools_inv = _resolve_attempt_run_and_invocation(
        attempt_dir, attempt_id, bound_cfg=bound_cfg, persisted=persisted, outcome_doc=outcome_doc
    )
    if run_id is None:
        run_id = resolved_run
    stage = custody_stage or ("spawn_gate_closed" if isinstance(outcome_doc, dict) else "pre_custodian")
    intent_tx = intent_receipt.get("transaction_id") if isinstance(intent_receipt, dict) else None
    intent_sha = digest(intent_receipt) if isinstance(intent_receipt, dict) else None
    doc = {
        "schema": "vp.qemu_desk_never_spawned/v1",
        "run_id": run_id,
        "attempt_id": attempt_id,
        "boot_id": boot_id,
        "invocation_id": invocation_id,
        "scope_invocation_id": scope_inv,
        "tools_invocation_id": tools_inv,
        "custody_stage": stage,
        "intent_issued": isinstance(intent_receipt, dict),
        "gate_closed": True,
        "spawn_in_progress": False,
        "spawned": False,
        "launch_token": launch_token,
        "intent_transaction_id": intent_tx,
        "intent_receipt_sha256": intent_sha,
        "outcome_sha256": digest(outcome_doc) if isinstance(outcome_doc, dict) else None,
        "reason": reason,
        "recorded_mono_ns": str(time.monotonic_ns()),
    }
    if isinstance(persisted, dict) and isinstance(persisted.get("control_secret"), str) and SHA256_RE.fullmatch(persisted["control_secret"]):
        doc["custody_hmac"] = _custody_seal(persisted["control_secret"], doc)
    if isinstance(bound_cfg, dict) and isinstance(bound_cfg.get("main_signer"), dict) and isinstance(bound_cfg.get("tools_signer"), dict):
        try:
            _, _, sign_main = load_signers(bound_cfg)
            doc = sign_main(doc)
        except Exception:
            pass
    write_record(attempt_dir / "desk-never-spawned.json", doc, replace=True)
    return doc


def _seal_gate_outcome_python(hmac_key_hex, outcome_doc):
    clean = {k: v for k, v in outcome_doc.items() if k != "gate_hmac"}
    return hmac.new(bytes.fromhex(hmac_key_hex), canonical(clean), hashlib.sha256).hexdigest()


def _holders_closed_unspawned(holders_doc, persisted):
    if holders_doc is None:
        return True
    if not isinstance(holders_doc, dict) or not isinstance(persisted, dict):
        return False
    return (
        holders_doc.get("schema") == "vp.srf_vm_holders/v1"
        and holders_doc.get("phase") == "aborted_unspawned"
        and holders_doc.get("qemu_pid") == 0
        and holders_doc.get("qemu_start_ticks") == ""
        and holders_doc.get("attempt_id") == persisted.get("attempt_id")
        and holders_doc.get("boot_id") == persisted.get("boot_id")
        and holders_doc.get("incarnation") == persisted.get("incarnation")
        and holders_doc.get("intent_receipt_sha256") == persisted.get("intent_receipt_sha256")
        and holders_doc.get("launch_token") == persisted.get("launch_token")
    )


def _holders_recorded_birth(outcome_doc, holders_doc):
    if isinstance(outcome_doc, dict) and (outcome_doc.get("spawned") is True or int(outcome_doc.get("qemu_pid") or 0) > 0):
        return True
    if isinstance(holders_doc, dict) and (holders_doc.get("phase") == "born" or int(holders_doc.get("qemu_pid") or 0) > 0):
        return True
    return False


def _verify_spawn_gate_record(outcome_doc, persisted, scope_inv):
    """Verify the MAC and the complete attempt and intent binding."""
    if not isinstance(outcome_doc, dict) or not isinstance(persisted, dict):
        return False
    if outcome_doc.get("schema") != "vp.spawn_gate_outcome/v1":
        return False
    gate_key = persisted.get("gate_hmac_key")
    gate_mac = outcome_doc.get("gate_hmac")
    if (not isinstance(gate_key, str)
            or not SHA256_RE.fullmatch(gate_key)
            or not isinstance(gate_mac, str)
            or not SHA256_RE.fullmatch(gate_mac)):
        return False
    expected_mac = _seal_gate_outcome_python(gate_key, outcome_doc)
    if not hmac.compare_digest(gate_mac, expected_mac):
        return False
    return (
        outcome_doc.get("attempt_id") == persisted.get("attempt_id")
        and outcome_doc.get("boot_id") == persisted.get("boot_id")
        and outcome_doc.get("incarnation") == persisted.get("incarnation")
        and outcome_doc.get("scope_invocation_id") == scope_inv
        and outcome_doc.get("intent_transaction_id") == persisted.get("intent_transaction_id")
        and outcome_doc.get("intent_receipt_sha256") == persisted.get("intent_receipt_sha256")
        and outcome_doc.get("launch_token") == persisted.get("launch_token")
    )


def _verify_closed_spawn_gate_outcome(outcome_doc, persisted, holders_state):
    """Return True ONLY if an authenticated attempt-bound SpawnGate decision proves zero births."""
    if isinstance(holders_state, bool):
        if holders_state:
            return False
    elif not _holders_closed_unspawned(holders_state, persisted):
        return False
    scope_inv = (persisted.get("scope") or {}).get("invocation_id") if isinstance(persisted, dict) else None
    return (
        _verify_spawn_gate_record(outcome_doc, persisted, scope_inv)
        and outcome_doc.get("gate_closed") is True
        and outcome_doc.get("spawn_in_progress") is False
        and outcome_doc.get("spawned") is False
        and outcome_doc.get("qemu_pid") == 0
    )


def _reap_owned_scope_and_persist_zero(attempt_dir, persisted, effective_env, boot_id, recovery):
    """Drain an owned scope to kernel populated=0 via verified scope_fd, persist bound scope-populated-zero.json, and remove scope/runtime trees."""
    scope_meta = persisted["scope"]
    scope_path = Path(scope_meta["path"])
    runtime_meta = persisted["runtime"]
    runtime_dir = Path(runtime_meta["path"])
    proc_root = Path(persisted.get("proc_root", effective_env.proc_root))
    real_cgroupfs = bool(persisted.get("real_cgroupfs", True))
    control_secret = persisted.get("control_secret")
    cap_dir_meta = persisted.get("capsule_dir")
    cust_meta = persisted.get("custodian")

    if isinstance(cap_dir_meta, dict) and os.path.lexists(cap_dir_meta.get("path", "")):
        c_st = Path(cap_dir_meta["path"]).lstat()
        if (str(c_st.st_dev), str(c_st.st_ino)) != (str(cap_dir_meta["device"]), str(cap_dir_meta["inode"])):
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Capsule directory inode changed before interrupted-birth recovery; refusing to touch substituted desk.",
                recovery,
            )
    if os.path.lexists(runtime_dir):
        r_st = runtime_dir.lstat()
        if (str(r_st.st_dev), str(r_st.st_ino)) != (str(runtime_meta["device"]), str(runtime_meta["inode"])):
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Runtime directory inode changed before interrupted-birth recovery; refusing to touch substituted desk.",
                recovery,
            )
    ctl_cand = None
    if isinstance(cust_meta, dict) and isinstance(cust_meta.get("ctl_socket"), str) and cust_meta["ctl_socket"]:
        ctl_cand = Path(cust_meta["ctl_socket"])
    elif isinstance(cap_dir_meta, dict) and isinstance(cap_dir_meta.get("path"), str):
        ctl_cand = Path(cap_dir_meta["path"]) / "ctl.sock"
    if ctl_cand is not None and os.path.lexists(ctl_cand) and isinstance(cust_meta, dict) and "pid" in cust_meta and "start_ticks" in cust_meta:
        ctl_st = ctl_cand.lstat()
        if not stat.S_ISSOCK(ctl_st.st_mode) or ctl_st.st_uid != os.getuid():
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Custodian control socket is unsafe during recovery.", recovery)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC) as cs:
                cs.settimeout(1.5)
                cs.connect(str(ctl_cand))
                if not _verify_custodian_peer(cs, cust_meta, scope_meta, boot_id, proc_root):
                    raise LaunchRefusal(
                        "DESK_CUSTODY_UNPROVED",
                        "Custodian control socket peer failed boot, PID, start_ticks, UID, or scope inode check during recovery.",
                        recovery,
                    )
        except LaunchRefusal:
            raise
        except OSError:
            pass

    scope_fd = -1
    try:
        scope_fd = os.open(scope_path, DIRECTORY_FLAGS)
    except FileNotFoundError:
        scope_fd = -1
    except OSError as open_err:
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Cannot open owned scope {scope_path}: {open_err}.", recovery) from open_err

    if scope_fd < 0:
        if not _verify_bound_populated_zero(attempt_dir, persisted):
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Recorded attempt scope is absent without bound populated=0 evidence; retaining charge.",
                recovery,
            )
    else:
        try:
            s_st = os.fstat(scope_fd)
            if (str(s_st.st_dev), str(s_st.st_ino)) != (str(scope_meta["device"]), str(scope_meta["inode"])):
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Owned scope inode changed before recovery reap.", recovery)
            if _cg_has_subdirs(scope_fd):
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Owned scope contains unexpected child hierarchy during recovery.", recovery)
            if _cg_has_leaf(scope_fd, "cgroup.freeze"):
                _cg_write_ascii_at(scope_fd, "cgroup.freeze", "1\n")
            if _cg_has_leaf(scope_fd, "cgroup.kill"):
                _cg_write_ascii_at(scope_fd, "cgroup.kill", "1\n")
            procs_tokens = _cg_read_text_at(scope_fd, "cgroup.procs").split() if _cg_has_leaf(scope_fd, "cgroup.procs") else ()
            for p_str in procs_tokens:
                if p_str.isdigit():
                    p_i = int(p_str)
                    st_p = _safe_read_stat(proc_root, p_i)
                    if st_p not in ("ABSENT", None) and _fs_magic(proc_root) == PROC_SUPER_MAGIC:
                        try:
                            pfd_i = os.pidfd_open(p_i, 0)
                        except OSError:
                            continue
                        try:
                            ac10_pidfd_signal_scoped(
                                pid=p_i,
                                expected_ticks=st_p[1],
                                expected_boot_id=boot_id,
                                pidfd=pfd_i,
                                scope_fd=scope_fd,
                                scope_identity=(s_st.st_dev, s_st.st_ino),
                                proc_root=proc_root,
                                sig=signal.SIGKILL,
                            )
                        except PermissionError:
                            pass
                        finally:
                            os.close(pfd_i)
                        try:
                            os.waitpid(p_i, os.WNOHANG)
                        except OSError:
                            pass

            deadline = time.monotonic() + float(effective_env.retire_timeout_s)
            events_raw = None
            while time.monotonic() < deadline:
                if not real_cgroupfs:
                    _cg_write_ascii_at(scope_fd, "cgroup.procs", "", create=True)
                    _cg_write_ascii_at(scope_fd, "cgroup.events", "populated 0\nfrozen 1\n", create=True)
                if _cg_has_leaf(scope_fd, "cgroup.events"):
                    cand_raw = _cg_read_bytes_at(scope_fd, "cgroup.events")
                    ev = _parse_cgroup_events(cand_raw)
                    procs_empty = not _cg_read_text_at(scope_fd, "cgroup.procs").split() if _cg_has_leaf(scope_fd, "cgroup.procs") else True
                    if ev is not None and ev["populated"] == 0 and procs_empty:
                        events_raw = cand_raw
                        break
                time.sleep(0.02)
            if events_raw is None:
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Owned scope remained populated during recovery reap.", recovery)
            _persist_scope_populated_zero(attempt_dir, scope_meta, events_raw, control_secret, persisted=persisted)
            if not real_cgroupfs:
                _cg_unlink_synthetic_leaves(scope_fd)
            elif _cg_has_leaf(scope_fd, "cgroup.freeze"):
                try:
                    _cg_write_ascii_at(scope_fd, "cgroup.freeze", "0\n")
                except OSError:
                    pass
        finally:
            os.close(scope_fd)

        _cg_rmdir_verified(scope_path, scope_meta, recovery)

    if os.path.lexists(runtime_dir):
        _remove_verified_tree(runtime_dir, (runtime_meta["device"], runtime_meta["inode"]), recovery)
    if isinstance(cap_dir_meta, dict) and os.path.lexists(cap_dir_meta["path"]):
        _remove_verified_tree(cap_dir_meta["path"], (cap_dir_meta["device"], cap_dir_meta["inode"]), recovery)
    shm_meta = persisted.get("shm")
    if isinstance(shm_meta, dict) and os.path.lexists(shm_meta["path"]):
        _remove_verified_tree(shm_meta["path"], (shm_meta["device"], shm_meta["inode"]), recovery)


def _fence_and_release_paused_spawn_gate(attempt_dir, attempt_id):
    attempt_dir = Path(attempt_dir)
    paused_pre = os.path.lexists(attempt_dir / "spawn-gate-paused.json")
    paused_post = os.path.lexists(attempt_dir / "after-prebirth-paused.json")
    if not (paused_pre or paused_post):
        return
    with _exclusive_file_lock(attempt_dir / "spawn-gate.lock"):
        write_record(attempt_dir / "desk-stop-fenced.json", {"attempt_id": attempt_id}, replace=True)
        if paused_pre and not os.path.lexists(attempt_dir / "spawn-gate-release.json"):
            write_record(attempt_dir / "spawn-gate-release.json", {"released": True, "reason": "stop_fenced"}, replace=True)
        if paused_post and not os.path.lexists(attempt_dir / "after-prebirth-release.json"):
            write_record(attempt_dir / "after-prebirth-release.json", {"released": True, "reason": "stop_fenced"}, replace=True)
    wait_out = time.monotonic() + 1.5
    while time.monotonic() < wait_out:
        if os.path.lexists(attempt_dir / "spawn-gate-outcome.json"):
            try:
                out_d = read_record(attempt_dir / "spawn-gate-outcome.json")
                if isinstance(out_d, dict) and out_d.get("spawn_in_progress") is False:
                    break
            except (OSError, ValueError):
                pass
        time.sleep(0.01)


def recover_custody_inventory(grant, claim, attempt_dir, *, env=None):
    """Reconcile interrupted launch state across crashes: prove closed spawn gate, adopt ready VM, or hold charge."""
    attempt_dir = Path(attempt_dir)
    effective_env, _, _, existing_persisted = _resolve_context(attempt_dir, env=env)
    recovery = _BOUND_OWNER.get("recovery")
    attempt_id = claim.get("attempt_id") if isinstance(claim, dict) else None
    boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    if not isinstance(attempt_id, str) or not isinstance(grant, dict) or grant.get("attempt_id") != attempt_id:
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Invalid grant/claim bindings during custody recovery.", recovery)

    intent_doc = read_record(attempt_dir / "launch-intent.json") if os.path.lexists(attempt_dir / "launch-intent.json") else None
    intent_rec = intent_doc.get("intent_receipt") if isinstance(intent_doc, dict) else None
    launch_token = intent_rec.get("launch_token") if isinstance(intent_rec, dict) else None

    if existing_persisted == "CORRUPT":
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Corrupted desk-custody.json prevents custody recovery.", recovery)

    # If srf-vm-entry is paused before or after pre-birth fsync, fence birth under spawn-gate.lock, release pause, and let it write its sealed closed outcome.
    _fence_and_release_paused_spawn_gate(attempt_dir, attempt_id)

    # Serialize recovery against any concurrent or paused srf-vm-entry SpawnGate!
    with _exclusive_file_lock(attempt_dir / "spawn-gate.lock"):
        if os.path.lexists(attempt_dir / "desk-custody.json"):
            try:
                existing_persisted = read_record(attempt_dir / "desk-custody.json")
            except (OSError, ValueError) as exc:
                write_record(attempt_dir / "desk-stop-fenced.json", {"attempt_id": attempt_id}, replace=True)
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Corrupted desk-custody.json: {exc}.", recovery) from exc

        if existing_persisted is None:
            write_record(attempt_dir / "desk-stop-fenced.json", {"attempt_id": attempt_id}, replace=True)
            scope_cand = Path(effective_env.cgroup_root) / f"{attempt_id}.scope" if effective_env.cgroup_root else None
            rt_cand = Path(effective_env.runtime_root) / attempt_id if effective_env.runtime_root else None
            if (scope_cand and os.path.lexists(scope_cand)) or (rt_cand and os.path.lexists(rt_cand)):
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Scope or runtime exists without desk-custody.json; retaining charge.", recovery)
            _record_never_spawned(
                attempt_dir,
                launch_token,
                reason="fenced_before_custodian_birth",
                attempt_id=attempt_id,
                boot_id=boot_id,
                intent_receipt=intent_rec,
            )
            return None

        if not _verify_custody_record(
            existing_persisted, expected_attempt_id=attempt_id, expected_boot_id=boot_id, expected_claim=claim
        ):
            write_record(attempt_dir / "desk-stop-fenced.json", {"attempt_id": attempt_id}, replace=True)
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "desk-custody.json does not bind this attempt and boot.", recovery)

        phase = existing_persisted.get("phase")
        if phase == "ready" and isinstance(existing_persisted.get("inventory"), dict):
            return existing_persisted["inventory"]

        write_record(attempt_dir / "desk-stop-fenced.json", {"attempt_id": attempt_id}, replace=True)

        if phase == "aborted_unspawned":
            cap_dir_chk = existing_persisted.get("capsule_dir") or {}
            vmrt_chk = Path(cap_dir_chk.get("path", "")) / "vmrt" if cap_dir_chk.get("path") else None
            holders_chk = read_record(vmrt_chk / "vm-holders.json") if (vmrt_chk and os.path.lexists(vmrt_chk / "vm-holders.json")) else None
            outcome_chk_p = attempt_dir / "spawn-gate-outcome.json"
            outcome_chk = read_record(outcome_chk_p) if os.path.lexists(outcome_chk_p) else None
            pop_ok = _verify_bound_populated_zero(attempt_dir, existing_persisted)
            if not pop_ok or not _verify_closed_spawn_gate_outcome(outcome_chk, existing_persisted, holders_chk):
                raise LaunchRefusal(
                    "DESK_CUSTODY_UNPROVED",
                    "aborted_unspawned custody record lacks an authenticated closed spawn-gate outcome or populated-zero proof; retaining charge.",
                    recovery,
                )
            _record_never_spawned(
                attempt_dir,
                launch_token,
                reason="spawn_gate_closed",
                attempt_id=attempt_id,
                boot_id=boot_id,
                intent_receipt=intent_rec,
                persisted=existing_persisted,
                outcome_doc=outcome_chk,
                custody_stage="spawn_gate_closed",
            )
            return None

        if phase == "reaped_exit_unobserved":
            raise LaunchRefusal(
                "DESK_EXIT_UNOBSERVED",
                "Recorded VM birth lacked observed exit evidence; reservation stays held.",
                recovery,
            )

        if phase == "birthing":
            cap_dir_meta = existing_persisted.get("capsule_dir") or {}
            if isinstance(cap_dir_meta, dict) and os.path.lexists(cap_dir_meta.get("path", "")):
                c_st_b = Path(cap_dir_meta["path"]).lstat()
                if (str(c_st_b.st_dev), str(c_st_b.st_ino)) != (str(cap_dir_meta["device"]), str(cap_dir_meta["inode"])):
                    raise LaunchRefusal(
                        "DESK_CUSTODY_UNPROVED",
                        "Capsule directory inode changed before interrupted-birth recovery; retaining charge.",
                        recovery,
                    )
            vmrt_dir = Path(cap_dir_meta.get("path", "")) / "vmrt" if cap_dir_meta.get("path") else None
            holders_doc = read_record(vmrt_dir / "vm-holders.json") if (vmrt_dir and os.path.lexists(vmrt_dir / "vm-holders.json")) else None
            outcome_path = attempt_dir / "spawn-gate-outcome.json"
            outcome_doc = read_record(outcome_path) if os.path.lexists(outcome_path) else None
            proved_closed = _verify_closed_spawn_gate_outcome(outcome_doc, existing_persisted, holders_doc)
            born_recorded = _holders_recorded_birth(outcome_doc, holders_doc)
            exit_observed = False
            if born_recorded and vmrt_dir is not None:
                q_pid_cand = int((holders_doc or {}).get("qemu_pid") or (outcome_doc or {}).get("qemu_pid") or 0)
                q_ticks_cand = str((holders_doc or {}).get("qemu_start_ticks") or (outcome_doc or {}).get("qemu_start_ticks") or "")
                if q_pid_cand > 1 and q_ticks_cand:
                    exit_observed = _read_vm_exit_record(vmrt_dir / "vm-exit.json", q_pid_cand, q_ticks_cand) is not None

            _reap_owned_scope_and_persist_zero(attempt_dir, existing_persisted, effective_env, boot_id, recovery)
            if proved_closed:
                closed_rec = {**existing_persisted, "phase": "aborted_unspawned"}
                closed_rec["custody_hmac"] = _custody_seal(existing_persisted["control_secret"], closed_rec)
                write_record(attempt_dir / "desk-custody.json", closed_rec, replace=True)
                _record_never_spawned(
                    attempt_dir,
                    launch_token,
                    reason="fenced_before_vm_spawn",
                    attempt_id=attempt_id,
                    boot_id=boot_id,
                    intent_receipt=intent_rec,
                    persisted=closed_rec,
                    outcome_doc=outcome_doc,
                    custody_stage="spawn_gate_closed",
                )
                return None

            if born_recorded and not exit_observed:
                unobs_rec = {**existing_persisted, "phase": "reaped_exit_unobserved"}
                unobs_rec["custody_hmac"] = _custody_seal(existing_persisted["control_secret"], unobs_rec)
                write_record(attempt_dir / "desk-custody.json", unobs_rec, replace=True)
                raise LaunchRefusal(
                    "DESK_EXIT_UNOBSERVED",
                    "Interrupted birthing recorded a VM birth without observed exit evidence; scope reaped and charge held.",
                    recovery,
                )

            unproved_rec = {**existing_persisted, "phase": "reaped_unproved"}
            unproved_rec["custody_hmac"] = _custody_seal(existing_persisted["control_secret"], unproved_rec)
            write_record(attempt_dir / "desk-custody.json", unproved_rec, replace=True)
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Interrupted birthing lacked an authenticated closed spawn-gate decision; scope reaped and charge held.",
                recovery,
            )

        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Custody record in phase={phase!r} requires held reservation.", recovery)


def _validate_launch_intent_for_spawn(intent_receipt, grant, claim, bound_cfg, now_ns, recovery, *, attempt_dir=None):
    if not isinstance(intent_receipt, dict):
        raise LaunchRefusal(
            "DESK_LAUNCH_INTENT_REQUIRED",
            "Authenticated vp.desk_launch_intent_receipt/v1 is required before VM spawn.",
            recovery,
        )
    if (intent_receipt.get("schema") != "vp.desk_launch_intent_receipt/v1"
            or not isinstance(intent_receipt.get("launch_token"), str)
            or not TRANSACTION_ID.fullmatch(intent_receipt["launch_token"])
            or not isinstance(intent_receipt.get("transaction_id"), str)
            or not TRANSACTION_ID.fullmatch(intent_receipt["transaction_id"])):
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", "Launch intent receipt schema or token is invalid.", recovery)

    bind_fields = (
        "host_id", "boot_id", "slot_id", "lease_id", "epoch", "attempt_id",
        "principal_id", "profile_sha256", "ram_reservation_bytes", "receipt_ref",
    )
    for k in bind_fields:
        if k in grant and intent_receipt.get(k) != grant.get(k):
            raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", f"Launch intent field {k} disagrees with grant.", recovery)
    if intent_receipt.get("create_request_sha256") != claim.get("create_request_sha256"):
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", "Launch intent create_request_sha256 disagrees with claim.", recovery)
    try:
        begun_ns = int(intent_receipt["begun_mono_ns"])
        intent_exp_ns = int(intent_receipt["expires_mono_ns"])
        grant_exp_ns = int(grant["expires_mono_ns"])
    except (KeyError, ValueError, TypeError) as exc:
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", f"Launch intent monotonic bounds invalid: {exc}.", recovery) from exc
    if not (begun_ns < intent_exp_ns <= grant_exp_ns):
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", "Launch intent expiry window exceeds grant expiry.", recovery)

    if not isinstance(bound_cfg, dict) or not isinstance(bound_cfg.get("tools_signer"), dict):
        raise LaunchRefusal(
            "DESK_LAUNCH_INTENT_INVALID",
            "Mandatory tools_signer configuration is absent for launch intent verification.",
            recovery,
        )
    ts = bound_cfg["tools_signer"]
    try:
        pub_iss, pub_kid, pub_key = load_public_signer(ts)
        verify_signature(intent_receipt, pub_iss, pub_kid, pub_key)
    except Exception as exc:
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", f"Launch intent signature invalid: {exc}.", recovery) from exc

    if now_ns >= grant_exp_ns:
        raise LaunchRefusal("GRANT_EXPIRED", "Desk grant expired before VM spawn.", recovery, scope="current_lane")
    if now_ns >= intent_exp_ns:
        raise LaunchRefusal("DESK_LAUNCH_INTENT_EXPIRED", "Desk launch intent expired before VM spawn.", recovery, scope="current_lane")

    if attempt_dir is not None:
        journal_path = Path(attempt_dir) / "launch-intent.json"
        if not os.path.lexists(journal_path):
            raise LaunchRefusal(
                "DESK_LAUNCH_INTENT_INVALID",
                "Journaled launch-intent.json authority record is absent in attempt directory.",
                recovery,
            )
        try:
            j_raw = private_read(journal_path)
            j_doc = decode(j_raw)
        except (OSError, ValueError) as exc:
            raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", f"Invalid launch-intent.json journal: {exc}.", recovery) from exc
        j_canon = canonical(j_doc)
        if j_raw not in (j_canon, j_canon + b"\n"):
            raise LaunchRefusal(
                "DESK_LAUNCH_INTENT_INVALID",
                "Journaled launch-intent.json bytes are not canonical RFC 8785 JCS.",
                recovery,
            )
        if (not isinstance(j_doc, dict)
                or set(j_doc) != {"claim", "intent_receipt"}
                or canonical(j_doc.get("claim")) != canonical(claim)
                or digest(j_doc.get("intent_receipt")) != digest(intent_receipt)):
            raise LaunchRefusal(
                "DESK_LAUNCH_INTENT_INVALID",
                "Journaled launch-intent.json disagrees with authenticated claim or intent_receipt.",
                recovery,
            )


def launch(grant, claim, attempt_dir, *, intent_receipt=None, env=None):
    """Launch the ARM64 VM directly under Option A same-user custody with zero Docker births."""
    attempt_dir = Path(attempt_dir)
    effective_env, bound_cfg, bound_limits, existing_persisted = _resolve_context(attempt_dir, env=env)
    recovery = _BOUND_OWNER.get("recovery")

    if not isinstance(grant, dict) or not isinstance(claim, dict):
        raise LaunchRefusal("DESK_INVENTORY_INVALID", "Launch requires verified grant and claim records.", recovery)
    attempt_id = claim.get("attempt_id")
    if not isinstance(attempt_id, str) or attempt_id != grant.get("attempt_id") or not LEAF_RE.fullmatch(attempt_id):
        raise LaunchRefusal("GRANT_MISMATCH", "Claim and grant attempt_id bindings disagree.", recovery)

    boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    if grant.get("boot_id") != boot_id or claim.get("boot_id") != boot_id:
        raise LaunchRefusal("GRANT_MISMATCH", "Desk grant or claim belongs to a previous host boot.", recovery)

    if os.path.lexists(attempt_dir / "stop-request.json") or os.path.lexists(attempt_dir / "desk-stop-fenced.json"):
        if existing_persisted is None:
            with _exclusive_file_lock(attempt_dir / "spawn-gate.lock"):
                if not os.path.lexists(attempt_dir / "desk-custody.json"):
                    tok = intent_receipt.get("launch_token") if isinstance(intent_receipt, dict) else None
                    _record_never_spawned(
                        attempt_dir,
                        tok,
                        reason="stop_fenced_before_launch",
                        attempt_id=attempt_id,
                        boot_id=boot_id,
                        intent_receipt=intent_receipt if isinstance(intent_receipt, dict) else None,
                    )
        raise LaunchRefusal("DESK_STOP_REQUESTED", "Retirement was requested before desk spawn.", recovery, scope="current_lane")

    # Crash recovery adoption: if a verified ready desk (or still-completing birthing Custodian) exists for this exact claim & boot, adopt it!
    if isinstance(existing_persisted, dict) and _verify_custody_record(
        existing_persisted, expected_attempt_id=attempt_id, expected_boot_id=boot_id, expected_claim=claim
    ):
        if existing_persisted.get("phase") == "birthing":
            b_cust = existing_persisted.get("custodian") or {}
            b_pid = b_cust.get("pid")
            b_ticks = b_cust.get("start_ticks")
            proc_r = Path(existing_persisted.get("proc_root", effective_env.proc_root))
            if type(b_pid) is int and b_pid > 1:
                wait_end = time.monotonic() + float(effective_env.startup_timeout_s)
                while time.monotonic() < wait_end and not os.path.lexists(attempt_dir / "custodian-ready.json"):
                    if os.path.lexists(attempt_dir / "custodian-error.json"):
                        break
                    st_b = _safe_read_stat(proc_r, b_pid)
                    if st_b in ("ABSENT", None) or str(st_b[1]) != str(b_ticks) or st_b[0] in (b"Z", b"X", b"x"):
                        break
                    time.sleep(effective_env.poll_interval_s)
                existing_persisted = read_record(attempt_dir / "desk-custody.json")
        if existing_persisted.get("phase") == "ready" and isinstance(existing_persisted.get("inventory"), dict):
            live_check = observe_live(existing_persisted["inventory"], attempt_dir, env=effective_env)
            if live_check is not None and live_check.get("ok") is True:
                return existing_persisted["inventory"]
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Existing partial or unhealthy custody record prevents duplicate spawn.", recovery)
    elif existing_persisted == "CORRUPT":
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Corrupted desk-custody.json prevents safe launch.", recovery)

    launch_token = intent_receipt.get("launch_token") if isinstance(intent_receipt, dict) else None

    def _fail_pre_birth(refusal_exc):
        with _exclusive_file_lock(attempt_dir / "spawn-gate.lock"):
            if not os.path.lexists(attempt_dir / "desk-custody.json"):
                _record_never_spawned(
                    attempt_dir,
                    launch_token,
                    reason=refusal_exc.reply["code"].lower(),
                    attempt_id=attempt_id,
                    boot_id=boot_id,
                    intent_receipt=intent_receipt if isinstance(intent_receipt, dict) else None,
                )
        raise refusal_exc

    now_ns = effective_env.clock_ns()
    try:
        if now_ns >= int(grant["expires_mono_ns"]):
            raise LaunchRefusal("GRANT_EXPIRED", "Desk grant expired before launch resolution.", recovery, scope="current_lane")
        _validate_launch_intent_for_spawn(
            intent_receipt, grant, claim, bound_cfg, now_ns, recovery, attempt_dir=attempt_dir
        )
        if effective_env.require_unset_display and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            raise LaunchRefusal("DESK_HOST_DISPLAY_FORBIDDEN", "DISPLAY and WAYLAND_DISPLAY must be unset on the launch host.", recovery)
        if effective_env.cgroup_root is None or effective_env.runtime_root is None:
            raise LaunchRefusal("DESK_CGROUP_INVALID", "Explicit cgroup_root and runtime_root are required.", recovery)
    except LaunchRefusal as pre_err:
        _fail_pre_birth(pre_err)

    profile_path = (
        Path(bound_cfg["profile"]["path"])
        if (isinstance(bound_cfg, dict) and isinstance(bound_cfg.get("profile"), dict) and "path" in bound_cfg["profile"])
        else DEFAULT_PROFILE_PATH
    )
    try:
        _, prof_raw, _, _, _ = _open_verified_file(profile_path, "desk profile", recovery, max_bytes=MIB)
        try:
            profile = decode(prof_raw)
        except ValueError as error:
            raise LaunchRefusal("DESK_PROFILE_INVALID", f"Desk profile JSON invalid: {error}.", recovery) from error
    except LaunchRefusal as prof_err:
        _fail_pre_birth(prof_err)

    verify_pins = bool(isinstance(bound_cfg, dict) and bound_cfg.get("verify_runtime_pins", True))

    with ExitStack() as stack:
        try:
            spec = stack.enter_context(
                resolve_launch_spec(
                    profile,
                    bound_cfg,
                    guardian_limits=bound_limits,
                    verify_profile_pins=verify_pins,
                    keep_fds=True,
                    env=effective_env,
                    recovery=recovery,
                )
            )
            _check_mem_available(effective_env.meminfo_path, recovery)

            cgroup_root = _canonical_path(effective_env.cgroup_root, "cgroup_root", recovery, code="DESK_CGROUP_INVALID")
            runtime_root = _canonical_path(effective_env.runtime_root, "runtime_root", recovery, code="DESK_CGROUP_INVALID")
            cg_magic = _fs_magic(cgroup_root)
            real_cgroupfs = cg_magic == CGROUP2_SUPER_MAGIC
            if not real_cgroupfs and not effective_env.allow_synthetic_cgroup_for_tests:
                raise LaunchRefusal(
                    "DESK_CGROUP_INVALID",
                    f"Production launch requires kernel cgroup v2 at {cgroup_root} (got magic 0x{cg_magic:x}).",
                    recovery,
                )
        except LaunchRefusal as spec_err:
            _fail_pre_birth(spec_err)

        scope_path = cgroup_root / f"{attempt_id}.scope"
        runtime_dir = runtime_root / attempt_id
        shm_base = _canonical_path(effective_env.shm_base, "/dev/shm base", recovery)
        safe_att_tok = hashlib.sha256(attempt_id.encode("ascii")).hexdigest()[:12]
        shm_dir = shm_base / f"b5-desk-{safe_att_tok}"

        scope_fd = runtime_fd = shm_fd = cust_pidfd = -1
        birthing_record = None
        try:
            with _exclusive_file_lock(attempt_dir / "spawn-gate.lock"):
                if os.path.lexists(attempt_dir / "stop-request.json") or os.path.lexists(attempt_dir / "desk-stop-fenced.json"):
                    _record_never_spawned(
                        attempt_dir, launch_token, reason="stop_fenced_at_exec_gate",
                        attempt_id=attempt_id, boot_id=boot_id, intent_receipt=intent_receipt,
                    )
                    raise LaunchRefusal("DESK_STOP_REQUESTED", "Retirement was requested at the serialized exec gate.", recovery, scope="current_lane")
                gate_now = effective_env.clock_ns()
                try:
                    _validate_launch_intent_for_spawn(
                        intent_receipt, grant, claim, bound_cfg, gate_now, recovery, attempt_dir=attempt_dir
                    )
                except LaunchRefusal as gate_auth_err:
                    _record_never_spawned(
                        attempt_dir, launch_token, reason=gate_auth_err.reply["code"].lower(),
                        attempt_id=attempt_id, boot_id=boot_id, intent_receipt=intent_receipt,
                    )
                    raise

                if not _absent_child(cgroup_root, scope_path.name) or not _absent_child(runtime_root, attempt_id):
                    raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Scope or runtime directory already existed before birth.", recovery)
                if os.path.lexists(shm_dir):
                    raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"RAM frame directory {shm_dir} already existed.", recovery)

                scope_path.mkdir(mode=0o755)
                scope_fd = os.open(scope_path, DIRECTORY_FLAGS)
                scope_st = os.fstat(scope_fd)

                limits = spec.guardian_limits
                if not real_cgroupfs:
                    _cg_write_ascii_at(scope_fd, "cgroup.procs", "", create=True)
                    _cg_write_ascii_at(scope_fd, "cgroup.events", "populated 0\nfrozen 0\n", create=True)
                    _cg_write_ascii_at(scope_fd, "cgroup.freeze", "0\n", create=True)
                    _cg_write_ascii_at(scope_fd, "cgroup.kill", "0\n", create=True)
                controls = {
                    "memory.high": str(limits["memory_high"]),
                    "memory.max": str(limits["memory_max"]),
                    "memory.swap.max": str(limits["memory_swap_max"]),
                    "pids.max": str(limits["pids_max"]),
                    "cpu.max": f"{limits['cpu_quota_us']} {limits['cpu_period_us']}",
                }
                for k, v in controls.items():
                    _cg_write_ascii_at(scope_fd, k, v + "\n", create=not real_cgroupfs)

                _verify_cgroup_hierarchy(
                    scope_path, cgroup_root, effective_env.cgroup_mount_root, limits, real_cgroupfs, recovery, scope_fd=scope_fd
                )

                rt_root_fd = os.open(runtime_root, DIRECTORY_FLAGS)
                try:
                    os.mkdir(attempt_id, 0o700, dir_fd=rt_root_fd)
                    runtime_fd = os.open(attempt_id, DIRECTORY_FLAGS, dir_fd=rt_root_fd)
                    os.fsync(rt_root_fd)
                finally:
                    os.close(rt_root_fd)
                runtime_st = os.fstat(runtime_fd)

                shm_dir.mkdir(mode=0o700)
                shm_fd = os.open(shm_dir, DIRECTORY_FLAGS)
                shm_st = os.fstat(shm_fd)

                incarnation = f"inc-{safe_att_tok}-{secrets.token_hex(6)}"
                invocation_id = f"inv-{secrets.token_hex(12)}"
                control_secret = secrets.token_hex(32)
                gate_hmac_key = secrets.token_hex(32)
                probe_token = secrets.token_hex(16)
                intent_sha256 = digest(intent_receipt)
                intent_tx_id = intent_receipt["transaction_id"]
                real_guest_rootfs_open = int(spec.closure_info["guest_files"]["root.raw"]["size_bytes"]) >= 4096

                expanded = spec.expand_attempt(
                    attempt_id=attempt_id,
                    slot_id=claim["slot_id"],
                    incarnation=incarnation,
                    scope_path=scope_path,
                    runtime_dir=runtime_dir,
                    attempt_dir=attempt_dir,
                    shm_dir=shm_dir,
                    recovery=recovery,
                )
                write_record(attempt_dir / "expanded-launch-spec.json", expanded, replace=True)
                capsule_dir = Path(expanded["capsule_root"])
                if os.path.lexists(capsule_dir):
                    raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Capsule runtime directory {capsule_dir} already existed.", recovery)
                capsule_dir.mkdir(mode=0o700)
                cap_st = capsule_dir.lstat()

                resolved_run_id, _, _, resolved_tools_inv = _resolve_attempt_run_and_invocation(
                    attempt_dir, attempt_id, bound_cfg=bound_cfg
                )
                logical_desk_id = _resolve_logical_desk_id(attempt_dir, claim, bound_cfg=bound_cfg)
                active_inc_path = attempt_dir.parent / f"active-desk-incarnation-{logical_desk_id}.json"
                if os.path.lexists(attempt_dir / "attempt.json"):
                    try:
                        att_hdr = read_record(attempt_dir / "attempt.json")
                    except (OSError, ValueError) as exc:
                        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Corrupt attempt.json header: {exc}.", recovery) from exc
                    if (not isinstance(att_hdr, dict)
                            or not isinstance(att_hdr.get("run"), str)
                            or not att_hdr["run"]
                            or (attempt_dir.name.startswith("desk-") and attempt_dir.name != f"desk-{att_hdr['run']}")):
                        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "attempt.json run disagrees with attempt directory.", recovery)

                custodian_plan = {
                    "attempt_id": attempt_id,
                    "run_id": resolved_run_id,
                    "tools_invocation_id": resolved_tools_inv,
                    "logical_desk_id": logical_desk_id,
                    "active_incarnation_path": str(active_inc_path),
                    "boot_id": boot_id,
                    "claim": claim,
                    "incarnation": incarnation,
                    "invocation_id": invocation_id,
                    "launch_token": launch_token,
                    "grant_expires_mono_ns": str(grant["expires_mono_ns"]),
                    "intent_expires_mono_ns": str(intent_receipt["expires_mono_ns"]),
                    "intent_journal_path": str(attempt_dir / "launch-intent.json"),
                    "intent_transaction_id": intent_tx_id,
                    "intent_receipt_sha256": intent_sha256,
                    "gate_hmac_key": gate_hmac_key,
                    "pause_at_spawn": effective_env.pause_at_spawn or (attempt_dir / "pause-at-spawn.json").is_file(),
                    "control_secret": control_secret,
                    "probe_token": probe_token,
                    "cgroup_root": str(cgroup_root),
                    "cgroup_mount_root": str(effective_env.cgroup_mount_root),
                    "runtime_root": str(runtime_root),
                    "proc_root": str(effective_env.proc_root),
                    "real_cgroupfs": real_cgroupfs,
                    "real_guest_rootfs_open": real_guest_rootfs_open,
                    "scope_path": str(scope_path),
                    "scope_device": str(scope_st.st_dev),
                    "scope_inode": str(scope_st.st_ino),
                    "runtime_dir": str(runtime_dir),
                    "runtime_device": str(runtime_st.st_dev),
                    "runtime_inode": str(runtime_st.st_ino),
                    "shm_dir": str(shm_dir),
                    "shm_device": str(shm_st.st_dev),
                    "shm_inode": str(shm_st.st_ino),
                    "capsule_root": expanded["capsule_root"],
                    "capsule_device": str(cap_st.st_dev),
                    "capsule_inode": str(cap_st.st_ino),
                    "capsule_suffix": expanded["capsule_suffix"],
                    "store_root": expanded["store_root"],
                    "srf_state_dir": expanded["srf_state_dir"],
                    "vm_runtime_dir": expanded["vm_runtime_dir"],
                    "identity_id": expanded["identity_id"],
                    "capsule_name": expanded["capsule_name"],
                    "view_socket_path": f"{expanded['host_view_dir']}/xpra.sock",
                    "guest_cpus": int(profile["resources"]["vcpu"]),
                    "guest_mem_mib": int(profile["resources"].get("guest_memory_mib", 6144)),
                    "disk_bytes": int(profile["resources"]["disk_bytes"]),
                    "guest_dir": str(spec.closure_info["guest_dir"]),
                    "guest_digests": spec.closure_info["guest_digests"],
                    "guest_files": spec.closure_info["guest_files"],
                    "qemu_lib_dir": str(spec.closure_info["qemu_lib_dir"]),
                    "qemu_data_dir": str(spec.closure_info["qemu_data_dir"]),
                    "guardian_limits": limits,
                    "image_id": spec.image_id,
                    "kvm_gid": spec.kvm_device["gid"],
                    "source_commit": spec.source_commit,
                    "core_version": spec.core_version,
                    "contracts_dir": str(spec.contracts_dir),
                    "startup_timeout_s": effective_env.startup_timeout_s,
                    "executables": {k: str(v) for k, v in spec.executables.items()},
                    "exec_identities": spec.exec_identities,
                    "executable_sha256": {
                        k: spec.runtime_closure["executables"][k]["sha256"] for k in spec.executables
                    },
                    "expected_entry_argv": expanded["native_entry_argv"],
                    "expected_qemu_argv": expanded["direct_qemu_argv"],
                }
                write_record(attempt_dir / "custodian-plan.json", custodian_plan, replace=True)

                birthing_record = {
                    "schema": "vp.qemu_desk_custody/v2",
                    "phase": "birthing",
                    "run_id": resolved_run_id,
                    "tools_invocation_id": resolved_tools_inv,
                    "logical_desk_id": logical_desk_id,
                    "active_incarnation_path": str(active_inc_path),
                    "boot_id": boot_id,
                    "attempt_id": attempt_id,
                    "claim": claim,
                    "incarnation": incarnation,
                    "intent_transaction_id": intent_tx_id,
                    "intent_receipt_sha256": intent_sha256,
                    "launch_token": launch_token,
                    "gate_hmac_key": gate_hmac_key,
                    "control_secret": control_secret,
                    "probe_token": probe_token,
                    "cgroup_root": str(cgroup_root),
                    "cgroup_mount_root": str(effective_env.cgroup_mount_root),
                    "runtime_root": str(runtime_root),
                    "proc_root": str(effective_env.proc_root),
                    "real_cgroupfs": real_cgroupfs,
                    "real_guest_rootfs_open": real_guest_rootfs_open,
                    "guardian_limits": limits,
                    "scope": {
                        "path": str(scope_path),
                        "device": str(scope_st.st_dev),
                        "inode": str(scope_st.st_ino),
                        "invocation_id": invocation_id,
                    },
                    "runtime": {"path": str(runtime_dir), "device": str(runtime_st.st_dev), "inode": str(runtime_st.st_ino)},
                    "shm": {"path": str(shm_dir), "device": str(shm_st.st_dev), "inode": str(shm_st.st_ino)},
                    "capsule_dir": {"path": str(capsule_dir), "device": str(cap_st.st_dev), "inode": str(cap_st.st_ino)},
                }
                birthing_record["custody_hmac"] = _custody_seal(control_secret, birthing_record)
                write_record(attempt_dir / "desk-custody.json", birthing_record, replace=True)

                cust_pid, cust_ticks, cust_pidfd = _spawn_scoped_fexecve(
                    exe_fd=spec.open_fds["python"],
                    argv=expanded["custodian_argv"],
                    env_map=_scoped_python_env("/usr/sbin:/usr/bin:/sbin:/bin"),
                    scope_fd=scope_fd,
                    scope_path=scope_path,
                    scope_identity=(scope_st.st_dev, scope_st.st_ino),
                    proc_root=effective_env.proc_root,
                    real_cgroupfs=real_cgroupfs,
                    detach_daemon=True,
                    recovery=recovery,
                )
                birthing_record["custodian"] = {
                    "pid": cust_pid,
                    "start_ticks": str(cust_ticks),
                    "ctl_socket": str(capsule_dir / "ctl.sock"),
                }
                birthing_record["custody_hmac"] = _custody_seal(control_secret, birthing_record)
                write_record(attempt_dir / "desk-custody.json", birthing_record, replace=True)

            ready_file = attempt_dir / "custodian-ready.json"
            err_file = attempt_dir / "custodian-error.json"
            deadline = time.monotonic() + float(effective_env.startup_timeout_s)
            while not ready_file.exists():
                if err_file.exists():
                    err_doc = read_record(err_file)
                    raise LaunchRefusal(err_doc["code"], err_doc["reason"], recovery)
                cust_exited = False
                if cust_pidfd >= 0:
                    r_pfd, _, _ = select.select([cust_pidfd], [], [], 0.0)
                    if r_pfd:
                        cust_exited = True
                if not cust_exited:
                    cp = _safe_read_stat(Path(effective_env.proc_root), cust_pid)
                    if cp == "ABSENT" or cp is None or cp[1] != cust_ticks or cp[0] in (b"Z", b"X", b"x"):
                        cust_exited = True
                if cust_exited:
                    _record_custodian_exit(
                        attempt_dir, scope_path, scope_fd, effective_env.proc_root, cust_pid, cust_ticks, cust_pidfd,
                    )
                    if err_file.exists():
                        err_doc = read_record(err_file)
                        raise LaunchRefusal(err_doc["code"], err_doc["reason"], recovery)
                    startup = read_custodian_startup_evidence(attempt_dir)
                    if startup.get("stage") == "imports" and startup.get("failure") == "dependency":
                        dependency = startup.get("dependency", "unknown")
                        raise LaunchRefusal(
                            "DESK_CUSTODY_UNPROVED",
                            f"Custodian startup failed at stage=imports for dependency={dependency}.",
                            recovery,
                        )
                    raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Custodian exited prematurely before readiness.", recovery)
                if time.monotonic() >= deadline:
                    raise LaunchRefusal("DESK_LAUNCH_TIMEOUT", "Timed out waiting for custodian VM readiness.", recovery)
                time.sleep(effective_env.poll_interval_s)

            final_custody = read_record(attempt_dir / "desk-custody.json")
            if not _verify_custody_record(
                final_custody, expected_attempt_id=attempt_id, expected_boot_id=boot_id, expected_claim=claim
            ) or final_custody.get("phase") != "ready":
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Custodian did not publish a verified ready custody record.", recovery)

            inventory = final_custody["inventory"]
            live = observe_live(inventory, attempt_dir, env=effective_env)
            if live is None or live.get("ok") is not True:
                raise LaunchRefusal(
                    "DESK_INVENTORY_INVALID",
                    f"Independent live inventory failed before publication: {(live or {}).get('reason', 'unknown')}.",
                    recovery,
                )
            with _exclusive_file_lock(_desk_delivery_fence(active_inc_path)):
                if not os.path.lexists(active_inc_path):
                    write_record(
                        active_inc_path,
                        {
                            "schema": "vp.active_desk_incarnation/v1",
                            "logical_desk_id": logical_desk_id,
                            "attempt_id": attempt_id,
                            "boot_id": boot_id,
                            "incarnation": incarnation,
                        },
                        replace=True,
                    )
            return inventory
        except BaseException:
            for fd_open in (cust_pidfd, shm_fd, runtime_fd, scope_fd):
                if fd_open >= 0:
                    try:
                        os.close(fd_open)
                    except OSError:
                        pass
            cust_pidfd = shm_fd = runtime_fd = scope_fd = -1
            if birthing_record is not None:
                try:
                    _fence_and_release_paused_spawn_gate(attempt_dir, attempt_id)
                    with _exclusive_file_lock(attempt_dir / "spawn-gate.lock"):
                        write_record(attempt_dir / "desk-stop-fenced.json", {"attempt_id": attempt_id}, replace=True)
                        vmrt_p = Path(birthing_record["capsule_dir"]["path"]) / "vmrt"
                        holders_d = read_record(vmrt_p / "vm-holders.json") if os.path.lexists(vmrt_p / "vm-holders.json") else None
                        outcome_p = attempt_dir / "spawn-gate-outcome.json"
                        outcome_d = read_record(outcome_p) if os.path.lexists(outcome_p) else None
                        proved_closed = _verify_closed_spawn_gate_outcome(outcome_d, birthing_record, holders_d)
                        born_rec = _holders_recorded_birth(outcome_d, holders_d)
                        exit_obs = False
                        if born_rec:
                            q_pid_c = int((holders_d or {}).get("qemu_pid") or (outcome_d or {}).get("qemu_pid") or 0)
                            q_ticks_c = str((holders_d or {}).get("qemu_start_ticks") or (outcome_d or {}).get("qemu_start_ticks") or "")
                            if q_pid_c > 1 and q_ticks_c:
                                exit_obs = _read_vm_exit_record(vmrt_p / "vm-exit.json", q_pid_c, q_ticks_c) is not None
                        _reap_owned_scope_and_persist_zero(attempt_dir, birthing_record, effective_env, boot_id, recovery)
                        if proved_closed:
                            closed_b = {**birthing_record, "phase": "aborted_unspawned"}
                            closed_b["custody_hmac"] = _custody_seal(birthing_record["control_secret"], closed_b)
                            write_record(attempt_dir / "desk-custody.json", closed_b, replace=True)
                            _record_never_spawned(
                                attempt_dir,
                                launch_token,
                                reason="spawn_gate_closed",
                                attempt_id=attempt_id,
                                boot_id=boot_id,
                                intent_receipt=intent_receipt,
                                persisted=closed_b,
                                outcome_doc=outcome_d,
                                custody_stage="spawn_gate_closed",
                            )
                        elif born_rec and not exit_obs:
                            unobs_b = {**birthing_record, "phase": "reaped_exit_unobserved"}
                            unobs_b["custody_hmac"] = _custody_seal(birthing_record["control_secret"], unobs_b)
                            write_record(attempt_dir / "desk-custody.json", unobs_b, replace=True)
                        else:
                            # Absence of an authenticated closed decision NEVER proves zero births!
                            unproved_b = {**birthing_record, "phase": "reaped_unproved"}
                            unproved_b["custody_hmac"] = _custody_seal(birthing_record["control_secret"], unproved_b)
                            write_record(attempt_dir / "desk-custody.json", unproved_b, replace=True)
                except LaunchRefusal:
                    raise
                except BaseException as cleanup_exc:
                    raise LaunchRefusal(
                        "DESK_CUSTODY_UNPROVED",
                        f"Failed to verify or reap birthing scope during error cleanup: {cleanup_exc}",
                        recovery,
                    ) from cleanup_exc
            raise
        finally:
            for fd_open in (cust_pidfd, shm_fd, runtime_fd, scope_fd):
                if fd_open >= 0:
                    try:
                        os.close(fd_open)
                    except OSError:
                        pass


def _read_scope_peak_bytes_fd(scope_fd, fallback_bytes):
    for leaf in ("memory.peak", "memory.current"):
        if _cg_has_leaf(scope_fd, leaf):
            try:
                v = int(_cg_read_text_at(scope_fd, leaf).strip())
                if v > 0:
                    return v
            except (OSError, ValueError):
                pass
    return fallback_bytes


def observe_live(inventory, attempt_dir, *, env=None):
    """Independently inspect live guardian, OS cgroup/PIDs, QEMU writable-disk fd, native xpra bridge, and Core join."""
    attempt_dir = Path(attempt_dir)
    effective_env, _, bound_limits, persisted = _resolve_context(attempt_dir, env=env)
    if not isinstance(inventory, dict) or inventory.get("schema") != "vp.qemu_desk_launch/v1":
        return {"ok": False, "reason": "invalid_inventory_schema"}
    if not isinstance(persisted, dict):
        return {"ok": False, "reason": "missing_or_corrupt_desk_custody"}

    claim = inventory.get("claim", {})
    attempt_id = claim.get("attempt_id")
    boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    if not _verify_custody_record(
        persisted, expected_attempt_id=attempt_id, expected_boot_id=boot_id, expected_claim=claim
    ):
        return {"ok": False, "reason": "unauthenticated_desk_custody"}
    if persisted.get("incarnation") != inventory.get("incarnation"):
        return {"ok": False, "reason": "incarnation_mismatch"}

    scope_meta = inventory["scope"]
    scope_path = Path(scope_meta["path"])
    runtime_meta = persisted["runtime"]
    runtime_dir = Path(runtime_meta["path"])
    overlay_meta = persisted.get("overlay") or {}

    try:
        s_st = scope_path.lstat()
        r_st = runtime_dir.lstat()
        o_st = (runtime_dir / inventory["overlay_path"]).lstat()
    except OSError as exc:
        return {"ok": False, "reason": f"missing_scope_or_runtime: {exc}"}

    if (not stat.S_ISDIR(s_st.st_mode)
            or (str(s_st.st_dev), str(s_st.st_ino)) != (str(scope_meta["device"]), str(scope_meta["inode"]))
            or not stat.S_ISDIR(r_st.st_mode)
            or (str(r_st.st_dev), str(r_st.st_ino)) != (str(runtime_meta["device"]), str(runtime_meta["inode"]))
            or not stat.S_ISREG(o_st.st_mode)
            or (str(o_st.st_dev), str(o_st.st_ino)) != (str(overlay_meta.get("device")), str(overlay_meta.get("inode")))):
        return {"ok": False, "reason": "scope_runtime_or_overlay_inode_changed"}

    limits = bound_limits or persisted.get("guardian_limits")
    try:
        _verify_cgroup_hierarchy(
            scope_path,
            Path(persisted["cgroup_root"]),
            Path(persisted.get("cgroup_mount_root", "/sys/fs/cgroup")),
            limits,
            bool(persisted.get("real_cgroupfs", True)),
            None,
        )
    except LaunchRefusal as ref:
        return {"ok": False, "reason": f"guardian_or_cgroup_failed: {ref.reply['code']}"}

    proc_root = Path(persisted.get("proc_root", effective_env.proc_root))
    member_pids = set()
    runtime_pid = None
    for m in inventory["members"]:
        pid = m["pid"]
        ticks = str(m["start_ticks"])
        member_pids.add(pid)
        if m.get("role") == "runtime":
            runtime_pid = pid
        try:
            raw_st = (proc_root / str(pid) / "stat").read_bytes()
            raw_env = (proc_root / str(pid) / "environ").read_bytes()
        except OSError:
            return {"ok": False, "reason": f"member_missing:{pid}"}
        parsed = _parse_stat_identity(raw_st, pid)
        if parsed is None or parsed[1] != ticks or parsed[0] in (b"Z", b"X", b"x"):
            return {"ok": False, "reason": f"member_identity_mismatch:{pid}"}
        for item in raw_env.split(b"\x00"):
            if item.startswith((b"DISPLAY=", b"WAYLAND_DISPLAY=")) and item.split(b"=", 1)[1]:
                return {"ok": False, "reason": f"member_display_exposed:{pid}"}

    if runtime_pid is None:
        return {"ok": False, "reason": "cgroup_membership_mismatch"}

    vm_h = persisted.get("vm_holders") or {}
    surf_pin = vm_h.get("srf_surface_binary")

    def _accounted_transient_surface(epid):
        if not isinstance(surf_pin, dict):
            return False
        try:
            raw_est = (proc_root / str(epid) / "stat").read_bytes()
            text_est = raw_est.decode("latin1")
            fields_est = text_est[text_est.rindex(") ") + 2:].split()
            if len(fields_est) < 20 or int(fields_est[1]) not in member_pids:
                return False
            exe_st = os.stat(proc_root / str(epid) / "exe")
            if (str(exe_st.st_dev), str(exe_st.st_ino)) != (str(surf_pin["device"]), str(surf_pin["inode"])):
                return False
            raw_eenv = (proc_root / str(epid) / "environ").read_bytes()
        except (OSError, ValueError):
            return False
        for item in raw_eenv.split(b"\x00"):
            if item.startswith((b"DISPLAY=", b"WAYLAND_DISPLAY=")) and item.split(b"=", 1)[1]:
                return False
        return True

    membership_ok = False
    settle_end = time.monotonic() + 0.5
    obs_scope_fd = -1
    try:
        obs_scope_fd = os.open(scope_path, DIRECTORY_FLAGS)
        obs_st = os.fstat(obs_scope_fd)
        if (str(obs_st.st_dev), str(obs_st.st_ino)) != (str(scope_meta["device"]), str(scope_meta["inode"])):
            return {"ok": False, "reason": "scope_runtime_or_overlay_inode_changed"}
        while True:
            try:
                scoped_pids = {int(x) for x in _cg_read_text_at(obs_scope_fd, "cgroup.procs").split() if x.isdigit()}
            except (OSError, ValueError):
                return {"ok": False, "reason": "cgroup_procs_unreadable"}
            if not member_pids.issubset(scoped_pids):
                return {"ok": False, "reason": "cgroup_membership_mismatch"}
            extra_pids = scoped_pids - member_pids
            if not extra_pids or all(_accounted_transient_surface(ep) for ep in extra_pids):
                membership_ok = True
                break
            if time.monotonic() >= settle_end:
                break
            time.sleep(0.02)
    except OSError:
        return {"ok": False, "reason": "cgroup_procs_unreadable"}
    finally:
        if obs_scope_fd >= 0:
            os.close(obs_scope_fd)

    if not membership_ok:
        return {"ok": False, "reason": "cgroup_membership_mismatch"}
    ok_q, q_err = _verify_qemu_process_bindings(
        proc_root,
        runtime_pid,
        overlay_meta,
        vm_h.get("qemu_binary"),
        vm_h.get("guest_files") if persisted.get("real_guest_rootfs_open", True) else None,
    )
    if not ok_q:
        return {"ok": False, "reason": q_err}

    cust = persisted["custodian"]
    try:
        ctl_st = Path(cust["ctl_socket"]).lstat()
        if not stat.S_ISSOCK(ctl_st.st_mode) or ctl_st.st_uid != os.getuid():
            return {"ok": False, "reason": "custodian_ctl_socket_unsafe"}
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC) as cs:
            cs.settimeout(2.0)
            cs.connect(cust["ctl_socket"])
            if not _verify_custodian_peer(cs, cust, scope_meta, boot_id, proc_root):
                return {"ok": False, "reason": "custodian_peer_mismatch"}
            cs.sendall(canonical({"op": "STATUS", "secret": persisted["control_secret"]}) + b"\n")
            rep = decode(cs.recv(4096))
            if rep.get("ok") is not True or rep.get("pid") != cust["pid"] or str(rep.get("start_ticks")) != str(cust["start_ticks"]):
                return {"ok": False, "reason": "custodian_status_mismatch"}
    except (OSError, ValueError):
        return {"ok": False, "reason": "custodian_unreachable"}

    cap = persisted["capsule"]
    view_sock = Path(cap["view_socket_path"])
    try:
        vs_st = view_sock.lstat()
        if not stat.S_ISSOCK(vs_st.st_mode):
            return {"ok": False, "reason": "capsule_view_socket_not_sock"}
    except OSError:
        return {"ok": False, "reason": "capsule_view_socket_absent"}

    if not probe_xpra_socket(
        runtime_dir / SOCKETS_SPEC["xpra"],
        probe_token=persisted.get("probe_token"),
        expected_peer_pid=vm_h.get("relay_pid"),
        timeout_s=3.0,
    ):
        return {"ok": False, "reason": "xpra_bridge_probe_failed"}

    try:
        ag_s, ag_r, ag_seq = _core_connect_role(
            cap["core_socket_path"], cap["core_session_id"], cap["core_regs"]["agent"], cap["core_regs"]["core"], timeout_s=3.0
        )
        try:
            _core_send_envelope(
                ag_s,
                cap["core_session_id"],
                cap["core_regs"]["agent"]["endpoint"],
                cap["core_regs"]["core"]["endpoint"],
                ag_seq,
                {"schema": "mv_tool_call/v0.2", "request_id": f"inv-{secrets.token_hex(6)}", "op": "observe", "args": {"surface_id": cap["surface_id"]}},
            )
            obs_res = None
            deadline_o = time.monotonic() + 3.0
            while time.monotonic() < deadline_o:
                line = ag_r.readline((1 << 20) + 1)
                if not line:
                    break
                body = decode(line).get("body", {})
                if body.get("schema") == "mv_tool_result/v0.2":
                    obs_res = body
                    break
            if obs_res is None or obs_res.get("status") != "ok":
                return {"ok": False, "reason": "core_surface_observe_refused"}
            obs_payload = obs_res.get("observation") or obs_res.get("result") or {}
            frame_ref = obs_payload["frame_ref"]
        finally:
            ag_r.close()
            ag_s.close()
    except (OSError, ValueError, KeyError) as exc:
        return {"ok": False, "reason": f"core_receiver_join_failed: {exc}"}

    return {
        "ok": True,
        "incarnation": inventory["incarnation"],
        "container_name": cap["container_name"],
        "qemu_pid": runtime_pid,
        "surface_id": cap["surface_id"],
        "frame_generation": frame_ref["generation"],
        "frame_sha256": frame_ref["sha256"],
    }


def stop(inventory, attempt_dir, *, env=None):
    """Stop and retire only the verified owned attempt scope, Custodian, and direct VM."""
    attempt_dir = Path(attempt_dir)
    effective_env, _, _, persisted = _resolve_context(attempt_dir, env=env)
    recovery = _BOUND_OWNER.get("recovery")
    if not isinstance(inventory, dict) or inventory.get("schema") != "vp.qemu_desk_launch/v1":
        raise LaunchRefusal("DESK_INVENTORY_INVALID", "Cannot stop an invalid desk launch inventory.", recovery)

    claim = inventory["claim"]
    attempt_id = claim["attempt_id"]
    write_record(attempt_dir / "desk-stop-fenced.json", {"attempt_id": attempt_id}, replace=True)

    boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    if claim.get("boot_id") != boot_id:
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Refusing to signal PIDs from a previous host boot.", recovery)

    if not isinstance(persisted, dict) or not _verify_custody_record(
        persisted, expected_attempt_id=attempt_id, expected_boot_id=boot_id, expected_claim=claim
    ):
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Missing or unauthenticated desk-custody.json; retaining charge.", recovery)
    if persisted.get("incarnation") != inventory["incarnation"]:
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Persisted custody disagrees with launch incarnation.", recovery)

    closure_path = attempt_dir / "desk-closure-state.json"
    if os.path.lexists(closure_path):
        existing_closure = read_record(closure_path)
        if (isinstance(existing_closure, dict)
                and existing_closure.get("custody_hmac") == _custody_seal(persisted["control_secret"], existing_closure)
                and existing_closure.get("attempt_id") == attempt_id
                and existing_closure.get("incarnation") == inventory["incarnation"]
                and _verify_bound_populated_zero(attempt_dir, persisted)
                and not os.path.lexists(Path(inventory["scope"]["path"]))
                and not os.path.lexists(Path(persisted["runtime"]["path"]))):
            return existing_closure

    scope_meta = inventory["scope"]
    scope_path = Path(scope_meta["path"])
    runtime_meta = persisted["runtime"]
    runtime_dir = Path(runtime_meta["path"])
    cgroup_root = Path(persisted["cgroup_root"])
    proc_root = Path(persisted.get("proc_root", effective_env.proc_root))
    real_cgroupfs = bool(persisted.get("real_cgroupfs", True))
    control_secret = persisted["control_secret"]
    cust_meta = persisted["custodian"]
    cap = persisted["capsule"]
    vm_h = persisted.get("vm_holders") or {}
    cap_dir_meta = persisted.get("capsule_dir") or {}

    # Verify capsule_dir inode has not been substituted before touching ctl.sock or srf-identity-surface stop!
    if isinstance(cap_dir_meta, dict) and os.path.lexists(cap_dir_meta.get("path", "")):
        c_st = Path(cap_dir_meta["path"]).lstat()
        if (str(c_st.st_dev), str(c_st.st_ino)) != (str(cap_dir_meta["device"]), str(cap_dir_meta["inode"])):
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Capsule directory inode changed before retirement; refusing to signal substituted desk.",
                recovery,
            )

    ctl_sock_path = Path(cust_meta["ctl_socket"])
    custodian_retired_doc = None
    if os.path.lexists(ctl_sock_path):
        ctl_st = ctl_sock_path.lstat()
        if not stat.S_ISSOCK(ctl_st.st_mode) or ctl_st.st_uid != os.getuid():
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Custodian control socket is unsafe or owned by another user.", recovery)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC) as cs:
                cs.settimeout(float(effective_env.retire_timeout_s))
                cs.connect(str(ctl_sock_path))
                if not _verify_custodian_peer(cs, cust_meta, scope_meta, boot_id, proc_root):
                    raise LaunchRefusal(
                        "DESK_CUSTODY_UNPROVED",
                        "Custodian control socket peer failed boot, PID, start_ticks, UID, or scope inode check; refusing RETIRE.",
                        recovery,
                    )
                cs.sendall(canonical({"op": "RETIRE", "secret": control_secret}) + b"\n")
                rep = decode(cs.recv(8192))
                if rep.get("ok") is not True:
                    raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Custodian retirement refused: {rep.get('error')}", recovery)
        except LaunchRefusal:
            raise
        except (OSError, ValueError):
            # If the genuine Custodian died before accepting connect, fall through to scoped kernel reap.
            pass

    if (attempt_dir / "custodian-retired.json").exists():
        cand = read_record(attempt_dir / "custodian-retired.json")
        if isinstance(cand, dict) and cand.get("custody_hmac") == _custody_seal(control_secret, cand):
            custodian_retired_doc = cand
            cust_stat_p = proc_root / str(cust_meta["pid"]) / "stat"
            wait_cust = time.monotonic() + 2.0
            while time.monotonic() < wait_cust and cust_stat_p.exists():
                try:
                    os.waitpid(int(cust_meta["pid"]), os.WNOHANG)
                except OSError:
                    pass
                c_p = _safe_read_stat(proc_root, int(cust_meta["pid"]))
                if c_p == "ABSENT" or c_p is None or c_p[1] != str(cust_meta["start_ticks"]) or c_p[0] in (b"Z", b"X", b"x"):
                    break
                time.sleep(0.01)

    if not os.path.lexists(scope_path) and custodian_retired_doc is None:
        raise LaunchRefusal(
            "DESK_CUSTODY_UNPROVED",
            "Owned attempt scope vanished without verified custodian retirement; retaining charge.",
            recovery,
        )

    exits = dict(custodian_retired_doc["exits"]) if custodian_retired_doc else {}
    backstop = (
        custodian_retired_doc.get("backstop", "none")
        if custodian_retired_doc and custodian_retired_doc.get("backstop") in {"none", "reconciled"}
        else "none"
    )
    peak_bytes = GIB
    populated_zero_proved = False
    custodian_handles_closed = bool(custodian_retired_doc and custodian_retired_doc.get("custodian_handles_closed") is True)

    if custodian_retired_doc is None:
        human_ev = _count_core_human_events(cap["core_state_dir"], cap["core_session_id"])
        relay_tel = read_record(attempt_dir / "relay-telemetry.json") if (attempt_dir / "relay-telemetry.json").exists() else {}
        op_sessions = int(relay_tel.get("operator_client_sessions", 0))
        if (attempt_dir / "custodian-telemetry.json").exists():
            tel_doc = read_record(attempt_dir / "custodian-telemetry.json")
            tel_doc["operator_touches"] = max(int(tel_doc.get("operator_touches", 0)), human_ev + op_sessions)
            tel_doc["retired_sampled"] = True
            tel_doc["retired_mono_ns"] = str(time.monotonic_ns())
            write_record(attempt_dir / "custodian-telemetry.json", tel_doc, replace=True)

        # Attempt graceful direct VM stop via verified srf-identity-surface stop while scope inode matches.
        if os.path.lexists(scope_path):
            s_chk = scope_path.lstat()
            if (str(s_chk.st_dev), str(s_chk.st_ino)) == (str(scope_meta["device"]), str(scope_meta["inode"])):
                native_env = {
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                    "HOME": cap["capsule_root"],
                    "SRF_IDENTITY_STORE_ROOT": cap["store_root"],
                    "SRF_PROXY_REGISTRY": str(Path(cap["store_root"]) / "proxies.json"),
                    "SRF_CAPSULE_REGISTRY": str(Path(cap["capsule_root"]) / "registry"),
                    "SRF_VM_RESOLVED_PLAN": cap["plan_path"],
                }
                try:
                    subprocess.run(
                        [cap["srf_surface_path"], "stop", "--container", cap["container_name"], "--state-dir", cap["srf_state_dir"]],
                        stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False, env=native_env,
                    )
                except (OSError, subprocess.SubprocessError):
                    backstop = "reconciled"

    scope_fd = -1
    if os.path.lexists(scope_path):
        try:
            scope_fd = os.open(scope_path, DIRECTORY_FLAGS)
        except FileNotFoundError:
            scope_fd = -1
    if scope_fd >= 0:
        try:
            s_info = os.fstat(scope_fd)
            if (scope_path.parent.resolve() != cgroup_root.resolve()
                    or (str(s_info.st_dev), str(s_info.st_ino)) != (str(scope_meta["device"]), str(scope_meta["inode"]))
                    or _cg_has_subdirs(scope_fd)):
                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Owned attempt scope identity or child hierarchy changed before retirement.", recovery)
            peak_bytes = _read_scope_peak_bytes_fd(scope_fd, GIB)

            deadline = time.monotonic() + float(effective_env.retire_timeout_s)
            has_freeze = _cg_has_leaf(scope_fd, "cgroup.freeze")
            has_kill = _cg_has_leaf(scope_fd, "cgroup.kill")
            has_events = _cg_has_leaf(scope_fd, "cgroup.events")
            has_procs = _cg_has_leaf(scope_fd, "cgroup.procs")
            if has_freeze:
                _cg_write_ascii_at(scope_fd, "cgroup.freeze", "1\n")
                if real_cgroupfs and has_events:
                    while time.monotonic() < deadline:
                        ev = _parse_cgroup_events(_cg_read_bytes_at(scope_fd, "cgroup.events"))
                        if ev is None:
                            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Malformed cgroup.events during freeze.", recovery)
                        if ev["populated"] == 0 or ev.get("frozen") == 1:
                            break
                        time.sleep(effective_env.poll_interval_s)

            registered_by_pid = {m["pid"]: str(m["start_ticks"]) for m in inventory["members"]}
            current_scoped = [int(x) for x in _cg_read_text_at(scope_fd, "cgroup.procs").split() if x.isdigit()] if has_procs else []
            for m_pid, m_ticks in registered_by_pid.items():
                p_parsed = _safe_read_stat(proc_root, m_pid)
                if p_parsed not in ("ABSENT", None) and p_parsed[1] == m_ticks and p_parsed[0] not in (b"Z", b"X", b"x"):
                    if m_pid not in current_scoped:
                        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Registered holder {m_pid} migrated outside owned scope.", recovery)

            if current_scoped and has_kill:
                _cg_write_ascii_at(scope_fd, "cgroup.kill", "1\n")
                backstop = "reconciled"

            if _fs_magic(proc_root) == PROC_SUPER_MAGIC:
                used_cgroup_kill = bool(current_scoped and has_kill)
                for s_pid in current_scoped:
                    p_parsed = _safe_read_stat(proc_root, s_pid)
                    if p_parsed == "ABSENT":
                        continue
                    if p_parsed is None:
                        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Malformed stat for scoped PID {s_pid}.", recovery)
                    exp_ticks = registered_by_pid.get(s_pid, p_parsed[1])
                    if p_parsed[1] != exp_ticks or p_parsed[0] in (b"Z", b"X", b"x"):
                        continue
                    try:
                        pfd = os.pidfd_open(s_pid, 0)
                    except OSError:
                        continue
                    try:
                        try:
                            sent = ac10_pidfd_signal_scoped(
                                pid=s_pid,
                                expected_ticks=exp_ticks,
                                expected_boot_id=boot_id,
                                pidfd=pfd,
                                scope_fd=scope_fd,
                                scope_identity=(s_info.st_dev, s_info.st_ino),
                                proc_root=proc_root,
                                sig=signal.SIGKILL,
                            )
                        except PermissionError as perm_err:
                            if used_cgroup_kill:
                                select.select([pfd], [], [], 0.5)
                            after_parsed = _safe_read_stat(proc_root, s_pid)
                            kpid_after = _pidfd_kernel_pid(proc_root, pfd)
                            if (kpid_after != -1
                                    and after_parsed not in ("ABSENT", None)
                                    and after_parsed[1] == exp_ticks
                                    and after_parsed[0] not in (b"Z", b"X", b"x")):
                                raise LaunchRefusal("DESK_CUSTODY_UNPROVED", str(perm_err), recovery) from perm_err
                            sent = used_cgroup_kill
                        if sent:
                            backstop = "reconciled"
                    finally:
                        os.close(pfd)

            events_zero_raw = None
            while True:
                for m in inventory["members"]:
                    m_pid = m["pid"]
                    try:
                        wpid, wst = os.waitpid(m_pid, os.WNOHANG)
                        if wpid == m_pid and str(m_pid) not in exits:
                            exits[str(m_pid)] = (
                                {"kind": "signal", "signal": os.WTERMSIG(wst)}
                                if os.WIFSIGNALED(wst)
                                else {"kind": "exit", "code": os.WEXITSTATUS(wst) if os.WIFEXITED(wst) else 0}
                            )
                    except ChildProcessError:
                        pass

                still_live = False
                for m in inventory["members"]:
                    p_parsed = _safe_read_stat(proc_root, m["pid"])
                    if p_parsed not in ("ABSENT", None) and p_parsed[1] == str(m["start_ticks"]) and p_parsed[0] not in (b"X", b"x"):
                        if p_parsed[0] == b"Z":
                            try:
                                wpid, wst = os.waitpid(m["pid"], os.WNOHANG)
                                if wpid == m["pid"] and str(m["pid"]) not in exits:
                                    exits[str(m["pid"])] = (
                                        {"kind": "signal", "signal": os.WTERMSIG(wst)}
                                        if os.WIFSIGNALED(wst)
                                        else {"kind": "exit", "code": os.WEXITSTATUS(wst) if os.WIFEXITED(wst) else 0}
                                    )
                            except ChildProcessError:
                                pass
                        p_after = _safe_read_stat(proc_root, m["pid"])
                        if p_after not in ("ABSENT", None) and p_after[1] == str(m["start_ticks"]):
                            still_live = True

                if not real_cgroupfs and not still_live:
                    _cg_write_ascii_at(scope_fd, "cgroup.procs", "", create=True)
                    _cg_write_ascii_at(scope_fd, "cgroup.events", "populated 0\nfrozen 1\n", create=True)

                cand_ev_raw = _cg_read_bytes_at(scope_fd, "cgroup.events") if _cg_has_leaf(scope_fd, "cgroup.events") else None
                ev_now = _parse_cgroup_events(cand_ev_raw) if cand_ev_raw is not None else None
                procs_empty = not _cg_read_text_at(scope_fd, "cgroup.procs").split() if _cg_has_leaf(scope_fd, "cgroup.procs") else True
                if ev_now is not None and ev_now["populated"] == 0 and procs_empty and not still_live:
                    events_zero_raw = cand_ev_raw
                    populated_zero_proved = True
                    c_after = _safe_read_stat(proc_root, cust_meta["pid"])
                    cust_gone = c_after == "ABSENT" or (c_after is not None and c_after[1] != str(cust_meta["start_ticks"]))
                    if cust_gone:
                        custodian_handles_closed = True
                    break
                if time.monotonic() >= deadline:
                    raise LaunchRefusal(
                        "DESK_CUSTODY_UNPROVED",
                        "Owned attempt scope remained populated or a holder survived retirement.",
                        recovery,
                    )
                time.sleep(effective_env.poll_interval_s)

            # Persist kernel populated=0 evidence BEFORE removing the cgroup directory!
            _persist_scope_populated_zero(attempt_dir, scope_meta, events_zero_raw, control_secret, persisted=persisted)
            if not real_cgroupfs:
                _cg_unlink_synthetic_leaves(scope_fd)
            elif _cg_has_leaf(scope_fd, "cgroup.freeze"):
                try:
                    _cg_write_ascii_at(scope_fd, "cgroup.freeze", "0\n")
                except OSError:
                    pass
        finally:
            os.close(scope_fd)

        _cg_rmdir_verified(scope_path, scope_meta, recovery)
    elif _verify_bound_populated_zero(attempt_dir, persisted):
        populated_zero_proved = True

    if not populated_zero_proved or not custodian_handles_closed:
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Custody retirement did not prove populated 0 and handle closure.", recovery)

    # Read genuine VM exit from vm-exit.json before deleting capsule_dir if not yet recorded; never fabricate exits!
    if vm_h.get("qemu_pid") and str(vm_h["qemu_pid"]) not in exits and vm_h.get("exit_path"):
        vm_exit_rec = _read_vm_exit_record(vm_h["exit_path"], vm_h["qemu_pid"], vm_h["qemu_start_ticks"])
        if vm_exit_rec is not None:
            exits[str(vm_h["qemu_pid"])] = vm_exit_rec

    for m in inventory["members"]:
        key = str(m["pid"])
        if key not in exits:
            exits[key] = {"kind": "unobserved"}

    _remove_verified_tree(runtime_dir, (runtime_meta["device"], runtime_meta["inode"]), recovery)
    if isinstance(cap_dir_meta, dict) and os.path.lexists(cap_dir_meta["path"]):
        _remove_verified_tree(cap_dir_meta["path"], (cap_dir_meta["device"], cap_dir_meta["inode"]), recovery)
    shm_meta = persisted.get("shm")
    if isinstance(shm_meta, dict) and os.path.lexists(shm_meta["path"]):
        _remove_verified_tree(shm_meta["path"], (shm_meta["device"], shm_meta["inode"]), recovery)

    if not _absent_child(cgroup_root, scope_path.name) or not _absent_child(runtime_dir.parent, runtime_dir.name):
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Owned scope or runtime directory remained after retirement.", recovery)

    closure_state = {
        "schema": "vp.qemu_desk_closure_state/v1",
        "attempt_id": attempt_id,
        "boot_id": boot_id,
        "incarnation": inventory["incarnation"],
        "custodian": {"pid": cust_meta["pid"], "start_ticks": str(cust_meta["start_ticks"])},
        "retired": True,
        "populated_zero": True,
        "custodian_handles_closed": True,
        "backstop": backstop,
        "peak_bytes": peak_bytes,
        "exits": exits,
    }
    closure_state["custody_hmac"] = _custody_seal(control_secret, closure_state)
    write_record(closure_path, closure_state, replace=True)
    return closure_state


def _count_open_overlay_users(proc_root, candidate_pids, overlay_meta):
    if not isinstance(overlay_meta, dict):
        return 0
    target = (str(overlay_meta.get("device")), str(overlay_meta.get("inode")))
    users = 0
    for pid in candidate_pids:
        fd_dir = Path(proc_root) / str(pid) / "fd"
        if not fd_dir.is_dir():
            continue
        try:
            names = os.listdir(fd_dir)
        except OSError:
            continue
        for name in names:
            try:
                st = os.stat(fd_dir / name)
            except OSError:
                continue
            if (str(st.st_dev), str(st.st_ino)) == target:
                users += 1
                break
    return users


def observe(inventory, attempt_dir, *, env=None):
    """Independently inspect Custodian, member PIDs, persisted populated=0, runtime, sockets, and disk after stop."""
    attempt_dir = Path(attempt_dir)
    effective_env, _, _, persisted = _resolve_context(attempt_dir, env=env)
    if not isinstance(inventory, dict) or inventory.get("schema") != "vp.qemu_desk_launch/v1":
        return None
    if not isinstance(persisted, dict):
        return None

    claim = inventory["claim"]
    attempt_id = claim["attempt_id"]
    boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    if not _verify_custody_record(
        persisted, expected_attempt_id=attempt_id, expected_boot_id=boot_id, expected_claim=claim
    ):
        return None
    if persisted.get("incarnation") != inventory["incarnation"]:
        return None

    closure_path = attempt_dir / "desk-closure-state.json"
    pop_zero_path = attempt_dir / "scope-populated-zero.json"
    if not os.path.lexists(closure_path) or not os.path.lexists(pop_zero_path):
        return None
    closure_state = read_record(closure_path)
    if (not isinstance(closure_state, dict)
            or closure_state.get("custody_hmac") != _custody_seal(persisted["control_secret"], closure_state)
            or closure_state.get("attempt_id") != attempt_id
            or closure_state.get("boot_id") != boot_id
            or closure_state.get("incarnation") != inventory["incarnation"]
            or closure_state.get("populated_zero") is not True
            or closure_state.get("custodian_handles_closed") is not True):
        return None
    if not _verify_bound_populated_zero(attempt_dir, persisted):
        return None

    scope_path = Path(inventory["scope"]["path"])
    runtime_dir = Path(persisted["runtime"]["path"])
    proc_root = Path(persisted.get("proc_root", effective_env.proc_root))
    if os.path.lexists(scope_path) or os.path.lexists(runtime_dir):
        return None

    cust = persisted["custodian"]
    c_parsed = _safe_read_stat(proc_root, cust["pid"])
    if c_parsed != "ABSENT" and (c_parsed is None or c_parsed[1] == str(cust["start_ticks"])):
        return None

    unix_net = proc_root / "net" / "unix"
    if unix_net.exists():
        prefix = os.fsencode(runtime_dir) + b"/"
        for line in unix_net.read_bytes().splitlines()[1:]:
            parts = line.split(None, 7)
            if len(parts) == 8 and parts[7].startswith(prefix):
                return None

    member_reports = []
    for member in inventory["members"]:
        pid = member["pid"]
        ticks = str(member["start_ticks"])
        parsed = _safe_read_stat(proc_root, pid)
        if parsed == "ABSENT":
            absence = "pid_absent"
        elif parsed is None or parsed[1] == ticks:
            return None
        else:
            absence = "start_ticks_changed"
        exit_info = (closure_state.get("exits") or {}).get(str(pid), {"kind": "unobserved"})
        member_reports.append({
            "pid": pid,
            "role": member["role"],
            "start_ticks": ticks,
            "absence": absence,
            "exit": exit_info,
        })

    overlay_path = runtime_dir / inventory["overlay_path"]
    overlay_removed = not os.path.lexists(overlay_path) and not os.path.lexists(runtime_dir)
    open_users = _count_open_overlay_users(
        proc_root,
        [cust["pid"], *(m["pid"] for m in inventory["members"])],
        persisted.get("overlay"),
    )
    if not overlay_removed or open_users != 0:
        return None
    return {
        "members": member_reports,
        "backstop": closure_state.get("backstop", "none"),
        "peak_bytes": closure_state.get("peak_bytes", GIB),
        "overlay_removed": True,
        "open_overlay_users": 0,
    }


def _resolve_logical_desk_id(attempt_dir, claim, bound_cfg=None):
    _ = attempt_dir, bound_cfg
    slot_id = claim.get("slot_id") if isinstance(claim, dict) else None
    if not isinstance(slot_id, str) or not LEAF_RE.fullmatch(slot_id):
        raise LaunchRefusal(
            "DESK_INVENTORY_INVALID",
            "Authenticated claim slot_id is required to bind logical slot incarnation.",
            _BOUND_OWNER.get("recovery"),
        )
    return f"slot-{slot_id}"


def activate_desk_incarnation(inventory, attempt_dir, *, launch_receipt=None, env=None):
    """Publish or replace the per-slot active desk incarnation ONLY after live verification and authoritative Tools registration."""
    attempt_dir = Path(attempt_dir)
    _, bound_cfg, _, persisted = _resolve_context(attempt_dir, env=env)
    recovery = _BOUND_OWNER.get("recovery")
    if not isinstance(inventory, dict) or not isinstance(inventory.get("claim"), dict) or not isinstance(persisted, dict):
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Active incarnation update requires verified ready custody state.", recovery)
    claim = inventory["claim"]
    attempt_id = claim.get("attempt_id")
    slot_id = claim.get("slot_id")
    if not isinstance(slot_id, str) or not LEAF_RE.fullmatch(slot_id):
        raise LaunchRefusal("DESK_INVENTORY_INVALID", "Claim lacks a valid authenticated slot_id.", recovery)
    boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    if (
        persisted.get("phase") != "ready"
        or persisted.get("incarnation") != inventory.get("incarnation")
        or not _verify_custody_record(
            persisted, expected_attempt_id=attempt_id, expected_boot_id=boot_id, expected_claim=claim
        )
    ):
        raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Active incarnation update rejected unverified custody record.", recovery)

    if launch_receipt is None:
        raise LaunchRefusal(
            "DESK_LAUNCH_INTENT_REQUIRED",
            "Activating or replacing a logical slot incarnation requires an authenticated vp.desk_launch_receipt/v1.",
            recovery,
        )
    if (
        not isinstance(launch_receipt, dict)
        or launch_receipt.get("schema") != "vp.desk_launch_receipt/v1"
        or launch_receipt.get("attempt_id") != attempt_id
        or launch_receipt.get("slot_id") != slot_id
        or launch_receipt.get("boot_id") != boot_id
        or launch_receipt.get("launch_token") != persisted.get("launch_token")
    ):
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", "Launch receipt does not bind this desk attempt and slot_id.", recovery)
    if not isinstance(bound_cfg, dict) or not isinstance(bound_cfg.get("tools_signer"), dict):
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", "Mandatory tools_signer missing for launch receipt check.", recovery)
    try:
        pub_iss, pub_kid, pub_key = load_public_signer(bound_cfg["tools_signer"])
        verify_signature(launch_receipt, pub_iss, pub_kid, pub_key)
    except Exception as exc:
        raise LaunchRefusal("DESK_LAUNCH_INTENT_INVALID", f"Launch receipt signature invalid: {exc}.", recovery) from exc

    logical_desk_id = _resolve_logical_desk_id(attempt_dir, claim, bound_cfg=bound_cfg)
    expected_inc_path = attempt_dir.parent / f"active-desk-incarnation-{logical_desk_id}.json"
    if isinstance(persisted.get("active_incarnation_path"), str) and persisted["active_incarnation_path"]:
        if Path(persisted["active_incarnation_path"]) != expected_inc_path:
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Custody active_incarnation_path disagrees with authenticated slot_id.", recovery)
    active_inc_path = expected_inc_path
    active_doc = {
        "schema": "vp.active_desk_incarnation/v1",
        "slot_id": slot_id,
        "logical_desk_id": logical_desk_id,
        "attempt_id": attempt_id,
        "boot_id": boot_id,
        "incarnation": inventory["incarnation"],
        "launch_receipt_sha256": digest(launch_receipt),
    }

    # Validate any replacement target BEFORE publishing either incarnation record,
    # so a corrupt or unauthenticated target can never leave a half-published state.
    superseded_doc = None
    prior_inc_path = None
    rep_target_path = attempt_dir / "replacement-target.json"
    if os.path.lexists(rep_target_path):
        try:
            rep_doc = read_record(rep_target_path)
        except (OSError, ValueError) as exc:
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", f"Corrupt replacement-target.json: {exc}.", recovery) from exc
        rep_run = rep_doc.get("replaces_run") if isinstance(rep_doc, dict) else None
        rep_att_id = rep_doc.get("replaces_attempt_id") if isinstance(rep_doc, dict) else None
        rep_slot_id = rep_doc.get("replaces_slot_id") if isinstance(rep_doc, dict) else None
        if (
            not isinstance(rep_doc, dict)
            or rep_doc.get("schema") != "vp.desk_replacement_target/v1"
            or rep_doc.get("run") != attempt_dir.name.removeprefix("desk-")
            or not isinstance(rep_run, str) or not re.fullmatch(r"[0-9a-f]{32}", rep_run)
            or rep_run == attempt_dir.name.removeprefix("desk-")
            or not isinstance(rep_att_id, str) or not LEAF_RE.fullmatch(rep_att_id)
            or not isinstance(rep_slot_id, str) or not LEAF_RE.fullmatch(rep_slot_id)
            or rep_att_id == attempt_id
        ):
            raise LaunchRefusal("DESK_CUSTODY_UNPROVED", "Invalid replacement-target.json record.", recovery)
        prior_attempt_dir = attempt_dir.parent / f"desk-{rep_run}"
        _, _, _, prior_persisted = _resolve_context(prior_attempt_dir, env=env)
        prior_claim = prior_persisted.get("claim") if isinstance(prior_persisted, dict) else None
        if (
            not isinstance(prior_persisted, dict)
            or not isinstance(prior_claim, dict)
            or prior_claim.get("slot_id") != rep_slot_id
            or prior_claim.get("principal_id") != claim.get("principal_id")
            or not _verify_custody_record(
                prior_persisted,
                expected_attempt_id=rep_att_id,
                expected_boot_id=boot_id,
                expected_claim=prior_claim,
            )
        ):
            raise LaunchRefusal(
                "DESK_CUSTODY_UNPROVED",
                "Replacement target custody record failed HMAC or claim verification.",
                recovery,
            )
        if rep_slot_id != slot_id:
            prior_logical_id = f"slot-{rep_slot_id}"
            prior_inc_path = attempt_dir.parent / f"active-desk-incarnation-{prior_logical_id}.json"
            superseded_doc = {
                "schema": "vp.active_desk_incarnation/v1",
                "slot_id": slot_id,
                "replaces_slot_id": rep_slot_id,
                "replaces_attempt_id": rep_att_id,
                "logical_desk_id": prior_logical_id,
                "attempt_id": attempt_id,
                "boot_id": boot_id,
                "incarnation": inventory["incarnation"],
                "launch_receipt_sha256": digest(launch_receipt),
            }

    # Hold both slot fences until both publications are durable. Sorting keeps
    # concurrent replacements from acquiring the same pair in opposite orders.
    fences = {_desk_delivery_fence(active_inc_path)}
    if prior_inc_path is not None:
        fences.add(_desk_delivery_fence(prior_inc_path))
    with ExitStack() as locks:
        for fence in sorted(fences):
            locks.enter_context(_exclusive_file_lock(fence))
        write_record(active_inc_path, active_doc, replace=True)
        if superseded_doc is not None and prior_inc_path is not None:
            write_record(prior_inc_path, superseded_doc, replace=True)
    return active_doc


def _append_guest_input_evidence(attempt_dir, persisted, inventory, entry):
    attempt_dir = Path(attempt_dir)
    ev_path = attempt_dir / "guest-input-evidence.json"
    existing_entries = []
    if os.path.lexists(ev_path):
        try:
            prev = read_record(ev_path)
            if isinstance(prev, dict) and isinstance(prev.get("entries"), list):
                existing_entries = list(prev["entries"])[-63:]
        except (OSError, ValueError):
            existing_entries = []
    gate_path = attempt_dir / "guest-input-gate.json"
    gate_doc = read_record(gate_path) if os.path.lexists(gate_path) else None
    attempt_id = (inventory.get("claim") or {}).get("attempt_id")
    surface_id = ((persisted or {}).get("capsule") or {}).get("surface_id")
    gate_last = None
    gate_last_outcome = None
    gate_authorized = 0
    gate_delivered = 0
    gate_refused = 0
    gate_undelivered = 0
    gate_delivered_proposal = False
    if isinstance(gate_doc, dict):
        gate_authorized = int(gate_doc.get("authorized_mutating_opens", gate_doc.get("delivered_mutating_opens", 0)))
        gate_delivered = int(gate_doc.get("delivered_mutating_opens", 0))
        gate_refused = int(gate_doc.get("refused_mutating_opens", 0))
        gate_undelivered = int(gate_doc.get("undelivered_mutating_opens", 0))
        evs = gate_doc.get("events")
        proposal_id = entry.get("proposal_id")
        if (isinstance(evs, list) and proposal_id and attempt_id and surface_id
                and gate_doc.get("schema") == "vp.guest_input_gate_evidence/v1"
                and gate_doc.get("attempt_id") == attempt_id
                and gate_doc.get("incarnation") == inventory.get("incarnation")):
            for event in reversed(evs):
                if (isinstance(event, dict) and event.get("proposal_id") == proposal_id
                        and event.get("attempt_id") == attempt_id and event.get("surface_id") == surface_id):
                    gate_delivered_proposal |= event.get("outcome") == "delivered"
                    if gate_last_outcome is None:
                        gate_last = event.get("reason")
                        gate_last_outcome = event.get("outcome")
    observed_delivered = bool(entry.get("dispatches") == 1 and entry.get("receipt_result") == "ok")
    authorized_open = bool(
        observed_delivered
        or (entry.get("proposal_id") is not None and gate_last_outcome in ("authorized", "delivered", "undelivered", "withdrawn"))
    )
    rec_entry = {
        **entry,
        "authorized_open": authorized_open,
        "observed_delivered": observed_delivered,
        "gate_authorized_mutating_opens": gate_authorized,
        "gate_delivered_mutating_opens": gate_delivered,
        "gate_refused_mutating_opens": gate_refused,
        "gate_undelivered_mutating_opens": gate_undelivered,
        "gate_last_outcome": gate_last_outcome,
        "gate_last_reason": gate_last,
        "recorded_mono_ns": str(time.monotonic_ns()),
    }
    existing_entries.append(rec_entry)
    doc = {
        "schema": "vp.qemu_desk_guest_input_evidence/v1",
        "attempt_id": attempt_id,
        "incarnation": inventory.get("incarnation") if isinstance(inventory, dict) else None,
        "surface_id": surface_id,
        "entries": existing_entries,
    }
    write_record(ev_path, doc, replace=True)
    return gate_last if not gate_delivered_proposal and gate_last_outcome in ("refused", "withdrawn") else None


def _map_gate_refusal_code(gate_reason, fallback_code):
    if gate_reason == "grant_expired":
        return "DESK_EXPIRED"
    if gate_reason == "desk_replaced":
        return "DESK_REPLACED"
    if gate_reason == "control_revoked":
        return "CONTROL_REVOKED"
    if gate_reason in ("desk_stopped", "stop_fenced", "stop_fence"):
        return "DESK_STOPPED"
    return fallback_code


def _receipt_missing_outcome(gate_reason, fallback="CORE_RECEIPT_MISSING"):
    """Only a matching gate refusal proves no input reached the guest."""
    code = _map_gate_refusal_code(gate_reason, fallback)
    return {"dispatches": 0, "undelivered": code != fallback, "code": code}


def _proposal_journal_evidence(attempt_dir, cap, proposal_id):
    """Return bounded, attempt-local audit evidence, without inferring delivery."""
    session = cap.get("core_session_id")
    root = attempt_dir / "core-state"
    if (proposal_id is None or not isinstance(session, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", session)
            or cap.get("core_state_dir") != str(root)):
        return {}
    directory = root / "metaviewer" / "sessions" / session
    try:
        checkpoint = decode(private_read(directory / "checkpoint.json", limit=64 * 1024))
        count = checkpoint["count"]
        if type(count) is not int or not 1 <= count <= (1 << 53) - 1:
            return {}
    except (OSError, ValueError, TypeError, KeyError):
        return {}
    facts = {}
    for seq in range(max(1, count - 63), count + 1):
        try:
            event = decode(private_read(directory / "events" / f"{seq}.json", limit=256 * 1024))
            record, envelope, inp, out = (event[key] for key in ("record", "envelope", "input", "outcome"))
            if (event["schema"] != "metaviewer.event/v1" or envelope["session_id"] != session
                    or record["core_seq"] != seq or out["core_seq"] != seq):
                continue
            if inp.get("event") == "Propose":
                body = inp["envelope"]["body"]
                if body.get("proposal_id") == proposal_id and body.get("surface_id") == cap.get("surface_id"):
                    facts.update(core_seq=seq, core_admitted=record.get("kind") == "admitted")
            if not facts.get("core_admitted"):
                continue
            if inp.get("event") == "Dispatch" and inp.get("proposal_id") == proposal_id and out.get("dispatch") is True:
                facts.update(core_seq=seq, core_dispatched=True)
            if (inp.get("surface_id") == cap.get("surface_id") and proposal_id in (out.get("cancelled") or [])
                    and out.get("cancellation_reason") == "SURFACE_NOT_AGENT_CONTROLLED"):
                facts.update(core_seq=seq, core_cancellation_reason=out["cancellation_reason"])
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return facts


def _native_desk_input_unattempted(evidence):
    """Only a native receipt with an explicit zero input timestamp proves non-attempt."""
    mono_ns = evidence.get("input_mono_ns")
    return type(evidence.get("focus_verified")) is bool and type(mono_ns) is int and mono_ns == 0


def dispatch(inventory, attempt_dir, incarnation, expires_mono_ns, *, based_on_frame=None, action=None,
             expectation=None, env=None, action_timeout_s=55.0):
    """Serialize and deliver one input ONLY through the real metaviewer-core receiver with live lease/epoch/focus checks."""
    attempt_dir = Path(attempt_dir)
    effective_env, _, _, persisted = _resolve_context(attempt_dir, env=env)
    if not isinstance(inventory, dict):
        return {"dispatches": 0, "undelivered": True, "code": "DESK_STOPPED"}

    with _exclusive_file_lock(attempt_dir / "dispatch.lock"):
        action_type = str((action or {}).get("type", "key"))
        if os.path.lexists(attempt_dir / "stop-request.json") or os.path.lexists(attempt_dir / "desk-stop-fenced.json"):
            _append_guest_input_evidence(
                attempt_dir, persisted, inventory,
                {"proposal_id": None, "action_type": action_type, "dispatches": 0, "code": "DESK_STOPPED"},
            )
            return {"dispatches": 0, "undelivered": True, "code": "DESK_STOPPED"}
        if incarnation != inventory.get("incarnation"):
            _append_guest_input_evidence(
                attempt_dir, persisted, inventory,
                {"proposal_id": None, "action_type": action_type, "dispatches": 0, "code": "DESK_REPLACED"},
            )
            return {"dispatches": 0, "undelivered": True, "code": "DESK_REPLACED"}
        if effective_env.clock_ns() >= int(expires_mono_ns):
            _append_guest_input_evidence(
                attempt_dir, persisted, inventory,
                {"proposal_id": None, "action_type": action_type, "dispatches": 0, "code": "DESK_EXPIRED"},
            )
            return {"dispatches": 0, "undelivered": True, "code": "DESK_EXPIRED"}

        live = observe_live(inventory, attempt_dir, env=effective_env)
        if live is None or live.get("ok") is not True:
            _append_guest_input_evidence(
                attempt_dir, persisted, inventory,
                {"proposal_id": None, "action_type": action_type, "dispatches": 0, "code": "DESK_NOT_LIVE"},
            )
            return {"dispatches": 0, "undelivered": True, "code": "DESK_NOT_LIVE", "detail": (live or {}).get("reason")}

        cap = persisted["capsule"]
        prop_id = None
        effective_action = {"type": "key", "keys": ["Escape"]} if action is None else dict(action)
        effective_expectation = {"type": "text_present", "text": "ready"} if expectation is None else dict(expectation)
        try:
            ag_s, ag_r, ag_seq = _core_connect_role(
                cap["core_socket_path"], cap["core_session_id"], cap["core_regs"]["agent"], cap["core_regs"]["core"], timeout_s=5.0
            )
            try:
                if based_on_frame is None:
                    ag_seq = _core_send_envelope(
                        ag_s,
                        cap["core_session_id"],
                        cap["core_regs"]["agent"]["endpoint"],
                        cap["core_regs"]["core"]["endpoint"],
                        ag_seq,
                        {
                            "schema": "mv_tool_call/v0.2",
                            "request_id": f"obs-{secrets.token_hex(6)}",
                            "op": "observe",
                            "args": {"surface_id": cap["surface_id"]},
                        },
                    )
                    obs_frame = None
                    deadline_obs = time.monotonic() + 5.0
                    observe_code = "CORE_OBSERVE_TIMEOUT"
                    while time.monotonic() < deadline_obs:
                        ag_s.settimeout(max(0.001, deadline_obs - time.monotonic()))
                        try:
                            line = ag_r.readline((1 << 20) + 1)
                        except TimeoutError:
                            break
                        if not line:
                            observe_code = "CORE_OBSERVE_CLOSED"
                            break
                        body = decode(line).get("body", {})
                        if body.get("schema") == "mv_tool_result/v0.2":
                            if body.get("status") != "ok":
                                err_code = body.get("reason_code") or body.get("code") or (body.get("error") or {}).get("code") or "CORE_OBSERVE_REFUSED"
                                _append_guest_input_evidence(
                                    attempt_dir, persisted, inventory,
                                    {"proposal_id": None, "action_type": action_type, "dispatches": 0, "code": err_code},
                                )
                                return {"dispatches": 0, "undelivered": True, "code": err_code}
                            obs_payload = body.get("observation") or obs_res_fallback(body)
                            obs_frame = obs_payload["frame_ref"]
                            break
                    if obs_frame is None:
                        _append_guest_input_evidence(
                            attempt_dir, persisted, inventory,
                            {"proposal_id": None, "action_type": action_type, "dispatches": 0, "code": observe_code},
                        )
                        return {"dispatches": 0, "undelivered": True, "code": observe_code}
                    frame_sel = {"generation": obs_frame["generation"], "sha256": obs_frame["sha256"]}
                else:
                    frame_sel = {"generation": int(based_on_frame["generation"]), "sha256": str(based_on_frame["sha256"])}

                if os.path.lexists(attempt_dir / "desk-stop-fenced.json") or os.path.lexists(attempt_dir / "stop-request.json"):
                    return {"dispatches": 0, "undelivered": True, "code": "DESK_STOPPED"}
                if incarnation != inventory.get("incarnation"):
                    return {"dispatches": 0, "undelivered": True, "code": "DESK_REPLACED"}
                if effective_env.clock_ns() >= int(expires_mono_ns):
                    return {"dispatches": 0, "undelivered": True, "code": "DESK_EXPIRED"}

                prop_id = f"b5-disp-{secrets.token_hex(8)}"
                handoff_path = attempt_dir / "active-input-handoff.json"
                gate_key_hex = persisted.get("gate_hmac_key") if isinstance(persisted, dict) else None
                claim_slot_id = ((inventory.get("claim") or {}).get("slot_id") or "") if isinstance(inventory, dict) else ""
                if isinstance(gate_key_hex, str) and SHA256_RE.fullmatch(gate_key_hex):
                    handoff_doc = {
                        "schema": "vp.qemu_desk_input_handoff/v1",
                        "attempt_id": (inventory.get("claim") or {}).get("attempt_id"),
                        "boot_id": BOOT_ID.read_text(encoding="ascii").strip(),
                        "slot_id": str(claim_slot_id),
                        "incarnation": str(incarnation),
                        "surface_id": str(cap["surface_id"]),
                        "proposal_id": prop_id,
                        "action_type": str(effective_action.get("type", action_type)),
                        "expires_mono_ns": str(int(expires_mono_ns)),
                    }
                    handoff_mac = hmac.new(bytes.fromhex(gate_key_hex), canonical(handoff_doc), hashlib.sha256).hexdigest()
                    write_record(handoff_path, {**handoff_doc, "gate_hmac": handoff_mac}, replace=True)
                ag_seq = _core_send_envelope(
                    ag_s,
                    cap["core_session_id"],
                    cap["core_regs"]["agent"]["endpoint"],
                    cap["core_regs"]["core"]["endpoint"],
                    ag_seq,
                    {
                        "schema": "action_proposal/v0.2",
                        "proposal_id": prop_id,
                        "surface_id": cap["surface_id"],
                        "based_on_frame": frame_sel,
                        "action": effective_action,
                        "expectation": effective_expectation,
                        "budget": {"max_ms": 60000, "max_retries": 0},
                    },
                )
                verdict = None
                receipt = None
                closed = False
                # The caller orders deadlines outward: its own budget must outlive
                # this admitted action, or a kill could hide a delivery.
                deadline_act = time.monotonic() + float(action_timeout_s)
                last_send_t = time.monotonic()
                rx_buf = bytearray()
                ag_s.settimeout(5.0)
                with selectors.DefaultSelector() as wait_sel:
                    wait_sel.register(ag_s, selectors.EVENT_READ)
                    while time.monotonic() < deadline_act and (verdict is None or (verdict.get("decision") == "admitted" and receipt is None)):
                        if b"\n" not in rx_buf:
                            now_w = time.monotonic()
                            if now_w - last_send_t >= 10.0:
                                ag_seq = _core_send_envelope(
                                    ag_s,
                                    cap["core_session_id"],
                                    cap["core_regs"]["agent"]["endpoint"],
                                    cap["core_regs"]["core"]["endpoint"],
                                    ag_seq,
                                    {"schema": "surface_request/v0.2", "op": "list", "params": {}},
                                )
                                last_send_t = now_w
                            wait_t = max(0.05, min(2.0, deadline_act - now_w, 10.0 - (now_w - last_send_t)))
                            if not wait_sel.select(timeout=wait_t):
                                continue
                            chunk = ag_s.recv(65536)
                            if not chunk:
                                closed = True
                                break
                            rx_buf.extend(chunk)
                            if len(rx_buf) > (1 << 20) + 1 and b"\n" not in rx_buf:
                                raise ValueError("oversized core frame")
                            continue
                        nl_idx = rx_buf.index(b"\n")
                        line = bytes(rx_buf[: nl_idx + 1])
                        del rx_buf[: nl_idx + 1]
                        body = decode(line).get("body", {})
                        if body.get("schema") == "action_verdict/v0.2" and body.get("proposal_id") == prop_id:
                            verdict = body
                            if verdict.get("decision") == "refused":
                                ref_code = verdict.get("reason_code", "CORE_REFUSED")
                                _append_guest_input_evidence(
                                    attempt_dir, persisted, inventory,
                                    {
                                        "proposal_id": prop_id,
                                        "action_type": action_type,
                                        "based_on_frame": frame_sel,
                                        "verdict_decision": verdict.get("decision"),
                                        "dispatches": 0,
                                        "code": ref_code,
                                    },
                                )
                                return {"dispatches": 0, "undelivered": True, "code": ref_code}
                        elif body.get("schema") == "action_receipt/v0.2" and body.get("proposal_id") == prop_id:
                            receipt = body

                if verdict is None or verdict.get("decision") != "admitted" or receipt is None:
                    journal = _proposal_journal_evidence(attempt_dir, cap, prop_id)
                    if closed:
                        fallback = "CORE_LANE_CLOSED"
                    elif (verdict or {}).get("decision") == "admitted" or journal.get("core_admitted"):
                        fallback = "CORE_RECEIPT_MISSING"
                    else:
                        fallback = "CORE_VERDICT_TIMEOUT"
                    gate_last = _append_guest_input_evidence(
                        attempt_dir, persisted, inventory,
                        {
                            "proposal_id": prop_id,
                            "action_type": action_type,
                            "based_on_frame": frame_sel,
                            "verdict_decision": (verdict or {}).get("decision"),
                            "dispatches": 0,
                            "code": fallback,
                            **journal,
                        },
                    )
                    # The guest writes its refusal before it closes the lane, so a
                    # fresh gate event names the reason a receipt never arrived.
                    return _receipt_missing_outcome(gate_last, fallback)
                native_ev = receipt.get("native_evidence") or {}
                if native_ev.get("focus_verified") is not True or native_ev.get("result") != "ok":
                    raw_rc = receipt.get("reason_code") or "CORE_FOCUS_UNVERIFIED"
                    last_r = _append_guest_input_evidence(
                        attempt_dir, persisted, inventory,
                        {
                            "proposal_id": prop_id,
                            "action_type": action_type,
                            "based_on_frame": frame_sel,
                            "verdict_decision": verdict.get("decision"),
                            "receipt_result": native_ev.get("result"),
                            "focus_verified": bool(native_ev.get("focus_verified")),
                            "dispatches": 0,
                            "code": raw_rc,
                        },
                    )
                    return {"dispatches": 0, "undelivered": _native_desk_input_unattempted(native_ev) or last_r is not None,
                            "code": _map_gate_refusal_code(last_r, raw_rc)}
                _append_guest_input_evidence(
                    attempt_dir, persisted, inventory,
                    {
                        "proposal_id": prop_id,
                        "action_type": action_type,
                        "based_on_frame": frame_sel,
                        "verdict_decision": verdict.get("decision"),
                        "receipt_result": "ok",
                        "focus_verified": True,
                        "input_mono_ns": native_ev.get("input_mono_ns"),
                        "dispatches": 1,
                        "code": None,
                    },
                )
                return {
                    "dispatches": 1,
                    "code": None,
                    "proposal_id": prop_id,
                    "surface_id": cap["surface_id"],
                    "input_mono_ns": native_ev.get("input_mono_ns"),
                    "focus_verified": True,
                }
            finally:
                (attempt_dir / "active-input-handoff.json").unlink(missing_ok=True)
                ag_r.close()
                ag_s.close()
        except (OSError, ValueError, KeyError):
            _append_guest_input_evidence(
                attempt_dir, persisted, inventory,
                {"proposal_id": prop_id, "action_type": action_type, "dispatches": 0, "code": "CORE_TRANSPORT_ERROR",
                 **_proposal_journal_evidence(attempt_dir, cap, prop_id)},
            )
            return {"dispatches": 0, "undelivered": prop_id is None, "code": "CORE_TRANSPORT_ERROR"}


def obs_res_fallback(body):
    return body.get("result") or {}


def observe_touches(inventory, attempt_dir, stage, *, env=None):
    """Sample operational operator-touch telemetry sourced from Core events and xpra relay from birth through retirement."""
    attempt_dir = Path(attempt_dir)
    effective_env, _, _, persisted = _resolve_context(attempt_dir, env=env)
    recovery = _BOUND_OWNER.get("recovery")
    if stage not in ("live", "retired"):
        raise LaunchRefusal("DESK_TOUCH_EVIDENCE_MISSING", f"Unsupported touch stage: {stage}.", recovery)
    if not isinstance(inventory, dict) or not isinstance(persisted, dict):
        raise LaunchRefusal("DESK_TOUCH_EVIDENCE_MISSING", "Desk custody record is missing for touch observation.", recovery)
    boot_id = BOOT_ID.read_text(encoding="ascii").strip()
    if not _verify_custody_record(
        persisted,
        expected_attempt_id=inventory["claim"]["attempt_id"],
        expected_boot_id=boot_id,
        expected_claim=inventory["claim"],
    ):
        raise LaunchRefusal("DESK_TOUCH_EVIDENCE_MISSING", "Unauthenticated desk custody record for touch observation.", recovery)

    tel_path = attempt_dir / "custodian-telemetry.json"
    if not os.path.lexists(tel_path):
        raise LaunchRefusal("DESK_TOUCH_EVIDENCE_MISSING", "Birth-initialized custodian-telemetry.json is absent.", recovery)
    tel = read_record(tel_path)
    if (not isinstance(tel, dict)
            or tel.get("schema") != "vp.qemu_desk_touch_telemetry/v1"
            or tel.get("incarnation") != inventory["incarnation"]
            or tel.get("boot_id") != boot_id):
        raise LaunchRefusal("DESK_TOUCH_EVIDENCE_MISSING", "custodian-telemetry.json does not bind this desk incarnation.", recovery)

    cap = persisted["capsule"]
    human_ev = _count_core_human_events(cap["core_state_dir"], cap["core_session_id"])
    relay_tel = read_record(attempt_dir / "relay-telemetry.json") if os.path.lexists(attempt_dir / "relay-telemetry.json") else None
    if relay_tel is None:
        raise LaunchRefusal("DESK_TOUCH_EVIDENCE_MISSING", "xpra relay telemetry record is absent.", recovery)
    op_sessions = int(relay_tel.get("operator_client_sessions", 0))

    env_exposures = 0
    if stage == "live":
        proc_root = Path(persisted.get("proc_root", effective_env.proc_root))
        for m in inventory["members"]:
            env_f = proc_root / str(m["pid"]) / "environ"
            if env_f.exists():
                for entry in env_f.read_bytes().split(b"\x00"):
                    if entry.startswith((b"DISPLAY=", b"WAYLAND_DISPLAY=")) and entry.split(b"=", 1)[1]:
                        env_exposures += 1
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            env_exposures += 1

    touches = max(int(tel.get("operator_touches", 0)), human_ev + op_sessions + env_exposures)
    tel["seq"] = int(tel.get("seq", 0)) + 1
    tel["operator_touches"] = touches
    write_record(tel_path, tel, replace=True)

    if stage == "retired":
        if tel.get("retired_sampled") is not True or not os.path.lexists(attempt_dir / "closure.json"):
            raise LaunchRefusal(
                "DESK_TOUCH_EVIDENCE_MISSING",
                "Touch telemetry was not sampled continuously through custodian retirement.",
                recovery,
            )
        sampled_through_retirement = True
    else:
        sampled_through_retirement = False

    return {
        "observer": "qemu-desk-core-and-xpra-relay",
        "incarnation": inventory["incarnation"],
        "stage": stage,
        "operator_touches": touches,
        "sample_seq": tel["seq"],
        "sampled_mono_ns": str(effective_env.clock_ns()),
        "sampled_through_retirement": sampled_through_retirement,
    }


def _cli_main(argv):
    if argv[1:] == ["--check-custodian-imports"]:
        return 0
    if len(argv) == 3 and argv[1] == "--custodian-daemon":
        return _run_custodian_daemon(argv[2])
    if len(argv) == 3 and argv[1] == "--xpra-relay-daemon":
        return _run_xpra_relay_daemon(argv[2])
    if len(argv) == 3 and argv[1] == "--extract-closure":
        res = extract_vm_closure(argv[2])
        sys.stdout.write(json.dumps({
            "closure_root": str(res["closure_root"]),
            "manifest_sha256": res["manifest_sha256"],
            "image_id": res["image_id"],
            "guest_digests": res["guest_digests"],
        }, indent=2) + "\n")
        return 0
    if len(argv) == 2 and argv[1] == "--measure-profile":
        sys.stdout.write(json.dumps(measure_notepad_vm_profile(), indent=2) + "\n")
        return 0
    raise SystemExit(2)


if __name__ == "__main__":
    raise SystemExit(_cli_main(sys.argv))
