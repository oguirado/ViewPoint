#!/usr/bin/env python3
"""Replay and verify the managed Docker custody contract with a disposable CLI fake."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.check_contracts import ValidationError, Validator, loads_strict

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA_PATH = ROOT / 'contracts/v0.3/docker_managed_contract.schema.json'
CONTRACT_EXAMPLES_DIR = ROOT / 'contracts/examples/v0.3'
SCHEMA_CONST = 'metaviewer.docker_managed_contract/v0.3'
MAX_ARTIFACT_BYTES = 16 << 20
MAX_EXCHANGE_ENTRIES = 256

RE_ATTEMPT = re.compile(r'^[0-9a-f]{32}$')
RE_CAPSULE = re.compile(r'^capsule-[a-z0-9][a-z0-9._-]{0,63}$')
RE_SURFACE = re.compile(r'^surface-[a-z0-9][a-z0-9._-]{0,63}$')
RE_PROFILE = re.compile(r'^[a-z0-9][a-z0-9-]{1,39}$')
RE_OWNER = re.compile(r'^actor-[a-z0-9][a-z0-9._-]{0,63}$')
RE_JOB = re.compile(r'^job-[a-z0-9][a-z0-9._-]{0,63}$')
RE_REC = re.compile(r'^rec-[a-z0-9][a-z0-9._-]{0,63}$')
RE_HEX64 = re.compile(r'^[0-9a-f]{64}$')
RE_IMAGE = re.compile(r'^sha256:[0-9a-f]{64}$')
RE_ENV_KEY = re.compile(r'^[A-Z0-9_]{1,256}$')
RE_CWD = re.compile(r'^/profile(?:/[A-Za-z0-9._-]+)*$')
RE_REL_ART = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9._/-]{0,511}$')

FORBIDDEN_ENV_PREFIXES = ('LD_', 'DYLD_', 'PYTHON', 'NODE_', 'ELECTRON_')
FORBIDDEN_ENV_EXACT = frozenset({
    'BASH_ENV', 'ENV', 'GCONV_PATH', 'HOSTALIASES', 'ZDOTDIR',
    'GLIBC_TUNABLES', 'LOCPATH', 'NLSPATH', 'TZDIR',
    'DOCKER_HOST', 'DOCKER_CONFIG',
})


class ManagedDockerRefused(ValueError):
    """Typed refusal carrying contract refusal_code and optional leaked resource list."""

    def __init__(self, code: str, detail: str, leaked: list[dict] | None = None):
        super().__init__(f'{code}: {detail}')
        self.code = code
        self.detail = detail
        self.leaked = list(leaked or [])


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_contract_validator() -> tuple[Validator, dict]:
    validator = Validator(CONTRACT_SCHEMA_PATH.parent)
    schema = validator.load(CONTRACT_SCHEMA_PATH.name)
    return validator, schema


def validate_contract_record(value: dict) -> dict:
    validator, schema = load_contract_validator()
    validator.validate(value, schema)
    return value


def default_capability(isa: str = 'aarch64') -> dict:
    return {
        'schema': SCHEMA_CONST,
        'kind': 'capability_descriptor',
        'backend': 'docker',
        'isa': isa,
        'command_form': 'argv',
        'max_argv_items': 64,
        'max_argv_bytes': 16384,
        'max_cwd_bytes': 1024,
        'max_stream_bytes': 65536,
        'max_timeout_ms': 60000,
        'max_active_runs': 1,
        'supports_cancellation': True,
        'supports_rewind': False,
        'retained_authority': {
            'network_mode': 'none',
            'user': '10001:10001',
            'readonly_rootfs': True,
            'cap_drop_all': True,
            'no_new_privileges': True,
            'docker_socket_delegated': False,
            'writable_mounts': ['/profile', '/srfview'],
        },
    }


def validate_capability(cap: dict) -> None:
    try:
        if not isinstance(cap, dict) or cap.get('kind') != 'capability_descriptor':
            raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'not a capability_descriptor')
        validate_contract_record(cap)
    except ValidationError as exc:
        raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', str(exc)) from exc


def check_private_dir(path: str | Path, refusal_code: str = 'TRACE_DESTINATION_INVALID') -> Path:
    raw = str(path)
    if not raw or not raw.startswith('/') or raw.startswith('//') or '\x00' in raw or '\n' in raw or '\r' in raw:
        raise ManagedDockerRefused(refusal_code, 'canonical absolute path required')
    p = Path(raw)
    if str(p) != raw or '..' in p.parts:
        raise ManagedDockerRefused(refusal_code, 'non-canonical directory path refused')
    try:
        st = p.lstat()
    except OSError as exc:
        raise ManagedDockerRefused(refusal_code, 'directory unavailable') from exc
    if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise ManagedDockerRefused(refusal_code, 'symlink or non-directory refused')
    try:
        resolved = str(p.resolve(strict=True))
    except OSError as exc:
        raise ManagedDockerRefused(refusal_code, 'directory resolution failed') from exc
    if resolved != raw:
        raise ManagedDockerRefused(refusal_code, 'symlinked ancestor refused')
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise ManagedDockerRefused(refusal_code, 'owner-private 0700 directory required')
    return p


def is_confirmed_absent(path: Path) -> tuple[bool, str | None]:
    """Require explicit ENOENT to report absence; propagate any other OSError as unknown."""
    try:
        os.lstat(path)
        return False, None
    except FileNotFoundError:
        return True, None
    except OSError as exc:
        return False, str(exc)


def read_proc_pid(pid: int) -> dict | None:
    if not isinstance(pid, int) or pid <= 0:
        return None
    stat_path = Path(f'/proc/{pid}/stat')
    try:
        raw = stat_path.read_text(encoding='utf-8')
    except FileNotFoundError:
        return None
    idx = raw.rfind(') ')
    if idx < 0 or not raw.startswith(f'{pid} ('):
        raise ValueError('malformed /proc stat')
    fields = raw[idx + 2:].split()
    if len(fields) < 20:
        raise ValueError('short /proc stat')
    if fields[0] in ('Z', 'X'):
        return None
    start_ticks = int(fields[19])
    if start_ticks <= 0:
        raise ValueError('invalid start_ticks')
    return {'pid': pid, 'start_ticks': start_ticks}


def observe_proc_pid(pid: int) -> tuple[dict | None, str | None]:
    """Observe /proc/<pid>/stat returning (identity_or_None, error_or_None)."""
    if not isinstance(pid, int) or pid <= 0:
        return None, 'invalid pid value'
    try:
        return read_proc_pid(pid), None
    except (OSError, ValueError) as exc:
        return None, str(exc)


def sync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_fd_bounded(fd: int, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = os.read(fd, min(65536, max_bytes + 1 - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if total > max_bytes:
            break
    return b''.join(chunks)


def write_atomic_private(path: Path, content: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp_path, path, follow_symlinks=False)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    sync_dir(path.parent)


def validate_command_spec(
    cap: dict,
    argv: list[str],
    cwd: str,
    env: dict[str, str] | None,
    timeout_ms: int,
) -> None:
    if not isinstance(argv, list) or not (1 <= len(argv) <= cap['max_argv_items']):
        raise ManagedDockerRefused('INVALID_ARGV', 'argv item count outside capability bounds')
    total_bytes = 0
    for idx, item in enumerate(argv):
        if not isinstance(item, str) or not item or '\x00' in item:
            raise ManagedDockerRefused('INVALID_ARGV', 'argv item empty or contains NUL')
        encoded = item.encode('utf-8')
        if len(encoded) > 4096:
            raise ManagedDockerRefused('INVALID_ARGV', 'argv item exceeds 4096 bytes')
        if idx == 0:
            if not item.startswith('/') or item.startswith('//') or str(Path(item)) != item or '..' in Path(item).parts:
                raise ManagedDockerRefused('INVALID_ARGV', 'argv[0] must be canonical absolute path')
        total_bytes += len(encoded)
    if total_bytes > cap['max_argv_bytes']:
        raise ManagedDockerRefused('INVALID_ARGV', 'argv total UTF-8 bytes exceed cap')

    if (not isinstance(cwd, str)
            or len(cwd.encode('utf-8')) > cap['max_cwd_bytes']
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in cwd)
            or '..' in cwd.split('/')
            or not RE_CWD.fullmatch(cwd)):
        raise ManagedDockerRefused('INVALID_CWD', 'cwd must be canonical under /profile')

    if env is not None:
        if not isinstance(env, dict) or len(env) > 64:
            raise ManagedDockerRefused('INVALID_ENV', 'environment map invalid or exceeds bound')
        for k, v in env.items():
            if (not isinstance(k, str) or not isinstance(v, str)
                    or not RE_ENV_KEY.fullmatch(k)
                    or k in FORBIDDEN_ENV_EXACT
                    or any(k.startswith(p) for p in FORBIDDEN_ENV_PREFIXES)
                    or '\x00' in v or len(v.encode('utf-8')) > 65536):
                raise ManagedDockerRefused('INVALID_ENV', f'disallowed environment variable {k!r}')

    if type(timeout_ms) is not int or not (1 <= timeout_ms <= cap['max_timeout_ms']):
        raise ManagedDockerRefused('INVALID_ARGV', 'timeout_ms outside capability bounds')


DISPOSABLE_CLI_SOURCE = """#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

state_dir = Path(os.environ["MV_DOCKER_FAKE_STATE"])
state_dir.mkdir(mode=0o700, exist_ok=True)
db_file = state_dir / "containers.json"
calls_file = state_dir / "calls.jsonl"
inspect_counts_file = state_dir / "post_start_inspects.json"
fault = os.environ.get("MV_DOCKER_FAKE_FAULT", "")

def load_db():
    return json.loads(db_file.read_text(encoding="utf-8")) if db_file.exists() else {}

def save_db(data):
    db_file.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")

def proc_ticks(pid):
    txt = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    return int(txt[txt.rfind(") ") + 2:].split()[19])

cli = sys.argv[1:]
if cli[:2] == ["--host", "unix:///var/run/docker.sock"]:
    cli = cli[2:]
with calls_file.open("a", encoding="utf-8") as log:
    log.write(json.dumps(cli) + "\\n")

op = cli[0] if cli else ""
args = cli[1:]

if op == "info":
    if args[-1:] == ["{{.CgroupDriver}}"]:
        print("systemd")
    else:
        print(json.dumps({"ServerVersion": "29.6.2", "CgroupDriver": "systemd",
                          "CgroupVersion": "2", "SecurityOptions": []}))
    sys.exit(0)

if op in ("volume", "network") and args[:1] == ["ls"]:
    if op == "network":
        for i, name in enumerate(("bridge", "host", "none"), 1):
            print(f"{i:064x} {name}")
    sys.exit(0)

if op == "image" and args[:1] == ["inspect"]:
    volumes = {"/anonymous": {}} if fault == "anon_volume" or args[-1] == os.environ.get("MV_DOCKER_FAKE_VOLUME_IMAGE") else None
    print(json.dumps([{"Id": args[-1], "Config": {"Volumes": volumes}}]))
    sys.exit(0)

if op == "create":
    caps = {}
    restart = ""
    name = ""
    user = ""
    net = ""
    ro = False
    cap_drops = []
    sec_opts = []
    workdir = ""
    labels = {}
    mounts = []
    image = args[-1]
    i = 0
    while i < len(args) - 1:
        a = args[i]
        if a == "--name":
            name = args[i + 1]; i += 2
        elif a in ("--memory", "--memory-swap", "--pids-limit"):
            caps[a] = int(args[i + 1]); i += 2
        elif a == "--restart":
            restart = args[i + 1]; i += 2
        elif a == "--pull":
            if args[i + 1] != "never":
                sys.exit("disposable CLI refuses image pulls")
            i += 2
        elif a == "--user":
            user = args[i + 1]; i += 2
        elif a == "--network":
            net = args[i + 1]; i += 2
        elif a == "--read-only":
            ro = True; i += 1
        elif a == "--init":
            i += 1
        elif a == "--cap-drop":
            cap_drops.append(args[i + 1]); i += 2
        elif a == "--security-opt":
            sec_opts.append(args[i + 1]); i += 2
        elif a == "--workdir":
            workdir = args[i + 1]; i += 2
        elif a == "--volume":
            src, dst, mode = args[i + 1].split(":")
            mounts.append({"Source": src, "Destination": dst, "RW": mode == "rw"})
            i += 2
        elif a == "--label":
            k, v = args[i + 1].split("=", 1)
            labels[k] = v
            i += 2
        else:
            i += 1
    cid = hashlib.sha256((name + ":" + labels.get("metaviewer.attempt_id", "")).encode()).hexdigest()
    if fault == "unlabeled_same_name":
        labels = {}
    elif fault == "foreign_container":
        labels["metaviewer.owner_id"] = "actor-foreign-other"
    elif fault == "mismatched_label":
        labels["metaviewer.capsule_id"] = "capsule-mismatched-other"
    elif fault == "mismatched_mount":
        mounts = [{"Source": "/tmp", "Destination": "/profile", "RW": True}]
    elif fault == "wrong_network":
        net = "host"
    elif fault == "writable_rootfs":
        ro = False
    partial_running = fault in (
        "partial_crash",
        "partial_unremovable",
        "partial_inventory_fail",
        "partial_inspect_fail",
        "partial_pid_observe_fail",
        "create_premature_start",
    )
    db = load_db()
    if any(row["Name"] == "/" + name for row in db.values()):
        sys.exit("disposable CLI: container name already in use")
    db[cid] = {
        "Id": cid,
        "Name": "/" + name,
        "Image": "sha256:" + "f" * 64 if fault == "wrong_image" else image,
        "Running": partial_running,
        "Pid": 48100 if partial_running else 0,
        "StartTicks": 910001 if partial_running else 0,
        "NetworkMode": net,
        "ReadonlyRootfs": ro,
        "CapDropAll": "ALL" in cap_drops and fault != "missing_cap_drop",
        "NoNewPrivileges": (
            any(opt in ("no-new-privileges", "no-new-privileges:true") for opt in sec_opts)
            and fault != "missing_no_new_privs"
        ),
        "User": user,
        "Workdir": workdir,
        "Labels": labels,
        "Mounts": mounts,
    }
    if caps:
        memory = caps.get("--memory", 0)
        pids = caps.get("--pids-limit", 0)
        db[cid]["ResourceConfig"] = {
            "Memory": 0 if fault == "uncapped" else memory,
            "MemorySwap": caps.get("--memory-swap", 0),
            "PidsLimit": pids,
            "Restart": restart,
        }
        db[cid]["KernelView"] = {
            "memory.max": "max" if fault == "cap_max_literal" else str(memory),
            "memory.swap.max": "1" if fault == "swap_nonzero" else "0",
            "pids.max": str(pids),
            "interfaces": ["lo", "eth0"] if net == "bridge" or (net == "none" and fault == "network_leak") else ["lo"],
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "start_ticks": 910001,
            "oom_kill": 0,
        }
        if os.environ.get("MV_DOCKER_FAKE_QUALIFICATION") != "1":
            del db[cid]["KernelView"]["oom_kill"]
        if fault == "boot_change":
            db[cid]["KernelView"]["boot_id"] = "00000000-0000-0000-0000-000000000000"
        if fault == "pid_reuse":
            db[cid]["KernelView"]["start_ticks"] += 1
    save_db(db)
    if fault in (
        "partial_crash",
        "partial_unremovable",
        "partial_inventory_fail",
        "partial_inspect_fail",
        "partial_pid_observe_fail",
    ):
        if fault == "partial_unremovable":
            extra_state = state_dir.parent / "state" / "native-state" / f"{name}.json"
            extra_state.parent.mkdir(mode=0o700, exist_ok=True)
            extra_state.write_text('{"partial":true}\\n', encoding="utf-8")
        sys.stderr.write("simulated partial creation failure\\n")
        sys.exit(1)
    if fault == "wrong_returned_cid":
        print("e" * 64)
        sys.exit(0)
    if fault == "invalid_returned_cid":
        print("not-a-valid-cid")
        sys.exit(0)
    print(cid)
    sys.exit(0)

if op == "start":
    target = args[-1] if args else ""
    db = load_db()
    rec = db.get(target)
    if rec is None:
        sys.stderr.write("No such container\\n")
        sys.exit(1)
    if fault == "start_fail":
        sys.stderr.write("simulated start failure\\n")
        sys.exit(1)
    rec["Running"] = True
    rec["Pid"] = (1000000000 + int(target[:6], 16)) if os.environ.get("MV_DOCKER_FAKE_QUALIFICATION") == "1" else 48100
    rec["StartTicks"] = 910001
    save_db(db)
    if fault == "start_partial_running_fail":
        sys.stderr.write("simulated start failure after spawning runtime process\\n")
        sys.exit(1)
    if fault == "wrong_start_cid":
        print("f" * 64)
        sys.exit(0)
    print(target)
    sys.exit(0)

if op == "inspect":
    if fault in ("inspect_fail", "partial_inspect_fail"):
        sys.stderr.write("simulated inspect failure\\n")
        sys.exit(2)
    target = args[-1]
    db = load_db()
    for cid, rec in db.items():
        if cid == target or rec["Name"] == "/" + target:
            out_rec = json.loads(json.dumps(rec))
            if out_rec.get("Running"):
                counts = (
                    json.loads(inspect_counts_file.read_text(encoding="utf-8"))
                    if inspect_counts_file.exists()
                    else {}
                )
                count = int(counts.get(cid, 0)) + 1
                counts[cid] = count
                inspect_counts_file.write_text(json.dumps(counts, sort_keys=True), encoding="utf-8")
                if count == 2:
                    if fault == "second_inspect_label_drift":
                        out_rec["Labels"]["metaviewer.surface_id"] = "surface-drifted-99"
                    elif fault == "second_inspect_mount_drift":
                        out_rec["Mounts"] = [{"Source": "/tmp", "Destination": "/profile", "RW": True}]
                    elif fault == "second_inspect_security_drift":
                        out_rec["ReadonlyRootfs"] = False
                    elif fault == "second_inspect_pid_drift":
                        out_rec["Pid"] = 49999
                    elif fault == "second_inspect_cid_drift":
                        out_rec["Id"] = "d" * 64
            phase = f"running-{count}" if out_rec.get("Running") else "stopped"
            for field in ("CapDropAll", "NoNewPrivileges"):
                if fault == f"omit-{phase}-{field}":
                    del out_rec[field]
            if args[:2] == ["--type", "container"]:
                config = out_rec.get("ResourceConfig", {})
                out_rec = [{
                    "Id": cid, "Name": out_rec["Name"], "Image": out_rec["Image"],
                    "State": {"Running": out_rec["Running"], "Pid": out_rec["Pid"]},
                    "Config": {"User": out_rec["User"], "WorkingDir": out_rec["Workdir"],
                               "Labels": out_rec["Labels"]},
                    "Mounts": out_rec["Mounts"],
                    "NetworkSettings": {"Networks": {out_rec["NetworkMode"]: {}}},
                    "HostConfig": {"NetworkMode": out_rec["NetworkMode"],
                                   "ReadonlyRootfs": out_rec["ReadonlyRootfs"],
                                   "CapDrop": ["ALL"] if out_rec.get("CapDropAll") else [],
                                   "SecurityOpt": ["no-new-privileges"] if out_rec.get("NoNewPrivileges") else [],
                                   **config},
                }]
            print(json.dumps(out_rec))
            sys.exit(0)
    sys.exit(1)

if op == "ps":
    if fault in ("partial_inventory_fail", "ps_fail"):
        sys.stderr.write("simulated inventory ps failure\\n")
        sys.exit(1)
    flt = ""
    for i, a in enumerate(args):
        if a == "--filter" and i + 1 < len(args):
            flt = args[i + 1]
    db = load_db()
    for cid, rec in db.items():
        if flt.startswith("id="):
            if cid == flt[3:]:
                print(cid)
        elif flt.startswith("name="):
            if rec["Name"] == "/" + flt[5:] or flt[5:] == "^" + rec["Name"] + "$":
                print(cid)
        elif flt.startswith("label="):
            k, v = flt[6:].split("=", 1)
            if rec["Labels"].get(k) == v:
                print(cid)
        else:
            print(cid)
    sys.exit(0)

if op in ("stop", "rm"):
    if op == "rm" and fault in ("partial_unremovable", "teardown_leak"):
        sys.stderr.write("simulated rm refusal\\n")
        sys.exit(1)
    target = args[-1]
    db = load_db()
    if op == "stop":
        if target in db and fault != "teardown_stop_and_rm_leak":
            db[target]["Running"] = False
            db[target]["Pid"] = 0
            db[target]["StartTicks"] = 0
            if fault == "owner_drift_after_stop":
                db[target]["Labels"]["metaviewer.owner_id"] = "actor-foreign-after-stop"
            save_db(db)
    else:
        if fault == "teardown_stop_and_rm_leak":
            sys.stderr.write("simulated rm refusal with running pid\\n")
            sys.exit(1)
        db.pop(target, None)
        save_db(db)
    print(target)
    sys.exit(0)

if op == "exec":
    sep = args.index("--")
    opts = args[:sep]
    cid = opts[-1]
    cmd_argv = args[sep + 1:]
    cwd = "/profile"
    env_over = {}
    i = 0
    while i < len(opts) - 1:
        if opts[i] == "--workdir":
            cwd = opts[i + 1]; i += 2
        elif opts[i] == "--user":
            i += 2
        elif opts[i] == "--env":
            k, v = opts[i + 1].split("=", 1)
            env_over[k] = v; i += 2
        else:
            i += 1
    db = load_db()
    rec = db.get(cid)
    if not rec or not rec["Running"]:
        sys.exit(125)
    prof_src = rec["Mounts"][0]["Source"]
    rel = cwd[len("/profile"):].lstrip("/")
    host_cwd = Path(prof_src) / rel if rel else Path(prof_src)
    # Model operator endpoint reachability without opening a network socket.
    if cmd_argv[:1] == ["/usr/bin/curl"]:
        sys.exit(0 if "eth0" in rec.get("KernelView", {}).get("interfaces", ()) else 7)
    child_env = {"PATH": "/usr/bin:/bin", **env_over}
    if os.environ.get("MV_DOCKER_FAKE_QUALIFICATION") == "1" and cmd_argv[:1] == ["/bin/sleep"]:
        cmd_argv = ["/bin/sleep", "1"]
    proc = subprocess.Popen(cmd_argv, cwd=str(host_cwd), env=child_env)
    rec_payload = {
        "pid": proc.pid,
        "start_ticks": proc_ticks(proc.pid),
        "wrapper_pid": {"pid": os.getpid(), "start_ticks": proc_ticks(os.getpid())},
    }
    encoded_rec = json.dumps(rec_payload, sort_keys=True)
    (state_dir / f"exec_pid_{os.getpid()}.json").write_text(encoded_rec, encoding="utf-8")
    (state_dir / "last_exec_pid.json").write_text(encoded_rec, encoding="utf-8")
    if fault == "exec_wrapper_drop_payload":
        def drop_and_exit(_signum, _frame):
            os._exit(143)
        signal.signal(signal.SIGTERM, drop_and_exit)
    else:
        def forward(_signum, _frame):
            proc.terminate()
        signal.signal(signal.SIGTERM, forward)
    sys.exit(proc.wait())

sys.exit(2)
"""


def install_disposable_cli(bin_dir: Path) -> Path:
    cli_path = bin_dir / 'docker-disposable-fake'
    cli_path.write_text(DISPOSABLE_CLI_SOURCE, encoding='utf-8')
    cli_path.chmod(0o700)
    return cli_path


def _protected_profile(profile_id: str) -> bool:
    return profile_id.startswith(('srf-id-cuentas-', 'srf-id-perplexity-', 'srf-pg-'))


def _check_foreign_labels(labels: dict, owner_id: str, capsule_id: str, attempt_id: str) -> bool:
    if not isinstance(labels, dict) or not all(labels.get(key) for key in (
        'metaviewer.owner_id', 'metaviewer.capsule_id', 'metaviewer.attempt_id',
    )):
        return True
    obs_owner = labels.get('metaviewer.owner_id')
    if obs_owner is not None and obs_owner != owner_id:
        return True
    obs_cap = labels.get('metaviewer.capsule_id')
    if obs_cap is not None and obs_cap != capsule_id and labels.get('metaviewer.attempt_id') != attempt_id:
        return True
    return False


class ManagedDockerAdapter:
    """Mirrors daemon-adapter custody sequence against a disposable Docker CLI."""

    def __init__(
        self,
        *,
        capability: dict,
        cli_path: Path,
        state_root: Path,
        ram_root: Path,
        fake_state_dir: Path,
        fault: str = '',
        post_bind_hook=None,
        trace_write_hook=None,
        pid_observer=None,
        capsule_v04: bool = False,
    ):
        validate_capability(capability)
        self.capability = capability
        self.capsule_v04 = capsule_v04
        self.cli_path = Path(cli_path)
        self.state_root = check_private_dir(state_root, 'INCOMPATIBLE_CAPABILITY')
        self.ram_root = check_private_dir(ram_root, 'INCOMPATIBLE_CAPABILITY')
        self.fake_state_dir = check_private_dir(fake_state_dir, 'INCOMPATIBLE_CAPABILITY')
        self.native_state_dir = self.state_root / 'native-state'
        self.native_state_dir.mkdir(mode=0o700, exist_ok=True)
        self.native_state_dir.chmod(0o700)
        self.fault = fault
        self.post_bind_hook = post_bind_hook
        self.trace_write_hook = trace_write_hook
        self._custom_pid_observer = pid_observer
        self.quarantined: set[str] = set()
        self.sessions: dict[str, dict] = {}
        self.events: list[dict] = []
        self._lock = threading.Lock()
        self._running_exec: dict[str, dict] = {}

    def _cli_env(self) -> dict[str, str]:
        env = {'PATH': '/usr/bin:/bin', 'MV_DOCKER_FAKE_STATE': str(self.fake_state_dir)}
        if self.fault:
            env['MV_DOCKER_FAKE_FAULT'] = self.fault
        return env

    def _observe_container_pid(self, pid: int) -> tuple[dict | None, str | None]:
        if self._custom_pid_observer is not None:
            return self._custom_pid_observer(pid)
        if self.fault in ('pid_observe_fail', 'partial_pid_observe_fail'):
            return None, 'simulated PID observation error'
        if not isinstance(pid, int) or pid <= 0:
            return None, 'invalid container pid'
        db_file = self.fake_state_dir / 'containers.json'
        try:
            raw_db = db_file.read_text(encoding='utf-8')
        except FileNotFoundError:
            if pid in (48100, 49999):
                return None, None
            return observe_proc_pid(pid)
        except OSError as exc:
            return None, f'container PID store unreadable: {exc}'
        try:
            db = loads_strict(raw_db)
        except ValidationError as exc:
            return None, f'container PID store corrupt: {exc}'
        for rec in db.values():
            if rec.get('Pid') == pid and rec.get('Running') is True:
                ticks = rec.get('StartTicks', 0)
                if not isinstance(ticks, int) or ticks <= 0:
                    return None, 'invalid StartTicks in container store'
                return {'pid': int(pid), 'start_ticks': int(ticks)}, None
        if pid in (48100, 49999):
            return None, None
        return observe_proc_pid(pid)

    def _emit_event(self, stage: str, meta: dict, refusal_code: str | None, detail: str) -> dict:
        ev = {
            'schema': SCHEMA_CONST,
            'kind': 'custody_event',
            'seq': len(self.events) + 1,
            'stage': stage,
            'attempt_id': meta['attempt_id'],
            'capsule_id': meta['capsule_id'],
            'surface_id': meta['surface_id'],
            'profile_id': meta['profile_id'],
            'owner_id': meta['owner_id'],
            'generation': meta['generation'],
            'refusal_code': refusal_code,
            'detail': detail[:512],
        }
        validate_contract_record(ev)
        self.events.append(ev)
        return ev

    def _run_cli(self, *args: str, timeout: float = 10.0) -> subprocess.CompletedProcess:
        proc = subprocess.run(
            [str(self.cli_path), *args],
            env=self._cli_env(),
            capture_output=True,
            timeout=timeout,
            check=False,
            start_new_session=True,
        )
        cap = self.capability['max_stream_bytes']
        if len(proc.stdout) > cap or len(proc.stderr) > cap:
            raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'CLI output exceeded cap')
        return proc

    def _list_containers(self, flt: str) -> tuple[list[str] | None, str | None]:
        try:
            res = self._run_cli('ps', '--all', '--no-trunc', '--filter', flt)
        except (OSError, subprocess.SubprocessError, ManagedDockerRefused) as exc:
            return None, f'inventory command failed: {exc}'
        if res.returncode != 0:
            stderr_msg = res.stderr.decode('utf-8', errors='replace').strip()
            return None, f'inventory ps failed rc={res.returncode}: {stderr_msg}'
        ids = res.stdout.decode('utf-8', errors='replace').split()
        if any(not RE_HEX64.fullmatch(cid) for cid in ids):
            return None, 'inventory returned a malformed container ID'
        return ids, None

    def _inspect(self, target: str) -> tuple[dict | None, str | None]:
        try:
            res = self._run_cli('inspect', target)
        except (OSError, subprocess.SubprocessError, ManagedDockerRefused) as exc:
            return None, f'inspect command failed: {exc}'
        if res.returncode != 0:
            stderr_msg = res.stderr.decode('utf-8', errors='replace').strip()
            return None, f'inspect failed rc={res.returncode}: {stderr_msg}'
        try:
            doc = loads_strict(res.stdout.decode('utf-8'))
        except (UnicodeDecodeError, ValidationError) as exc:
            return None, f'inspect invalid JSON: {exc}'
        if not isinstance(doc, dict):
            return None, 'inspect payload must be JSON object'
        return doc, None

    @staticmethod
    def _validate_inspected_posture(
        doc: dict,
        *,
        expected_cid: str | None,
        container_name: str,
        image_id: str,
        expected_labels: dict,
        payload_dir: Path,
        expect_running: bool,
        network: str = "none",
    ) -> str | None:
        cid_val = str(doc.get('Id', ''))
        if not RE_HEX64.fullmatch(cid_val):
            return 'container Id missing or malformed'
        if expected_cid is not None and cid_val != expected_cid:
            return 'inspected container Id differs from bound CID'
        if doc.get('Name') != f'/{container_name}':
            return 'container Name mismatch'
        if doc.get('Image') != image_id:
            return 'container Image digest mismatch'
        if expect_running:
            if doc.get('Running') is not True or type(doc.get('Pid')) is not int or doc['Pid'] <= 0:
                return 'started container must report Running=true and positive Pid'
        else:
            if doc.get('Running') is not False or type(doc.get('Pid')) is not int or doc['Pid'] != 0:
                return 'newly created container must be stopped until explicit start'
        if (doc.get('NetworkMode') != network
                or doc.get('ReadonlyRootfs') is not True
                or doc.get('CapDropAll') is not True
                or doc.get('NoNewPrivileges') is not True
                or doc.get('User') != '10001:10001'
                or doc.get('Workdir') != '/profile'):
            return 'container security posture or workdir mismatch'
        if doc.get('Labels') != expected_labels:
            return 'container labels mismatch'
        observed_mounts = doc.get('Mounts')
        if not isinstance(observed_mounts, list) or any(not isinstance(m, dict) for m in observed_mounts):
            return 'container mounts are missing or malformed'
        mounts = [m for m in observed_mounts if m.get('Destination') == '/profile']
        if len(mounts) != 1 or mounts[0].get('Source') != str(payload_dir) or mounts[0].get('RW') is not True:
            return 'container /profile mount mismatch'
        for m in observed_mounts:
            if m.get('Destination') not in ('/profile', '/srfview'):
                return 'unapproved container mount destination'
        return None

    def _retire_container(
        self, cid: str, name: str, labels: dict, recorded_pid: dict | None = None,
        binding: dict | None = None,
        network: str = "none",
    ) -> tuple[bool, bool, str | None, int | None]:
        """Recheck ownership at each destructive CLI call and then observe absence."""
        def inspect_owned() -> tuple[dict | None, str | None]:
            doc, err = self._inspect(cid)
            if err is not None or doc is None:
                return None, 'container ownership could not be inspected'
            if (doc.get('Id') != cid or doc.get('Name') != f'/{name}' or doc.get('Labels') != labels):
                return None, 'container ownership binding changed'
            if binding is not None:
                err = self._validate_inspected_posture(
                    doc, expected_cid=cid, container_name=name, image_id=binding['image_id'],
                    expected_labels=labels, payload_dir=Path(binding['exchange_dir']).parent,
                    expect_running=doc.get('Running') is True, network=network,
                )
                if err is not None:
                    return None, err
            return doc, None

        doc, error = inspect_owned()
        if doc is None:
            return False, False, error, None
        pid = doc.get('Pid')
        if (type(pid) is not int or pid < 0 or doc.get('Running') is not (pid > 0)):
            return False, False, 'container PID or running state is unverified', None
        if recorded_pid is not None and pid not in (0, recorded_pid['pid']):
            return False, False, 'container PID changed before cleanup', pid
        pid_to_check = recorded_pid['pid'] if recorded_pid is not None else pid
        if pid_to_check:
            before, error = self._observe_container_pid(pid_to_check)
            if (error is not None or (recorded_pid is not None and before != recorded_pid
                    and (before is not None or pid != 0))):
                return False, False, 'container PID identity is unverified before cleanup', pid_to_check
        try:
            if self._run_cli('stop', cid).returncode != 0:
                return False, False, 'container stop failed', pid_to_check
            stopped, error = inspect_owned()
            if stopped is None or stopped.get('Running') is not False or stopped.get('Pid') != 0:
                return False, False, error or 'container stop was not verified', pid_to_check
            flags = ('-f', '-v') if self.capsule_v04 else ('-f',)
            rm = self._run_cli('rm', *flags, cid)
        except (OSError, subprocess.SubprocessError, ManagedDockerRefused) as exc:
            return False, False, f'container cleanup command failed: {exc}', pid_to_check

        still, inventory_error = self._list_containers(f'id={cid}')
        container_absent = rm.returncode == 0 and inventory_error is None and still == []
        pid_absent = True
        if pid_to_check:
            after, error = self._observe_container_pid(pid_to_check)
            pid_absent = error is None and after is None
        return container_absent, pid_absent, None, pid_to_check

    def _retire_local_paths(self, state_path: Path, ram_dir: Path, *, remove: bool) -> tuple[bool, bool]:
        if remove:
            try:
                state_path.unlink(missing_ok=True)
            except OSError:
                pass
            try:
                for child in sorted(ram_dir.rglob('*'), reverse=True):
                    if child.is_symlink() or child.is_file():
                        child.unlink()
                    elif child.is_dir():
                        child.rmdir()
                ram_dir.rmdir()
            except OSError:
                pass
        state_absent, state_error = is_confirmed_absent(state_path)
        ram_absent, ram_error = is_confirmed_absent(ram_dir)
        return state_absent and state_error is None, ram_absent and ram_error is None

    def _detect_and_compensate_partial(
        self, meta: dict, container_name: str, labels: dict, state_path: Path,
        ram_run_dir: Path, extra_cid: str | None = None,
    ) -> tuple[list[dict], bool, bool]:
        leaked: list[dict] = []

        def record(kind: str, identifier: str, gone: bool) -> None:
            leaked.append({
                'resource_kind': kind, 'identifier': identifier,
                'remediated': gone, 'retained_quarantine': not gone,
            })

        filters = [f'label=metaviewer.attempt_id={meta["attempt_id"]}', f'name={container_name}']
        if extra_cid:
            filters.append(f'id={extra_cid}')
        candidates = {}
        for flt in filters:
            ids, err = self._list_containers(flt)
            if err is not None:
                record('container', f'inventory_unknown:{flt}', False)
            for cid in ids or []:
                candidates[cid] = None

        foreign = False
        if not leaked:
            for cid in candidates:
                doc, _ = self._inspect(cid)
                if doc is None:
                    record('container', cid, False)
                    continue
                if _check_foreign_labels(doc.get('Labels', {}), meta['owner_id'], meta['capsule_id'], meta['attempt_id']):
                    foreign = True
                    record('container', cid, False)
                    continue
                gone, pid_gone, _, pid = self._retire_container(cid, container_name, labels)
                record('container', cid, gone)
                if pid:
                    record('process', f'pid={pid}', pid_gone)

        state_present = not is_confirmed_absent(state_path)[0]
        ram_present = not is_confirmed_absent(ram_run_dir)[0]
        remove = all(item['remediated'] for item in leaked)
        state_gone, ram_gone = self._retire_local_paths(state_path, ram_run_dir, remove=remove)
        if state_present or not state_gone:
            record('state_file', str(state_path), state_gone)
        if ram_present or not ram_gone:
            record('mount_or_dir', str(ram_run_dir), ram_gone)
        return leaked, foreign, bool(leaked) and all(item['remediated'] for item in leaked)

    def _compensate_owned(
        self, meta: dict, cid: str, labels: dict, recorded_pid: dict | None,
        state_path: Path, ram_run_dir: Path,
    ) -> bool:
        container_gone, pid_gone, error, _ = self._retire_container(
            cid, labels['metaviewer.run_id'], labels, recorded_pid,
        )
        state_gone, ram_gone = self._retire_local_paths(state_path, ram_run_dir, remove=container_gone and pid_gone)
        if container_gone and pid_gone and state_gone and ram_gone:
            self.quarantined.discard(meta['profile_id'])
            return True
        self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', error or 'cleanup failed to prove absence; quarantine retained')
        return False

    def create(
        self,
        *,
        attempt_id: str,
        capsule_id: str,
        surface_id: str,
        profile_id: str,
        owner_id: str,
        generation: int,
        image_id: str,
        exchange_dir: str | Path,
        require_recording: bool = True,
        recording_id: str = 'rec-default-01',
        trace_destination: str | Path | None = None,
        resource_caps: dict | None = None,
        network_policy: str | None = None,
    ) -> dict:
        meta = {
            'attempt_id': attempt_id,
            'capsule_id': capsule_id,
            'surface_id': surface_id,
            'profile_id': profile_id,
            'owner_id': owner_id,
            'generation': generation,
        }
        if (not RE_ATTEMPT.fullmatch(attempt_id)
                or not RE_CAPSULE.fullmatch(capsule_id)
                or not RE_SURFACE.fullmatch(surface_id)
                or not RE_PROFILE.fullmatch(profile_id)
                or _protected_profile(profile_id)
                or not RE_OWNER.fullmatch(owner_id)
                or type(generation) is not int or generation < 1
                or not RE_IMAGE.fullmatch(image_id)):
            raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'invalid create identity or unpinned image')

        if profile_id in self.quarantined or any(
            s['binding']['profile_id'] == profile_id or cid == capsule_id for cid, s in self.sessions.items()
        ):
            self._emit_event('preflight_refused', meta, 'PROFILE_QUARANTINED', 'profile quarantined or active')
            raise ManagedDockerRefused('PROFILE_QUARANTINED', 'profile quarantined or active')

        if require_recording:
            if trace_destination is None or str(trace_destination).strip() == '':
                self._emit_event('preflight_refused', meta, 'TRACE_DESTINATION_UNSET', 'recording destination unset before allocation')
                raise ManagedDockerRefused('TRACE_DESTINATION_UNSET', 'recording destination unset before allocation')
            if not RE_REC.fullmatch(recording_id):
                self._emit_event('preflight_refused', meta, 'TRACE_DESTINATION_INVALID', 'invalid recording_id')
                raise ManagedDockerRefused('TRACE_DESTINATION_INVALID', 'invalid recording_id')
            try:
                td_preflight = check_private_dir(trace_destination, 'TRACE_DESTINATION_INVALID')
                prof_trace_pre = td_preflight / profile_id
                pre_abs, pre_err = is_confirmed_absent(prof_trace_pre)
                if pre_err is not None:
                    raise ManagedDockerRefused('TRACE_DESTINATION_INVALID', f'trace profile dir stat error: {pre_err}')
                if not pre_abs:
                    check_private_dir(prof_trace_pre, 'TRACE_DESTINATION_INVALID')
            except ManagedDockerRefused as exc:
                self._emit_event('preflight_refused', meta, exc.code, exc.detail)
                raise

        ex_path = check_private_dir(exchange_dir, 'INCOMPATIBLE_CAPABILITY')
        if ex_path.name != 'exchange':
            self._emit_event('preflight_refused', meta, 'INCOMPATIBLE_CAPABILITY', 'exchange_dir must end with /exchange')
            raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'exchange_dir must end with /exchange')
        ex_stat_before = ex_path.lstat()
        payload_dir = ex_path.parent

        container_name = f'srf-dk-{profile_id}'
        run_id = container_name
        expected_labels = {
            'metaviewer.managed': 'true',
            'metaviewer.capsule_id': capsule_id,
            'metaviewer.surface_id': surface_id,
            'metaviewer.profile_id': profile_id,
            'metaviewer.attempt_id': attempt_id,
            'metaviewer.owner_id': owner_id,
            'metaviewer.run_id': run_id,
            'metaviewer.generation': str(generation),
        }
        state_path = self.native_state_dir / f'{container_name}.json'
        ram_run_dir = self.ram_root / run_id

        cap_args = []
        expected_config = None
        boot = None
        network = 'none'
        if self.capsule_v04:
            network = 'bridge' if network_policy is None else network_policy
            if network not in ('bridge', 'none'):
                raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'unsupported Docker network policy')
            if (type(resource_caps) is not dict or 'memory_swap_max_bytes' not in resource_caps
                    or resource_caps.keys() - {'memory_max_bytes', 'memory_swap_max_bytes', 'pids_max'}
                    or any(type(value) is not int for value in resource_caps.values())):
                raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'invalid capsule resource caps')
            memory = resource_caps.get('memory_max_bytes', 2 << 30)
            pids = resource_caps.get('pids_max', 64)
            if not (1 <= memory <= 8 << 30 and resource_caps['memory_swap_max_bytes'] == 0 and 1 <= pids < 1 << 53):
                raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'invalid capsule resource caps')
            expected_config = {'Memory': memory, 'MemorySwap': memory, 'PidsLimit': pids, 'Restart': 'no'}
            cap_args = ['--pull', 'never', '--memory', str(memory), '--memory-swap', str(memory),
                        '--pids-limit', str(pids), '--restart', 'no']
            inspect = self._run_cli('image', 'inspect', image_id)
            if inspect.returncode != 0:
                raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'local image inspect failed')
            expected_image = [{'Id': image_id, 'Config': {'Volumes': None}}]
            try:
                image = loads_strict(inspect.stdout.decode('utf-8'))
            except (UnicodeDecodeError, ValidationError) as exc:
                raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'invalid local image inspect') from exc
            if image != expected_image:
                raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'local image ID or volume posture mismatch')
            boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        elif resource_caps is not None or network_policy is not None:
            raise ManagedDockerRefused('INCOMPATIBLE_CAPABILITY', 'caps and network overrides require the v0.4 disposable replay mode')

        self.quarantined.add(profile_id)
        self._emit_event('pending', meta, None, 'quarantined profile before managed create')
        try:
            ram_run_dir.mkdir(mode=0o700)
        except OSError as exc:
            self._emit_event('unknown', meta, 'PARTIAL_CREATION_LEAK', 'RAM run directory unavailable; quarantine retained')
            raise ManagedDockerRefused('PARTIAL_CREATION_LEAK', 'RAM run directory unavailable') from exc

        cli_args = [
            'create',
            '--name', container_name,
            '--user', '10001:10001',
            '--network', network,
            *cap_args,
            '--read-only',
            '--cap-drop', 'ALL',
            '--security-opt', 'no-new-privileges',
            '--workdir', '/profile',
            '--volume', f'{payload_dir}:/profile:rw',
        ]
        for k, v in expected_labels.items():
            cli_args.extend(['--label', f'{k}={v}'])
        cli_args.append(image_id)

        res = self._run_cli(*cli_args)
        if res.returncode != 0:
            leaked, foreign, remediated = self._detect_and_compensate_partial(meta, container_name, expected_labels, state_path, ram_run_dir)
            if foreign:
                self._emit_event('foreign_refused', meta, 'FOREIGN_CONTAINER', 'foreign container found after create error; preserved')
                raise ManagedDockerRefused('FOREIGN_CONTAINER', 'foreign container preserved', leaked)
            self._emit_event('leak_detected', meta, 'PARTIAL_CREATION_LEAK', 'partial creation left residual resources')
            if remediated:
                self.quarantined.discard(profile_id)
            else:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', 'unremediated partial creation resources; quarantine retained')
            raise ManagedDockerRefused('PARTIAL_CREATION_LEAK', 'create failed after partial resource allocation', leaked)

        created_cid = res.stdout.decode('utf-8', errors='replace').strip()
        if not RE_HEX64.fullmatch(created_cid):
            leaked, foreign, remediated = self._detect_and_compensate_partial(meta, container_name, expected_labels, state_path, ram_run_dir)
            if foreign:
                self._emit_event('foreign_refused', meta, 'FOREIGN_CONTAINER', 'foreign container observed after malformed create output')
                raise ManagedDockerRefused('FOREIGN_CONTAINER', 'foreign container preserved', leaked)
            if remediated:
                self.quarantined.discard(profile_id)
            else:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', 'cleanup incomplete after malformed create CID; quarantine retained')
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', 'create returned invalid container ID')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'create returned invalid container ID', leaked)

        # Pre-start inspect by returned CID and expected container name so we bind to created_cid
        # and never start a foreign or mismatched container.
        insp_pre_id, err_pre_id = self._inspect(created_cid)
        insp_pre_name, err_pre_name = self._inspect(container_name)

        for doc in (insp_pre_id, insp_pre_name):
            if doc is not None and _check_foreign_labels(doc.get('Labels', {}), owner_id, capsule_id, attempt_id):
                self._emit_event('foreign_refused', meta, 'FOREIGN_CONTAINER', 'container carries foreign owner or capsule label; preserved untouched')
                raise ManagedDockerRefused('FOREIGN_CONTAINER', 'container carries foreign owner or capsule label')

        if err_pre_id is not None and err_pre_name is not None:
            leaked, _, remediated = self._detect_and_compensate_partial(
                meta, container_name, expected_labels, state_path, ram_run_dir, extra_cid=created_cid
            )
            self._emit_event('leak_detected', meta, 'PARTIAL_CREATION_LEAK', 'inspect unavailable after create')
            if remediated:
                self.quarantined.discard(profile_id)
            else:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', 'inspect failed after create; quarantine retained')
            raise ManagedDockerRefused('PARTIAL_CREATION_LEAK', 'inspect unavailable after create', leaked)

        if (insp_pre_id is None
                or insp_pre_name is None
                or insp_pre_id.get('Id') != created_cid
                or insp_pre_name.get('Id') != created_cid):
            leaked, foreign, remediated = self._detect_and_compensate_partial(
                meta, container_name, expected_labels, state_path, ram_run_dir, extra_cid=created_cid
            )
            if foreign:
                self._emit_event('foreign_refused', meta, 'FOREIGN_CONTAINER', 'foreign container encountered during CID mismatch check')
                raise ManagedDockerRefused('FOREIGN_CONTAINER', 'foreign container preserved', leaked)
            if remediated:
                self.quarantined.discard(profile_id)
            else:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', 'cleanup incomplete after returned CID mismatch; quarantine retained')
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', 'returned CID from create does not match created container')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'returned CID from create does not match created container', leaked)

        for doc in (insp_pre_id, insp_pre_name):
            pre_mismatch = self._validate_inspected_posture(
                doc, expected_cid=created_cid, container_name=container_name, image_id=image_id,
                expected_labels=expected_labels, payload_dir=payload_dir, expect_running=False, network=network,
            )
            if expected_config is not None and doc.get('ResourceConfig') != expected_config:
                pre_mismatch = 'configured capsule resource caps mismatch'
            if pre_mismatch is not None:
                self._compensate_owned(meta, created_cid, expected_labels, None, state_path, ram_run_dir)
                self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', pre_mismatch)
                raise ManagedDockerRefused('MISMATCHED_CONTAINER', pre_mismatch)

        # Explicit start bound strictly to created_cid.
        start_res = self._run_cli('start', created_cid)
        if start_res.returncode != 0:
            leaked, foreign, remediated = self._detect_and_compensate_partial(
                meta, container_name, expected_labels, state_path, ram_run_dir, extra_cid=created_cid
            )
            if foreign:
                self._emit_event('foreign_refused', meta, 'FOREIGN_CONTAINER', 'foreign container encountered after start failure')
                raise ManagedDockerRefused('FOREIGN_CONTAINER', 'foreign container preserved', leaked)
            self._emit_event('leak_detected', meta, 'PARTIAL_CREATION_LEAK', 'start failed after container allocation')
            if remediated:
                self.quarantined.discard(profile_id)
            else:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', 'unremediated resources after start failure; quarantine retained')
            raise ManagedDockerRefused('PARTIAL_CREATION_LEAK', 'start failed after container allocation', leaked)

        started_cid = start_res.stdout.decode('utf-8', errors='replace').strip()
        if started_cid != created_cid:
            self._compensate_owned(meta, created_cid, expected_labels, None, state_path, ram_run_dir)
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', 'start returned unexpected container ID')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'start returned unexpected container ID')

        insp1, err1 = self._inspect(created_cid)
        if err1 is not None or insp1 is None:
            leaked, _, remediated = self._detect_and_compensate_partial(
                meta, container_name, expected_labels, state_path, ram_run_dir, extra_cid=created_cid
            )
            self._emit_event('leak_detected', meta, 'PARTIAL_CREATION_LEAK', 'inspect unavailable after start')
            if remediated:
                self.quarantined.discard(profile_id)
            else:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', 'inspect failed after start; quarantine retained')
            raise ManagedDockerRefused('PARTIAL_CREATION_LEAK', 'inspect unavailable after start', leaked)

        obs_labels = insp1.get('Labels', {})
        if _check_foreign_labels(obs_labels, owner_id, capsule_id, attempt_id):
            self._emit_event('foreign_refused', meta, 'FOREIGN_CONTAINER', 'container carries foreign owner label; preserved untouched')
            raise ManagedDockerRefused('FOREIGN_CONTAINER', 'container carries foreign owner label')

        mismatch1 = self._validate_inspected_posture(
            insp1,
            expected_cid=created_cid,
            container_name=container_name,
            image_id=image_id,
            expected_labels=expected_labels,
            payload_dir=payload_dir,
            expect_running=True, network=network,
        )
        if mismatch1 is not None:
            self._compensate_owned(meta, created_cid, expected_labels, None, state_path, ram_run_dir)
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', mismatch1)
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', mismatch1)

        pid1, pid1_err = self._observe_container_pid(insp1['Pid'])
        if pid1_err is not None or pid1 is None:
            self._compensate_owned(meta, created_cid, expected_labels, None, state_path, ram_run_dir)
            if pid1_err is not None:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', f'PID observation error after start: {pid1_err}')
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', 'container PID unobserved after start')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'container PID unobserved after start')

        try:
            check_private_dir(ex_path, 'MISMATCHED_CONTAINER')
            ex_stat_after = ex_path.lstat()
        except (ManagedDockerRefused, OSError) as exc:
            self._compensate_owned(meta, created_cid, expected_labels, pid1, state_path, ram_run_dir)
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', f'exchange directory invalid during binding: {exc}')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'exchange directory invalid during binding') from exc

        insp2, err2 = self._inspect(created_cid)
        if err2 is not None or insp2 is None:
            self._compensate_owned(meta, created_cid, expected_labels, pid1, state_path, ram_run_dir)
            self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', f'second inspect failed: {err2}')
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', 'second inspect failed during binding')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'second inspect failed during binding')

        if _check_foreign_labels(insp2.get('Labels', {}), owner_id, capsule_id, attempt_id):
            self._emit_event('foreign_refused', meta, 'FOREIGN_CONTAINER', 'second inspect observed foreign container label')
            raise ManagedDockerRefused('FOREIGN_CONTAINER', 'second inspect observed foreign container label')

        mismatch2 = self._validate_inspected_posture(
            insp2,
            expected_cid=created_cid,
            container_name=container_name,
            image_id=image_id,
            expected_labels=expected_labels,
            payload_dir=payload_dir,
            expect_running=True, network=network,
        )
        pid2, pid2_err = (self._observe_container_pid(insp2['Pid']) if mismatch2 is None else (None, None))
        if (mismatch2 is not None
                or insp2.get('Pid') != insp1['Pid']
                or pid2_err is not None
                or pid2 != pid1
                or (ex_stat_after.st_dev, ex_stat_after.st_ino) != (ex_stat_before.st_dev, ex_stat_before.st_ino)):
            reason = mismatch2 or pid2_err or 'container binding, PID or exchange inode drifted on second inspect'
            self._compensate_owned(meta, created_cid, expected_labels, pid1, state_path, ram_run_dir)
            if pid2_err is not None:
                self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', f'PID observation error on second inspect: {pid2_err}')
            self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', reason)
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', reason)

        if expected_config is not None:
            kernel = {
                'memory.max': str(memory), 'memory.swap.max': '0', 'pids.max': str(pids),
                'interfaces': ['lo', 'eth0'] if network == 'bridge' else ['lo'], 'boot_id': boot, 'start_ticks': pid1['start_ticks'],
            }
            if any(doc.get('ResourceConfig') != expected_config or doc.get('KernelView') != kernel
                   for doc in (insp1, insp2)):
                self._compensate_owned(meta, created_cid, expected_labels, pid1, state_path, ram_run_dir)
                self._emit_event('preflight_refused', meta, 'MISMATCHED_CONTAINER', 'fake kernel capsule proof mismatch')
                raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'fake kernel capsule proof mismatch')

        binding = {
            'capsule_id': capsule_id,
            'surface_id': surface_id,
            'profile_id': profile_id,
            'attempt_id': attempt_id,
            'owner_id': owner_id,
            'generation': generation,
            'container_name': container_name,
            'cid': created_cid,
            'run_id': run_id,
            'image_id': image_id,
            'labels': expected_labels,
            'native_pid': pid1,
            'exchange_dir': str(ex_path),
            'exchange_device': ex_stat_before.st_dev,
            'exchange_inode': ex_stat_before.st_ino,
        }
        try:
            write_atomic_private(state_path, (json.dumps(binding, sort_keys=True) + '\n').encode('utf-8'))
        except OSError as exc:
            self._compensate_owned(meta, created_cid, expected_labels, pid1, state_path, ram_run_dir)
            self._emit_event('preflight_refused', meta, 'PARTIAL_CREATION_LEAK', f'failed to persist native state: {exc}')
            raise ManagedDockerRefused('PARTIAL_CREATION_LEAK', f'failed to persist native state: {exc}') from exc

        self._emit_event('bound', meta, None, 'verified container labels, PID and exchange mount')

        if self.post_bind_hook is not None:
            try:
                self.post_bind_hook()
            except Exception as exc:
                self._compensate_owned(meta, created_cid, expected_labels, pid1, state_path, ram_run_dir)
                if isinstance(exc, ManagedDockerRefused):
                    self._emit_event('preflight_refused', meta, exc.code, exc.detail)
                    raise
                self._emit_event('preflight_refused', meta, 'TRACE_DESTINATION_INVALID', f'post-bind hook failed: {exc}')
                raise ManagedDockerRefused('TRACE_DESTINATION_INVALID', f'post-bind hook failed: {exc}') from exc

        trace_fd = None
        trace_path = None
        trace_events = 0
        trace_digest = hashlib.sha256()
        trace_bytes = 0
        if require_recording:
            created_trace_file = False
            raw_fd = None
            try:
                td_root = check_private_dir(trace_destination, 'TRACE_DESTINATION_UNSET')
                prof_trace_dir = td_root / profile_id
                prof_trace_dir.mkdir(mode=0o700, exist_ok=True)
                check_private_dir(prof_trace_dir, 'TRACE_DESTINATION_INVALID')
                trace_path = prof_trace_dir / f'{recording_id}.jsonl'
                raw_fd = os.open(
                    trace_path,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                    0o600,
                )
                created_trace_file = True
                trace_fd = os.fdopen(raw_fd, 'wb')
                raw_fd = None
                if self.trace_write_hook is not None:
                    self.trace_write_hook(trace_fd)
                if self.fault == 'trace_write_fail':
                    raise OSError(errno.EIO, 'simulated trace write I/O error')
                line = (json.dumps({
                    'seq': 1, 'recording_id': recording_id, 'capsule_id': capsule_id,
                    'surface_id': surface_id, 'cid': binding['cid'], 'event': 'recording_started',
                }, sort_keys=True) + '\n').encode('utf-8')
                if trace_fd.write(line) != len(line):
                    raise OSError('short trace write')
                trace_fd.flush()
                os.fsync(trace_fd.fileno())
                sync_dir(prof_trace_dir)
                trace_digest.update(line)
                trace_bytes = len(line)
                trace_events = 1
                self._emit_event('recording_started', meta, None, 'opened private trace recording')
            except (OSError, ValueError) as exc:
                if raw_fd is not None:
                    try:
                        os.close(raw_fd)
                    except OSError:
                        pass
                if trace_fd is not None:
                    try:
                        trace_fd.close()
                    except (OSError, ValueError):
                        pass
                    trace_fd = None
                if created_trace_file and trace_path is not None:
                    try:
                        trace_path.unlink()
                    except OSError:
                        pass
                refusal = (
                    exc
                    if isinstance(exc, ManagedDockerRefused)
                    else ManagedDockerRefused('TRACE_DESTINATION_INVALID', f'trace recording open/write failed: {exc}')
                )
                self._compensate_owned(meta, binding['cid'], expected_labels, pid1, state_path, ram_run_dir)
                self._emit_event('preflight_refused', meta, refusal.code, f'post-bind recording refused: {refusal.detail}')
                raise refusal from exc

        session = {
            'meta': meta,
            'binding': binding,
            'network': network,
            'resource_config': expected_config,
            'kernel_view': kernel if expected_config is not None else None,
            'state_path': state_path,
            'ram_run_dir': ram_run_dir,
            'recording_id': recording_id if require_recording else None,
            'trace_file': trace_fd,
            'trace_path': trace_path,
            'trace_events': trace_events,
            'trace_digest': trace_digest,
            'trace_bytes': trace_bytes,
            'trace_error': None,
            'pending_trace_job': None,
            'operation_lock': threading.RLock(),
            'recording_summary': None,
            'command_summary': None,
            'last_wrapper_pid': None,
            'artifact_ref': None,
            'teardown_summary': None,
        }
        self.sessions[capsule_id] = session
        self.quarantined.discard(profile_id)
        return binding

    def _write_trace(self, sess: dict, event: str, **details) -> None:
        if (event == 'command_started' and sess['pending_trace_job'] is not None
                and sess['trace_error'] is None):
            sess['trace_error'] = ManagedDockerRefused('TRACE_DESTINATION_INVALID', 'recording lacks a command terminal event')
        if sess['trace_error'] is not None:
            raise sess['trace_error']
        tf = sess['trace_file']
        if tf is None:
            return
        row = {
            'seq': sess['trace_events'] + 1,
            'recording_id': sess['recording_id'],
            'capsule_id': sess['binding']['capsule_id'],
            'surface_id': sess['binding']['surface_id'],
            'cid': sess['binding']['cid'],
            'event': event,
            'details': details,
        }
        try:
            if self.trace_write_hook is not None:
                self.trace_write_hook(tf)
            line = (json.dumps(row, sort_keys=True) + '\n').encode('utf-8')
            if tf.write(line) != len(line):
                raise OSError('short trace write')
            tf.flush()
            os.fsync(tf.fileno())
            sess['trace_digest'].update(line)
            sess['trace_bytes'] += len(line)
            sess['trace_events'] += 1
            if event == 'command_started':
                sess['pending_trace_job'] = details['job_id']
            elif event in ('command_finished', 'command_cancelled'):
                sess['pending_trace_job'] = None
        except (OSError, ValueError) as exc:
            sess['trace_error'] = ManagedDockerRefused('TRACE_DESTINATION_INVALID', f'trace write failed: {exc}')
            raise sess['trace_error'] from exc

    def _recheck_bound(self, sess: dict) -> None:
        b = sess['binding']
        meta = sess['meta']
        insp, insp_err = self._inspect(b['cid'])
        if insp_err is not None or insp is None:
            self.quarantined.add(b['profile_id'])
            self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', f'inspect failed on bound container: {insp_err}')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', f'bound container inspect failed: {insp_err}')
        mismatch = self._validate_inspected_posture(
            insp,
            expected_cid=b['cid'],
            container_name=b['container_name'],
            image_id=b['image_id'],
            expected_labels=b['labels'],
            payload_dir=Path(b['exchange_dir']).parent,
            expect_running=True, network=sess['network'],
        )
        if sess['resource_config'] is not None and (
            insp.get('ResourceConfig') != sess['resource_config']
            or insp.get('KernelView') != sess['kernel_view']
        ):
            mismatch = 'fake kernel capsule proof drifted before exec'
        if mismatch is not None or insp.get('Pid') != b['native_pid']['pid']:
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', mismatch or 'bound container Pid changed')
        now_pid, pid_err = self._observe_container_pid(b['native_pid']['pid'])
        if pid_err is not None:
            self.quarantined.add(b['profile_id'])
            self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', f'PID observation failed on bound container: {pid_err}')
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', f'bound container PID observation failed: {pid_err}')
        if now_pid != b['native_pid']:
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'bound container PID start_ticks drifted')

    def _open_verified_exchange_parent(self, binding: dict, relpath: str) -> tuple[list[int], str]:
        ex_dir = check_private_dir(binding['exchange_dir'], 'ARTIFACT_MISMATCH')
        parts = Path(relpath).parts
        if not parts or any(p in ('', '.', '..') for p in parts):
            raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'invalid relative artifact path')
        opened: list[int] = []
        try:
            dir_lstat = ex_dir.lstat()
            dir_fd = os.open(ex_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
            opened.append(dir_fd)
            dir_fstat = os.fstat(dir_fd)
            want_pair = (binding['exchange_device'], binding['exchange_inode'])
            if ((dir_lstat.st_dev, dir_lstat.st_ino) != want_pair
                    or (dir_fstat.st_dev, dir_fstat.st_ino) != want_pair
                    or dir_fstat.st_uid != os.getuid()
                    or stat.S_IMODE(dir_fstat.st_mode) != 0o700):
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'exchange_dir device/inode or custody drifted')
            cur_fd = dir_fd
            for seg in parts[:-1]:
                try:
                    sub_fd = os.open(seg, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=cur_fd)
                except FileNotFoundError:
                    raise
                except OSError as exc:
                    raise ManagedDockerRefused('ARTIFACT_MISMATCH', f'invalid artifact subdirectory {seg!r}: {exc}') from exc
                opened.append(sub_fd)
                sub_st = os.fstat(sub_fd)
                if (not stat.S_ISDIR(sub_st.st_mode)
                        or sub_st.st_dev != binding['exchange_device']
                        or sub_st.st_uid != os.getuid()):
                    raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'artifact subdirectory device or ownership mismatch')
                cur_fd = sub_fd
            return opened, parts[-1]
        except Exception:
            for fd in reversed(opened):
                try:
                    os.close(fd)
                except OSError:
                    pass
            raise

    def _snapshot_pre_artifact(self, binding: dict) -> dict:
        """Capture all eligible source inodes in the bound exchange before dispatch."""
        opened: list[int] = []
        inodes = {}
        remaining = MAX_EXCHANGE_ENTRIES
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK

        def scan(dir_fd: int) -> None:
            nonlocal remaining
            before = os.fstat(dir_fd)
            with os.scandir(dir_fd) as entries:
                for entry in entries:
                    remaining -= 1
                    if remaining < 0:
                        raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'exchange provenance scan exceeds entry limit')
                    observed = entry.stat(follow_symlinks=False)
                    is_dir = stat.S_ISDIR(observed.st_mode)
                    if not is_dir and not stat.S_ISREG(observed.st_mode):
                        continue
                    fd = os.open(entry.name, flags | (os.O_DIRECTORY if is_dir else 0), dir_fd=dir_fd)
                    try:
                        current = os.fstat(fd)
                        if (current != observed or current.st_dev != binding['exchange_device']
                                or current.st_uid != os.getuid()):
                            raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'exchange entry changed or is outside custody')
                        if is_dir:
                            scan(fd)
                        else:
                            if current.st_size > MAX_ARTIFACT_BYTES:
                                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'exchange source exceeds artifact size limit')
                            raw = read_fd_bounded(fd, MAX_ARTIFACT_BYTES)
                            after = os.fstat(fd)
                            if (len(raw) != current.st_size or current.st_size != after.st_size
                                    or current.st_mtime_ns != after.st_mtime_ns
                                    or current.st_ctime_ns != after.st_ctime_ns):
                                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'exchange source changed during provenance scan')
                            inodes[(current.st_dev, current.st_ino)] = (
                                current.st_mtime_ns, current.st_ctime_ns, sha256_hex(raw)
                            )
                    finally:
                        os.close(fd)
            after = os.fstat(dir_fd)
            if (before.st_mtime_ns, before.st_ctime_ns) != (after.st_mtime_ns, after.st_ctime_ns):
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'exchange directory changed during provenance scan')

        try:
            # A root-level leaf opens only the verified exchange directory.
            opened, _ = self._open_verified_exchange_parent(binding, '.provenance')
            scan(opened[0])
            current = Path(binding['exchange_dir']).lstat()
            if (current.st_dev, current.st_ino) != (binding['exchange_device'], binding['exchange_inode']):
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'exchange directory replaced during provenance scan')
            return inodes
        except OSError as exc:
            raise ManagedDockerRefused('ARTIFACT_MISMATCH', f'exchange provenance scan failed: {exc}') from exc
        finally:
            for fd in reversed(opened):
                os.close(fd)

    def run_command(
        self,
        capsule_id: str,
        *,
        job_id: str,
        argv: list[str],
        cwd: str = '/profile',
        env: dict[str, str] | None = None,
        timeout_ms: int = 10000,
        expected_artifact_relpath: str | None = None,
    ) -> tuple[dict, dict | None]:
        sess = self.sessions.get(capsule_id)
        if sess is None:
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'unknown capsule_id')
        with sess['operation_lock']:
            if sess['trace_error'] is not None:
                raise sess['trace_error']
            if self.sessions.get(capsule_id) is not sess:
                raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'capsule already torn down')
            try:
                return self._run_command(
                    sess, job_id=job_id, argv=argv, cwd=cwd, env=env, timeout_ms=timeout_ms,
                    expected_artifact_relpath=expected_artifact_relpath,
                )
            except ManagedDockerRefused:
                if sess['trace_error'] is not None:
                    self._teardown_session(sess)
                raise

    def _run_command(
        self, sess: dict, *, job_id: str, argv: list[str], cwd: str,
        env: dict[str, str] | None, timeout_ms: int, expected_artifact_relpath: str | None,
    ) -> tuple[dict, dict | None]:
        capsule_id = sess['binding']['capsule_id']
        meta = sess['meta']
        if not RE_JOB.fullmatch(job_id):
            self._emit_event('preflight_refused', meta, 'INVALID_ARGV', 'invalid job_id')
            raise ManagedDockerRefused('INVALID_ARGV', 'invalid job_id')
        try:
            validate_command_spec(self.capability, argv, cwd, env, timeout_ms)
        except ManagedDockerRefused as exc:
            self._emit_event('preflight_refused', meta, exc.code, exc.detail)
            raise
        if expected_artifact_relpath is not None and (
            not RE_REL_ART.fullmatch(expected_artifact_relpath) or '..' in Path(expected_artifact_relpath).parts
        ):
            self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'invalid relative artifact path')
            raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'invalid relative artifact path')

        try:
            self._recheck_bound(sess)
        except ManagedDockerRefused as exc:
            self._emit_event('preflight_refused', meta, exc.code, exc.detail)
            raise

        pre_artifact = None
        if expected_artifact_relpath is not None:
            try:
                pre_artifact = self._snapshot_pre_artifact(sess['binding'])
            except ManagedDockerRefused as exc:
                self._emit_event('preflight_refused', meta, exc.code, exc.detail)
                raise

        self._write_trace(sess, 'command_started', job_id=job_id, argv=argv, cwd=cwd)

        cli_args = [str(self.cli_path), 'exec', '--workdir', cwd, '--user', '10001:10001']
        for k, v in sorted((env or {}).items()):
            cli_args.extend(['--env', f'{k}={v}'])
        cli_args.extend([sess['binding']['cid'], '--', *argv])

        try:
            proc = subprocess.Popen(
                cli_args,
                env=self._cli_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
        except OSError:
            self._write_trace(sess, 'command_finished', job_id=job_id, cause='launch_failed')
            raise
        self._emit_event('command_started', meta, None, f'dispatched bounded argv {job_id}')
        wrapper_pid = read_proc_pid(proc.pid)
        cancel_event = threading.Event()
        with self._lock:
            self._running_exec[capsule_id] = {
                'job_id': job_id,
                'proc': proc,
                'wrapper_pid': wrapper_pid,
                'cancel_event': cancel_event,
            }

        cause = 'exit'
        sig_num = None
        exit_code = None
        output_complete = True
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        try:
            while proc.poll() is None:
                if cancel_event.is_set():
                    cause = 'cancel'
                    sig_num = int(signal.SIGTERM)
                    self._terminate_recorded_exec(proc, wrapper_pid)
                    break
                if time.monotonic() >= deadline:
                    cause = 'timeout'
                    output_complete = False
                    self._terminate_recorded_exec(proc, wrapper_pid)
                    break
                time.sleep(0.01)
            stdout_bytes, stderr_bytes = proc.communicate(timeout=2.0)
            if cause in ('cancel', 'timeout') and wrapper_pid is not None:
                self._ensure_pgroup_retired(wrapper_pid)
        finally:
            with self._lock:
                self._running_exec.pop(capsule_id, None)

        cap_bytes = self.capability['max_stream_bytes']
        if len(stdout_bytes) > cap_bytes or len(stderr_bytes) > cap_bytes:
            stdout_bytes = stdout_bytes[:cap_bytes]
            stderr_bytes = stderr_bytes[:cap_bytes]
            output_complete = False

        if cause == 'exit':
            if proc.returncode is not None and proc.returncode < 0:
                sig_num = -proc.returncode
                cause = 'cancel'
            else:
                exit_code = int(proc.returncode or 0)

        recorded_exec_pid = wrapper_pid
        if wrapper_pid is not None:
            per_exec_file = self.fake_state_dir / f'exec_pid_{wrapper_pid["pid"]}.json'
            if per_exec_file.exists():
                rec_doc = loads_strict(per_exec_file.read_text(encoding='utf-8'))
                if rec_doc.get('wrapper_pid') == wrapper_pid:
                    recorded_exec_pid = {'pid': rec_doc['pid'], 'start_ticks': rec_doc['start_ticks']}

        sess['last_wrapper_pid'] = wrapper_pid
        cmd_summary = {
            'job_id': job_id,
            'argv': list(argv),
            'cwd': cwd,
            'timeout_ms': timeout_ms,
            'cause': cause,
            'exit_code': exit_code,
            'signal': sig_num,
            'output_complete': output_complete,
            'stdout_sha256': sha256_hex(stdout_bytes),
            'stderr_sha256': sha256_hex(stderr_bytes),
            'exec_pid': recorded_exec_pid,
        }
        if cause == 'cancel':
            self._write_trace(sess, 'command_cancelled', job_id=job_id)
            sess['command_summary'] = cmd_summary
            sess['artifact_ref'] = None
            self._emit_event('command_cancelled', meta, None, f'cancelled job {job_id}')
            return cmd_summary, None

        self._write_trace(sess, 'command_finished', job_id=job_id, cause=cause)
        sess['command_summary'] = cmd_summary
        sess['artifact_ref'] = None
        self._emit_event('command_finished', meta, None, f'finished job {job_id}')
        self._recheck_bound(sess)
        art_ref = None
        if expected_artifact_relpath is not None:
            if cause != 'exit' or exit_code != 0:
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'command did not exit 0; artifact unattributed')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'command did not exit 0; artifact unattributed')
            art_ref = self._verify_host_artifact(
                sess['binding'], job_id, expected_artifact_relpath, pre_artifact, meta
            )
            sess['artifact_ref'] = art_ref

        return cmd_summary, art_ref

    @staticmethod
    def _reap_adopted_pgroup(pgid: int) -> None:
        while True:
            try:
                wpid, _ = os.waitpid(-pgid, os.WNOHANG)
                if wpid == 0:
                    break
            except ChildProcessError:
                break
            except OSError:
                break

    @staticmethod
    def _signal_exec_group(recorded_pid: dict, sig: int) -> None:
        pgid = recorded_pid['pid']
        if type(pgid) is not int or pgid <= 1 or pgid in (os.getpid(), os.getpgrp()):
            raise PermissionError('unsafe exec process group')
        try:
            current_group = os.getpgid(pgid)
        except ProcessLookupError:
            # A detached wrapper may already have exited. Its remaining
            # members still hold the group ID until the last one exits.
            current_group = None
        current, error = observe_proc_pid(pgid)
        if error is not None or (
            (current_group is not None or current is not None)
            and (current_group != pgid or current != recorded_pid)
        ):
            raise PermissionError('exec process group identity could not be verified')
        os.killpg(pgid, sig)

    @classmethod
    def _pgroup_gone(cls, recorded_pid: dict) -> bool:
        try:
            cls._signal_exec_group(recorded_pid, 0)
            cls._reap_adopted_pgroup(recorded_pid['pid'])
            cls._signal_exec_group(recorded_pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        return False

    @classmethod
    def _ensure_pgroup_retired(cls, recorded_pid: dict) -> None:
        if cls._pgroup_gone(recorded_pid):
            return
        try:
            cls._signal_exec_group(recorded_pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            return
        deadline = time.monotonic() + 0.3
        while time.monotonic() < deadline:
            if cls._pgroup_gone(recorded_pid):
                return
            time.sleep(0.01)

    def _terminate_recorded_exec(self, proc: subprocess.Popen, recorded_pid: dict | None) -> None:
        if recorded_pid is None or recorded_pid['pid'] != proc.pid:
            return
        try:
            self._signal_exec_group(recorded_pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            return
        end = time.monotonic() + 0.35
        while time.monotonic() < end:
            if proc.poll() is not None and self._pgroup_gone(recorded_pid):
                return
            time.sleep(0.01)
        if not self._pgroup_gone(recorded_pid):
            try:
                self._signal_exec_group(recorded_pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                return
            kill_end = time.monotonic() + 0.25
            while time.monotonic() < kill_end:
                if proc.poll() is not None and self._pgroup_gone(recorded_pid):
                    return
                time.sleep(0.01)

    def cancel_command(self, capsule_id: str, job_id: str) -> None:
        with self._lock:
            entry = self._running_exec.get(capsule_id)
            if entry is None or entry['job_id'] != job_id:
                raise ManagedDockerRefused('INVALID_ARGV', 'no matching in-flight job')
            entry['cancel_event'].set()

    def _verify_host_artifact(
        self,
        binding: dict,
        job_id: str,
        relpath: str,
        pre_artifact: dict,
        meta: dict,
    ) -> dict:
        opened: list[int] = []
        try:
            try:
                opened, leaf = self._open_verified_exchange_parent(binding, relpath)
            except FileNotFoundError as exc:
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'expected artifact absent')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'expected artifact absent') from exc
            except ManagedDockerRefused as exc:
                self._emit_event('preflight_refused', meta, exc.code, exc.detail)
                raise

            dir_fd = opened[0]
            parent_fd = opened[-1]
            ex_dir = Path(binding['exchange_dir'])
            candidate = ex_dir / relpath

            try:
                st_before = os.stat(leaf, dir_fd=parent_fd, follow_symlinks=False)
            except OSError as exc:
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'expected artifact absent')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'expected artifact absent') from exc

            if (not stat.S_ISREG(st_before.st_mode)
                    or stat.S_ISLNK(st_before.st_mode)
                    or st_before.st_nlink != 1
                    or st_before.st_uid != os.getuid()
                    or st_before.st_dev != binding['exchange_device']):
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'artifact must be single-link owned regular file on bound exchange device')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'artifact must be single-link owned regular file on bound exchange device')

            try:
                resolved = candidate.resolve(strict=True)
            except OSError as exc:
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'artifact path resolution failed')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'artifact path resolution failed') from exc
            if str(resolved) != str(candidate) or not resolved.is_relative_to(ex_dir):
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'artifact escapes exchange_dir')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'artifact escapes exchange_dir')

            try:
                fd = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=parent_fd)
            except OSError as exc:
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', f'artifact open failed: {exc}')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', f'artifact open failed: {exc}') from exc
            opened.append(fd)

            f_before = os.fstat(fd)
            if ((f_before.st_dev, f_before.st_ino) != (st_before.st_dev, st_before.st_ino)
                    or f_before.st_dev != binding['exchange_device']
                    or f_before.st_nlink != 1
                    or f_before.st_size > MAX_ARTIFACT_BYTES):
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'artifact inode/device mismatch or oversize')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'artifact inode/device mismatch or oversize')

            raw = read_fd_bounded(fd, MAX_ARTIFACT_BYTES)
            if len(raw) > MAX_ARTIFACT_BYTES:
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'artifact exceeds size bound')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'artifact exceeds size bound')

            f_after = os.fstat(fd)
            l_after = os.stat(leaf, dir_fd=parent_fd, follow_symlinks=False)
            dir_after_f = os.fstat(dir_fd)
            dir_after_l = ex_dir.lstat()
            fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_nlink')
            if (any(getattr(f_before, k) != getattr(f_after, k) or getattr(f_before, k) != getattr(l_after, k) for k in fields)
                    or (dir_after_f.st_dev, dir_after_f.st_ino) != (binding['exchange_device'], binding['exchange_inode'])
                    or (dir_after_l.st_dev, dir_after_l.st_ino) != (binding['exchange_device'], binding['exchange_inode'])):
                self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', 'artifact or exchange_dir mutated during verification')
                raise ManagedDockerRefused('ARTIFACT_MISMATCH', 'artifact or exchange_dir mutated during verification')

            digest = sha256_hex(raw)
            prev_entry = pre_artifact.get((f_before.st_dev, f_before.st_ino))
            if prev_entry is not None:
                prev_mtime, prev_ctime, prev_sha = prev_entry
                if digest == prev_sha or (f_before.st_mtime_ns, f_before.st_ctime_ns) == (prev_mtime, prev_ctime):
                    self._emit_event('preflight_refused', meta, 'ARTIFACT_MISMATCH', f'pre-existing inode not produced by {job_id}')
                    raise ManagedDockerRefused('ARTIFACT_MISMATCH', f'pre-existing inode not produced by {job_id}')

            return {
                'relpath': relpath,
                'host_path': str(candidate),
                'sha256': digest,
                'byte_count': len(raw),
                'device': f_before.st_dev,
                'inode': f_before.st_ino,
                'capsule_id': binding['capsule_id'],
                'cid': binding['cid'],
                'job_id': job_id,
            }
        finally:
            for fd in reversed(opened):
                try:
                    os.close(fd)
                except OSError:
                    pass

    def teardown(self, capsule_id: str) -> dict:
        sess = self.sessions.get(capsule_id)
        if sess is None:
            raise ManagedDockerRefused('MISMATCHED_CONTAINER', 'unknown capsule_id for teardown')
        with sess['operation_lock']:
            if sess['teardown_summary'] is not None:
                if sess['trace_error'] is not None:
                    raise sess['trace_error']
                if not sess['teardown_summary']['retired']:
                    raise ManagedDockerRefused('TEARDOWN_INCOMPLETE', 'teardown incomplete; reservation retained')
                return sess['teardown_summary']
            return self._teardown_session(sess)

    def _teardown_session(self, sess: dict) -> dict:
        meta = sess['meta']
        b = sess['binding']
        if sess['pending_trace_job'] is not None and sess['trace_error'] is None:
            sess['trace_error'] = ManagedDockerRefused('TRACE_DESTINATION_INVALID', 'recording lacks a command terminal event')
        if sess['trace_file'] is not None:
            try:
                self._write_trace(sess, 'recording_stopped', cid=b['cid'])
                sess['trace_file'].close()
                sess['trace_file'] = None
                sync_dir(sess['trace_path'].parent)
                trace_fd = os.open(sess['trace_path'], os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
                try:
                    raw_trace = read_fd_bounded(trace_fd, sess['trace_bytes'])
                finally:
                    os.close(trace_fd)
                if (len(raw_trace) != sess['trace_bytes']
                        or sha256_hex(raw_trace) != sess['trace_digest'].hexdigest()):
                    raise OSError('trace bytes differ from recorded events')
                sess['recording_summary'] = {
                    'recording_id': sess['recording_id'],
                    'destination_path': str(sess['trace_path']),
                    'trace_sha256': sha256_hex(raw_trace),
                    'byte_count': len(raw_trace),
                    'event_count': sess['trace_events'],
                    'state': 'stopped',
                }
                self._emit_event('recording_stopped', meta, None, 'sealed trace recording')
            except (ManagedDockerRefused, OSError, ValueError) as exc:
                if sess['trace_error'] is None:
                    sess['trace_error'] = ManagedDockerRefused('TRACE_DESTINATION_INVALID', f'failed sealing trace: {exc}')
            finally:
                if sess['trace_file'] is not None:
                    try:
                        sess['trace_file'].close()
                    except (OSError, ValueError):
                        pass
                    sess['trace_file'] = None

        self.quarantined.add(b['profile_id'])
        container_absent, pid_absent, error, _ = self._retire_container(
            b['cid'], b['container_name'], b['labels'], b['native_pid'], b,
            network=sess['network'],
        )
        state_absent, ram_absent = self._retire_local_paths(
            sess['state_path'], sess['ram_run_dir'], remove=container_absent and pid_absent,
        )
        retired = container_absent and pid_absent and state_absent and ram_absent
        td = {
            'container_absent': container_absent,
            'pid_absent': pid_absent,
            'state_absent': state_absent,
            'ram_dir_absent': ram_absent,
            'quarantine_released': retired,
            'retired': retired,
        }
        sess['teardown_summary'] = td
        self.sessions.pop(b['capsule_id'], None)
        if retired:
            self.quarantined.discard(b['profile_id'])
            self._emit_event('closed', meta, None, 'verified container, PID, state and RAM dir absence')
        else:
            self._emit_event('unknown', meta, 'TEARDOWN_INCOMPLETE', error or 'teardown incomplete; reservation retained')
        if sess['trace_error'] is not None:
            sess['artifact_ref'] = None
            self._emit_event('preflight_refused', meta, sess['trace_error'].code, sess['trace_error'].detail)
            raise sess['trace_error']
        if not retired:
            raise ManagedDockerRefused('TEARDOWN_INCOMPLETE', 'teardown incomplete; reservation retained')
        return td

    def export_replay_bundle(
        self,
        *,
        meta: dict,
        status: str,
        refusal_code: str | None = None,
        session: dict | None = None,
        leaked_resources: list[dict] | None = None,
    ) -> dict:
        events = [e for e in self.events if e['attempt_id'] == meta['attempt_id']]
        if status in ('completed', 'cancelled'):
            if any(e['refusal_code'] == 'TRACE_DESTINATION_INVALID' for e in events):
                unresolved = any(e['stage'] == 'unknown' for e in events)
                status = 'unknown' if unresolved else 'refused'
                refusal_code = 'TRACE_DESTINATION_INVALID'
            elif (session is None or session['teardown_summary'] is None
                    or not session['teardown_summary']['retired']):
                status = 'unknown'
                refusal_code = 'TEARDOWN_INCOMPLETE'
            elif session['recording_id'] is not None and session['recording_summary'] is None:
                status = 'refused'
                refusal_code = 'TRACE_DESTINATION_INVALID'
        bundle = {
            'schema': SCHEMA_CONST,
            'kind': 'replay_bundle',
            'attempt_id': meta['attempt_id'],
            'capsule_id': meta['capsule_id'],
            'surface_id': meta['surface_id'],
            'profile_id': meta['profile_id'],
            'owner_id': meta['owner_id'],
            'generation': meta['generation'],
            'status': status,
            'refusal_code': refusal_code,
            'capability': self.capability,
            'binding': session['binding'] if session else None,
            'recording': session['recording_summary'] if session else None,
            'command': session['command_summary'] if session else None,
            'artifact_ref': session['artifact_ref'] if session else None,
            'teardown': session['teardown_summary'] if session else None,
            'leaked_resources': list(leaked_resources or []),
            'events': events,
        }
        return validate_contract_record(bundle)


def _run_cancelled_bundle_in_pidns() -> dict:
    script = """
import json, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tools import docker_managed_contract as dmc

with tempfile.TemporaryDirectory(prefix='mv-suite-pidns-') as tmp:
    root = Path(tmp).resolve()
    root.chmod(0o700)
    for rel in ('bin', 'state', 'ram', 'traces', 'fake', 'profiles/cancel-prof/exchange'):
        p = root / rel
        p.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.chmod(0o700)
    (root / 'profiles').chmod(0o700)
    (root / 'profiles/cancel-prof').chmod(0o700)
    cli = dmc.install_disposable_cli(root / 'bin')
    adapter = dmc.ManagedDockerAdapter(
        capability=dmc.default_capability('aarch64'),
        cli_path=cli,
        state_root=root / 'state',
        ram_root=root / 'ram',
        fake_state_dir=root / 'fake',
    )
    meta = {
        'attempt_id': '2' * 32,
        'capsule_id': 'capsule-suite-cancel',
        'surface_id': 'surface-suite-cancel',
        'profile_id': 'cancel-prof',
        'owner_id': 'actor-suite-01',
        'generation': 1,
    }
    adapter.create(
        **meta,
        image_id='sha256:' + '2' * 64,
        exchange_dir=root / 'profiles/cancel-prof/exchange',
        require_recording=True,
        recording_id='rec-suite-cancel',
        trace_destination=root / 'traces',
    )
    sess = adapter.sessions['capsule-suite-cancel']
    holder = {}
    def worker():
        holder['res'] = adapter.run_command(
            'capsule-suite-cancel',
            job_id='job-suite-cancel',
            argv=['/bin/sleep', '30'],
            cwd='/profile',
            timeout_ms=10000,
        )
    t = threading.Thread(target=worker)
    t.start()
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if (root / 'fake/last_exec_pid.json').exists():
            try:
                adapter.cancel_command('capsule-suite-cancel', 'job-suite-cancel')
                break
            except dmc.ManagedDockerRefused:
                pass
        time.sleep(0.02)
    t.join(timeout=5.0)
    cmd_sum, _ = holder['res']
    assert cmd_sum['cause'] == 'cancel'
    assert dmc.read_proc_pid(cmd_sum['exec_pid']['pid']) != cmd_sum['exec_pid']
    assert dmc.read_proc_pid(sess['last_wrapper_pid']['pid']) != sess['last_wrapper_pid']
    adapter.teardown('capsule-suite-cancel')
    bundle = adapter.export_replay_bundle(meta=meta, status='cancelled', session=sess)
    print(json.dumps(bundle, sort_keys=True))
"""
    proc = subprocess.run(
        ['unshare', '-Urpf', '--mount-proc', sys.executable, '-c', script, str(ROOT)],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return validate_contract_record(loads_strict(proc.stdout.strip()))


def run_demo_suite(output_dir: Path) -> dict:
    """Execute deterministic offline replay scenarios and write verified bundles."""
    output_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    bundles: dict[str, dict] = {}
    image_id = 'sha256:' + '2' * 64

    with tempfile.TemporaryDirectory(prefix='mv-docker-suite-') as tmp:
        root = Path(tmp).resolve()
        root.chmod(0o700)
        for name in (
            'bin', 'state', 'ram', 'traces', 'fake',
            'profiles/demo-prof/exchange',
            'profiles/unset-prof/exchange',
            'profiles/collide-prof/exchange',
            'profiles/mismatch-prof/exchange',
            'profiles/stale-prof/exchange',
            'profiles/foreign-prof/exchange',
            'profiles/leak-prof/exchange',
            'profiles/invfail-prof/exchange',
        ):
            p = root / name
            p.mkdir(mode=0o700, parents=True, exist_ok=True)
            p.chmod(0o700)
        (root / 'profiles').chmod(0o700)
        for sub in (root / 'profiles').iterdir():
            sub.chmod(0o700)
        cli = install_disposable_cli(root / 'bin')

        # 1. Positive completed lifecycle (separate create + start + artifact + teardown).
        adapter = ManagedDockerAdapter(
            capability=default_capability('aarch64'),
            cli_path=cli,
            state_root=root / 'state',
            ram_root=root / 'ram',
            fake_state_dir=root / 'fake',
        )
        meta_ok = {
            'attempt_id': '1' * 32,
            'capsule_id': 'capsule-suite-01',
            'surface_id': 'surface-suite-01',
            'profile_id': 'demo-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        adapter.create(
            **meta_ok,
            image_id=image_id,
            exchange_dir=root / 'profiles/demo-prof/exchange',
            require_recording=True,
            recording_id='rec-suite-01',
            trace_destination=root / 'traces',
        )
        sess_ok = adapter.sessions['capsule-suite-01']
        adapter.run_command(
            'capsule-suite-01',
            job_id='job-suite-01',
            argv=['/usr/bin/python3', '-c', "from pathlib import Path; Path('out.txt').write_text('hello\\n')"],
            cwd='/profile/exchange',
            timeout_ms=5000,
            expected_artifact_relpath='out.txt',
        )
        adapter.teardown('capsule-suite-01')
        bundles['positive_completed'] = adapter.export_replay_bundle(
            meta=meta_ok, status='completed', session=sess_ok
        )

        # 2. Cancelled command inside isolated PID namespace.
        bundles['cancelled_in_pidns'] = _run_cancelled_bundle_in_pidns()

        # 3. Preflight refusal: trace destination unset.
        meta_unset = {
            'attempt_id': '3' * 32,
            'capsule_id': 'capsule-suite-unset',
            'surface_id': 'surface-suite-unset',
            'profile_id': 'unset-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        try:
            adapter.create(
                **meta_unset,
                image_id=image_id,
                exchange_dir=root / 'profiles/unset-prof/exchange',
                require_recording=True,
                recording_id='rec-suite-unset',
                trace_destination=None,
            )
        except ManagedDockerRefused as exc:
            bundles['refused_trace_unset'] = adapter.export_replay_bundle(
                meta=meta_unset, status='refused', refusal_code=exc.code
            )

        # 4. Post-bind no-clobber trace collision compensated cleanly.
        collide_dir = root / 'traces/collide-prof'
        collide_dir.mkdir(mode=0o700, exist_ok=True)
        collide_dir.chmod(0o700)
        (collide_dir / 'rec-suite-collide.jsonl').write_text('{"existing":true}\n', encoding='utf-8')
        meta_collide = {
            'attempt_id': '4' * 32,
            'capsule_id': 'capsule-suite-collide',
            'surface_id': 'surface-suite-collide',
            'profile_id': 'collide-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        try:
            adapter.create(
                **meta_collide,
                image_id=image_id,
                exchange_dir=root / 'profiles/collide-prof/exchange',
                require_recording=True,
                recording_id='rec-suite-collide',
                trace_destination=root / 'traces',
            )
        except ManagedDockerRefused as exc:
            bundles['refused_post_bind_trace_collision'] = adapter.export_replay_bundle(
                meta=meta_collide, status='refused', refusal_code=exc.code
            )

        # 5. Mismatched container (same-CID drift on second inspect).
        adapter_drift = ManagedDockerAdapter(
            capability=default_capability('aarch64'),
            cli_path=cli,
            state_root=root / 'state',
            ram_root=root / 'ram',
            fake_state_dir=root / 'fake',
            fault='second_inspect_label_drift',
        )
        meta_mismatch = {
            'attempt_id': '5' * 32,
            'capsule_id': 'capsule-suite-mismatch',
            'surface_id': 'surface-suite-mismatch',
            'profile_id': 'mismatch-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        try:
            adapter_drift.create(
                **meta_mismatch,
                image_id=image_id,
                exchange_dir=root / 'profiles/mismatch-prof/exchange',
                require_recording=False,
            )
        except ManagedDockerRefused as exc:
            bundles['refused_mismatched_container'] = adapter_drift.export_replay_bundle(
                meta=meta_mismatch, status='refused', refusal_code=exc.code
            )

        # 6. Stale pre-existing artifact refused on no-op job.
        stale_file = root / 'profiles/stale-prof/exchange/stale.txt'
        stale_file.write_text('preexisting\n', encoding='utf-8')
        meta_stale = {
            'attempt_id': '6' * 32,
            'capsule_id': 'capsule-suite-stale',
            'surface_id': 'surface-suite-stale',
            'profile_id': 'stale-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        adapter.create(
            **meta_stale,
            image_id=image_id,
            exchange_dir=root / 'profiles/stale-prof/exchange',
            require_recording=False,
        )
        sess_stale = adapter.sessions['capsule-suite-stale']
        try:
            adapter.run_command(
                'capsule-suite-stale',
                job_id='job-suite-stale',
                argv=['/bin/true'],
                cwd='/profile/exchange',
                expected_artifact_relpath='stale.txt',
            )
        except ManagedDockerRefused as exc:
            adapter.teardown('capsule-suite-stale')
            bundles['refused_stale_artifact'] = adapter.export_replay_bundle(
                meta=meta_stale, status='refused', refusal_code=exc.code, session=sess_stale
            )

        # 7. Foreign container preserved untouched.
        adapter_foreign = ManagedDockerAdapter(
            capability=default_capability('aarch64'),
            cli_path=cli,
            state_root=root / 'state',
            ram_root=root / 'ram',
            fake_state_dir=root / 'fake',
            fault='foreign_container',
        )
        meta_foreign = {
            'attempt_id': '7' * 32,
            'capsule_id': 'capsule-suite-foreign',
            'surface_id': 'surface-suite-foreign',
            'profile_id': 'foreign-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        try:
            adapter_foreign.create(
                **meta_foreign,
                image_id=image_id,
                exchange_dir=root / 'profiles/foreign-prof/exchange',
                require_recording=False,
            )
        except ManagedDockerRefused as exc:
            bundles['foreign_preserved'] = adapter_foreign.export_replay_bundle(
                meta=meta_foreign, status='unknown', refusal_code=exc.code
            )

        # 8. Partial creation leak remediated cleanly.
        fake_leak = root / 'fake-leak'
        fake_leak.mkdir(mode=0o700)
        fake_leak.chmod(0o700)
        adapter_leak = ManagedDockerAdapter(
            capability=default_capability('aarch64'),
            cli_path=cli,
            state_root=root / 'state',
            ram_root=root / 'ram',
            fake_state_dir=fake_leak,
            fault='partial_crash',
        )
        meta_leak = {
            'attempt_id': '8' * 32,
            'capsule_id': 'capsule-suite-leak',
            'surface_id': 'surface-suite-leak',
            'profile_id': 'leak-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        try:
            adapter_leak.create(
                **meta_leak,
                image_id=image_id,
                exchange_dir=root / 'profiles/leak-prof/exchange',
                require_recording=False,
            )
        except ManagedDockerRefused as exc:
            bundles['partial_creation_leak'] = adapter_leak.export_replay_bundle(
                meta=meta_leak,
                status='leak_detected',
                refusal_code=exc.code,
                leaked_resources=exc.leaked,
            )

        # 9. Partial creation with failed inventory retains quarantine with unknown state.
        fake_inv = root / 'fake-inv'
        fake_inv.mkdir(mode=0o700)
        fake_inv.chmod(0o700)
        adapter_inv = ManagedDockerAdapter(
            capability=default_capability('aarch64'),
            cli_path=cli,
            state_root=root / 'state',
            ram_root=root / 'ram',
            fake_state_dir=fake_inv,
            fault='partial_inventory_fail',
        )
        meta_inv = {
            'attempt_id': '9' * 32,
            'capsule_id': 'capsule-suite-invfail',
            'surface_id': 'surface-suite-invfail',
            'profile_id': 'invfail-prof',
            'owner_id': 'actor-suite-01',
            'generation': 1,
        }
        try:
            adapter_inv.create(
                **meta_inv,
                image_id=image_id,
                exchange_dir=root / 'profiles/invfail-prof/exchange',
                require_recording=False,
            )
        except ManagedDockerRefused as exc:
            bundles['unknown_inventory_failure'] = adapter_inv.export_replay_bundle(
                meta=meta_inv,
                status='unknown',
                refusal_code=exc.code,
                leaked_resources=exc.leaked,
            )

    out_path = output_dir / 'replay-bundles.json'
    out_path.write_text(json.dumps(bundles, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return {'bundles': sorted(bundles), 'output': str(out_path)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('operation', choices=('check-contract', 'replay-suite'))
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args(argv)
    if args.operation == 'check-contract':
        validator, schema = load_contract_validator()
        positives = []
        for path in sorted(CONTRACT_EXAMPLES_DIR.glob('docker_managed_contract.*.json')):
            val = loads_strict(path.read_text(encoding='utf-8'))
            is_valid = '.valid' in path.name
            try:
                validator.validate(val, schema)
                passed = True
            except ValidationError:
                passed = False
            if passed != is_valid:
                print(f'ERROR: fixture mismatch on {path.name}', file=sys.stderr)
                return 1
            if is_valid:
                positives.append(val)
        from tools.check_contracts import variant_coverage
        missing = variant_coverage(validator, schema, positives)
        if missing:
            print(f'ERROR: unwitnessed contract variants: {missing}', file=sys.stderr)
            return 1
        print(json.dumps({'contract': str(CONTRACT_SCHEMA_PATH.name), 'positives': len(positives), 'ok': True}))
        return 0
    if args.output_dir is None:
        print('ERROR: --output-dir required for replay-suite', file=sys.stderr)
        return 2
    print(json.dumps(run_demo_suite(args.output_dir), sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
