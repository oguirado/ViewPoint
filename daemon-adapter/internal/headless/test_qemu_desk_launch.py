"""Unit, offline notepad-vm resolution, unshare -Urpf, and real direct-QEMU VM tests for qemu_desk_launch."""

from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

_HEADLESS_DIR = Path(__file__).resolve().parent
_TOOLS_DIR = _HEADLESS_DIR.parent.parent / "tools"
_REPO_ROOT = _HEADLESS_DIR.parents[2]
for _p in (str(_HEADLESS_DIR), str(_TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    import qemu_desk_launch as qdl
    import b5_desk_driver as driver
    import b5_desk_gate as gate
    import b5_desk_preflight as preflight
    import b5_qualification as qualification
    from b5_tools_fixture import read_pinned_tools_archive
    from fc_boot import BOOT_ID, canonical, decode, digest, hash_bytes, write_record
    from fc_boot_owner import read_record
except ImportError:
    if __name__ == "__main__":
        raise SystemExit("[HARNESS_PREFLIGHT_REFUSAL] stage=imports outer runner imports failed") from None
    raise

FAKE_ELF_AARCH64 = b"\x7fELF\x02\x01\x01" + b"\x00" * 11 + (183).to_bytes(2, "little") + b"\x00" * 44


def _qualification_child_env():
    return {key: value for key, value in os.environ.items() if key not in ("DISPLAY", "WAYLAND_DISPLAY")}


def _write_exec(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, mode=0o755, exist_ok=True)
    path.write_bytes(payload)
    os.chmod(path, 0o755)
    return path, hash_bytes(payload)


def _write_data(path, payload, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, mode=0o755, exist_ok=True)
    path.write_bytes(payload)
    os.chmod(path, mode)
    return path, hash_bytes(payload)


def _make_fake_closure(closure_dir, vm_image, *, entry_payload=None, qemu_payload=None, loader_payload=None, surf_payload=None, admin_payload=None):
    closure_dir = Path(closure_dir).resolve()
    closure_dir.mkdir(parents=True, mode=0o755, exist_ok=True)
    image_hex = vm_image.split(":", 1)[1]
    _, k_sha = _write_data(closure_dir / "guest/Image", b"FAKE_ARM64_KERNEL_IMAGE", 0o600)
    _, r_sha = _write_data(closure_dir / "guest/root.raw", b"FAKE_ARM64_GUEST_ROOTFS", 0o600)
    man_bytes = f"{k_sha}  Image\n{r_sha}  root.raw\n".encode("ascii")
    _, m_sha = _write_data(closure_dir / "guest/MANIFEST.sha256", man_bytes, 0o600)

    qbin_p, qbin_sha = _write_exec(
        closure_dir / "qemu/bin/qemu-system-aarch64",
        qemu_payload if qemu_payload is not None else (FAKE_ELF_AARCH64 + b"qemu-system-aarch64"),
    )
    qldr_p, qldr_sha = _write_exec(
        closure_dir / "qemu/lib/ld-linux-aarch64.so.1",
        loader_payload if loader_payload is not None else (FAKE_ELF_AARCH64 + b"ld-linux"),
    )
    _, rom_sha = _write_data(closure_dir / "qemu/share/qemu/efi-virtio.rom", b"ROMDATA", 0o644)
    entry_p, entry_sha = _write_exec(
        closure_dir / "bin/srf-vm-entry",
        entry_payload if entry_payload is not None else (FAKE_ELF_AARCH64 + b"srf-vm-entry"),
    )
    surf_p, surf_sha = _write_exec(
        closure_dir / "bin/srf-identity-surface",
        surf_payload if surf_payload is not None else (FAKE_ELF_AARCH64 + b"surface"),
    )
    admin_p, admin_sha = _write_exec(
        closure_dir / "bin/srf-identity-admin",
        admin_payload if admin_payload is not None else (FAKE_ELF_AARCH64 + b"admin"),
    )

    manifest_doc = {
        "schema": qdl.CLOSURE_SCHEMA,
        "arch": "aarch64",
        "program_id": "notepad-vm",
        "image_name": qdl.IMAGE_NAME,
        "image_id": vm_image,
        "image_sha256": image_hex,
        "guest_digests": {"Image": k_sha, "root.raw": r_sha, "MANIFEST.sha256": m_sha},
        "files": {
            "bin/srf-identity-admin": admin_sha,
            "bin/srf-identity-surface": surf_sha,
            "bin/srf-vm-entry": entry_sha,
            "guest/Image": k_sha,
            "guest/MANIFEST.sha256": m_sha,
            "guest/root.raw": r_sha,
            "qemu/bin/qemu-system-aarch64": qbin_sha,
            "qemu/lib/ld-linux-aarch64.so.1": qldr_sha,
            "qemu/share/qemu/efi-virtio.rom": rom_sha,
        },
    }
    write_record(closure_dir / qdl.CLOSURE_MANIFEST_LEAF, manifest_doc, replace=True)
    raw_manifest_sha = hash_bytes((closure_dir / qdl.CLOSURE_MANIFEST_LEAF).read_bytes())
    return {
        "closure_dir": closure_dir,
        "manifest_sha256": raw_manifest_sha,
        "entry_path": entry_p,
        "surf_path": surf_p,
        "admin_path": admin_p,
        "admin_sha": admin_sha,
        "surf_sha": surf_sha,
        "qemu_path": qbin_p,
        "loader_path": qldr_p,
    }


def _make_fake_fixture(root):
    root = Path(root).resolve()
    os.chmod(root, 0o700)
    bin_dir = root / "bin"
    bin_dir.mkdir(mode=0o755)
    py_p, py_sha = _write_exec(bin_dir / "python3", FAKE_ELF_AARCH64 + b"python3")
    docker_p, _ = _write_exec(bin_dir / "docker", FAKE_ELF_AARCH64 + b"docker")
    qemu_img_p, _ = _write_exec(bin_dir / "qemu-img", FAKE_ELF_AARCH64 + b"qemu-img")
    mke2fs_p, _ = _write_exec(bin_dir / "mke2fs", FAKE_ELF_AARCH64 + b"mke2fs")
    xpra_p, _ = _write_exec(bin_dir / "xpra", b"#!/usr/bin/python3\n")
    core_p, _ = _write_exec(bin_dir / "metaviewer-core", FAKE_ELF_AARCH64 + b"core")
    adap_p, _ = _write_exec(bin_dir / "mv-daemon-adapter", FAKE_ELF_AARCH64 + b"adapter")

    image_hex = "164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37"
    vm_image = f"sha256:{image_hex}"
    closure = _make_fake_closure(root / "vm-closure", vm_image)

    setup_path = root / "setup.json"
    setup_doc = {
        "schema": "metaviewer-arm64-setup/v1",
        "source_commit": "05fa54989083e131b9257da301e9d50e0c910d75",
        "source_root": str(_REPO_ROOT),
        "vm_image": vm_image,
        "vm_closure": {
            "path": str(closure["closure_dir"]),
            "manifest_sha256": closure["manifest_sha256"],
        },
        "python": {"path": str(py_p), "sha256": py_sha},
        "native": {
            "srf-identity-admin": {"path": str(closure["admin_path"]), "sha256": closure["admin_sha"]},
            "srf-identity-surface": {"path": str(closure["surf_path"]), "sha256": closure["surf_sha"]},
        },
    }
    setup_path.write_bytes(canonical(setup_doc) + b"\n")
    os.chmod(setup_path, 0o600)

    meminfo_path = root / "meminfo"
    meminfo_path.write_text(
        f"MemTotal:       126877696 kB\nMemAvailable:    {48 * 1024 * 1024} kB\n",
        encoding="ascii",
    )

    cgroup_root = root / "cgroups"
    cgroup_root.mkdir(mode=0o755)
    for name, val in (
        ("memory.high", "max"),
        ("memory.max", "max"),
        ("pids.max", "max"),
        ("cpu.max", "max 100000"),
        ("cpuset.cpus.effective", "0-15"),
    ):
        (cgroup_root / name).write_text(val + "\n", encoding="ascii")

    runtime_root = root / "runtime"
    runtime_root.mkdir(mode=0o700)
    shm_base = root / "shm"
    shm_base.mkdir(mode=0o700)

    guardian_doc = {
        "unit": "mv-live-cell-1124.scope",
        "slice": "newton-ia.slice",
        "properties": {
            "MemoryHigh": "6G",
            "MemoryMax": "8G",
            "TasksMax": 256,
            "AllowedCPUs": "0-15",
        },
    }
    guardian_path = root / "guardian.json"
    guardian_path.write_text(json.dumps(guardian_doc, indent=2) + "\n", encoding="utf-8")
    os.chmod(guardian_path, 0o600)
    guardian_jcs = digest(guardian_doc)

    def fake_docker_inspect(ref):
        if ref not in (vm_image, qdl.IMAGE_NAME):
            raise qdl.LaunchRefusal("DESK_IMAGE_UNVERIFIED", f"unexpected image ref {ref}")
        return {
            "Id": vm_image,
            "Os": "linux",
            "Architecture": "arm64",
            "Config": {
                "Entrypoint": ["/usr/local/bin/identity-entrypoint.sh"],
                "User": "10001:10001",
            },
        }

    env = qdl.LaunchEnv(
        setup_path=setup_path,
        docker_path=docker_p,
        qemu_img_path=qemu_img_p,
        mke2fs_path=mke2fs_p,
        xpra_path=xpra_p,
        core_bin_path=core_p,
        daemon_adapter_bin_path=adap_p,
        kvm_path=Path("/dev/kvm"),
        proc_root=Path("/proc"),
        cgroup_root=cgroup_root,
        cgroup_mount_root=cgroup_root,
        runtime_root=runtime_root,
        shm_base=shm_base,
        meminfo_path=meminfo_path,
        docker_inspect=fake_docker_inspect,
        allow_synthetic_cgroup_for_tests=True,
        require_unset_display=True,
    )

    base_profile = {
        "schema": "vp.capsule_profile/v1",
        "profile_id": "notepad-vm",
        "class": "desk",
        "backend": "qemu",
        "required_isolation": "vm",
        "trust_class": "operator_owned",
        "trust_domain": "notepad-vm",
        "web_input": False,
        "untrusted_input": False,
        "speculative": False,
        "priority_class": "operator_interactive",
        "credential_free": True,
        "credential_provenance": {"id": "credential-provenance.json", "sha256": "6" * 64},
        "guardian_policy_sha256": guardian_jcs,
        "network_policy": {"mode": "none"},
        "persistence": {"mode": "ephemeral", "snapshot": False, "fork": False, "export": False},
        "resources": {
            "vcpu": 4,
            "guest_memory_mib": 6144,
            "memory_max_bytes": 8 * 1024 ** 3,
            "swap_max_bytes": 0,
            "pids_max": 64,
            "disk_bytes": 1024 ** 3,
        },
        "image": {
            "name": "opensuperficies-vm-arm64:0.1.0",
            "image_sha256": image_hex,
            "runtime_sha256": "1" * 64,
            "config_sha256": "5" * 64,
        },
    }
    with qdl.resolve_launch_spec(
        base_profile,
        guardian_limits=qdl.parse_desk_guardian(guardian_doc),
        verify_profile_pins=False,
        env=env,
    ) as measured:
        enrolled_profile = deepcopy(base_profile)
        enrolled_profile["image"]["runtime_sha256"] = measured.runtime_sha256
        enrolled_profile["image"]["config_sha256"] = measured.config_sha256
        measured_record = measured.to_record()

    return {
        "root": root,
        "env": env,
        "profile": enrolled_profile,
        "guardian_doc": guardian_doc,
        "guardian_path": guardian_path,
        "guardian_jcs": guardian_jcs,
        "setup_path": setup_path,
        "setup_doc": setup_doc,
        "admin_path": closure["admin_path"],
        "core_path": core_p,
        "docker_path": docker_p,
        "closure": closure,
        "measured_record": measured_record,
    }


REAL_CGROUP_UNSHARE_HARNESS = r"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import socket as _sock
import subprocess
import sys
import tempfile
import time

headless_dir, tools_dir, repo_root, desks_cgroup_dir, tools_archive_dir, host_inv_id = sys.argv[1:7]
for entry in (
    tools_archive_dir,
    str(Path(tools_archive_dir) / "tests"),
    headless_dir,
    tools_dir,
    os.environ.get("VP_PYDEPS"),
):
    if entry and os.path.isdir(entry) and entry not in sys.path:
        sys.path.insert(0, entry)

import test_vp_qemu_desk as tools_desk
from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
from tools import vp_fc_wire as wire

import b5_desk_driver as driver
import b5_desk_gate as gate
import b5_desk_preflight as preflight
from fc_boot import BOOT_ID, canonical, decode, digest, hash_bytes, write_record
from fc_boot_owner import read_record
import qemu_desk_launch as qdl
import b5_qualification as qualification

desks_cg = Path(desks_cgroup_dir).resolve()
assert qdl._fs_magic(desks_cg) == qdl.CGROUP2_SUPER_MAGIC, "desks_cg must be real kernel cgroup v2"

real_setup = decode(qualification.qualification_setup_path().read_bytes())
real_pkg_dir = Path(real_setup["package"]["app"]["path"]).resolve().parent
real_core_bin = real_pkg_dir / "resources" / "bin" / "metaviewer-core"
real_adap_bin = real_pkg_dir / "resources" / "bin" / "mv-daemon-adapter"
assert real_core_bin.is_file() and real_adap_bin.is_file()

with tempfile.TemporaryDirectory(prefix="b5-realcg-") as tmp:
    ws = Path(tmp).resolve()
    os.chmod(ws, 0o700)
    bin_dir = ws / "bin"
    bin_dir.mkdir(mode=0o755)

    py_bin = bin_dir / "python3"
    shutil.copy2(sys.executable, py_bin)
    os.chmod(py_bin, 0o755)
    core_bin = bin_dir / "metaviewer-core"
    shutil.copy2(real_core_bin, core_bin)
    os.chmod(core_bin, 0o755)
    adap_bin = bin_dir / "mv-daemon-adapter"
    shutil.copy2(real_adap_bin, adap_bin)
    os.chmod(adap_bin, 0o755)

    guest_state_root = ws / "capsule-harness-state"
    guest_state_root.mkdir(mode=0o700)

    closure_dir = ws / "vm-closure"
    for sub in ("guest", "qemu/bin", "qemu/lib", "qemu/share/qemu", "bin"):
        (closure_dir / sub).mkdir(parents=True, mode=0o755)

    # Scoped fake QEMU runtime inside unshare -Urpf: stays inside attempt.scope, keeps private.qcow2 & guest/root.raw open,
    # and serves native xpra 'P'-framed bencoded hello + disconnect on view_socket!
    qemu_imports = [headless_dir, tools_dir]
    if os.environ.get("VP_PYDEPS"):
        qemu_imports.append(os.environ["VP_PYDEPS"])
    qemu_script = closure_dir / "qemu/bin/qemu-system-aarch64"
    qemu_script.write_text(
        f"#!{py_bin}\n"
        f"import sys; sys.path[:0] = {qemu_imports!r}\n"
        "import mmap, os, selectors, signal, socket, time\n"
        "import qemu_desk_launch as qdl\n"
        "self_fd = os.open(os.path.realpath(__file__), os.O_RDONLY)\n"
        "self_mm = mmap.mmap(self_fd, 0, access=mmap.ACCESS_READ)\n"
        "disk_path, sock_path, root_path = sys.argv[1], sys.argv[2], sys.argv[3]\n"
        "disk_fd = os.open(disk_path, os.O_RDWR | os.O_NOFOLLOW)\n"
        "root_fd = os.open(root_path, os.O_RDONLY | os.O_NOFOLLOW)\n"
        "if os.path.lexists(sock_path):\n"
        "    os.unlink(sock_path)\n"
        "srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
        "srv.bind(sock_path)\n"
        "os.chmod(sock_path, 0o600)\n"
        "srv.listen(16)\n"
        "srv.setblocking(False)\n"
        "sel = selectors.DefaultSelector()\n"
        "sel.register(srv, selectors.EVENT_READ, 'accept')\n"
        "stopping = False\n"
        "def _stop(*_):\n"
        "    global stopping\n"
        "    stopping = True\n"
        "signal.signal(signal.SIGTERM, _stop)\n"
        "while not stopping:\n"
        "    for key, _ in sel.select(timeout=0.05):\n"
        "        if key.data == 'accept':\n"
        "            c, _ = srv.accept()\n"
        "            c.settimeout(2.0)\n"
        "            try:\n"
        "                pkt = qdl.recv_xpra_packet(c)\n"
        "                if pkt and pkt[0] == b'hello':\n"
        "                    c.sendall(qdl.pack_xpra_packet(['hello', {'version': '3.1.5', 'readonly': True}]))\n"
        "                    try:\n"
        "                        qdl.recv_xpra_packet(c)\n"
        "                    except Exception:\n"
        "                        pass\n"
        "            except Exception:\n"
        "                pass\n"
        "            finally:\n"
        "                c.close()\n"
        "srv.close()\n"
        "os.close(root_fd)\n"
        "os.close(disk_fd)\n"
        "if os.path.lexists(sock_path):\n"
        "    os.unlink(sock_path)\n",
        encoding="utf-8",
    )
    os.chmod(qemu_script, 0o755)

    entry_script = closure_dir / "bin/srf-vm-entry"
    entry_script.write_text(
        f"#!{py_bin}\n"
        "import hashlib, hmac, json, os, pathlib, signal, subprocess, sys, time\n"
        "plan_path = sys.argv[1]\n"
        "plan = json.loads(pathlib.Path(plan_path).read_text(encoding='utf-8'))\n"
        "vdir = pathlib.Path(plan['view_socket']).parent\n"
        "vdir.mkdir(parents=True, mode=0o700, exist_ok=True)\n"
        "def _ticks(pid):\n"
        "    raw = pathlib.Path(f'/proc/{pid}/stat').read_text(encoding='latin1')\n"
        "    return raw[raw.rindex(') ') + 2:].split()[19]\n"
        "def _seal(key_hex, doc):\n"
        "    clean = {k: v for k, v in doc.items() if k != 'gate_hmac'}\n"
        "    raw = json.dumps(clean, sort_keys=True, separators=(',', ':')).encode('utf-8')\n"
        "    return hmac.new(bytes.fromhex(key_hex), raw, hashlib.sha256).hexdigest()\n"
        f"if pathlib.Path({str(ws / 'crash-entry-before-gate.flag')!r}).exists():\n"
        "    os._exit(1)\n"
        "sg = plan['spawn_gate']\n"
        "pre_out = {\n"
        "    'schema': 'vp.spawn_gate_outcome/v1',\n"
        "    'attempt_id': plan['attempt_id'], 'boot_id': plan['boot_id'],\n"
        "    'incarnation': plan['incarnation'], 'scope_invocation_id': plan['scope']['invocation_id'],\n"
        "    'intent_transaction_id': sg['intent_transaction_id'], 'intent_receipt_sha256': sg['intent_receipt_sha256'],\n"
        "    'launch_token': sg['launch_token'], 'decided_mono_ns': str(time.monotonic_ns()),\n"
        "    'gate_closed': False, 'spawn_in_progress': True, 'spawned': False, 'reason': 'spawning',\n"
        "    'entry_pid': os.getpid(), 'entry_start_ticks': _ticks(os.getpid()), 'qemu_pid': 0, 'qemu_start_ticks': '',\n"
        "}\n"
        "pre_out['gate_hmac'] = _seal(sg['gate_hmac_key'], pre_out)\n"
        "pathlib.Path(sg['outcome_path']).write_text(json.dumps(pre_out), encoding='utf-8')\n"
        "os.chmod(sg['outcome_path'], 0o600)\n"
        "qproc = subprocess.Popen(\n"
        "    [plan['qemu']['binary_path'], plan['writable_disk']['path'], plan['view_socket'], plan['guest_files']['root.raw']['path']],\n"
        "    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,\n"
        ")\n"
        "for _ in range(100):\n"
        "    if pathlib.Path(plan['view_socket']).exists():\n"
        "        break\n"
        "    time.sleep(0.02)\n"
        "qticks = _ticks(qproc.pid)\n"
        "holders = {\n"
        "    'schema': 'vp.srf_vm_holders/v1', 'phase': 'born',\n"
        "    'attempt_id': plan['attempt_id'], 'incarnation': plan['incarnation'],\n"
        "    'boot_id': plan['boot_id'], 'scope': plan['scope'],\n"
        "    'entry_pid': os.getpid(), 'entry_start_ticks': _ticks(os.getpid()),\n"
        "    'qemu_pid': qproc.pid, 'qemu_start_ticks': qticks,\n"
        "    'writable_disk': plan['writable_disk'], 'qemu_binary': plan['qemu'], 'guest_files': plan['guest_files'],\n"
        "}\n"
        "pathlib.Path(plan['holders_path']).write_text(json.dumps(holders), encoding='utf-8')\n"
        "os.chmod(plan['holders_path'], 0o600)\n"
        "post_out = {**pre_out, 'spawn_in_progress': False, 'spawned': True, 'reason': 'spawned', 'qemu_pid': qproc.pid, 'qemu_start_ticks': qticks}\n"
        "post_out['gate_hmac'] = _seal(sg['gate_hmac_key'], post_out)\n"
        "pathlib.Path(sg['outcome_path']).write_text(json.dumps(post_out), encoding='utf-8')\n"
        "os.chmod(sg['outcome_path'], 0o600)\n"
        "stopping = False\n"
        "def _on_term(*_):\n"
        "    global stopping\n"
        "    stopping = True\n"
        "signal.signal(signal.SIGTERM, _on_term)\n"
        "while not stopping and qproc.poll() is None:\n"
        "    time.sleep(0.05)\n"
        "if qproc.poll() is None:\n"
        "    qproc.terminate()\n"
        "rc = qproc.wait(timeout=5)\n"
        "vm_exit = {\n"
        "    'schema': 'vp.srf_vm_exit/v1',\n"
        "    'attempt_id': plan['attempt_id'], 'incarnation': plan['incarnation'],\n"
        "    'qemu_pid': qproc.pid, 'qemu_start_ticks': qticks,\n"
        "    'observed': True,\n"
        "    'exit_code': rc if rc >= 0 else None,\n"
        "    'term_signal': (-rc) if rc < 0 else None,\n"
        "}\n"
        "pathlib.Path(plan['exit_path']).write_text(json.dumps(vm_exit), encoding='utf-8')\n"
        "os.chmod(plan['exit_path'], 0o600)\n",
        encoding="utf-8",
    )
    os.chmod(entry_script, 0o755)

    admin_script = closure_dir / "bin/srf-identity-admin"
    admin_script.write_text(
        f"#!{py_bin}\n"
        "import json, os, pathlib, sys\n"
        "args = sys.argv[1:]\n"
        "if args and args[0] in ('create', 'show'):\n"
        "    idx = args.index('--id')\n"
        "    ident = args[idx + 1]\n"
        "    store = pathlib.Path(os.environ['SRF_IDENTITY_STORE_ROOT'])\n"
        "    prof = store / 'profiles' / ident\n"
        "    prof.mkdir(parents=True, mode=0o700, exist_ok=True)\n"
        "    print(json.dumps({'profile_id': ident, 'browser': 'program', 'payload_dir': str(prof)}))\n"
        "    raise SystemExit(0)\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )
    os.chmod(admin_script, 0o755)

    surf_script = closure_dir / "bin/srf-identity-surface"
    surf_script.write_text(
        f"#!{py_bin}\n"
        "import hashlib, json, os, pathlib, signal, struct, subprocess, sys, time, zlib\n"
        f"STATE_ROOT = pathlib.Path({str(guest_state_root)!r})\n"
        "args = sys.argv[1:]\n"
        "cmd = args[0]\n"
        "def opt(flag, default=None):\n"
        "    return args[args.index(flag) + 1] if flag in args else default\n"
        "def make_rgb_png(w, h, r, g, b):\n"
        "    raw = (b'\\x00' + bytes([r, g, b]) * w) * h\n"
        "    def chunk(tag, data):\n"
        "        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)\n"
        "    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)\n"
        "    return b'\\x89PNG\\r\\n\\x1a\\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')\n"
        "sdir = pathlib.Path(opt('--state-dir'))\n"
        "if cmd == 'start':\n"
        "    plan_path = sdir / 'direct-vm-plan.json'\n"
        "    plan = json.loads(plan_path.read_text(encoding='utf-8'))\n"
        "    cname = plan['capsule_name']\n"
        "    run_id = cname\n"
        "    pathlib.Path(plan['runtime_dir']).mkdir(parents=True, mode=0o700, exist_ok=True)\n"
        "    eproc = subprocess.Popen(\n"
        "        [plan['entry_binary']['path'], str(plan_path)],\n"
        "        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,\n"
        "        start_new_session=True,\n"
        "    )\n"
        "    for _ in range(150):\n"
        "        if pathlib.Path(plan['holders_path']).is_file():\n"
        "            break\n"
        "        time.sleep(0.02)\n"
        "    ram_root = pathlib.Path('/dev/shm/vqa-ramws/opensuperficies/os-cu-0')\n"
        "    frames_dir = ram_root / run_id / 'frames' / 'w1'\n"
        "    for anc in (ram_root.parents[1], ram_root.parents[0], ram_root, ram_root / run_id, ram_root / run_id / 'frames', frames_dir):\n"
        "        anc.mkdir(mode=0o700, exist_ok=True)\n"
        "    rgb = b'\\x20\\x40\\x60' * (64 * 64)\n"
        "    f1 = frames_dir / 'f000001.png'\n"
        "    f1.write_bytes(make_rgb_png(64, 64, 0x20, 0x40, 0x60))\n"
        "    os.chmod(f1, 0o600)\n"
        "    meta = {\n"
        "        'container': cname, 'run_id': run_id, 'entry_pid': eproc.pid,\n"
        "        'holders_path': plan['holders_path'], 'exit_path': plan['exit_path'],\n"
        "        'frames_dir': str(frames_dir), 'frame_sha': hashlib.sha256(rgb).hexdigest(),\n"
        "        'seq': 0, 'inputs': [],\n"
        "    }\n"
        "    (STATE_ROOT / f'{cname}.json').write_text(json.dumps(meta), encoding='utf-8')\n"
        "    print(json.dumps({\n"
        "        'kind': 'vm', 'container': cname, 'run_id': run_id,\n"
        "        'windows': [{'id': 'w1', 'x': 0, 'y': 0, 'w': 64, 'h': 64, 'title': 'notepad-vm', 'url': ''}],\n"
        "    }))\n"
        "    raise SystemExit(0)\n"
        "cname = opt('--container', 'default')\n"
        "meta_p = STATE_ROOT / f'{cname}.json'\n"
        "if cmd == 'frame':\n"
        "    win = opt('--window', 'w1')\n"
        "    meta = json.loads(meta_p.read_text(encoding='utf-8'))\n"
        "    seq = int(meta.get('seq', 0)) + 1\n"
        "    meta['seq'] = seq\n"
        "    meta_p.write_text(json.dumps(meta), encoding='utf-8')\n"
        "    fpath = pathlib.Path(meta['frames_dir']) / f'f{seq:06d}.png'\n"
        "    if not fpath.exists():\n"
        "        fpath.write_bytes(make_rgb_png(64, 64, 0x20, 0x40, 0x60))\n"
        "        os.chmod(fpath, 0o600)\n"
        "    print(json.dumps({\n"
        "        'path': str(fpath), 'seq': seq, 'sha256_rgb24': meta['frame_sha'],\n"
        "        'width': 64, 'height': 64, 'capture_mono_ns': time.monotonic_ns(),\n"
        "        'generation': cname,\n"
        "        'window': {'id': win, 'x': 0, 'y': 0, 'w': 64, 'h': 64, 'title': 'notepad-vm', 'url': ''},\n"
        "    }))\n"
        "    raise SystemExit(0)\n"
        "if cmd == 'input':\n"
        "    win = opt('--window', 'w1')\n"
        "    in_kind = 'key' if '--key' in args else ('click' if '--click' in args else ('scroll' if '--scroll' in args else 'text'))\n"
        "    meta = json.loads(meta_p.read_text(encoding='utf-8'))\n"
        "    now_ns = time.monotonic_ns()\n"
        "    meta['inputs'].append({'argv': args, 'mono_ns': now_ns})\n"
        "    meta_p.write_text(json.dumps(meta), encoding='utf-8')\n"
        "    print(json.dumps({\n"
        "        'surface_id': win, 'kind': in_kind,\n"
        "        'input_mono_ns': now_ns, 'focus_verified': True, 'result': 'ok',\n"
        "    }))\n"
        "    raise SystemExit(0)\n"
        "if cmd == 'stop':\n"
        "    if meta_p.exists():\n"
        "        meta = json.loads(meta_p.read_text(encoding='utf-8'))\n"
        "        pid = int(meta['entry_pid'])\n"
        "        if pid > 1 and pid != os.getpid() and pid != os.getpgid(0):\n"
        "            try:\n"
        "                pfd = os.pidfd_open(pid, 0)\n"
        "                try:\n"
        "                    signal.pidfd_send_signal(pfd, signal.SIGTERM)\n"
        "                finally:\n"
        "                    os.close(pfd)\n"
        "            except OSError:\n"
        "                pass\n"
        "        for _ in range(100):\n"
        "            if pathlib.Path(meta['exit_path']).is_file() and not pathlib.Path(f'/proc/{pid}').exists():\n"
        "                break\n"
        "            time.sleep(0.02)\n"
        "        meta_p.unlink(missing_ok=True)\n"
        "    print(json.dumps({'stopped': cname, 'removed_verified': True}))\n"
        "    raise SystemExit(0)\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )
    os.chmod(surf_script, 0o755)

    ldr_file = closure_dir / "qemu/lib/ld-linux-aarch64.so.1"
    ldr_file.write_bytes(b"\x7fELF" + b"ld-linux")
    os.chmod(ldr_file, 0o755)
    rom_file = closure_dir / "qemu/share/qemu/efi-virtio.rom"
    rom_file.write_bytes(b"ROM")
    os.chmod(rom_file, 0o644)
    img_f = closure_dir / "guest/Image"
    img_f.write_bytes(b"KERNEL")
    os.chmod(img_f, 0o600)
    root_f = closure_dir / "guest/root.raw"
    root_f.write_bytes(b"ROOTFS")
    os.chmod(root_f, 0o600)
    k_sha = hash_bytes(img_f.read_bytes())
    r_sha = hash_bytes(root_f.read_bytes())
    man_f = closure_dir / "guest/MANIFEST.sha256"
    man_f.write_bytes(f"{k_sha}  Image\n{r_sha}  root.raw\n".encode("ascii"))
    os.chmod(man_f, 0o600)

    img_hex = "164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37"
    vm_image = f"sha256:{img_hex}"
    closure_doc = {
        "schema": qdl.CLOSURE_SCHEMA,
        "arch": "aarch64",
        "program_id": "notepad-vm",
        "image_name": qdl.IMAGE_NAME,
        "image_id": vm_image,
        "image_sha256": img_hex,
        "guest_digests": {"Image": k_sha, "root.raw": r_sha, "MANIFEST.sha256": hash_bytes(man_f.read_bytes())},
        "files": {
            "bin/srf-identity-admin": hash_bytes(admin_script.read_bytes()),
            "bin/srf-identity-surface": hash_bytes(surf_script.read_bytes()),
            "bin/srf-vm-entry": hash_bytes(entry_script.read_bytes()),
            "guest/Image": k_sha,
            "guest/MANIFEST.sha256": hash_bytes(man_f.read_bytes()),
            "guest/root.raw": r_sha,
            "qemu/bin/qemu-system-aarch64": hash_bytes(qemu_script.read_bytes()),
            "qemu/lib/ld-linux-aarch64.so.1": hash_bytes(ldr_file.read_bytes()),
            "qemu/share/qemu/efi-virtio.rom": hash_bytes(rom_file.read_bytes()),
        },
    }
    write_record(closure_dir / qdl.CLOSURE_MANIFEST_LEAF, closure_doc, replace=True)
    closure_raw_sha = hash_bytes((closure_dir / qdl.CLOSURE_MANIFEST_LEAF).read_bytes())

    # Docker binary refuses 100% of calls -> proves ZERO runtime Docker invocations when setup.json pins vm_closure!
    docker_script = bin_dir / "docker"
    docker_script.write_text(
        f"#!{py_bin}\n"
        "import sys\n"
        "sys.stderr.write(f'FORBIDDEN_DOCKER_INVOCATION: {sys.argv[1:]!r}\\n')\n"
        "raise SystemExit(97)\n",
        encoding="utf-8",
    )
    os.chmod(docker_script, 0o755)

    setup_path = ws / "setup.json"
    setup_doc = {
        "schema": "metaviewer-arm64-setup/v1",
        "source_commit": real_setup.get("source_commit", "05fa54989083e131b9257da301e9d50e0c910d75"),
        "source_root": real_setup["source_root"],
        "vm_image": vm_image,
        "vm_closure": {"path": str(closure_dir), "manifest_sha256": closure_raw_sha},
        "python": {"path": str(py_bin), "sha256": hash_bytes(py_bin.read_bytes())},
        "native": {
            "srf-identity-admin": {"path": str(admin_script), "sha256": hash_bytes(admin_script.read_bytes())},
            "srf-identity-surface": {"path": str(surf_script), "sha256": hash_bytes(surf_script.read_bytes())},
        },
    }
    setup_path.write_bytes(canonical(setup_doc) + b"\n")
    os.chmod(setup_path, 0o600)

    guardian_doc = decode(qdl.DEFAULT_GUARDIAN_PATH.read_bytes())
    guardian_limits = qdl.parse_desk_guardian(guardian_doc)
    guardian_jcs = digest(guardian_doc)
    guard_file = ws / "guardian.json"
    guard_file.write_text(json.dumps(guardian_doc, indent=2) + "\n", encoding="utf-8")
    os.chmod(guard_file, 0o600)

    runtime_root = ws / "runtime"
    runtime_root.mkdir(mode=0o700)
    subprocess.run(
        ["mount", "-t", "tmpfs", "-o", "size=32M,mode=1777", "tmpfs", "/dev/shm"],
        check=True,
    )
    shm_base = Path("/dev/shm")

    wrapper_adapter = ws / "prod_adapter_harness.py"
    wrapper_adapter.write_text(
        "from pathlib import Path\n"
        "import qemu_desk_launch as _qdl\n"
        "def _make_env():\n"
        "    return _qdl.LaunchEnv(\n"
        f"        setup_path=Path({str(setup_path)!r}),\n"
        f"        docker_path=Path({str(docker_script)!r}),\n"
        f"        core_bin_path=Path({str(core_bin)!r}),\n"
        f"        daemon_adapter_bin_path=Path({str(adap_bin)!r}),\n"
        f"        cgroup_root=Path({str(desks_cg)!r}),\n"
        f"        runtime_root=Path({str(runtime_root)!r}),\n"
        f"        shm_base=Path({str(shm_base)!r}),\n"
        "        allow_synthetic_cgroup_for_tests=False,\n"
        "    )\n"
        "def bind_owner(config, policy_limits=None, *, config_path=None, recovery=None, retry=None):\n"
        "    return _qdl.bind_owner(config, policy_limits, config_path=config_path, recovery=recovery, retry=retry, env=_make_env())\n"
        "def validate_before_admission(profile, config, policy_limits, *, recovery=None):\n"
        "    return _qdl.validate_before_admission(profile, config, policy_limits, env=_make_env(), recovery=recovery)\n"
        "def recover_custody_inventory(grant, claim, attempt_dir):\n"
        "    return _qdl.recover_custody_inventory(grant, claim, attempt_dir, env=_make_env())\n"
        "def launch(grant, claim, attempt_dir, *, intent_receipt=None):\n"
        f"    if Path({str(ws / 'crash-begin.flag')!r}).exists():\n"
        "        raise OSError('crash_after_begin')\n"
        "    return _qdl.launch(grant, claim, attempt_dir, intent_receipt=intent_receipt, env=_make_env())\n"
        "def observe_live(inventory, attempt_dir):\n"
        "    return _qdl.observe_live(inventory, attempt_dir, env=_make_env())\n"
        "def stop(inventory, attempt_dir):\n"
        "    return _qdl.stop(inventory, attempt_dir, env=_make_env())\n"
        "def observe(inventory, attempt_dir):\n"
        "    return _qdl.observe(inventory, attempt_dir, env=_make_env())\n"
        "def dispatch(inventory, attempt_dir, incarnation, expires_mono_ns, *, based_on_frame=None):\n"
        "    return _qdl.dispatch(inventory, attempt_dir, incarnation, expires_mono_ns, based_on_frame=based_on_frame, env=_make_env())\n"
        "def activate_desk_incarnation(inventory, attempt_dir, *, launch_receipt=None):\n"
        "    return _qdl.activate_desk_incarnation(inventory, attempt_dir, launch_receipt=launch_receipt, env=_make_env())\n"
        "def observe_touches(inventory, attempt_dir, stage):\n"
        "    return _qdl.observe_touches(inventory, attempt_dir, stage, env=_make_env())\n",
        encoding="utf-8",
    )

    harness_env = qdl.LaunchEnv(
        setup_path=setup_path,
        docker_path=docker_script,
        core_bin_path=core_bin,
        daemon_adapter_bin_path=adap_bin,
        cgroup_root=desks_cg,
        runtime_root=runtime_root,
        shm_base=shm_base,
        allow_synthetic_cgroup_for_tests=False,
    )

    td = tools_desk.QemuDesk()
    td.setUp()
    try:
        fx = td.fx
        fx.boot = BOOT_ID.read_text(encoding="ascii").strip()
        fx.proc = Path("/proc")
        fx.cgroups = desks_cg
        fx.runtime = runtime_root
        td.policy = guardian_limits
        enrolled = qualification.measure_profile(docker_path=docker_script, go_path=docker_script)["candidate_profile"]
        wire.VALIDATORS["capsule_profile"].validate(enrolled)
        pin = wire.digest(enrolled)
        assert pin == preflight.DESK_PROFILE_SHA256, (pin, preflight.DESK_PROFILE_SHA256)
        td.profile = enrolled
        td.pin = pin
        fx.config["cgroup_root"] = str(desks_cg)
        fx.config["runtime_root"] = str(runtime_root)
        fx.config["profiles"] = {
            pin: {
                **fx.pins(enrolled),
                "guardian_path": str(guard_file),
                "guardian_sha256": guardian_jcs,
                "outer_scope_cap_bytes": guardian_limits["memory_max"],
            }
        }
        demand = dict.fromkeys(tools_desk.scale.DIMENSIONS, 0)
        demand.update(cpu_slots=16, disk_bytes=1024 ** 3, disk_inodes=4, pids=256, seat_slots=1)
        td.slot = tools_desk.scale.Slot("desk-one", "xpra", pin, demand)
        fx.now = time.monotonic_ns()
        fx.config["grant_ttl_ns"] = 120_000_000_000
        fx.config["accepted_grant_ttl_ns"] = [120_000_000_000]
        td.headroom = replace(td.headroom, boot_id=fx.boot, sampled_mono_ns=fx.now)
        fx.service = fx.make_service()
        _orig_execute = fx.service.execute

        def _synced_execute(*a, **kw):
            fx.now = max(fx.now, time.monotonic_ns())
            return _orig_execute(*a, **kw)

        fx.service.execute = _synced_execute
        _orig_release = fx.service.release

        def _synced_release(*a, **kw):
            fx.now = max(fx.now, time.monotonic_ns())
            return _orig_release(*a, **kw)

        fx.service.release = _synced_release
        fx.service.custody.desk_fence = td.fence
        fx.service.witnesses[td.peer.owner] = fx.service.witnesses[tools_desk.OWNER]
        fx.service.desk_capacity = tools_desk.scale.DeskCapacity(
            [td.slot],
            lambda: replace(td.headroom, sampled_mono_ns=fx.now),
            5,
            {pin: guardian_limits},
            guardian_digests={pin: guardian_jcs},
            read_guardian=lambda pins: (guardian_limits, wire.digest(decode(Path(pins["guardian_path"]).read_bytes()))),
        )

        foreign_proc = subprocess.Popen(
            [str(py_bin), "-I", "-B", "-c", "import time\ntime.sleep(120)\n"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            journal = ws / "journal"
            journal.mkdir(mode=0o700)
            ledger = ws / "LIVE_LINES.jsonl"
            ledger.touch()
            prof_file = ws / "profile.json"
            write_record(prof_file, enrolled)

            owner_cfg = ws / "owner.json"
            write_record(owner_cfg, {
                "mode": "TOOLS_SOCKET",
                "host_id": fx.config["host_id"],
                "socket_path": str(fx.endpoint),
                "contract_root": str(wire.SCHEMA_ROOT),
                "journal_root": str(journal),
                "live_lines": str(ledger),
                "cgroup_root": str(desks_cg),
                "runtime_root": str(runtime_root),
                "evidence_root": str(fx.evidence),
                "proc_root": "/proc",
                "verify_runtime_pins": False,
                "tools_signer": {"iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1], "key_path": str(fx.private_keys["tools"][1])},
                "main_signer": {"iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1], "key_path": str(fx.private_keys["main"][0])},
                "profile": {"path": str(prof_file), "sha256": pin},
                "guardian": {"path": str(guard_file), "sha256": guardian_jcs, "digest_mode": "jcs-sha256"},
                "adapter": {"path": str(wrapper_adapter), "sha256": hash_bytes(wrapper_adapter.read_bytes())},
            })

            # Inside unshare -U, systemd DBus rejects userns peers; bind active_invocation to host_inv_id while keeping preflight pins unpatched!
            preflight.active_invocation = lambda: (host_inv_id, 1)
            with ledger.open("a", encoding="utf-8") as lf:
                lf.write(json.dumps({
                    "front": "Tools", "what": "fcbootl-next", "event": "READY",
                    "socket": str(fx.endpoint), "unit": preflight.UNIT.removesuffix(".service"),
                    "revision": preflight.TOOLS_REVISION, "invocation_id": host_inv_id,
                    "desk": True, "profiles": [preflight.DESK_PROFILE_SHA256, pin],
                }) + "\n")

            def run_driver(run_id, mode):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    rc = driver.main(["--inside-owner", "--config", str(owner_cfg), "--run-id", run_id, mode, "--live-lines", str(ledger)])
                return rc, json.loads(out.getvalue()), err.getvalue()

            with td.server():
                run1 = "1" * 32
                rc_open, opened, err_s = run_driver(run1, "--open")
                if rc_open:
                    evidence = qdl.read_custodian_startup_evidence(journal / f"desk-{run1}")
                    print("[HARNESS_CUSTODIAN_STARTUP] " + json.dumps(evidence, sort_keys=True),
                          file=sys.__stderr__, flush=True)
                assert rc_open == 0, f"open failed: {opened} {err_s}"
                att1 = journal / f"desk-{run1}"
                launch_doc = read_record(att1 / "launch.json")
                intent_doc = read_record(att1 / "launch-intent.json")
                assert intent_doc["intent_receipt"]["schema"] == "vp.desk_launch_intent_receipt/v1"
                assert launch_doc["launch_receipt"]["schema"] == "vp.desk_launch_receipt/v1"

                inv1 = launch_doc["inventory"]
                attempt_id1 = inv1["claim"]["attempt_id"]
                scope1 = Path(inv1["scope"]["path"])
                rt1 = runtime_root / attempt_id1
                assert qdl._fs_magic(scope1) == qdl.CGROUP2_SUPER_MAGIC

                # Verify QEMU runtime PID is inside attempt.scope and holds private.qcow2 + guest/root.raw (dev, ino)!
                cust_doc = read_record(att1 / "desk-custody.json")
                runtime_members = [m for m in inv1["members"] if m["role"] == "runtime"]
                assert len(runtime_members) == 1
                qemu_pid1 = runtime_members[0]["pid"]
                scoped_pids1 = {int(x) for x in (scope1 / "cgroup.procs").read_text(encoding="ascii").split() if x.isdigit()}
                assert qemu_pid1 in scoped_pids1
                ok_bind, bind_err = qdl._verify_qemu_process_bindings(
                    Path("/proc"),
                    qemu_pid1,
                    cust_doc["overlay"],
                    cust_doc["vm_holders"]["qemu_binary"],
                    cust_doc["vm_holders"]["guest_files"],
                )
                assert ok_bind, bind_err

                qcow_path = rt1 / inv1["overlay_path"]
                q_chk = subprocess.run(
                    ["/usr/bin/qemu-img", "check", "-f", "qcow2", str(qcow_path)],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
                )
                assert q_chk.returncode == 0, f"qemu-img check failed: {q_chk.stderr} {q_chk.stdout}"

                # Native xpra 'P'-framed bencoded hello + disconnect across relay!
                assert qdl.probe_xpra_socket(
                    rt1 / "xpra.sock",
                    probe_token=cust_doc["probe_token"],
                    expected_peer_pid=cust_doc["vm_holders"]["relay_pid"],
                    timeout_s=3.0,
                )

                mod = driver.load_desk_adapter(read_record(owner_cfg)["adapter"])
                mod.bind_owner(read_record(owner_cfg), guardian_limits)
                cap_meta = next(guest_state_root.glob("*.json"))
                assert len(json.loads(cap_meta.read_text(encoding="utf-8"))["inputs"]) == 0

                d_live = mod.dispatch(inv1, att1, inv1["incarnation"], opened["expires_mono_ns"])
                assert d_live["dispatches"] == 1 and d_live["code"] is None, d_live
                assert len(json.loads(cap_meta.read_text(encoding="utf-8"))["inputs"]) == 1

                d_exp = mod.dispatch(inv1, att1, inv1["incarnation"], "1")
                assert d_exp == {"dispatches": 0, "undelivered": True, "code": "DESK_EXPIRED"}, d_exp
                d_rep = mod.dispatch(inv1, att1, inv1["incarnation"] + "-other", opened["expires_mono_ns"])
                assert d_rep == {"dispatches": 0, "undelivered": True, "code": "DESK_REPLACED"}, d_rep
                d_stale = mod.dispatch(
                    inv1, att1, inv1["incarnation"], opened["expires_mono_ns"],
                    based_on_frame={"sha256": "0" * 64, "generation": 999},
                )
                assert d_stale["dispatches"] == 0, d_stale
                assert len(json.loads(cap_meta.read_text(encoding="utf-8"))["inputs"]) == 1

                t_live = mod.observe_touches(inv1, att1, "live")
                assert t_live["operator_touches"] == 0 and t_live["sampled_through_retirement"] is False

                cap_info = cust_doc["capsule"]
                ui_s, ui_r, u_seq = qdl._core_connect_role(
                    cap_info["core_socket_path"], cap_info["core_session_id"],
                    cap_info["core_regs"]["ui"], cap_info["core_regs"]["core"], timeout_s=3.0,
                )
                try:
                    qdl._core_send_envelope(
                        ui_s, cap_info["core_session_id"],
                        cap_info["core_regs"]["ui"]["endpoint"], cap_info["core_regs"]["core"]["endpoint"],
                        u_seq,
                        {
                            "schema": "ui_intent/v0.2",
                            "request_id": "take-1",
                            "op": "take_control",
                            "params": {"surface_id": cap_info["surface_id"]},
                        },
                    )
                    ui_r.readline(65536)
                finally:
                    ui_r.close()
                    ui_s.close()

                d_revoked = mod.dispatch(inv1, att1, inv1["incarnation"], opened["expires_mono_ns"])
                assert d_revoked["dispatches"] == 0, f"expected 0 dispatches after take_control, got {d_revoked}"
                assert len(json.loads(cap_meta.read_text(encoding="utf-8"))["inputs"]) == 1
                t_touched = mod.observe_touches(inv1, att1, "live")
                assert t_touched["operator_touches"] >= 1, t_touched

                descendant_pid = int(
                    subprocess.check_output(
                        [
                            str(py_bin), "-I", "-B", "-c",
                            "import os, sys, time\np = os.fork()\nif p > 0:\n sys.stdout.write(f'{p}\\n'); sys.stdout.flush(); os._exit(0)\nos.setsid()\ndn = os.open(os.devnull, os.O_RDWR)\nos.dup2(dn, 1); os.dup2(dn, 2); os.close(dn)\ntime.sleep(120)\n",
                        ],
                        stdin=subprocess.DEVNULL, text=True, timeout=5,
                    ).strip()
                )
                (scope1 / "cgroup.procs").write_text(f"{descendant_pid}\n", encoding="ascii")

                stop_sub = subprocess.run(
                    [
                        str(py_bin), "-B", str(Path(driver.__file__).resolve()),
                        "--inside-owner", "--config", str(owner_cfg), "--run-id", run1,
                        "--stop", "--live-lines", str(ledger),
                    ],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    env={
                        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                        "PYTHONPATH": os.pathsep.join(sys.path),
                    },
                    timeout=30, check=False,
                )
                assert stop_sub.returncode == 0, f"subprocess stop failed: {stop_sub.stderr} {stop_sub.stdout}"
                stopped1 = json.loads(stop_sub.stdout)
                assert stopped1["outcome"] == "stopped" and stopped1["release_basis"] == "reaped"
                assert (att1 / "scope-populated-zero.json").is_file()
                assert read_record(att1 / "scope-populated-zero.json")["populated"] == 0
                assert fx.total_charge() == 0
                assert not scope1.exists() and not rt1.exists()
                for _ in range(50):
                    if not Path(f"/proc/{descendant_pid}").exists():
                        break
                    time.sleep(0.02)
                assert not Path(f"/proc/{descendant_pid}").exists(), "descendant must be reaped"
                assert foreign_proc.poll() is None, "foreign desk process must survive retirement"

                # === Case 2: Interrupted launch after begin_desk_launch BEFORE custodian birth -> fenced under spawn-gate.lock + late exec refused ===
                run2 = "2" * 32
                crash_begin_flag = ws / "crash-begin.flag"
                crash_begin_flag.write_text("1", encoding="ascii")
                try:
                    rc_open2, body_open2, err_open2 = run_driver(run2, "--open")
                finally:
                    crash_begin_flag.unlink(missing_ok=True)
                assert rc_open2 != 0 and body_open2["code"] == "DESK_LAUNCH_FAILED" and err_open2 == "", f"{body_open2} {err_open2}"
                att2 = journal / f"desk-{run2}"
                assert (att2 / "launch-intent.json").exists() and not (att2 / "launch.json").exists()

                rc_stop2, stopped2, err2 = run_driver(run2, "--stop")
                assert rc_stop2 == 0 and stopped2["release_basis"] == "never_started", f"{stopped2} {err2}"
                assert (att2 / "desk-never-spawned.json").is_file()
                assert read_record(att2 / "desk-never-spawned.json")["gate_closed"] is True
                assert fx.total_charge() == 0

                grant2 = read_record(att2 / "grant.json")
                claim2 = read_record(att2 / "claim.json")
                try:
                    mod.launch(grant2, claim2, att2, intent_receipt=read_record(att2 / "launch-intent.json")["intent_receipt"])
                except qdl.LaunchRefusal as late_err:
                    assert late_err.reply["code"] == "DESK_STOP_REQUESTED"
                else:
                    raise AssertionError("late launch after stop must be refused")

                # === Case 3: Crash AFTER Custodian ready (via non-directory evidence_root, zero function patching) -> resume adopts exact same QEMU & Custodian ===
                run3 = "3" * 32
                ev_bak = fx.evidence.with_name("evidence.bak")
                fx.evidence.rename(ev_bak)
                fx.evidence.write_bytes(b"not-a-dir")
                try:
                    rc_crash3, body_crash3, err_crash3 = run_driver(run3, "--open")
                finally:
                    fx.evidence.unlink(missing_ok=True)
                    ev_bak.rename(fx.evidence)
                assert rc_crash3 != 0 and body_crash3["code"] in ("DESK_LAUNCH_FAILED", "DESK_CUSTODY_UNPROVED") and err_crash3 == "", f"{body_crash3} {err_crash3}"

                att3 = journal / f"desk-{run3}"
                assert (att3 / "desk-custody.json").exists() and not (att3 / "launch.json").exists()
                cust_pid_before = read_record(att3 / "desk-custody.json")["custodian"]["pid"]
                qemu_pid_before = read_record(att3 / "desk-custody.json")["vm_holders"]["qemu_pid"]

                rc_open3, opened3, err3 = run_driver(run3, "--open")
                assert rc_open3 == 0 and opened3["outcome"] == "opened", f"{opened3} {err3}"
                cust_pid_after = read_record(att3 / "desk-custody.json")["custodian"]["pid"]
                qemu_pid_after = read_record(att3 / "desk-custody.json")["vm_holders"]["qemu_pid"]
                assert cust_pid_after == cust_pid_before and qemu_pid_after == qemu_pid_before

                inv3 = read_record(att3 / "launch.json")["inventory"]
                tl3, prob_l3 = gate.sample_touch_observer(mod, inv3, att3, "live")
                assert prob_l3 is None and tl3["operator_touches"] == 0, f"{prob_l3} {tl3}"
                rc_stop3, stopped3, err_stop3 = run_driver(run3, "--stop")
                assert rc_stop3 == 0 and stopped3["release_basis"] == "reaped", f"{rc_stop3} {stopped3} {err_stop3}"
                tr3, prob_r3 = gate.sample_touch_observer(mod, inv3, att3, "retired")
                assert prob_r3 is None and tr3["operator_touches"] == 0 and tr3["sampled_through_retirement"] is True, f"{prob_r3} {tr3}"
                assert fx.total_charge() == 0
                assert foreign_proc.poll() is None

                # === Case 4 (CRITICAL 1): Custodian birthing crash BEFORE spawn-gate-outcome.json / vm-holders.json -> reaps scope and holds charge as DESK_CUSTODY_UNPROVED! ===
                run4 = "4" * 32
                crash_entry_flag = ws / "crash-entry-before-gate.flag"
                crash_entry_flag.write_text("1", encoding="ascii")
                try:
                    rc_open4, body_open4, _ = run_driver(run4, "--open")
                finally:
                    crash_entry_flag.unlink(missing_ok=True)
                assert rc_open4 != 0, body_open4
                att4 = journal / f"desk-{run4}"
                assert not (att4 / "desk-never-spawned.json").exists(), "Absence of birth records must NEVER write desk-never-spawned.json!"
                rc_stop4, stopped4, _ = run_driver(run4, "--stop")
                assert rc_stop4 != 0 and stopped4["code"] == "DESK_CUSTODY_UNPROVED", stopped4
                assert not (att4 / "desk-never-spawned.json").exists()
                assert (att4 / "scope-populated-zero.json").is_file()
                assert read_record(att4 / "scope-populated-zero.json")["populated"] == 0
                assert fx.total_charge() > 0, "Incomplete birth evidence must hold RAM reservation!"

                print(json.dumps({
                    "ok": True,
                    "qcow2_verified": True,
                    "xpra_native_bencode": True,
                    "core_live_dispatches": 1,
                    "core_revoked_dispatches": 0,
                    "descendant_reaped": True,
                    "foreign_alive": foreign_proc.poll() is None,
                    "crash_recovery_adopted_pid": qemu_pid_after,
                }))
        finally:
            if foreign_proc.poll() is None and foreign_proc.pid > 1 and foreign_proc.pid != os.getpid() and foreign_proc.pid != os.getpgid(0):
                pfd = os.pidfd_open(foreign_proc.pid, 0)
                try:
                    signal.pidfd_send_signal(pfd, signal.SIGKILL)
                finally:
                    os.close(pfd)
                foreign_proc.wait(timeout=5)
    finally:
        for _sc in list(desks_cg.glob("*.scope")):
            try:
                if (_sc / "cgroup.kill").exists():
                    (_sc / "cgroup.kill").write_text("1\n", encoding="ascii")
                time.sleep(0.05)
                _sc.rmdir()
            except OSError:
                pass
        td.doCleanups()
"""


REAL_DIRECT_QEMU_VM_HARNESS = r"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket as _sock
import subprocess
import sys
import tempfile
import threading
import time

headless_dir, tools_dir, repo_root, desks_cgroup_dir, tools_archive_dir = sys.argv[1:6]
for entry in (
    tools_archive_dir,
    str(Path(tools_archive_dir) / "tests"),
    headless_dir,
    tools_dir,
    os.environ.get("VP_PYDEPS"),
):
    if entry and os.path.isdir(entry) and entry not in sys.path:
        sys.path.insert(0, entry)

import test_vp_qemu_desk as tools_desk
from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
from tools import vp_fc_wire as wire

import b5_desk_driver as driver
import b5_desk_preflight as preflight
import b5_desk_public as public
from fc_boot import BOOT_ID, canonical, decode, digest, hash_bytes, write_record
from fc_boot_owner import private_read, read_record
import qemu_desk_launch as qdl
import b5_qualification as qualification


# Refusal reasons may embed paths, PIDs or error text, so only these exact strings and the
# bounded captures below are reported; anything else is reduced to a digest.
STEP4_REASONS = {
    "Direct VM did not expose the guest-to-host xpra socket.": "guest xpra socket missing",
    "Scoped xpra relay helper did not become ready.": "xpra relay readiness timed out",
    "Native xpra hello/disconnect probe across guest bridge failed.": "xpra relay probe failed",
    "Unaccounted or missing scoped tasks at publication.": "scope membership mismatch at publication",
    "Custodian exited prematurely before readiness.": "custodian exited before readiness",
    "Custodian did not publish a verified ready custody record.": "custody readiness unproved",
    "The Tools next service has no verifiable active invocation.": "tools invocation unverified",
    "LIVE_LINES has no desk READY for the active Tools invocation and registered profile.": "desk READY record absent",
    "The Tools invocation or socket changed during preflight.": "tools invocation changed during preflight",
    "The Tools next socket is unavailable.": "tools socket unavailable",
    "VM custodian refused startup.": "vm custodian refused startup",
    "Timed out waiting for VM surface creation.": "vm surface creation timed out",
}
STEP4_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,47}")
STEP4_BOUNDARY = re.compile(
    r"Redacted driver open boundary failure \(([A-Za-z]{1,40})\); verify owner and custody evidence\."
)
STEP4_LIVE_PREFIX = "Independent live inventory failed before publication: "
STEP4_DETAIL = re.compile(r"[a-z][a-z0-9_]{0,63}")
STEP4_NATIVE = re.compile(
    r"Core refused VM startup \(native exit status 4, stage ([a-z_]{1,32})\)\."
)


def step4_reply_summary(reply):
    raw_code = reply.get("code")
    code = raw_code if isinstance(raw_code, str) and STEP4_CODE.fullmatch(raw_code) else None
    if code is None and raw_code is None and reply.get("outcome") == "opened":
        code = "OPENED"
    raw_reason = reply.get("reason")
    safe_reason = raw_reason if isinstance(raw_reason, str) and len(raw_reason) <= 240 else ""
    boundary = STEP4_BOUNDARY.fullmatch(safe_reason)
    native = STEP4_NATIVE.fullmatch(safe_reason)
    reason = f"open boundary failure ({boundary[1]})" if boundary else STEP4_REASONS.get(safe_reason)
    if reason is None and native:
        reason = f"core refused vm startup (stage {native[1]})"
    if reason is None and safe_reason.startswith(STEP4_LIVE_PREFIX):
        detail = STEP4_DETAIL.match(safe_reason.removeprefix(STEP4_LIVE_PREFIX))
        reason = detail[0] if detail else None
    if reason is None and isinstance(raw_reason, str):
        # A digest keeps an unlisted reason identifiable without printing it.
        reason = "redacted:sha256:" + hashlib.sha256(raw_reason.encode("utf-8")).hexdigest()[:12]
    return {"code": code or "UNLISTED", "reason": reason}


def step4_custody_state(attempt, *, adopted):
    state = {"ownership_state": None, "incarnation": None, "scope_populated": None}
    try:
        grant = decode(private_read(attempt / "grant.json", limit=32768))
        custody = decode(private_read(attempt / "desk-custody.json", limit=262144))
        attempt_id = grant["attempt_id"]
        boot_id = BOOT_ID.read_text(encoding="ascii").strip()
        if qdl._verify_custody_record(custody, expected_attempt_id=attempt_id, expected_boot_id=boot_id):
            phase = custody.get("phase")
            if phase in ("birthing", "ready", "aborted_unspawned", "reaped_exit_unobserved", "reaped_unproved"):
                state["ownership_state"] = "adopted" if adopted else phase
            # The incarnation embeds a secret token, so only its truncated digest is reported.
            value = custody.get("incarnation")
            if isinstance(value, str) and 0 < len(value) <= 128:
                state["incarnation"] = "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
            scope = custody["scope"]
            scope_path = desks_cg / f"{attempt_id}.scope"
            if qdl.LEAF_RE.fullmatch(attempt_id) and scope["path"] == str(scope_path):
                try:
                    fd = os.open(scope_path, qdl.DIRECTORY_FLAGS)
                except FileNotFoundError:
                    if qdl._verify_bound_populated_zero(attempt, custody):
                        state["scope_populated"] = 0
                    fd = -1
                try:
                    if fd >= 0:
                        info = os.fstat(fd)
                        if (str(info.st_dev), str(info.st_ino)) == (str(scope["device"]), str(scope["inode"])):
                            events = qdl._parse_cgroup_events(qdl._cg_read_bytes_at(fd, "cgroup.events", 4096))
                            if events and events["populated"] in (0, 1):
                                state["scope_populated"] = events["populated"]
                finally:
                    if fd >= 0:
                        os.close(fd)
    except Exception:
        pass  # An unreadable witness leaves its fields unknown; it never fails Step 4.
    return state


def step4_host_sample():
    # Load and headroom differ between focused and full runs, so each reply carries both.
    sample = {"load1": None, "mem_available_bytes": None}
    try:
        sample["load1"] = round(os.getloadavg()[0], 2)
        rows = re.findall(r"^MemAvailable:[ \t]+([0-9]+) kB$", Path("/proc/meminfo").read_text(encoding="ascii"), re.M)
        if len(rows) == 1:
            sample["mem_available_bytes"] = int(rows[0]) * 1024
    except Exception:
        pass
    return sample


def report_step4_reply(reply, attempt, rc, *, adopted=False, seconds=None):
    summary = {"rc": rc if isinstance(rc, int) else None, **step4_reply_summary(reply),
               **step4_custody_state(attempt, adopted=adopted), **step4_host_sample()}
    if isinstance(seconds, float):
        summary["open_seconds"] = round(seconds, 1)
    print("[HARNESS_STEP4] " + json.dumps(summary, sort_keys=True), file=sys.__stderr__, flush=True)
    return summary

desks_cg = Path(desks_cgroup_dir).resolve()
assert qdl._fs_magic(desks_cg) == qdl.CGROUP2_SUPER_MAGIC

# HIGH 3: Forbid 100% of runtime Docker and Go calls on an enrolled VM closure!
with tempfile.TemporaryDirectory(prefix="b5-realvm-") as tmp:
    ws = Path(tmp).resolve()
    os.chmod(ws, 0o700)
    shm_root = Path("/dev/shm")
    runtime_root = ws / "runtime"
    runtime_root.mkdir(mode=0o700)

    docker_guard = ws / "docker-guard"
    docker_guard.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "sys.stderr.write(f'FORBIDDEN_RUNTIME_DOCKER_CALL: {sys.argv[1:]!r}\\n')\n"
        "raise SystemExit(97)\n",
        encoding="utf-8",
    )
    os.chmod(docker_guard, 0o755)
    go_guard = ws / "go-guard"
    go_guard.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "sys.stderr.write(f'FORBIDDEN_RUNTIME_GO_CALL: {sys.argv[1:]!r}\\n')\n"
        "raise SystemExit(97)\n",
        encoding="utf-8",
    )
    os.chmod(go_guard, 0o755)

    measured = qualification.measure_profile(docker_path=docker_guard, go_path=go_guard)
    closure_root = Path(measured["closure_dir"]).resolve()
    closure_manifest_sha = measured["closure_manifest_sha256"]
    vm_image_id = measured["image_id"]

    real_setup = decode(qualification.qualification_setup_path().read_bytes())
    real_pkg_dir = Path(real_setup["package"]["app"]["path"]).resolve().parent
    real_core_bin = real_pkg_dir / "resources" / "bin" / "metaviewer-core"
    real_adap_bin = real_pkg_dir / "resources" / "bin" / "mv-daemon-adapter"

    setup_path = ws / "setup.json"
    setup_doc = {
        "schema": "metaviewer-arm64-setup/v1",
        "source_commit": real_setup.get("source_commit", "05fa54989083e131b9257da301e9d50e0c910d75"),
        "source_root": real_setup["source_root"],
        "vm_image": vm_image_id,
        "vm_closure": {"path": str(closure_root), "manifest_sha256": closure_manifest_sha},
        "python": real_setup["python"],
        "native": {
            "srf-identity-admin": {
                "path": str(closure_root / "bin/srf-identity-admin"),
                "sha256": hash_bytes((closure_root / "bin/srf-identity-admin").read_bytes()),
            },
            "srf-identity-surface": {
                "path": str(closure_root / "bin/srf-identity-surface"),
                "sha256": hash_bytes((closure_root / "bin/srf-identity-surface").read_bytes()),
            },
        },
        "package": real_setup["package"],
    }
    setup_path.write_bytes(canonical(setup_doc) + b"\n")
    os.chmod(setup_path, 0o600)

    guardian_doc = decode(qdl.DEFAULT_GUARDIAN_PATH.read_bytes())
    guardian_limits = qdl.parse_desk_guardian(guardian_doc)
    guardian_jcs = digest(guardian_doc)
    guard_file = ws / "guardian.json"
    guard_file.write_text(json.dumps(guardian_doc, indent=2) + "\n", encoding="utf-8")
    os.chmod(guard_file, 0o600)

    wrapper_adapter = ws / "direct_qemu_adapter.py"
    wrapper_adapter.write_text(
        "from pathlib import Path\n"
        "import qemu_desk_launch as _qdl\n"
        "from qemu_desk_launch import (_verify_custody_record, _resolve_logical_desk_id,\n"
        "    _desk_delivery_fence, _exclusive_file_lock)\n"
        "def _make_env():\n"
        "    return _qdl.LaunchEnv(\n"
        f"        setup_path=Path({str(setup_path)!r}),\n"
        f"        docker_path=Path({str(docker_guard)!r}),\n"
        f"        go_path=Path({str(go_guard)!r}),\n"
        f"        core_bin_path=Path({str(real_core_bin)!r}),\n"
        f"        daemon_adapter_bin_path=Path({str(real_adap_bin)!r}),\n"
        f"        cgroup_root=Path({str(desks_cg)!r}),\n"
        f"        runtime_root=Path({str(runtime_root)!r}),\n"
        f"        shm_base=Path({str(shm_root)!r}),\n"
        "        startup_timeout_s=120.0,\n"
        "        retire_timeout_s=35.0,\n"
        "        allow_synthetic_cgroup_for_tests=False,\n"
        "    )\n"
        "def bind_owner(config, policy_limits=None, *, config_path=None, recovery=None, retry=None):\n"
        "    return _qdl.bind_owner(config, policy_limits, config_path=config_path, recovery=recovery, retry=retry, env=_make_env())\n"
        "def validate_before_admission(profile, config, policy_limits, *, recovery=None):\n"
        "    return _qdl.validate_before_admission(profile, config, policy_limits, env=_make_env(), recovery=recovery)\n"
        "def recover_custody_inventory(grant, claim, attempt_dir):\n"
        "    return _qdl.recover_custody_inventory(grant, claim, attempt_dir, env=_make_env())\n"
        "def launch(grant, claim, attempt_dir, *, intent_receipt=None):\n"
        "    return _qdl.launch(grant, claim, attempt_dir, intent_receipt=intent_receipt, env=_make_env())\n"
        "def observe_live(inventory, attempt_dir):\n"
        "    return _qdl.observe_live(inventory, attempt_dir, env=_make_env())\n"
        "def stop(inventory, attempt_dir):\n"
        "    return _qdl.stop(inventory, attempt_dir, env=_make_env())\n"
        "def observe(inventory, attempt_dir):\n"
        "    return _qdl.observe(inventory, attempt_dir, env=_make_env())\n"
        "def dispatch(inventory, attempt_dir, incarnation, expires_mono_ns, **request):\n"
        "    return _qdl.dispatch(inventory, attempt_dir, incarnation, expires_mono_ns, env=_make_env(), **request)\n"
        "def activate_desk_incarnation(inventory, attempt_dir, *, launch_receipt=None):\n"
        "    return _qdl.activate_desk_incarnation(inventory, attempt_dir, launch_receipt=launch_receipt, env=_make_env())\n"
        "def observe_touches(inventory, attempt_dir, stage):\n"
        "    return _qdl.observe_touches(inventory, attempt_dir, stage, env=_make_env())\n",
        encoding="utf-8",
    )

    real_env = qdl.LaunchEnv(
        setup_path=setup_path,
        docker_path=docker_guard,
        go_path=go_guard,
        core_bin_path=real_core_bin,
        daemon_adapter_bin_path=real_adap_bin,
        cgroup_root=desks_cg,
        runtime_root=runtime_root,
        shm_base=shm_root,
        startup_timeout_s=120.0,
        retire_timeout_s=35.0,
        allow_synthetic_cgroup_for_tests=False,
    )

    td = tools_desk.QemuDesk()
    td.setUp()
    try:
        fx = td.fx
        fx.boot = BOOT_ID.read_text(encoding="ascii").strip()
        fx.proc = Path("/proc")
        fx.cgroups = desks_cg
        fx.runtime = runtime_root
        td.policy = guardian_limits

        base_prof = decode(qdl.DEFAULT_PROFILE_PATH.read_bytes())
        with qdl.resolve_launch_spec(base_prof, guardian_limits=guardian_limits, verify_profile_pins=False, env=real_env) as spec:
            enrolled = {
                **base_prof,
                "guardian_policy_sha256": guardian_jcs,
                "image": {
                    **base_prof["image"],
                    "image_sha256": spec.image_sha256,
                    "runtime_sha256": spec.runtime_sha256,
                    "config_sha256": spec.config_sha256,
                },
            }
        wire.VALIDATORS["capsule_profile"].validate(enrolled)
        pin = wire.digest(enrolled)
        td.profile = enrolled
        td.pin = pin
        fx.config["cgroup_root"] = str(desks_cg)
        fx.config["runtime_root"] = str(runtime_root)
        fx.config["profiles"] = {
            pin: {
                **fx.pins(enrolled),
                "guardian_path": str(guard_file),
                "guardian_sha256": guardian_jcs,
                "outer_scope_cap_bytes": guardian_limits["memory_max"],
            }
        }
        demand = dict.fromkeys(tools_desk.scale.DIMENSIONS, 0)
        demand.update(cpu_slots=16, disk_bytes=1024 ** 3, disk_inodes=4, pids=256, seat_slots=1)
        td.slot = tools_desk.scale.Slot("desk-real", "xpra", pin, demand)
        slot2 = tools_desk.scale.Slot("desk-real-2", "xpra", pin, demand)
        fx.now = time.monotonic_ns()
        fx.config["grant_ttl_ns"] = 180_000_000_000
        fx.config["accepted_grant_ttl_ns"] = [180_000_000_000, 18_000_000_000, 28_000_000_000]
        td.headroom = replace(td.headroom, boot_id=fx.boot, sampled_mono_ns=fx.now, vision_slots=2)
        fx.service = fx.make_service()

        orig_execute = fx.service.execute

        def _synced_execute(*a, **kw):
            fx.now = max(fx.now, time.monotonic_ns())
            return orig_execute(*a, **kw)

        fx.service.execute = _synced_execute
        orig_release = fx.service.release

        def _synced_release(*a, **kw):
            fx.now = max(fx.now, time.monotonic_ns())
            return orig_release(*a, **kw)

        fx.service.release = _synced_release
        fx.service.custody.desk_fence = td.fence
        fx.service.witnesses[td.peer.owner] = fx.service.witnesses[tools_desk.OWNER]
        fx.service.desk_capacity = tools_desk.scale.DeskCapacity(
            [td.slot, slot2],
            lambda: replace(td.headroom, sampled_mono_ns=fx.now),
            5,
            {pin: guardian_limits},
            guardian_digests={pin: guardian_jcs},
            read_guardian=lambda pins: (guardian_limits, wire.digest(decode(Path(pins["guardian_path"]).read_bytes()))),
        )

        journal = ws / "journal"
        journal.mkdir(mode=0o700)
        ledger = ws / "LIVE_LINES.jsonl"
        ledger.touch()
        prof_file = ws / "profile.json"
        write_record(prof_file, enrolled)

        owner_cfg = ws / "owner.json"
        write_record(owner_cfg, {
            "mode": "TOOLS_SOCKET",
            "desk_id": "desk-primary",
            "host_id": fx.config["host_id"],
            "socket_path": str(fx.endpoint),
            "contract_root": str(wire.SCHEMA_ROOT),
            "journal_root": str(journal),
            "live_lines": str(ledger),
            "cgroup_root": str(desks_cg),
            "runtime_root": str(runtime_root),
            "evidence_root": str(fx.evidence),
            "proc_root": "/proc",
            "tools_signer": {"iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1], "key_path": str(fx.private_keys["tools"][1])},
            "main_signer": {"iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1], "key_path": str(fx.private_keys["main"][0])},
            "profile": {"path": str(prof_file), "sha256": pin},
            "guardian": {"path": str(guard_file), "sha256": guardian_jcs, "digest_mode": "jcs-sha256"},
            "adapter": {"path": str(wrapper_adapter), "sha256": hash_bytes(wrapper_adapter.read_bytes())},
        })

        # HIGH 6 / F2-H5: Unpatched preflight.DESK_PROFILE_SHA256, preflight.TOOLS_REVISION, preflight.check_tools, and preflight.active_invocation()!
        assert pin == preflight.DESK_PROFILE_SHA256, f"measured pin {pin} != preflight.DESK_PROFILE_SHA256 {preflight.DESK_PROFILE_SHA256}"
        active_inv_pair = preflight.active_invocation()
        assert active_inv_pair is not None, "vp-fcbootl-next.service must be active for unpatched check_tools"
        real_inv_id = active_inv_pair[0]
        with ledger.open("a", encoding="utf-8") as lf:
            lf.write(json.dumps({
                "front": "Tools", "what": "fcbootl-next", "event": "READY",
                "socket": str(fx.endpoint), "unit": preflight.UNIT.removesuffix(".service"),
                "revision": preflight.TOOLS_REVISION, "invocation_id": real_inv_id,
                "desk": True, "profiles": [preflight.DESK_PROFILE_SHA256],
            }) + "\n")

        def _diag_dir(path):
            try:
                files = sorted(p for p in Path(path).iterdir() if p.is_file() and p.suffix == ".json")
            except OSError as error:
                return {"unreadable": str(error)}
            records = {}
            for item in files:
                try:
                    records[item.name] = item.read_text(encoding="utf-8", errors="replace")[:4096]
                except OSError as error:
                    records[item.name] = f"unreadable: {error}"
            return records

        def _report_native_refusal(run_id, mode, rc):
            if rc and mode == "--open":
                evidence = qdl.read_custodian_refusal_evidence(journal / f"desk-{run_id}")
                if evidence.get("code") == "DESK_CAPSULE_START_FAILED" and "native_stage" in evidence:
                    evidence["run_id"] = run_id
                    print("[HARNESS_NATIVE_REFUSAL] " + json.dumps(evidence, sort_keys=True), file=sys.__stderr__, flush=True)

        def run_driver(run_id, mode):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = driver.main(["--inside-owner", "--config", str(owner_cfg), "--run-id", run_id, mode, "--live-lines", str(ledger)])
            raw_out = out.getvalue().strip()
            body = json.loads(raw_out) if raw_out else {"_empty_stdout": True, "stderr": err.getvalue()}
            _report_native_refusal(run_id, mode, rc)
            return rc, body, err.getvalue()

        def run_driver_subprocess(run_id, mode, timeout_s=90):
            sub_env = {
                "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                "PYTHONPATH": os.pathsep.join(sys.path),
            }
            for env_k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "VP_PYDEPS"):
                if os.environ.get(env_k):
                    sub_env[env_k] = os.environ[env_k]
            res = subprocess.run(
                [
                    sys.executable, "-B", str(Path(tools_dir) / "b5_desk_driver.py"),
                    "--inside-owner", "--config", str(owner_cfg), "--run-id", run_id, mode, "--live-lines", str(ledger),
                ],
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                env=sub_env, timeout=timeout_s, check=False,
            )
            body = json.loads(res.stdout.strip()) if res.stdout.strip() else {"_empty_stdout": True, "stderr": res.stderr}
            _report_native_refusal(run_id, mode, res.returncode)
            return res.returncode, body, res.stderr

        with td.server():
            assert preflight.check_tools(ledger, Path(fx.endpoint)) is None, "unpatched preflight.check_tools must pass"
            mod = driver.load_desk_adapter(read_record(owner_cfg)["adapter"])
            mod.bind_owner(read_record(owner_cfg), guardian_limits)
            sys.__stderr__.write("[HARNESS] starting Step 3A\n"); sys.__stderr__.flush()

            # === Step 3A (CRITICAL 2): Real concurrent --stop fences birth under spawn-gate.lock while --open holds owner.lock! ===
            run_s = "a" * 32
            att_s = journal / f"desk-{run_s}"
            att_s.mkdir(mode=0o700)
            write_record(att_s / "pause-at-spawn.json", {"pause": True})
            open_res_s = {}
            def _bg_open_s():
                open_res_s["res"] = run_driver_subprocess(run_s, "--open", timeout_s=60)
            th_s = threading.Thread(target=_bg_open_s, daemon=True)
            th_s.start()
            for _ in range(1200):
                if (att_s / "spawn-gate-paused.json").is_file() or not th_s.is_alive():
                    break
                time.sleep(0.05)
            assert (att_s / "spawn-gate-paused.json").is_file(), f"srf-vm-entry did not pause at SpawnGate: {open_res_s.get('res')} {_diag_dir(att_s)}"
            # Invoke REAL concurrent --stop entry point (NO direct stop-request.json write bypass!) while --open holds owner.lock!
            rc_ss, stopped_s, err_ss = run_driver_subprocess(run_s, "--stop", timeout_s=60)
            th_s.join(timeout=45)
            rc_os, body_os, _ = open_res_s["res"]
            assert rc_os != 0 and body_os["code"] == "DESK_STOP_REQUESTED", body_os
            assert rc_ss == 0 and stopped_s["outcome"] == "stopped" and stopped_s["release_basis"] == "never_started", f"{stopped_s} {err_ss}"
            outcome_s = read_record(att_s / "spawn-gate-outcome.json")
            assert outcome_s["gate_closed"] is True and outcome_s["spawned"] is False and outcome_s["reason"] in ("stop_fence", "stop_fenced"), outcome_s
            assert fx.total_charge() == 0
            sys.__stderr__.write("[HARNESS] Step 3A OK, starting Step 3B\n"); sys.__stderr__.flush()

            # === Step 3B (CRITICAL 2): Pause AFTER pre-birth fsync -> grant expiry wins at final gate -> ZERO QEMU births! ===
            fx.config["grant_ttl_ns"] = 18_000_000_000
            run_ge = "b" * 32
            att_ge = journal / f"desk-{run_ge}"
            att_ge.mkdir(mode=0o700)
            write_record(att_ge / "pause-after-prebirth.json", {"pause": True})
            open_res_ge = {}
            def _bg_open_ge():
                open_res_ge["res"] = run_driver_subprocess(run_ge, "--open", timeout_s=60)
            th_ge = threading.Thread(target=_bg_open_ge, daemon=True)
            th_ge.start()
            for _ in range(1200):
                if (att_ge / "after-prebirth-paused.json").is_file() or not th_ge.is_alive():
                    break
                time.sleep(0.05)
            assert (att_ge / "after-prebirth-paused.json").is_file(), f"Step 3B did not pause after prebirth: {open_res_ge.get('res')} {_diag_dir(att_ge)}"
            inprog_ge = read_record(att_ge / "spawn-gate-outcome.json")
            assert inprog_ge["spawn_in_progress"] is True and inprog_ge["gate_closed"] is False, inprog_ge
            grant_ge = read_record(att_ge / "grant.json")
            while time.monotonic_ns() <= int(grant_ge["expires_mono_ns"]):
                time.sleep(0.05)
            write_record(att_ge / "after-prebirth-release.json", {"release": True})
            th_ge.join(timeout=45)
            rc_oge, body_oge, _ = open_res_ge["res"]
            assert rc_oge != 0 and body_oge["code"] == "GRANT_EXPIRED", body_oge
            outcome_ge = read_record(att_ge / "spawn-gate-outcome.json")
            assert outcome_ge["gate_closed"] is True and outcome_ge["spawned"] is False and outcome_ge["reason"] == "grant_expired" and outcome_ge["pre_birth_persisted"] is True, outcome_ge
            assert (att_ge / "pre-birth-holders.json").is_file() and (att_ge / "closed-holders.json").is_file()
            rc_sge, stopped_ge, _ = run_driver(run_ge, "--stop")
            assert rc_sge == 0 and stopped_ge["release_basis"] == "never_started"
            assert fx.total_charge() == 0
            sys.__stderr__.write("[HARNESS] Step 3B OK, starting Step 3C\n"); sys.__stderr__.flush()

            # === Step 3C (CRITICAL 2): Pause AFTER pre-birth fsync -> intent expiry wins while grant is STILL FRESH -> ZERO QEMU births! ===
            fx.config["grant_ttl_ns"] = 180_000_000_000
            run_ie = "c" * 32
            att_ie = journal / f"desk-{run_ie}"
            att_ie.mkdir(mode=0o700)
            write_record(att_ie / "pause-after-prebirth.json", {"pause": True})
            orig_wire_begin = fx.service._wire_begin_desk_launch
            def _short_intent_begin(db, body, peer, transaction_id):
                rec = orig_wire_begin(db, body, peer, transaction_id)
                if isinstance(rec, dict) and rec.get("schema") == "vp.desk_launch_intent_receipt/v1":
                    short_no_sig = {k: v for k, v in rec.items() if k != "signer"}
                    short_no_sig["expires_mono_ns"] = str(int(rec["begun_mono_ns"]) + 18_000_000_000)
                    rec = fx.service._sign(short_no_sig, "desk_launch_intent_receipt")
                    item = fx.service.store.load_attempt(db, rec["slot_id"])
                    item["desk_launch_intent"]["expires_mono_ns"] = short_no_sig["expires_mono_ns"]
                    item["desk_launch_intent_receipt"] = rec
                    fx.service.store.save_attempt(db, item)
                return rec
            fx.service._wire_begin_desk_launch = _short_intent_begin
            open_res_ie = {}
            def _bg_open_ie():
                open_res_ie["res"] = run_driver_subprocess(run_ie, "--open", timeout_s=60)
            th_ie = threading.Thread(target=_bg_open_ie, daemon=True)
            th_ie.start()
            try:
                for _ in range(1200):
                    if (att_ie / "after-prebirth-paused.json").is_file() or not th_ie.is_alive():
                        break
                    time.sleep(0.05)
                assert (att_ie / "after-prebirth-paused.json").is_file(), f"Step 3C did not pause after prebirth: {open_res_ie.get('res')} {_diag_dir(att_ie)}"
                inprog_ie = read_record(att_ie / "spawn-gate-outcome.json")
                assert inprog_ie["spawn_in_progress"] is True and inprog_ie["gate_closed"] is False, inprog_ie
                intent_ie = read_record(att_ie / "launch-intent.json")["intent_receipt"]
                grant_ie = read_record(att_ie / "grant.json")
                while time.monotonic_ns() <= int(intent_ie["expires_mono_ns"]):
                    time.sleep(0.05)
                assert time.monotonic_ns() < int(grant_ie["expires_mono_ns"]), "grant must remain fresh when intent expires"
                write_record(att_ie / "after-prebirth-release.json", {"release": True})
                th_ie.join(timeout=45)
            finally:
                fx.service._wire_begin_desk_launch = orig_wire_begin
            rc_oie, body_oie, _ = open_res_ie["res"]
            assert rc_oie != 0 and body_oie["code"] == "DESK_LAUNCH_INTENT_EXPIRED", body_oie
            outcome_ie = read_record(att_ie / "spawn-gate-outcome.json")
            assert outcome_ie["gate_closed"] is True and outcome_ie["spawned"] is False and outcome_ie["reason"] == "intent_expired" and outcome_ie["pre_birth_persisted"] is True, outcome_ie
            assert (att_ie / "pre-birth-holders.json").is_file() and (att_ie / "closed-holders.json").is_file()
            rc_sie, stopped_ie, _ = run_driver(run_ie, "--stop")
            assert rc_sie == 0 and stopped_ie["release_basis"] == "never_started"
            assert fx.total_charge() == 0
            sys.__stderr__.write("[HARNESS] Step 3C OK, starting Step 3D/3E\n"); sys.__stderr__.flush()

            # === Step 3D (HIGH 1): Tamper launch-intent.json while paused at SpawnGate -> native authority_mismatch refusal! ===
            run_auth = "1" * 32
            att_auth = journal / f"desk-{run_auth}"
            att_auth.mkdir(mode=0o700)
            write_record(att_auth / "pause-at-spawn.json", {"pause": True})
            open_res_auth = {}
            def _bg_open_auth():
                open_res_auth["res"] = run_driver_subprocess(run_auth, "--open", timeout_s=60)
            th_auth = threading.Thread(target=_bg_open_auth, daemon=True)
            th_auth.start()
            for _ in range(1200):
                if (att_auth / "spawn-gate-paused.json").is_file() or not th_auth.is_alive():
                    break
                time.sleep(0.05)
            assert (att_auth / "spawn-gate-paused.json").is_file(), _diag_dir(att_auth)
            orig_intent_bytes = (att_auth / "launch-intent.json").read_bytes()
            tampered_intent_doc = decode(orig_intent_bytes)
            tampered_intent_doc["intent_receipt"] = {**tampered_intent_doc["intent_receipt"], "launch_token": "f" * 32}
            write_record(att_auth / "launch-intent.json", tampered_intent_doc, replace=True)
            write_record(att_auth / "spawn-gate-release.json", {"release": True})
            th_auth.join(timeout=45)
            rc_oa, body_oa, _ = open_res_auth["res"]
            assert rc_oa != 0 and body_oa["code"] == "DESK_LAUNCH_INTENT_INVALID", body_oa
            outcome_auth = read_record(att_auth / "spawn-gate-outcome.json")
            assert outcome_auth["gate_closed"] is True and outcome_auth["spawned"] is False and outcome_auth["reason"] == "authority_mismatch", outcome_auth
            # Restore authentic launch-intent.json so --stop verifies never_started against the true intent_receipt!
            write_record(att_auth / "launch-intent.json", decode(orig_intent_bytes), replace=True)
            rc_sa, stopped_auth, _ = run_driver(run_auth, "--stop")
            assert rc_sa == 0 and stopped_auth["release_basis"] == "never_started", stopped_auth
            assert fx.total_charge() == 0

            # === Step 3E (HIGH 2): Replace private.qcow2 inode between verification and q.Start() -> artifact_substituted refusal! ===
            run_sub = "2" * 32
            att_sub = journal / f"desk-{run_sub}"
            att_sub.mkdir(mode=0o700)
            write_record(att_sub / "pause-at-spawn.json", {"pause": True})
            open_res_sub = {}
            def _bg_open_sub():
                open_res_sub["res"] = run_driver_subprocess(run_sub, "--open", timeout_s=60)
            th_sub = threading.Thread(target=_bg_open_sub, daemon=True)
            th_sub.start()
            for _ in range(1200):
                if (att_sub / "spawn-gate-paused.json").is_file() or not th_sub.is_alive():
                    break
                time.sleep(0.05)
            assert (att_sub / "spawn-gate-paused.json").is_file(), _diag_dir(att_sub)
            grant_sub = read_record(att_sub / "grant.json")
            disk_sub_p = runtime_root / grant_sub["attempt_id"] / "private.qcow2"
            assert disk_sub_p.is_file()
            disk_sub_p.unlink()
            disk_sub_p.write_bytes(b"SUBSTITUTED_DISK_INODE")
            os.chmod(disk_sub_p, 0o600)
            write_record(att_sub / "spawn-gate-release.json", {"release": True})
            th_sub.join(timeout=45)
            rc_osub, body_osub, _ = open_res_sub["res"]
            assert rc_osub != 0 and body_osub["code"] == "DESK_RUNTIME_UNVERIFIED", body_osub
            outcome_sub = read_record(att_sub / "spawn-gate-outcome.json")
            assert outcome_sub["gate_closed"] is True and outcome_sub["spawned"] is False and outcome_sub["reason"] == "artifact_substituted", outcome_sub
            rc_ssub, stopped_sub, _ = run_driver(run_sub, "--stop")
            assert rc_ssub == 0 and stopped_sub["release_basis"] == "never_started", stopped_sub
            assert fx.total_charge() == 0
            sys.__stderr__.write("[HARNESS] Step 3D/3E OK, starting Step 4 + HIGH 4 Run C\n"); sys.__stderr__.flush()

            def _surf_env(cap_meta):
                return {
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                    "HOME": cap_meta["capsule_root"],
                    "SRF_IDENTITY_STORE_ROOT": cap_meta["store_root"],
                    "SRF_PROXY_REGISTRY": str(Path(cap_meta["store_root"]) / "proxies.json"),
                    "SRF_CAPSULE_REGISTRY": str(Path(cap_meta["capsule_root"]) / "registry"),
                    "SRF_VM_RESOLVED_PLAN": cap_meta["plan_path"],
                }

            def _export_guest_notepad_doc(cap_meta, doc_name="note.txt"):
                exp_dir = Path(tempfile.mkdtemp(prefix="np-exp-", dir=str(ws)))
                subprocess.run(
                    [
                        str(closure_root / "bin/srf-identity-surface"),
                        "downloads",
                        "--container", cap_meta["container_name"],
                        "--export", doc_name,
                        "--to", str(exp_dir),
                        "--state-dir", cap_meta["srf_state_dir"],
                    ],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    timeout=15, check=True, env=_surf_env(cap_meta),
                )
                return (exp_dir / doc_name).read_text(encoding="utf-8")

            def _capture_guest_frame(cap_meta):
                out_fr = subprocess.run(
                    [
                        str(closure_root / "bin/srf-identity-surface"),
                        "frame",
                        "--container", cap_meta["container_name"],
                        "--window", "w1",
                        "--state-dir", cap_meta["srf_state_dir"],
                    ],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    timeout=15, check=True, env=_surf_env(cap_meta),
                )
                return json.loads(out_fr.stdout)

            def _capture_cutoff_baseline(subcheck, cap_meta):
                from collections import Counter, deque

                # Sample the idle editor before offering input. A blinking
                # cursor can alternate between two exact recurring frames.
                recent = deque(maxlen=6)
                for sample in range(12):
                    recent.append(_capture_guest_frame(cap_meta))
                    counts = Counter(frame["sha256_rgb24"] for frame in recent)
                    if len(recent) == recent.maxlen and len(counts) == 2 and min(counts.values()) >= 2:
                        return {frame["sha256_rgb24"]: frame for frame in recent}
                    time.sleep(0.37 if sample % 2 else 0.53)
                if len(counts) == 1:
                    return {recent[-1]["sha256_rgb24"]: recent[-1]}
                first = recent[0]
                for frame in recent:
                    if frame["sha256_rgb24"] != first["sha256_rgb24"]:
                        _assert_guest_frame_unchanged(subcheck + "-baseline", first, frame)
                raise AssertionError(f"{subcheck} framebuffer did not reach a recurring idle state")

            def _frame_rgb(frame):
                import struct
                import zlib

                with Path(frame["path"]).open("rb") as source:
                    data = source.read((16 << 20) + 1)
                if len(data) > 16 << 20 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError("invalid framebuffer PNG")
                offset, chunks, geometry = 8, [], None
                while offset + 12 <= len(data):
                    size, kind = struct.unpack_from(">I4s", data, offset)
                    end = offset + 8 + size
                    if end + 4 > len(data):
                        raise ValueError("short framebuffer PNG")
                    payload = data[offset + 8:end]
                    offset = end + 4
                    if kind == b"IHDR":
                        geometry = struct.unpack(">IIBBBBB", payload)
                    elif kind == b"IDAT":
                        chunks.append(payload)
                    elif kind == b"IEND":
                        break
                if geometry is None:
                    raise ValueError("missing framebuffer geometry")
                width, height, depth, colour, compression, filtering, interlace = geometry
                if (width, height) != (frame["width"], frame["height"]) or not 1 <= width * height <= 4_194_304:
                    raise ValueError("invalid framebuffer geometry")
                if depth != 8 or colour not in (2, 6) or any((compression, filtering, interlace)):
                    raise ValueError("unsupported framebuffer PNG encoding")
                channels = 3 if colour == 2 else 4
                stride = width * channels
                expected = height * (stride + 1)
                decoder = zlib.decompressobj()
                raw = decoder.decompress(b"".join(chunks), expected + 1)
                if len(raw) != expected or not decoder.eof:
                    raise ValueError("invalid framebuffer scanlines")
                pixels = bytearray()
                previous = bytearray(stride)
                for offset in range(0, expected, stride + 1):
                    mode = raw[offset]
                    if mode > 4:
                        raise ValueError("invalid framebuffer filter")
                    row = bytearray(raw[offset + 1:offset + 1 + stride])
                    for index in range(stride):
                        left = row[index - channels] if index >= channels else 0
                        above = previous[index]
                        corner = previous[index - channels] if index >= channels else 0
                        if mode == 4:
                            predictor = left + above - corner
                            distances = (abs(predictor - left), abs(predictor - above), abs(predictor - corner))
                            correction = (left, above, corner)[distances.index(min(distances))]
                        elif mode == 3:
                            correction = (left + above) // 2
                        else:
                            correction = (0, left, above)[mode]
                        row[index] = (row[index] + correction) & 255
                    pixels.extend(row if channels == 3 else bytes(value for index, value in enumerate(row) if index % 4 != 3))
                    previous = row
                if hashlib.sha256(pixels).hexdigest() != frame["sha256_rgb24"]:
                    raise ValueError("decoded framebuffer digest mismatch")
                return pixels

            def _assert_guest_frame_unchanged(subcheck, before, after):
                import struct
                import zlib

                if before["sha256_rgb24"] == after["sha256_rgb24"]:
                    return
                evidence = {
                    "subcheck": subcheck,
                    "before": {key: before[key] for key in ("seq", "capture_mono_ns", "width", "height")},
                    "after": {key: after[key] for key in ("seq", "capture_mono_ns", "width", "height")},
                    "elapsed_ns": after["capture_mono_ns"] - before["capture_mono_ns"],
                }
                if (before["width"], before["height"]) == (after["width"], after["height"]):
                    try:
                        left, right = _frame_rgb(before), _frame_rgb(after)
                        width, height = before["width"], before["height"]
                        x0, y0, x1, y1, changed = width, height, -1, -1, 0
                        for offset in range(0, len(left), 3):
                            if left[offset:offset + 3] != right[offset:offset + 3]:
                                y, x = divmod(offset // 3, width)
                                x0, y0 = min(x0, x), min(y0, y)
                                x1, y1 = max(x1, x), max(y1, y)
                                changed += 1
                        evidence["changed_pixels"] = changed
                        evidence["box"] = [x0, y0, x1 - x0 + 1, y1 - y0 + 1] if changed else None
                    except (OSError, ValueError, struct.error, zlib.error) as error:
                        evidence["decode_error"] = type(error).__name__
                print("[HARNESS_FRAME_DIFF] " + json.dumps(evidence, sort_keys=True), file=sys.__stderr__, flush=True)
                raise AssertionError(f"{subcheck} framebuffer changed after an authorized input was withdrawn")

            def _assert_cutoff_frame(subcheck, baseline, cap_meta):
                after = _capture_guest_frame(cap_meta)
                if after["sha256_rgb24"] not in baseline:
                    _assert_guest_frame_unchanged(subcheck, next(iter(baseline.values())), after)

            def _flush_and_export_notepad(cap_meta, doc_name="note.txt"):
                subprocess.run(
                    [
                        str(closure_root / "bin/srf-identity-surface"),
                        "downloads",
                        "--container", cap_meta["container_name"],
                        "--delete", doc_name,
                        "--state-dir", cap_meta["srf_state_dir"],
                    ],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, check=True, env=_surf_env(cap_meta),
                )
                vm_agent_sock = Path(cap_meta["capsule_root"]) / "vmrt" / "vm-agent.sock"
                subprocess.run(
                    [
                        str(closure_root / "bin/srf-vm-entry"),
                        "--shim", str(vm_agent_sock),
                        "--shim-env", "DISPLAY=:100",
                        "--", "xdotool", "key", "--clearmodifiers", "ctrl+s",
                    ],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, check=True,
                    env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
                )
                return _export_guest_notepad_doc(cap_meta, doc_name)

            # === Step 4 (Unpatched crash adoption) + HIGH 2 full FD/mmap binding + HIGH 4 Run C (take_control while queued action is paused) ===
            run_vm = "d" * 32
            ev_bak = fx.evidence.with_name("evidence.bak")
            fx.evidence.rename(ev_bak)
            fx.evidence.write_bytes(b"not-a-dir")
            t_crash = time.monotonic()
            try:
                rc_vm_crash, body_vm_crash, err_vm_crash = run_driver_subprocess(run_vm, "--open")
            finally:
                fx.evidence.unlink(missing_ok=True)
                ev_bak.rename(fx.evidence)
            att_vm = journal / f"desk-{run_vm}"
            report_step4_reply(body_vm_crash, att_vm, rc_vm_crash, seconds=time.monotonic() - t_crash)
            refused = body_vm_crash.get("code") in ("DESK_LAUNCH_FAILED", "DESK_CUSTODY_UNPROVED")
            if rc_vm_crash == 0 or not refused or err_vm_crash:
                print("[HARNESS_STEP4_CHECK] " + json.dumps({
                    "nonzero_status": rc_vm_crash != 0, "refusal_code": refused, "empty_stderr": not err_vm_crash,
                    "stderr_bytes": len(err_vm_crash),
                }, sort_keys=True), file=sys.__stderr__, flush=True)
                raise AssertionError("Step 4 crash open did not return the expected refusal")
            cust_before = read_record(att_vm / "desk-custody.json")
            qemu_pid_before = cust_before["vm_holders"]["qemu_pid"]
            cust_pid_before = cust_before["custodian"]["pid"]
            inc_before = cust_before["incarnation"]
            # The crash must leave the reservation held and the open unfinished until adoption takes it back.
            reserved_kb = read_record(att_vm / "grant.json")["ram_reservation_bytes"] // 1024
            assert reserved_kb > 0 and fx.total_charge() == reserved_kb
            assert not (att_vm / "terminal-open.json").exists()

            # Resume --open after crash -> adopts the EXACT live real QEMU VM (zero duplicate births)!
            t_adopt = time.monotonic()
            rc_ovm, opened_vm, err_ovm = run_driver_subprocess(run_vm, "--open")
            if rc_ovm != 0 or opened_vm.get("outcome") != "opened":
                report_step4_reply(opened_vm, att_vm, rc_ovm, seconds=time.monotonic() - t_adopt)
                raise AssertionError("Step 4 recovery open did not adopt the existing desk")
            cust_after = read_record(att_vm / "desk-custody.json")
            inv_vm = read_record(att_vm / "launch.json")["inventory"]
            assert cust_after["vm_holders"]["qemu_pid"] == qemu_pid_before
            assert cust_after["custodian"]["pid"] == cust_pid_before
            assert inv_vm["incarnation"] == inc_before
            assert fx.total_charge() == reserved_kb
            report_step4_reply(opened_vm, att_vm, rc_ovm, adopted=True, seconds=time.monotonic() - t_adopt)

            # HIGH 2: Verify live qemu-system-aarch64 holds private.qcow2, guest/root.raw, and ELF mmap by verification-time (dev, ino)!
            ok_q_real, q_err_real = qdl._verify_qemu_process_bindings(
                Path("/proc"),
                qemu_pid_before,
                cust_after["overlay"],
                cust_after["vm_holders"]["qemu_binary"],
                cust_after["vm_holders"]["guest_files"],
            )
            assert ok_q_real, q_err_real

            rt_vm = Path(cust_after["runtime"]["path"])
            assert qdl.probe_xpra_socket(
                rt_vm / "xpra.sock",
                probe_token=cust_after["probe_token"],
                expected_peer_pid=cust_after["vm_holders"]["relay_pid"],
                timeout_s=5.0,
            )
            stale_sock = ws / "stale.sock"
            s_tmp = _sock.socket(_sock.AF_UNIX, _sock.SOCK_STREAM)
            s_tmp.bind(str(stale_sock))
            s_tmp.close()
            assert qdl.probe_xpra_socket(stale_sock, timeout_s=1.0) is False
            assert mod.observe_live(inv_vm, att_vm)["ok"] is True

            def _assert_paused_after_authorization(attempt):
                pause = read_record(attempt / "input-delivery-paused.json")
                event = read_record(attempt / "guest-input-gate.json")["events"][-1]
                assert event["outcome"] == "authorized" and event["kind"] == pause["kind"], event
                assert int(event["mono_ns"]) <= int(pause["paused_mono_ns"]), event

            # Run C preserves the full positive input, then loses two independently
            # authorized inputs to the handoff deadline and to BeginRoleSwitch.
            cap_vm = cust_after["capsule"]
            for step_lbl, step_act in (
                ("focus", {"type": "focus"}),
                ("click_name", {"type": "click", "x": 100, "y": 15, "button": "left"}),
                ("type_name", {"type": "type", "text": "note.txt"}),
                ("click_editor", {"type": "click", "x": 200, "y": 200, "button": "left"}),
                ("d1_alpha", {"type": "type", "text": "ALPHA"}),
                ("d2_beta", {"type": "type", "text": "BETA"}),
                ("save_doc", {"type": "key", "keys": ["ctrl+s"]}),
            ):
                d_step = mod.dispatch(inv_vm, att_vm, inv_vm["incarnation"], opened_vm["expires_mono_ns"], action=step_act)
                if step_lbl == "focus":
                    focus_record = read_record(att_vm / "guest-input-evidence.json")["entries"][-1]
                    focus_fields = ("code", "dispatches", "focus_verified", "verdict_decision",
                                    "core_seq", "core_admitted", "core_dispatched", "gate_last_reason")
                    sys.__stderr__.write("[HARNESS_FOCUS] " + json.dumps({
                        name: focus_record.get(name) for name in focus_fields}, sort_keys=True) + "\n")
                    sys.__stderr__.flush()
                    assert d_step.get("focus_verified") is True
                assert d_step["dispatches"] == 1 and d_step["code"] is None, f"{step_lbl}={d_step}"

            assert _export_guest_notepad_doc(cap_vm, "note.txt") == "ALPHABETA"
            frame_before_c = _capture_cutoff_baseline("C", cap_vm)

            handoff_deadline = time.monotonic_ns() + 5_000_000_000
            assert handoff_deadline < int(opened_vm["expires_mono_ns"])
            handoff_pause = att_vm / "input-delivery-paused.json"
            handoff_release = att_vm / "input-delivery-release.json"
            res_handoff = {}
            write_record(att_vm / "input-pause-at-delivery.json", {"arm": True}, replace=True)

            def _bg_handoff_expiry():
                res_handoff["res"] = mod.dispatch(
                    inv_vm, att_vm, inv_vm["incarnation"], handoff_deadline,
                    action={"type": "type", "text": "NOHANDOFF"},
                )

            th_handoff = threading.Thread(target=_bg_handoff_expiry, daemon=True)
            th_handoff.start()
            while time.monotonic_ns() < handoff_deadline and th_handoff.is_alive() and not handoff_pause.is_file():
                time.sleep(0.02)
            assert handoff_pause.is_file() and time.monotonic_ns() < handoff_deadline
            _assert_paused_after_authorization(att_vm)
            while time.monotonic_ns() <= handoff_deadline:
                time.sleep(0.02)
            write_record(handoff_release, {"release": True}, replace=True)
            th_handoff.join(timeout=30)
            assert res_handoff.get("res") == {"dispatches": 0, "undelivered": True, "code": "DESK_EXPIRED"}, res_handoff
            assert _export_guest_notepad_doc(cap_vm, "note.txt") == "ALPHABETA"
            _assert_cutoff_frame("C-handoff-expiry", frame_before_c, cap_vm)
            handoff_pause.unlink()
            handoff_release.unlink()

            write_record(att_vm / "input-pause-at-delivery.json", {"arm": True}, replace=True)
            res_in_c = {}
            delivery_id = "run-c-cutoff"
            def _bg_in_c():
                try:
                    public.perform(
                        str(owner_cfg), run_vm, {"op": "input", "capsule_id": f"desk-{run_vm}",
                                                "incarnation": inv_vm["incarnation"], "text": "NOTAKE"},
                        delivery_id,
                    )
                except public.Refusal as error:
                    res_in_c["code"] = str(error)
                else:
                    res_in_c["code"] = "ACCEPTED"
            th_in_c = threading.Thread(target=_bg_in_c, daemon=True)
            th_in_c.start()
            for _ in range(400):
                if (att_vm / "input-delivery-paused.json").is_file() or not th_in_c.is_alive():
                    break
                time.sleep(0.05)
            assert (att_vm / "input-delivery-paused.json").is_file(), f"Run C input did not pause: {res_in_c}"
            _assert_paused_after_authorization(att_vm)
            delivered_before_takeover = read_record(att_vm / "guest-input-gate.json")["delivered_mutating_opens"]

            ui_s, ui_r, u_seq = qdl._core_connect_role(
                cap_vm["core_socket_path"], cap_vm["core_session_id"],
                cap_vm["core_regs"]["ui"], cap_vm["core_regs"]["core"], timeout_s=5.0,
            )
            try:
                qdl._core_send_envelope(
                    ui_s, cap_vm["core_session_id"],
                    cap_vm["core_regs"]["ui"]["endpoint"], cap_vm["core_regs"]["core"]["endpoint"],
                    u_seq,
                    {
                        "schema": "metaviewer.role_switch/v0.3",
                        "request_id": "take-real-1",
                        "role": "human",
                        "surface_id": cap_vm["surface_id"],
                    },
                )
                events = att_vm / "core-state" / "metaviewer" / "sessions" / cap_vm["core_session_id"] / "events"
                switch_won = False
                for _ in range(250):
                    for event_path in events.glob("*.json"):
                        event = read_record(event_path)
                        action = event.get("input", {})
                        if (action.get("event") == "BeginRoleSwitch" and action.get("request_id") == "take-real-1"
                                and cap_vm["surface_id"] in event["state"].get("role_switches", {})):
                            switch_won = True
                            break
                    if switch_won:
                        break
                    time.sleep(0.02)
                assert switch_won, "BeginRoleSwitch did not close the active lease"
            finally:
                ui_r.close()
                ui_s.close()

            write_record(att_vm / "input-delivery-release.json", {"release": True}, replace=True)
            th_in_c.join(timeout=30)
            code = res_in_c.get("code")
            native = read_record(att_vm / "guest-input-evidence.json")["entries"][-1]
            dispatches = native.get("dispatches")
            undelivered = not public.input_record(att_vm, delivery_id).exists()
            print("[HARNESS_CUTOFF] " + json.dumps({
                "stage": "control_revoked",
                "code": code if isinstance(code, str) and STEP4_CODE.fullmatch(code) else None,
                "dispatches": dispatches if type(dispatches) is int else None,
                "undelivered": undelivered,
            }, sort_keys=True), file=sys.__stderr__, flush=True)
            assert code == "CONTROL_REVOKED" and dispatches == 0 and undelivered
            for _ in range(100):
                if read_record(att_vm / "guest-input-gate.json")["events"][-1]["reason"] == "control_revoked":
                    break
                time.sleep(0.02)
            gate_c = read_record(att_vm / "guest-input-gate.json")
            assert gate_c["refused_mutating_opens"] >= 1 and gate_c["events"][-1]["reason"] == "control_revoked", gate_c
            assert gate_c["delivered_mutating_opens"] == delivered_before_takeover
            ev_raw_c = (att_vm / "guest-input-evidence.json").read_text(encoding="utf-8")
            assert "NOTAKE" not in ev_raw_c and "ALPHABETA" not in ev_raw_c
            assert _export_guest_notepad_doc(cap_vm, "note.txt") == "ALPHABETA"
            _assert_cutoff_frame("C-role-switch", frame_before_c, cap_vm)

            # Sever bridge temporarily -> probe_xpra_socket & observe_live MUST reject!
            view_sock_p = Path(cust_after["capsule"]["view_socket_path"])
            severed_bak = view_sock_p.with_name("xpra.sock.severed")
            view_sock_p.rename(severed_bak)
            try:
                assert qdl.probe_xpra_socket(rt_vm / "xpra.sock", probe_token=cust_after["probe_token"], timeout_s=2.0) is False
                assert mod.observe_live(inv_vm, att_vm)["ok"] is False
            finally:
                severed_bak.rename(view_sock_p)

            scope_path = Path(inv_vm["scope"]["path"])
            scope_peak = int((scope_path / "memory.peak").read_text(encoding="ascii"))
            scope_cap = int((scope_path / "memory.max").read_text(encoding="ascii"))
            assert 0 < scope_peak <= scope_cap == guardian_limits["memory_max"]
            print("[HARNESS_RAM_PEAK] " + json.dumps({
                "counter": "cgroup-v2/memory.peak", "peak_bytes": scope_peak,
                "scope_cap_bytes": scope_cap, "guest_memory_mib": enrolled["resources"]["guest_memory_mib"],
                "config_sha256": enrolled["image"]["config_sha256"], "image_id": vm_image_id,
                "closure_manifest_sha256": closure_manifest_sha,
            }, sort_keys=True), file=sys.__stderr__, flush=True)
            rc_svm, stopped_vm, err_svm = run_driver(run_vm, "--stop")
            assert rc_svm == 0 and stopped_vm["release_basis"] == "reaped", f"{stopped_vm} {err_svm}"
            assert read_record(att_vm / "scope-populated-zero.json")["populated"] == 0
            assert read_record(att_vm / "desk-closure-state.json")["exits"][str(qemu_pid_before)]["kind"] in ("exit", "signal")
            assert fx.total_charge() == 0
            assert not Path(f"/proc/{qemu_pid_before}").exists()
            sys.__stderr__.write("[HARNESS] Step 4 + Run C OK, starting HIGH 4 Run A (grant expiry)\n"); sys.__stderr__.flush()

            # === HIGH 4 Run A: Separate real-QEMU run where queued in-flight action is paused across grant expiry! ===
            fx.config["grant_ttl_ns"] = 28_000_000_000
            run_ia = "3" * 32
            rc_oia, opened_ia, err_oia = run_driver(run_ia, "--open")
            assert rc_oia == 0 and opened_ia["outcome"] == "opened", f"{opened_ia} {err_oia}"
            att_ia = journal / f"desk-{run_ia}"
            cust_ia = read_record(att_ia / "desk-custody.json")
            inv_ia = read_record(att_ia / "launch.json")["inventory"]
            cap_ia = cust_ia["capsule"]
            for step_act in (
                {"type": "click", "x": 100, "y": 15, "button": "left"},
                {"type": "type", "text": "note.txt"},
                {"type": "click", "x": 200, "y": 200, "button": "left"},
                {"type": "type", "text": "ALPHA"},
                {"type": "key", "keys": ["ctrl+s"]},
            ):
                d_s = mod.dispatch(inv_ia, att_ia, inv_ia["incarnation"], opened_ia["expires_mono_ns"], action=step_act)
                assert d_s["dispatches"] == 1 and d_s["code"] is None, d_s
            assert _export_guest_notepad_doc(cap_ia, "note.txt") == "ALPHA"
            frame_before_a = _capture_cutoff_baseline("A", cap_ia)

            exp_ia_ns = int(opened_ia["expires_mono_ns"])
            while exp_ia_ns - time.monotonic_ns() > 3_000_000_000:
                time.sleep(0.05)
            write_record(att_ia / "input-pause-at-delivery.json", {"arm": True}, replace=True)
            res_in_a = {}
            def _bg_in_a():
                res_in_a["res"] = mod.dispatch(
                    inv_ia, att_ia, inv_ia["incarnation"], opened_ia["expires_mono_ns"],
                    action={"type": "type", "text": "NOEXP"},
                )
            th_in_a = threading.Thread(target=_bg_in_a, daemon=True)
            th_in_a.start()
            for _ in range(400):
                if (att_ia / "input-delivery-paused.json").is_file() or not th_in_a.is_alive():
                    break
                time.sleep(0.02)
            assert (att_ia / "input-delivery-paused.json").is_file(), f"Run A input did not pause: {res_in_a}"
            _assert_paused_after_authorization(att_ia)
            while time.monotonic_ns() <= exp_ia_ns:
                time.sleep(0.02)
            write_record(att_ia / "input-delivery-release.json", {"release": True}, replace=True)
            th_in_a.join(timeout=30)
            d_exp_ia = res_in_a["res"]
            assert d_exp_ia == {"dispatches": 0, "undelivered": True, "code": "DESK_EXPIRED"}, d_exp_ia
            gate_a = read_record(att_ia / "guest-input-gate.json")
            assert gate_a["refused_mutating_opens"] >= 1 and gate_a["events"][-1]["reason"] == "grant_expired", gate_a
            ev_raw_a = (att_ia / "guest-input-evidence.json").read_text(encoding="utf-8")
            assert "NOEXP" not in ev_raw_a and "ALPHA" not in ev_raw_a
            assert _export_guest_notepad_doc(cap_ia, "note.txt") == "ALPHA"
            _assert_cutoff_frame("A-grant-expiry", frame_before_a, cap_ia)
            rc_sia, stopped_ia, _ = run_driver(run_ia, "--stop")
            assert rc_sia == 0 and stopped_ia["release_basis"] == "reaped"
            assert fx.total_charge() == 0
            sys.__stderr__.write("[HARNESS] HIGH 4 Run A OK, starting HIGH 4 Run B (real incarnation replacement)\n"); sys.__stderr__.flush()

            # === HIGH 4 Run B: Concurrent-slot independence under ONE owner.json + ONE LIVE_LINES, failed-attempt non-interference, and authoritative replacement! ===
            fx.config["grant_ttl_ns"] = 180_000_000_000
            run_ib1 = "4" * 32
            rc_oib1, opened_ib1, err_oib1 = run_driver(run_ib1, "--open")
            assert rc_oib1 == 0 and opened_ib1["outcome"] == "opened", _diag_dir(journal / f"desk-{run_ib1}")
            att_ib1 = journal / f"desk-{run_ib1}"
            cust_ib1 = read_record(att_ib1 / "desk-custody.json")
            inv_ib1 = read_record(att_ib1 / "launch.json")["inventory"]
            slot_ib1 = inv_ib1["claim"]["slot_id"]
            cap_ib1 = cust_ib1["capsule"]
            active_inc_primary_path = Path(cust_ib1["active_incarnation_path"])
            assert active_inc_primary_path.name == f"active-desk-incarnation-slot-{slot_ib1}.json", active_inc_primary_path
            for step_act in (
                {"type": "click", "x": 100, "y": 15, "button": "left"},
                {"type": "type", "text": "note.txt"},
                {"type": "click", "x": 200, "y": 200, "button": "left"},
                {"type": "type", "text": "BETA"},
                {"type": "key", "keys": ["ctrl+s"]},
            ):
                d_s = mod.dispatch(inv_ib1, att_ib1, inv_ib1["incarnation"], opened_ib1["expires_mono_ns"], action=step_act)
                assert d_s["dispatches"] == 1 and d_s["code"] is None, d_s
            assert _export_guest_notepad_doc(cap_ib1, "note.txt") == "BETA"
            gate_ib1_pre = read_record(att_ib1 / "guest-input-gate.json")
            assert gate_ib1_pre["authorized_mutating_opens"] == gate_ib1_pre["delivered_mutating_opens"] >= 5, gate_ib1_pre
            ev_ib1_pre = read_record(att_ib1 / "guest-input-evidence.json")
            assert ev_ib1_pre["entries"][-1]["authorized_open"] is True and ev_ib1_pre["entries"][-1]["observed_delivered"] is True, ev_ib1_pre

            shared_cfg_doc = read_record(owner_cfg)
            t_key_s, m_key_s, _ = driver.load_signers(shared_cfg_doc)
            shared_custody = driver.DeskCustody(
                driver.DeskContract(shared_cfg_doc["contract_root"]),
                shared_cfg_doc["socket_path"],
                host_id=shared_cfg_doc["host_id"],
                tools_key=t_key_s,
                main_key=m_key_s,
                journal_root=journal,
                clock=lambda: time.monotonic_ns(),
                recovery=driver.command(str(owner_cfg), run_ib1, "--replay"),
            )

            def _invoke_shared_argv(argv, timeout_s):
                sub_env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "PYTHONPATH": os.pathsep.join(sys.path)}
                for env_k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "VP_PYDEPS"):
                    if os.environ.get(env_k):
                        sub_env[env_k] = os.environ[env_k]
                res = subprocess.run(
                    argv,
                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    env=sub_env, timeout=timeout_s, check=False,
                )
                body = json.loads(res.stdout.strip()) if res.stdout.strip() else {"_empty_stdout": True, "stderr": res.stderr}
                return res.returncode, body, res.stderr

            def _run_shared_owner(r_id, mode, *extra_args, timeout_s=90):
                rc, reply, stderr = _invoke_shared_argv([
                    sys.executable, "-B", str(Path(tools_dir) / "b5_desk_driver.py"),
                    "--inside-owner", "--config", str(owner_cfg), "--run-id", r_id, mode,
                    "--live-lines", str(ledger), *extra_args,
                ], timeout_s)
                if mode == "--open" and rc != 0:
                    summary = {"run_id": r_id, "rc": rc, **step4_reply_summary(reply)}
                    print("[HARNESS_SHARED_OPEN_REFUSAL] " + json.dumps(summary, sort_keys=True),
                          file=sys.__stderr__, flush=True)
                    _report_native_refusal(r_id, mode, rc)
                return rc, reply, stderr

            # Subcheck B1: Two admitted slots under ONE owner configuration (owner_cfg) and ONE ledger (LIVE_LINES.jsonl)!
            run_s2 = "6" * 32
            att_s2 = journal / f"desk-{run_s2}"
            att_s2.mkdir(mode=0o700)
            tx_s2 = driver.transactions(run_s2)
            grant_s2 = shared_custody.reserve(enrolled, pin, tx_s2["grant"])
            slot_s2 = grant_s2["slot_id"]
            assert slot_s2 != slot_ib1, (slot_s2, slot_ib1)
            write_record(att_s2 / "grant.json", grant_s2)
            write_record(att_s2 / "live-lines.json", {"path": str(ledger), "identity": driver.Ledger.checked(ledger.lstat())})
            assert not (att_s2 / "attempt.json").exists()
            rc_os2, opened_s2, _ = _run_shared_owner(run_s2, "--open", timeout_s=90)
            assert rc_os2 == 0 and opened_s2["outcome"] == "opened", _diag_dir(att_s2)
            hdr_s2 = read_record(att_s2 / "attempt.json")
            assert hdr_s2["run"] == run_s2 and hdr_s2["transactions"] == tx_s2
            assert hdr_s2["tools_invocation_id"] == real_inv_id
            assert hdr_s2["admission_sha256"] == digest(shared_custody.admission_body(enrolled, pin, tx_s2["grant"]))
            inv_s2 = read_record(att_s2 / "launch.json")["inventory"]
            assert (journal / f"active-desk-incarnation-slot-{slot_s2}.json").is_file()
            assert read_record(active_inc_primary_path)["incarnation"] == inv_ib1["incarnation"]
            d_s1_live = mod.dispatch(inv_ib1, att_ib1, inv_ib1["incarnation"], opened_ib1["expires_mono_ns"], action={"type": "key", "keys": ["ctrl+s"]})
            d_s2_live = mod.dispatch(inv_s2, att_s2, inv_s2["incarnation"], opened_s2["expires_mono_ns"], action={"type": "key", "keys": ["Escape"]})
            assert d_s1_live["dispatches"] == 1 and d_s2_live["dispatches"] == 1, (d_s1_live, d_s2_live)
            for bad_option, bad_value in (("--desk-transaction", tx_s2["release"]), ("--replaces-run", run_ib1)):
                rc_bad_stop, bad_stop, _ = _run_shared_owner(run_s2, "--stop", bad_option, bad_value)
                assert rc_bad_stop == 2 and bad_stop["code"] == "INVALID_ARGUMENTS" and bad_stop["run"] == run_s2
                assert set(("reason", "retry_after", "retry_on", "next_command")).issubset(bad_stop), bad_stop
                retry_argv = bad_stop["next_command"]["argv"]
                assert retry_argv[retry_argv.index("--run-id") + 1] == run_s2 and bad_option not in retry_argv
                rc_ss2, stopped_s2, _ = _invoke_shared_argv(retry_argv, 60)
                assert rc_ss2 == 0 and stopped_s2["run"] == run_s2 and stopped_s2["release_basis"] == "reaped", stopped_s2

            # Subcheck B2: Failed replacement attempt (--replaces-run) before registration NEVER overwrites active incarnation!
            run_fail = "7" * 32
            att_fail = journal / f"desk-{run_fail}"
            att_fail.mkdir(mode=0o700)
            tx_fail = driver.transactions(run_fail)
            grant_fail = shared_custody.reserve(enrolled, pin, tx_fail["grant"])
            write_record(att_fail / "grant.json", grant_fail)
            fail_identity = driver.Ledger.checked(ledger.lstat())
            write_record(att_fail / "live-lines.json", {"path": str(ledger), "identity": fail_identity})
            bad_header = dict(hdr_s2)
            bad_header.update(
                run=run_fail, transactions=tx_fail, tools_invocation_id="0" * 32,
                admission_sha256=digest(shared_custody.admission_body(enrolled, pin, tx_fail["grant"])),
            )
            header_fail = att_fail / "attempt.json"
            write_record(header_fail, bad_header)
            charged = fx.total_charge()
            rc_bad, bad_reply, _ = _run_shared_owner(run_fail, "--open", "--replaces-run", run_ib1)
            assert rc_bad != 0 and bad_reply["code"] == "DESK_TRANSACTION_MISMATCH", bad_reply
            assert read_record(header_fail) == bad_header and fx.total_charge() == charged
            assert not any((att_fail / name).exists() for name in (
                "claim-intent.json", "claim.json", "launch-intent.json", "desk-custody.json", "spawn-gate-outcome.json",
            ))
            assert not (Path(desks_cg) / f"{grant_fail['attempt_id']}.scope").exists()
            header_fail.rename(ws / "tampered-existing-grant-attempt.json")
            write_record(att_fail / "pause-at-spawn.json", {"pause": True})
            res_fail_open = {}
            th_fail = threading.Thread(
                target=lambda: res_fail_open.setdefault("res", _run_shared_owner(run_fail, "--open", "--replaces-run", run_ib1, timeout_s=60)),
                daemon=True,
            )
            th_fail.start()
            for _ in range(800):
                if (att_fail / "spawn-gate-paused.json").is_file() or not th_fail.is_alive():
                    break
                time.sleep(0.05)
            assert (att_fail / "spawn-gate-paused.json").is_file(), res_fail_open
            rc_sfail, stopped_fail, _ = _run_shared_owner(run_fail, "--stop", timeout_s=60)
            th_fail.join(timeout=45)
            assert rc_sfail == 0 and stopped_fail["release_basis"] == "never_started", stopped_fail
            assert read_record(active_inc_primary_path)["incarnation"] == inv_ib1["incarnation"]
            d_after_fail = mod.dispatch(inv_ib1, att_ib1, inv_ib1["incarnation"], opened_ib1["expires_mono_ns"], action={"type": "key", "keys": ["ctrl+s"]})
            assert d_after_fail["dispatches"] == 1 and d_after_fail["code"] is None, d_after_fail

            # Subcheck B3: Authoritative replacement (--replaces-run) cuts off queued in-flight handoff on run_ib1!
            assert _export_guest_notepad_doc(cap_ib1, "note.txt") == "BETA"
            frame_before_b = _capture_cutoff_baseline("B3", cap_ib1)
            auth_before_b = read_record(att_ib1 / "guest-input-gate.json")["authorized_mutating_opens"]
            deliv_before_b = read_record(att_ib1 / "guest-input-gate.json")["delivered_mutating_opens"]

            write_record(att_ib1 / "input-pause-at-delivery.json", {"arm": True}, replace=True)
            res_in_b = {}
            def _bg_in_b():
                res_in_b["res"] = mod.dispatch(
                    inv_ib1, att_ib1, inv_ib1["incarnation"], opened_ib1["expires_mono_ns"],
                    action={"type": "type", "text": "NOREP"},
                )
            th_in_b = threading.Thread(target=_bg_in_b, daemon=True)
            th_in_b.start()
            for _ in range(400):
                if (att_ib1 / "input-delivery-paused.json").is_file() or not th_in_b.is_alive():
                    break
                time.sleep(0.05)
            assert (att_ib1 / "input-delivery-paused.json").is_file(), f"Run B input did not pause: {res_in_b}"
            _assert_paused_after_authorization(att_ib1)

            run_ib2 = "5" * 32
            att_ib2 = journal / f"desk-{run_ib2}"
            att_ib2.mkdir(mode=0o700)
            tx_ib2 = driver.transactions(run_ib2)
            grant_ib2 = shared_custody.reserve(enrolled, pin, tx_ib2["grant"])
            write_record(att_ib2 / "grant.json", grant_ib2)
            write_record(att_ib2 / "live-lines.json", {"path": str(ledger), "identity": driver.Ledger.checked(ledger.lstat())})
            rc_oib2, opened_ib2, err_oib2 = _run_shared_owner(run_ib2, "--open", "--replaces-run", run_ib1, timeout_s=90)
            assert rc_oib2 == 0 and opened_ib2["outcome"] == "opened", _diag_dir(att_ib2)
            inv_ib2 = read_record(att_ib2 / "launch.json")["inventory"]
            slot_ib2 = inv_ib2["claim"]["slot_id"]
            assert (journal / f"active-desk-incarnation-slot-{slot_ib2}.json").is_file()
            active_inc_now = read_record(active_inc_primary_path)
            assert (
                active_inc_now["slot_id"] == slot_ib2
                and active_inc_now["replaces_slot_id"] == slot_ib1
                and active_inc_now["incarnation"] == inv_ib2["incarnation"]
                and len(active_inc_now.get("launch_receipt_sha256", "")) == 64
            ), active_inc_now

            write_record(att_ib1 / "input-delivery-release.json", {"release": True}, replace=True)
            th_in_b.join(timeout=30)
            d_rep_ib1 = res_in_b["res"]
            assert d_rep_ib1 == {"dispatches": 0, "undelivered": True, "code": "DESK_REPLACED"}, d_rep_ib1
            gate_b = read_record(att_ib1 / "guest-input-gate.json")
            assert (
                gate_b["refused_mutating_opens"] >= 1
                and gate_b["events"][-1]["reason"] == "desk_replaced"
                and gate_b["authorized_mutating_opens"] == auth_before_b + 1
                and gate_b["delivered_mutating_opens"] == deliv_before_b
            ), gate_b
            ev_doc_b = read_record(att_ib1 / "guest-input-evidence.json")
            assert ev_doc_b["entries"][-1]["authorized_open"] is True and ev_doc_b["entries"][-1]["observed_delivered"] is False, ev_doc_b
            ev_raw_b = (att_ib1 / "guest-input-evidence.json").read_text(encoding="utf-8")
            assert "NOREP" not in ev_raw_b and "BETA" not in ev_raw_b
            assert _export_guest_notepad_doc(cap_ib1, "note.txt") == "BETA"
            _assert_cutoff_frame("B3", frame_before_b, cap_ib1)
            d_ib2_ok = mod.dispatch(inv_ib2, att_ib2, inv_ib2["incarnation"], opened_ib2["expires_mono_ns"], action={"type": "key", "keys": ["Escape"]})
            assert d_ib2_ok["dispatches"] == 1 and d_ib2_ok["code"] is None, d_ib2_ok

            rc_sib2, stopped_ib2, _ = _run_shared_owner(run_ib2, "--stop", timeout_s=60)
            assert rc_sib2 == 0 and stopped_ib2["release_basis"] == "reaped", stopped_ib2
            rc_sib1, stopped_ib1, _ = run_driver(run_ib1, "--stop")
            assert rc_sib1 == 0 and stopped_ib1["release_basis"] == "reaped", stopped_ib1
            assert fx.total_charge() == 0

            print(json.dumps({
                "ok": True,
                "spawn_gate_stop_zero_births": True,
                "spawn_gate_grant_expiry_zero_births": True,
                "spawn_gate_intent_expiry_zero_births": True,
                "spawn_gate_authority_tamper_refused": True,
                "spawn_gate_disk_substitution_refused": True,
                "real_qemu_adopted_pid": qemu_pid_before,
                "run_c_reap": {"release_basis": "reaped", "populated": 0, "qemu_exit_observed": True,
                               "charge_released": True},
                "guest_notepad_received": "ALPHABETA",
                "queued_input_cutoffs_verified": ["grant_expired", "desk_replaced", "control_revoked"],
            }))
    finally:
        for _sc in list(desks_cg.glob("*.scope")):
            try:
                if (_sc / "cgroup.kill").exists():
                    (_sc / "cgroup.kill").write_text("1\n", encoding="ascii")
                time.sleep(0.05)
                _sc.rmdir()
            except OSError:
                pass
        td.doCleanups()
"""


REAL_QEMU_UNSHARE_KILL_HARNESS = r"""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time

headless_dir, tools_dir, repo_root, desks_cgroup_dir, tools_archive_dir, host_inv_id = sys.argv[1:7]
for entry in (
    tools_archive_dir,
    str(Path(tools_archive_dir) / "tests"),
    headless_dir,
    tools_dir,
    os.environ.get("VP_PYDEPS"),
):
    if entry and os.path.isdir(entry) and entry not in sys.path:
        sys.path.insert(0, entry)

import test_vp_qemu_desk as tools_desk
from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
from tools import vp_fc_wire as wire

import b5_desk_driver as driver
import b5_desk_preflight as preflight
from fc_boot import BOOT_ID, canonical, decode, digest, hash_bytes, write_record
from fc_boot_owner import read_record
import qemu_desk_launch as qdl
import b5_qualification as qualification

desks_cg = Path(desks_cgroup_dir).resolve()
assert qdl._fs_magic(desks_cg) == qdl.CGROUP2_SUPER_MAGIC

with tempfile.TemporaryDirectory(prefix="b5-killvm-") as tmp:
    ws = Path(tmp).resolve()
    os.chmod(ws, 0o700)
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=512M,mode=1777", "tmpfs", "/dev/shm"], check=True)
    shm_root = Path("/dev/shm")
    runtime_root = ws / "runtime"
    runtime_root.mkdir(mode=0o700)

    docker_guard = ws / "docker-guard"
    docker_guard.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
    os.chmod(docker_guard, 0o755)
    go_guard = ws / "go-guard"
    go_guard.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
    os.chmod(go_guard, 0o755)

    measured = qualification.measure_profile(docker_path=docker_guard, go_path=go_guard)
    closure_root = Path(measured["closure_dir"]).resolve()
    real_setup = decode(qualification.qualification_setup_path().read_bytes())
    real_pkg_dir = Path(real_setup["package"]["app"]["path"]).resolve().parent
    real_core_bin = real_pkg_dir / "resources" / "bin" / "metaviewer-core"
    real_adap_bin = real_pkg_dir / "resources" / "bin" / "mv-daemon-adapter"

    setup_path = ws / "setup.json"
    setup_doc = {
        "schema": "metaviewer-arm64-setup/v1",
        "source_commit": real_setup.get("source_commit", "05fa54989083e131b9257da301e9d50e0c910d75"),
        "source_root": real_setup["source_root"],
        "vm_image": measured["image_id"],
        "vm_closure": {"path": str(closure_root), "manifest_sha256": measured["closure_manifest_sha256"]},
        "python": real_setup["python"],
        "native": {
            "srf-identity-admin": {
                "path": str(closure_root / "bin/srf-identity-admin"),
                "sha256": hash_bytes((closure_root / "bin/srf-identity-admin").read_bytes()),
            },
            "srf-identity-surface": {
                "path": str(closure_root / "bin/srf-identity-surface"),
                "sha256": hash_bytes((closure_root / "bin/srf-identity-surface").read_bytes()),
            },
        },
        "package": real_setup["package"],
    }
    setup_path.write_bytes(canonical(setup_doc) + b"\n")
    os.chmod(setup_path, 0o600)

    guardian_doc = decode(qdl.DEFAULT_GUARDIAN_PATH.read_bytes())
    guardian_limits = qdl.parse_desk_guardian(guardian_doc)
    guardian_jcs = digest(guardian_doc)
    guard_file = ws / "guardian.json"
    guard_file.write_text(json.dumps(guardian_doc, indent=2) + "\n", encoding="utf-8")
    os.chmod(guard_file, 0o600)

    wrapper_adapter = ws / "kill_qemu_adapter.py"
    wrapper_adapter.write_text(
        "from pathlib import Path\n"
        "import qemu_desk_launch as _qdl\n"
        "def _make_env():\n"
        "    return _qdl.LaunchEnv(\n"
        f"        setup_path=Path({str(setup_path)!r}),\n"
        f"        docker_path=Path({str(docker_guard)!r}),\n"
        f"        go_path=Path({str(go_guard)!r}),\n"
        f"        core_bin_path=Path({str(real_core_bin)!r}),\n"
        f"        daemon_adapter_bin_path=Path({str(real_adap_bin)!r}),\n"
        f"        cgroup_root=Path({str(desks_cg)!r}),\n"
        f"        runtime_root=Path({str(runtime_root)!r}),\n"
        f"        shm_base=Path({str(shm_root)!r}),\n"
        "        startup_timeout_s=120.0,\n"
        "        retire_timeout_s=35.0,\n"
        "        allow_synthetic_cgroup_for_tests=False,\n"
        "    )\n"
        "def bind_owner(config, policy_limits=None, *, config_path=None, recovery=None, retry=None):\n"
        "    return _qdl.bind_owner(config, policy_limits, config_path=config_path, recovery=recovery, retry=retry, env=_make_env())\n"
        "def validate_before_admission(profile, config, policy_limits, *, recovery=None):\n"
        "    return _qdl.validate_before_admission(profile, config, policy_limits, env=_make_env(), recovery=recovery)\n"
        "def recover_custody_inventory(grant, claim, attempt_dir):\n"
        "    return _qdl.recover_custody_inventory(grant, claim, attempt_dir, env=_make_env())\n"
        "def launch(grant, claim, attempt_dir, *, intent_receipt=None):\n"
        "    return _qdl.launch(grant, claim, attempt_dir, intent_receipt=intent_receipt, env=_make_env())\n"
        "def observe_live(inventory, attempt_dir):\n"
        "    return _qdl.observe_live(inventory, attempt_dir, env=_make_env())\n"
        "def stop(inventory, attempt_dir):\n"
        "    return _qdl.stop(inventory, attempt_dir, env=_make_env())\n"
        "def observe(inventory, attempt_dir):\n"
        "    return _qdl.observe(inventory, attempt_dir, env=_make_env())\n"
        "def dispatch(inventory, attempt_dir, incarnation, expires_mono_ns, *, based_on_frame=None, action=None, expectation=None):\n"
        "    return _qdl.dispatch(inventory, attempt_dir, incarnation, expires_mono_ns, based_on_frame=based_on_frame, action=action, expectation=expectation, env=_make_env())\n"
        "def activate_desk_incarnation(inventory, attempt_dir, *, launch_receipt=None):\n"
        "    return _qdl.activate_desk_incarnation(inventory, attempt_dir, launch_receipt=launch_receipt, env=_make_env())\n"
        "def observe_touches(inventory, attempt_dir, stage):\n"
        "    return _qdl.observe_touches(inventory, attempt_dir, stage, env=_make_env())\n",
        encoding="utf-8",
    )

    kill_env = qdl.LaunchEnv(
        setup_path=setup_path, docker_path=docker_guard, go_path=go_guard,
        core_bin_path=real_core_bin, daemon_adapter_bin_path=real_adap_bin,
        cgroup_root=desks_cg, runtime_root=runtime_root, shm_base=shm_root,
        startup_timeout_s=120.0, retire_timeout_s=35.0, allow_synthetic_cgroup_for_tests=False,
    )

    td = tools_desk.QemuDesk()
    td.setUp()
    try:
        fx = td.fx
        fx.boot = BOOT_ID.read_text(encoding="ascii").strip()
        fx.proc = Path("/proc")
        fx.cgroups = desks_cg
        fx.runtime = runtime_root
        td.policy = guardian_limits

        base_prof = decode(qdl.DEFAULT_PROFILE_PATH.read_bytes())
        with qdl.resolve_launch_spec(base_prof, guardian_limits=guardian_limits, verify_profile_pins=False, env=kill_env) as spec:
            enrolled = {
                **base_prof,
                "guardian_policy_sha256": guardian_jcs,
                "image": {
                    **base_prof["image"],
                    "image_sha256": spec.image_sha256,
                    "runtime_sha256": spec.runtime_sha256,
                    "config_sha256": spec.config_sha256,
                },
            }
        wire.VALIDATORS["capsule_profile"].validate(enrolled)
        pin = wire.digest(enrolled)
        td.profile = enrolled
        td.pin = pin
        fx.config["cgroup_root"] = str(desks_cg)
        fx.config["runtime_root"] = str(runtime_root)
        fx.config["profiles"] = {
            pin: {
                **fx.pins(enrolled),
                "guardian_path": str(guard_file),
                "guardian_sha256": guardian_jcs,
                "outer_scope_cap_bytes": guardian_limits["memory_max"],
            }
        }
        demand = dict.fromkeys(tools_desk.scale.DIMENSIONS, 0)
        demand.update(cpu_slots=16, disk_bytes=1024 ** 3, disk_inodes=4, pids=256, seat_slots=1)
        slots = [tools_desk.scale.Slot(f"desk-kp-{i}", "xpra", pin, demand) for i in range(3)]
        fx.now = time.monotonic_ns()
        fx.config["grant_ttl_ns"] = 180_000_000_000
        fx.config["accepted_grant_ttl_ns"] = [180_000_000_000]
        td.headroom = replace(td.headroom, boot_id=fx.boot, sampled_mono_ns=fx.now, vision_slots=3)
        fx.service = fx.make_service()

        orig_execute = fx.service.execute
        def _synced_execute(*a, **kw):
            fx.now = max(fx.now, time.monotonic_ns())
            return orig_execute(*a, **kw)
        fx.service.execute = _synced_execute
        orig_release = fx.service.release
        def _synced_release(*a, **kw):
            fx.now = max(fx.now, time.monotonic_ns())
            return orig_release(*a, **kw)
        fx.service.release = _synced_release
        fx.service.custody.desk_fence = td.fence
        fx.service.witnesses[td.peer.owner] = fx.service.witnesses[tools_desk.OWNER]
        fx.service.desk_capacity = tools_desk.scale.DeskCapacity(
            slots,
            lambda: replace(td.headroom, sampled_mono_ns=fx.now),
            5,
            {pin: guardian_limits},
            guardian_digests={pin: guardian_jcs},
            read_guardian=lambda pins: (guardian_limits, wire.digest(decode(Path(pins["guardian_path"]).read_bytes()))),
        )

        journal = ws / "journal"
        journal.mkdir(mode=0o700)
        ledger = ws / "LIVE_LINES.jsonl"
        ledger.touch()
        prof_file = ws / "profile.json"
        write_record(prof_file, enrolled)

        owner_cfg = ws / "owner.json"
        write_record(owner_cfg, {
            "mode": "TOOLS_SOCKET",
            "desk_id": "desk-primary",
            "host_id": fx.config["host_id"],
            "socket_path": str(fx.endpoint),
            "contract_root": str(wire.SCHEMA_ROOT),
            "journal_root": str(journal),
            "live_lines": str(ledger),
            "cgroup_root": str(desks_cg),
            "runtime_root": str(runtime_root),
            "evidence_root": str(fx.evidence),
            "proc_root": "/proc",
            "tools_signer": {"iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1], "key_path": str(fx.private_keys["tools"][1])},
            "main_signer": {"iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1], "key_path": str(fx.private_keys["main"][0])},
            "profile": {"path": str(prof_file), "sha256": pin},
            "guardian": {"path": str(guard_file), "sha256": guardian_jcs, "digest_mode": "jcs-sha256"},
            "adapter": {"path": str(wrapper_adapter), "sha256": hash_bytes(wrapper_adapter.read_bytes())},
        })

        assert pin == preflight.DESK_PROFILE_SHA256, f"measured pin {pin} != preflight.DESK_PROFILE_SHA256 {preflight.DESK_PROFILE_SHA256}"
        preflight.active_invocation = lambda: (host_inv_id, 1)
        with ledger.open("a", encoding="utf-8") as lf:
            lf.write(json.dumps({
                "front": "Tools", "what": "fcbootl-next", "event": "READY",
                "socket": str(fx.endpoint), "unit": preflight.UNIT.removesuffix(".service"),
                "revision": preflight.TOOLS_REVISION, "invocation_id": host_inv_id,
                "desk": True, "profiles": [preflight.DESK_PROFILE_SHA256],
            }) + "\n")

        def _make_kp_lane(idx):
            lg = ws / f"LIVE_LINES_KP{idx}.jsonl"
            lg.write_text(
                json.dumps({
                    "front": "Tools", "what": "fcbootl-next", "event": "READY",
                    "socket": str(fx.endpoint), "unit": preflight.UNIT.removesuffix(".service"),
                    "revision": preflight.TOOLS_REVISION, "invocation_id": host_inv_id,
                    "desk": True, "profiles": [preflight.DESK_PROFILE_SHA256],
                }) + "\n",
                encoding="utf-8",
            )
            os.chmod(lg, 0o600)
            oc = ws / f"owner-kp{idx}.json"
            write_record(oc, {**read_record(owner_cfg), "live_lines": str(lg)})
            return lg, oc

        def run_driver_sub(run_id, mode, oc_path=owner_cfg, lg_path=ledger, timeout_s=90):
            res = subprocess.run(
                [
                    sys.executable, "-B", "-c",
                    (
                        "import b5_desk_driver as driver, b5_desk_preflight as preflight\n"
                        f"preflight.active_invocation = lambda: ({host_inv_id!r}, 1)\n"
                        f"raise SystemExit(driver.main(['--inside-owner', '--config', {str(oc_path)!r}, '--run-id', {run_id!r}, {mode!r}, '--live-lines', {str(lg_path)!r}]))\n"
                    ),
                ],
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                env={
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                    "PYTHONPATH": os.pathsep.join(sys.path),
                    "VP_PYDEPS": os.environ.get("VP_PYDEPS", ""),
                },
                timeout=timeout_s, check=False,
            )
            body = json.loads(res.stdout.strip()) if res.stdout.strip() else {"_empty_stdout": True, "stderr": res.stderr}
            if res.returncode and mode == "--open":
                attempt = journal / f"desk-{run_id}"
                startup = qdl.read_custodian_startup_evidence(attempt)
                if startup:
                    print("[HARNESS_CUSTODIAN_STARTUP] " + json.dumps(startup, sort_keys=True),
                          file=sys.__stderr__, flush=True)
                evidence = qdl.read_custodian_refusal_evidence(attempt)
                if evidence.get("code") == "DESK_CAPSULE_START_FAILED" and "native_stage" in evidence:
                    evidence["run_id"] = run_id
                    print("[HARNESS_NATIVE_REFUSAL] " + json.dumps(evidence, sort_keys=True), file=sys.__stderr__, flush=True)
            return res.returncode, body, res.stderr

        def _ac10_kill_scoped_member(scope_path, pid):
            parsed = qdl._safe_read_stat(Path("/proc"), pid)
            if parsed in ("ABSENT", None) or parsed[0] in (b"Z", b"X", b"x"):
                return
            sfd = os.open(scope_path, qdl.DIRECTORY_FLAGS)
            try:
                sst = os.fstat(sfd)
                pfd = os.pidfd_open(pid, 0)
                try:
                    qdl.ac10_checked_kill(
                        pid, signal.SIGKILL,
                        pidfd=pfd,
                        expected_ticks=str(parsed[1]),
                        expected_boot_id=fx.boot,
                        scope_fd=sfd,
                        scope_identity=(sst.st_dev, sst.st_ino),
                        proc_root=Path("/proc"),
                    )
                finally:
                    os.close(pfd)
            finally:
                os.close(sfd)

        with td.server():
            # === Kill Point A (CRITICAL 1): Abrupt SIGKILL BEFORE spawn (before spawn-gate-outcome.json / vm-holders.json) ===
            run_kp1 = "6" * 32
            att_kp1 = journal / f"desk-{run_kp1}"
            att_kp1.mkdir(mode=0o700)
            write_record(att_kp1 / "pause-at-spawn.json", {"pause": True})
            res_kp1 = {}
            th_kp1 = threading.Thread(target=lambda: res_kp1.update(res=run_driver_sub(run_kp1, "--open")), daemon=True)
            th_kp1.start()
            paused_path = att_kp1 / "spawn-gate-paused.json"
            deadline_kp1 = time.monotonic() + 60
            while time.monotonic() < deadline_kp1 and th_kp1.is_alive():
                if paused_path.is_file():
                    candidate = read_record(att_kp1 / "desk-custody.json")
                    if "custodian" in candidate:
                        break
                time.sleep(0.05)
            assert paused_path.is_file() and th_kp1.is_alive(), "KP1 did not reach the native pre-spawn hold"
            paused = read_record(paused_path)
            cust_kp1 = read_record(att_kp1 / "desk-custody.json")
            assert qdl._verify_custody_record(cust_kp1)
            assert paused["schema"] == "vp.spawn_gate_paused/v1"
            for binding in ("attempt_id", "incarnation", "launch_token"):
                assert paused[binding] == cust_kp1[binding]
            assert cust_kp1["phase"] == "birthing" and "custodian" in cust_kp1
            scope_kp1 = Path(cust_kp1["scope"]["path"])
            scope_pids = [int(x) for x in (scope_kp1 / "cgroup.procs").read_text(encoding="ascii").split()]
            assert paused["entry_pid"] in scope_pids
            assert not (att_kp1 / "spawn-gate-outcome.json").exists()
            assert not (att_kp1 / "spawn-gate-release.json").exists()
            for spid in scope_pids:
                _ac10_kill_scoped_member(scope_kp1, spid)
            th_kp1.join(timeout=45)
            assert not th_kp1.is_alive()
            assert not (att_kp1 / "desk-never-spawned.json").exists(), "KP1 must NEVER write desk-never-spawned.json!"
            rc_skp1, stop_kp1, _ = run_driver_sub(run_kp1, "--stop")
            assert rc_skp1 != 0 and stop_kp1["code"] == "DESK_CUSTODY_UNPROVED", stop_kp1
            assert not (att_kp1 / "desk-never-spawned.json").exists()
            assert read_record(att_kp1 / "scope-populated-zero.json")["populated"] == 0
            assert not scope_kp1.exists()
            charge_after_kp1 = fx.total_charge()
            assert charge_after_kp1 > 0

            # === Kill Point B (CRITICAL 1): Abrupt SIGKILL IMMEDIATELY AFTER real q.Start() BEFORE post-start born/spawned records! ===
            lg_kp2, oc_kp2 = _make_kp_lane(2)
            run_kp2 = "7" * 32
            att_kp2 = journal / f"desk-{run_kp2}"
            att_kp2.mkdir(mode=0o700)
            write_record(att_kp2 / "pause-after-qemu-start.json", {"pause": True})
            res_kp2 = {}
            th_kp2 = threading.Thread(target=lambda: res_kp2.update(res=run_driver_sub(run_kp2, "--open", oc_kp2, lg_kp2)), daemon=True)
            th_kp2.start()
            for _ in range(1200):
                if (att_kp2 / "after-qemu-start-paused.json").is_file() or not th_kp2.is_alive():
                    break
                time.sleep(0.05)
            assert (att_kp2 / "after-qemu-start-paused.json").is_file(), f"KP2 did not pause after q.Start(): {res_kp2}"
            paused_after = read_record(att_kp2 / "after-qemu-start-paused.json")
            real_qemu_kp2 = int(paused_after["qemu_pid"])
            assert real_qemu_kp2 > 1 and Path(f"/proc/{real_qemu_kp2}").exists()
            # Prove pre-start durable birth intent WAS ALREADY fsynced BEFORE q.Start()!
            pre_outcome_kp2 = read_record(att_kp2 / "spawn-gate-outcome.json")
            assert pre_outcome_kp2["spawn_in_progress"] is True and pre_outcome_kp2["spawned"] is False, pre_outcome_kp2
            cust_kp2 = read_record(att_kp2 / "desk-custody.json")
            holders_kp2_p = Path(cust_kp2["capsule_dir"]["path"]) / "vmrt" / "vm-holders.json"
            assert holders_kp2_p.is_file()
            assert read_record(holders_kp2_p)["phase"] == "spawning"
            scope_kp2 = Path(cust_kp2["scope"]["path"])
            # Kill Custodian + srf-vm-entry BEFORE post-start records while real qemu-system-aarch64 is running!
            _ac10_kill_scoped_member(scope_kp2, int(cust_kp2["custodian"]["pid"]))
            _ac10_kill_scoped_member(scope_kp2, int(paused_after["entry_pid"]))
            th_kp2.join(timeout=45)
            assert not (att_kp2 / "desk-never-spawned.json").exists(), "KP2 must NEVER write desk-never-spawned.json!"
            rc_skp2, stop_kp2, _ = run_driver_sub(run_kp2, "--stop", oc_kp2, lg_kp2)
            assert rc_skp2 != 0 and stop_kp2["code"] == "DESK_CUSTODY_UNPROVED", stop_kp2
            assert not (att_kp2 / "desk-never-spawned.json").exists()
            assert read_record(att_kp2 / "scope-populated-zero.json")["populated"] == 0
            assert not scope_kp2.exists()
            assert not Path(f"/proc/{real_qemu_kp2}").exists(), "Real QEMU must be reaped with scope!"
            charge_after_kp2 = fx.total_charge()
            assert charge_after_kp2 > charge_after_kp1

            # === Kill Point C (Post-ready Custodian SIGKILL under unshare -Urpf -> DESK_EXIT_UNOBSERVED holding charge!) ===
            lg_kp3, oc_kp3 = _make_kp_lane(3)
            run_kp3 = "8" * 32
            rc_okp3, opened_kp3, err_okp3 = run_driver_sub(run_kp3, "--open", oc_kp3, lg_kp3)
            att_kp3 = journal / f"desk-{run_kp3}"
            assert rc_okp3 == 0 and opened_kp3["outcome"] == "opened"
            cust_kp3 = read_record(att_kp3 / "desk-custody.json")
            scope_kp3 = Path(cust_kp3["scope"]["path"])
            qemu_kp3 = int(cust_kp3["vm_holders"]["qemu_pid"])
            _ac10_kill_scoped_member(scope_kp3, int(cust_kp3["custodian"]["pid"]))
            for _ in range(100):
                st_c3 = qdl._safe_read_stat(Path("/proc"), int(cust_kp3["custodian"]["pid"]))
                if st_c3 == "ABSENT" or (st_c3 is not None and st_c3[0] in (b"Z", b"X", b"x")):
                    break
                time.sleep(0.02)
            rc_skp3, stop_kp3, _ = run_driver_sub(run_kp3, "--stop", oc_kp3, lg_kp3)
            assert rc_skp3 != 0 and stop_kp3["code"] == "DESK_EXIT_UNOBSERVED", stop_kp3
            assert read_record(att_kp3 / "scope-populated-zero.json")["populated"] == 0
            assert not scope_kp3.exists()
            assert not Path(f"/proc/{qemu_kp3}").exists()
            charge_after_kp3 = fx.total_charge()
            assert charge_after_kp3 > charge_after_kp2

            print(json.dumps({
                "ok": True,
                "kp1_before_spawn_unproved": True,
                "kp1_receipt": {"paused": True, "spawn_proved": False, "populated": 0, "charge_held": True},
                "kp2_after_qemu_start_spawning_verified_and_reaped": True,
                "kp3_post_ready_unobserved": True,
                "held_charges": [charge_after_kp1, charge_after_kp2, charge_after_kp3],
            }))
    finally:
        for _sc in list(desks_cg.glob("*.scope")):
            try:
                if (_sc / "cgroup.kill").exists():
                    (_sc / "cgroup.kill").write_text("1\n", encoding="ascii")
                time.sleep(0.05)
                _sc.rmdir()
            except OSError:
                pass
        td.doCleanups()
"""


class GuestDispatchWireTest(unittest.TestCase):
    def test_guest_dispatch_distinguishes_refused_proposal_from_missing_receipt(self):
        registration = {
            role: {"endpoint": {"component": role, "instance": f"{role}-1"},
                   "hello": {"schema": "hello/v0.2", "component": role}}
            for role in ("agent", "core")
        }
        cases = (
            ("admitted", "CORE_LANE_CLOSED", False, None, False),
            ("admitted", "CORE_RECEIPT_MISSING", False, None, True),
            (None, "CORE_LANE_CLOSED", False, None, False),
            (None, "CORE_VERDICT_TIMEOUT", False, None, True),
            ("refused", "SURFACE_NOT_AGENT_CONTROLLED", True, None, False),
            ("admitted", "CONTROL_REVOKED", True, "matched", False),
            ("admitted", "CORE_LANE_CLOSED", False, "foreign", False),
            ("admitted", "CORE_LANE_CLOSED", False, "already_delivered", False),
        )
        for decision, code, undelivered, gate_case, hold_open in cases:
            with self.subTest(decision=decision, gate=gate_case, hold_open=hold_open), tempfile.TemporaryDirectory(prefix="b5-wire-") as directory:
                root = Path(directory)
                path = root / "core.sock"
                write_record(root / "desk-custody.json", {"capsule": {
                    "surface_id": "surface-1", "core_socket_path": str(path),
                    "core_session_id": "s-1", "core_regs": registration,
                }})
                gate_binding = {"attempt_id": "a-1", "surface_id": "surface-1"}
                old_event = {**gate_binding, "proposal_id": "older-proposal", "reason": "grant_expired", "outcome": "refused"}
                write_record(root / "guest-input-gate.json", {"schema": "vp.guest_input_gate_evidence/v1",
                             "attempt_id": "a-1", "incarnation": "i-1", "events": [old_event] * 64})
                with socket.socket(socket.AF_UNIX) as server:
                    server.bind(str(path))
                    server.listen()
                    server.settimeout(4)
                    errors = []

                    def receive():
                        try:
                            peer, _ = server.accept()
                            with peer, peer.makefile("rb") as reader:
                                peer.settimeout(4)
                                self.assertEqual(decode(reader.readline(65_537))["body"], registration["agent"]["hello"])
                                peer.sendall(canonical({"body": registration["core"]["hello"]}) + b"\n")
                                proposal = decode(reader.readline(65_537))["body"]
                                self.assertEqual(proposal["schema"], "action_proposal/v0.2")
                                self.assertEqual(proposal["action"], {"type": "type", "text": "Atalaya"})
                                verdict = {"schema": "action_verdict/v0.2", "proposal_id": proposal["proposal_id"],
                                           "decision": decision}
                                if decision == "refused":
                                    verdict["reason_code"] = "SURFACE_NOT_AGENT_CONTROLLED"
                                if decision is not None:
                                    peer.sendall(canonical({"body": verdict}) + b"\n")
                                if gate_case is not None:
                                    # The guest records its refusal, then the lane closes
                                    # without a receipt.
                                    gate_doc = read_record(root / "guest-input-gate.json")
                                    proposal_id = proposal["proposal_id"] if gate_case != "foreign" else "other-proposal"
                                    if gate_case == "already_delivered":
                                        gate_doc["events"].append({**gate_binding, "proposal_id": proposal_id,
                                                                   "reason": "ok", "outcome": "delivered"})
                                    gate_doc["events"].append({**gate_binding, "proposal_id": proposal_id,
                                                               "reason": "control_revoked", "outcome": "withdrawn"})
                                    gate_doc["events"] = gate_doc["events"][-64:]
                                    write_record(root / "guest-input-gate.json", gate_doc, replace=True)
                                if hold_open:
                                    self.assertEqual(reader.read(1), b"")
                        except (OSError, ValueError, AssertionError, KeyError) as error:
                            errors.append(error)

                    thread = threading.Thread(target=receive, daemon=True)
                    thread.start()
                    try:
                        with patch.object(qdl, "observe_live", return_value={"ok": True}):
                            result = qdl.dispatch({"incarnation": "i-1", "claim": {"attempt_id": "a-1"}}, root, "i-1",
                                                  time.monotonic_ns() + 10_000_000_000,
                                                  based_on_frame={"generation": 1, "sha256": "a" * 64},
                                                  action={"type": "type", "text": "Atalaya"}, action_timeout_s=0.5)
                    finally:
                        thread.join(5)
                    self.assertFalse(thread.is_alive())
                    self.assertEqual(errors, [])
                self.assertEqual(result, {"dispatches": 0, "code": code, "undelivered": undelivered})

    def test_core_dispatch_journal_is_bound_to_attempt_surface_and_proposal(self):
        with tempfile.TemporaryDirectory(prefix="b5-wire-") as directory:
            root = Path(directory)
            state = root / "core-state"
            cap = {"core_session_id": "s-1", "core_state_dir": str(state), "surface_id": "surface-1"}
            session = state / "metaviewer/sessions/s-1"
            events = session / "events"
            events.mkdir(parents=True, mode=0o700)
            write_record(session / "checkpoint.json", {"count": 3})
            proposal_id = "b5-disp-0123456789abcdef"
            rows = (
                ({"event": "Propose", "envelope": {"body": {"proposal_id": proposal_id, "surface_id": "surface-1"}}},
                 "admitted", {}),
                ({"event": "Dispatch", "proposal_id": proposal_id}, "executed", {"dispatch": True}),
                ({"event": "Lifecycle", "surface_id": "surface-1"}, "surface_changed",
                 {"cancelled": [proposal_id], "cancellation_reason": "SURFACE_NOT_AGENT_CONTROLLED"}),
            )
            for seq, (inp, kind, outcome) in enumerate(rows, 1):
                write_record(events / f"{seq}.json", {
                    "schema": "metaviewer.event/v1", "envelope": {"session_id": "s-1"}, "input": inp,
                    "record": {"core_seq": seq, "kind": kind}, "outcome": {"core_seq": seq, **outcome},
                })
            self.assertEqual(qdl._proposal_journal_evidence(root, cap, proposal_id), {
                "core_seq": 3, "core_admitted": True, "core_dispatched": True,
                "core_cancellation_reason": "SURFACE_NOT_AGENT_CONTROLLED",
            })
            self.assertEqual(qdl._proposal_journal_evidence(root, cap, "foreign-proposal"), {})
            self.assertEqual(qdl._proposal_journal_evidence(root, {**cap, "surface_id": "foreign"}, proposal_id), {})

    def test_missing_receipt_maps_a_fresh_gate_refusal_and_never_a_bare_timeout(self):
        for reason, code in (("control_revoked", "CONTROL_REVOKED"),
                             ("grant_expired", "DESK_EXPIRED"),
                             ("desk_replaced", "DESK_REPLACED"),
                             ("stop_fenced", "DESK_STOPPED")):
            with self.subTest(reason=reason):
                self.assertEqual(qdl._receipt_missing_outcome(reason),
                                 {"dispatches": 0, "undelivered": True, "code": code})
        for reason in (None, "handoff_authorized", "guest_commit_failed"):
            with self.subTest(reason=reason):
                self.assertEqual(qdl._receipt_missing_outcome(reason),
                                 {"dispatches": 0, "undelivered": False, "code": "CORE_RECEIPT_MISSING"})

    def test_native_receipt_requires_an_explicit_zero_to_prove_no_input(self):
        evidence = {"focus_verified": False, "input_mono_ns": 0}
        self.assertTrue(qdl._native_desk_input_unattempted(evidence))
        for uncertain in ({}, {"focus_verified": False}, {"input_mono_ns": 0},
                          {**evidence, "input_mono_ns": 1}, {**evidence, "input_mono_ns": False}):
            with self.subTest(evidence=uncertain):
                self.assertFalse(qdl._native_desk_input_unattempted(uncertain))

class QemuDeskLaunchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        launcher = _HEADLESS_DIR / "qemu_desk_launch.py"
        qualification.require_custodian_imports(sys.executable, launcher)
        try:
            measured = qualification.measure_profile()
            qualification.verify_source_closure(_REPO_ROOT, measured)
            pinned_python = Path(measured["resolved_spec"]["runtime_closure"]["executables"]["python"]["path"])
            if pinned_python != Path(sys.executable).resolve():
                qualification.require_custodian_imports(pinned_python, launcher)
            print(f"[HARNESS_CLOSURE] image={measured['image_id']} "
                  f"manifest={measured['closure_manifest_sha256']} "
                  f"profile={measured['candidate_profile_jcs_sha256']}", file=sys.stderr, flush=True)
            qualification.wait_for_headroom()
        except qdl.LaunchRefusal as error:
            print(f"[HARNESS_PREFLIGHT_REFUSAL] {error.reply['code']} {error.reply['reason']}",
                  file=sys.stderr, flush=True)
            raise

    def tearDown(self):
        qdl.reset_bound_owner()

    def test_offline_notepad_vm_resolution_is_repeat_stable_and_side_effect_free(self):
        """Measure the real host notepad-vm direct-QEMU capsule profile twice with zero Docker/Go calls."""
        with tempfile.TemporaryDirectory() as no_bin_tmp:
            no_docker = Path(no_bin_tmp) / "no-docker"
            no_docker.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(no_docker, 0o755)
            no_go = Path(no_bin_tmp) / "no-go"
            no_go.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(no_go, 0o755)
            offline_env = qdl.LaunchEnv(setup_path=qualification.qualification_setup_path(),
                                        docker_path=no_docker, go_path=no_go)
            m1 = qdl.measure_notepad_vm_profile(env=offline_env)
            m2 = qdl.measure_notepad_vm_profile(env=offline_env)
        for key in (
            "adapter_sha256",
            "closure_manifest_sha256",
            "image_id",
            "runtime_sha256",
            "config_sha256",
            "guardian_raw_sha256",
            "guardian_jcs_sha256",
            "baseline_profile_jcs_sha256",
            "candidate_profile_jcs_sha256",
        ):
            self.assertEqual(m1[key], m2[key], key)
        # The installed seed record and the private memory enrollment are both
        # pinned; the measured pair must match one of them and its own guardian.
        self.assertIn(m1["candidate_profile_jcs_sha256"], qualification.qualified_profiles())
        self.assertEqual(m1["baseline_profile_jcs_sha256"], m1["candidate_profile_jcs_sha256"])
        self.assertEqual(m1["guardian_jcs_sha256"], m1["candidate_profile"]["guardian_policy_sha256"])

        closure = m1["resolved_spec"]["runtime_closure"]
        self.assertEqual(closure["schema"], "vp.qemu_desk_runtime_closure/v2")
        self.assertEqual(closure["launch_mode"], "direct_qemu_scoped_custodian")
        self.assertNotIn("docker", closure["executables"])
        for req_exec in (
            "python", "launcher", "metaviewer_core", "mv_daemon_adapter",
            "srf_identity_admin", "srf_identity_surface", "srf_vm_entry",
            "qemu_binary", "qemu_loader", "qemu_img", "mke2fs", "xpra",
        ):
            self.assertIn(req_exec, closure["executables"])
        for req_guest in (
            "srf_vm_entry_sha256",
            "qemu_binary_sha256",
            "qemu_loader_sha256",
            "qemu_libs_sha256",
            "qemu_data_sha256",
            "kernel_in_closure",
            "rootfs_in_closure",
            "manifest_in_closure",
        ):
            self.assertIn(req_guest, closure["vm_guest_inputs"])

        cfg = m1["resolved_spec"]["canonical_config"]
        self.assertEqual(cfg["schema"], "vp.qemu_desk_launch_config/v2")
        self.assertEqual(cfg["docker_births"], 0)
        self.assertEqual(cfg["transport"]["guest_endpoint"], "/run/srfview/xpra.sock")
        self.assertEqual(cfg["transport"]["readiness_probe"], "native_xpra_bencode_hello_and_clean_disconnect")

        with qdl.resolve_launch_spec(
            m1["candidate_profile"],
            guardian_limits=qdl.parse_desk_guardian(read_record(qdl.DEFAULT_GUARDIAN_PATH)),
            env=offline_env,
            verify_profile_pins=True,
            keep_fds=True,
        ) as live_spec:
            for fd_key in ("python", "metaviewer_core", "qemu_binary", "qemu_loader", "srf_vm_entry"):
                self.assertGreaterEqual(live_spec.open_fds[fd_key], 0)
                self.assertFalse(os.get_inheritable(live_spec.open_fds[fd_key]))

    def test_native_xpra_probe_rejects_plain_http_stale_socket_and_severed_bridge(self):
        """Verify native 'P'-framed bencode hello + disconnect probe and negative HTTP/stale/severed controls."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1. Stale socket -> False
            stale = base / "stale.sock"
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.bind(str(stale))
            s.close()
            self.assertFalse(qdl.probe_xpra_socket(stale, timeout_s=0.5))

            # 2. Plain HTTP 200 OK server -> False
            http_sock = base / "http.sock"
            http_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            http_srv.bind(str(http_sock))
            http_srv.listen(4)
            stop_http = threading.Event()
            def _serve_http():
                http_srv.settimeout(0.2)
                while not stop_http.is_set():
                    try:
                        c, _ = http_srv.accept()
                    except OSError:
                        continue
                    with c:
                        try:
                            c.recv(1024)
                            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
                        except OSError:
                            pass
            th_h = threading.Thread(target=_serve_http, daemon=True)
            th_h.start()
            try:
                self.assertFalse(qdl.probe_xpra_socket(http_sock, timeout_s=1.0))
            finally:
                stop_http.set()
                http_srv.close()
                th_h.join(timeout=2)

            # 3. Severed bridge (accepts connection then closes immediately without hello) -> False
            sev_sock = base / "severed.sock"
            sev_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sev_srv.bind(str(sev_sock))
            sev_srv.listen(4)
            stop_sev = threading.Event()
            def _serve_sev():
                sev_srv.settimeout(0.2)
                while not stop_sev.is_set():
                    try:
                        c, _ = sev_srv.accept()
                        c.close()
                    except OSError:
                        continue
            th_s = threading.Thread(target=_serve_sev, daemon=True)
            th_s.start()
            try:
                self.assertFalse(qdl.probe_xpra_socket(sev_sock, timeout_s=1.0))
            finally:
                stop_sev.set()
                sev_srv.close()
                th_s.join(timeout=2)

            # 4. Native xpra 'P'-framed bencoded hello + disconnect server -> True, wrong peer PID -> False
            xpra_sock = base / "xpra.sock"
            xpra_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            xpra_srv.bind(str(xpra_sock))
            xpra_srv.listen(8)
            stop_xpra = threading.Event()
            disconnects = []
            def _serve_xpra():
                xpra_srv.settimeout(0.2)
                while not stop_xpra.is_set():
                    try:
                        c, _ = xpra_srv.accept()
                    except OSError:
                        continue
                    with c:
                        c.settimeout(2.0)
                        try:
                            pkt = qdl.recv_xpra_packet(c)
                            if pkt and pkt[0] == b"hello":
                                c.sendall(qdl.pack_xpra_packet(["hello", {"version": "3.1.5"}]))
                                d_pkt = qdl.recv_xpra_packet(c)
                                if d_pkt and d_pkt[0] == b"disconnect":
                                    disconnects.append(d_pkt[1])
                        except Exception:
                            pass
            th_x = threading.Thread(target=_serve_xpra, daemon=True)
            th_x.start()
            try:
                self.assertTrue(
                    qdl.probe_xpra_socket(
                        xpra_sock, probe_token="tok123", expected_peer_pid=os.getpid(), timeout_s=2.0
                    )
                )
                self.assertEqual(len(disconnects), 2)
                self.assertFalse(
                    qdl.probe_xpra_socket(
                        xpra_sock, probe_token="tok123", expected_peer_pid=os.getpid() + 99999, timeout_s=1.0
                    )
                )
            finally:
                stop_xpra.set()
                xpra_srv.close()
                th_x.join(timeout=2)

    def test_guardian_policy_jcs_and_r34_typed_refusals(self):
        """Verify strict JCS guardian checks (IntegerDomainError, FloatDomainError, RecursionError, duplicate, malformed)."""
        with tempfile.TemporaryDirectory() as tmp:
            fx = _make_fake_fixture(tmp)
            retry = ["b5-desk", "--config", str(Path(tmp) / "owner.json"), "--run-id", "a" * 32, "--open"]
            raw_guardian_sha = hash_bytes(fx["guardian_path"].read_bytes())
            self.assertNotEqual(raw_guardian_sha, fx["guardian_jcs"])

            _, limits = driver.load_guardian_policy(
                {"guardian": {"path": str(fx["guardian_path"]), "sha256": fx["guardian_jcs"]}},
                fx["profile"],
                retry,
            )
            self.assertEqual(limits["memory_max"], 8 * 1024 ** 3)

            with self.assertRaises(qdl.LaunchRefusal) as no_lim:
                qdl.resolve_launch_spec(fx["profile"], guardian_limits=None, env=fx["env"], recovery=retry)
            self.assertEqual(no_lim.exception.reply["code"], "DESK_GUARDIAN_POLICY_MISMATCH")
            self.assertEqual(no_lim.exception.reply["next_command"]["argv"], retry)

            raw_profile = {**fx["profile"], "guardian_policy_sha256": raw_guardian_sha}
            with self.assertRaises(driver.DriverRefusal) as raw_ctx:
                driver.load_guardian_policy(
                    {"guardian": {"path": str(fx["guardian_path"]), "sha256": fx["guardian_jcs"]}},
                    raw_profile,
                    retry,
                )
            self.assertEqual(raw_ctx.exception.reply["code"], "DESK_GUARDIAN_POLICY_MISMATCH")
            self.assertIn("JCS SHA-256", raw_ctx.exception.reply["reason"])

            deep_nested = (b'{"a":' * 1500) + b"1" + (b"}" * 1500)
            for label, bad_bytes in (
                ("duplicate", b'{"memory_high":1,"memory_high":2}'),
                ("malformed", b'{"memory_high":'),
                ("jcs_int_domain", b'{"memory_high":9007199254740993}'),
                ("jcs_float_domain", b'{"memory_high":1e400}'),
                ("recursion", deep_nested),
            ):
                with self.subTest(case=label):
                    bad_p = Path(tmp) / f"{label}-guardian.json"
                    bad_p.write_bytes(bad_bytes)
                    os.chmod(bad_p, 0o600)
                    with self.assertRaises(driver.DriverRefusal) as dup_ctx:
                        driver.load_guardian_policy(
                            {"guardian": {"path": str(bad_p), "sha256": "0" * 64}},
                            fx["profile"],
                            retry,
                        )
                    rep = dup_ctx.exception.reply
                    self.assertEqual(rep["code"], "DESK_GUARDIAN_POLICY_MISMATCH")
                    self.assertIsNone(rep["retry_after"])
                    self.assertEqual(rep["retry_on"], "owner_or_tools_evidence_changed")
                    self.assertEqual(rep["next_command"]["argv"], retry)

    def _check_native_refusal_evidence(self, attempt_dir):
        plan = dict(
            attempt_id="fixture-attempt", boot_id="fixture-boot", incarnation="fixture-incarnation",
            invocation_id="ab" * 16, intent_transaction_id="fixture-transaction",
            intent_receipt_sha256="ac" * 32, launch_token="private-launch-token", gate_hmac_key="ad" * 32,
        )
        bound = {key: value for key, value in plan.items() if key not in ("gate_hmac_key", "invocation_id")}
        outcome = dict(bound, schema="vp.spawn_gate_outcome/v1", scope_invocation_id=plan["invocation_id"],
                       gate_closed=False, spawned=True, spawn_in_progress=False, qemu_pid=42)
        grant_path = attempt_dir / "grant.json"
        marker = attempt_dir / "custodian-error.json"
        write_record(grant_path, {"attempt_id": plan["attempt_id"]})
        startup = attempt_dir / "custodian-startup.json"
        terminal = attempt_dir / "custodian-startup-exit.json"
        write_record(startup, {"stage": "imports", "failure": "dependency", "dependency": "rfc8785",
                               "reported_exit_status": 1, "raw": "/private/dependency-trace"})
        write_record(terminal, {"exit_status": None, "signal": None, "cgroup_v2": True,
                                "controllers": ["memory", "pids"], "scope_procs_writable": True})
        self.assertEqual(qdl.read_custodian_startup_evidence(attempt_dir), {
            "stage": "imports", "failure": "dependency", "dependency": "rfc8785", "reported_exit_status": 1,
            "exit_status": None, "signal": None, "cgroup_v2": True, "controllers": ["memory", "pids"],
            "scope_procs_writable": True,
        })
        write_record(startup, {"stage": "/private/path", "reported_exit_status": True}, replace=True)
        write_record(terminal, {"scope_procs_writable": "unknown", "controllers": ["memory", "unknown"]}, replace=True)
        self.assertEqual(qdl.read_custodian_startup_evidence(attempt_dir), {})
        startup.write_bytes(b" " * 1025)
        self.assertEqual(qdl.read_custodian_startup_evidence(attempt_dir), {})
        stage_detail = (
            "identity_unavailable: native start reported the identity unavailable (exit status 4): "
            "the identity may be exclusively held by a live capsule or by a lease abandoned by an earlier "
            "session; the adapter has no authority to reclaim a lease and no shipped native CLI reclaims it "
            "(ABSENT, do not invent); close the holder, or recover the lease out of band, before retrying "
            "[vm_start_refusal=view_socket]"
        )
        stage = qdl._native_vm_refusal_stage({"data": {"code": "IDENTITY_UNAVAILABLE", "detail": stage_detail}})
        self.assertEqual(stage, "view_socket")
        start_error = qdl.LaunchRefusal("DESK_CAPSULE_START_FAILED", "Core refused direct VM capsule creation.")
        for overrides, tamper, expected in (
            ({}, False, "spawned"),
            ({}, True, "unverified"),
            ({"attempt_id": "foreign-attempt"}, False, "unverified"),
            ({"gate_closed": True, "spawned": False, "qemu_pid": 0}, False, "closed_unspawned"),
        ):
            with self.subTest(spawn_state=expected, overrides=overrides):
                sealed = {**outcome, **overrides}
                mac = qdl._seal_gate_outcome_python(plan["gate_hmac_key"], sealed)
                sealed["gate_hmac"] = ("1" if mac[0] == "0" else "0") + mac[1:] if tamper else mac
                write_record(attempt_dir / "spawn-gate-outcome.json", sealed, replace=True)
                record = qdl._custodian_refusal_record(attempt_dir, plan, 123, start_error, stage)
                write_record(marker, record, replace=True)
                payload = marker.read_text(encoding="utf-8")
                self.assertNotIn("launch_token", payload)
                self.assertNotIn("private-launch-token", payload)
                self.assertNotIn("/", payload)
                self.assertEqual(qdl.read_custodian_refusal_evidence(attempt_dir), {
                    "attempt_id": plan["attempt_id"], "code": "DESK_CAPSULE_START_FAILED",
                    "elapsed_monotonic_ns": 123, "spawn_state": expected,
                    "native_exit_status": 4, "native_stage": "view_socket",
                })

        for code, detail in (
            ("IDENTITY_UNAVAILABLE", stage_detail.replace("view_socket", "unknown_stage")),
            ("IDENTITY_UNAVAILABLE", stage_detail + "x" * 512),
            ("IDENTITY_UNAVAILABLE", stage_detail + " trailing text"),
            ("CAPSULE_UNAVAILABLE", stage_detail),
        ):
            unknown = qdl._native_vm_refusal_stage({"reason_code": code, "detail": detail})
            self.assertIsNone(unknown)
            record = qdl._custodian_refusal_record(attempt_dir, plan, 123, start_error, unknown)
            self.assertNotIn("native_stage", record)
            self.assertNotIn("native_exit_status", record)

        stopped = qdl.LaunchRefusal("DESK_STOP_REQUESTED", "VM spawn gate fenced by concurrent stop request.")
        record = qdl._custodian_refusal_record(attempt_dir, plan, 123, stopped, stage)
        write_record(marker, record, replace=True)
        self.assertEqual(record["reason"], stopped.reply["reason"])
        self.assertNotIn("native_stage", qdl.read_custodian_refusal_evidence(attempt_dir))

        with tempfile.TemporaryDirectory(dir=attempt_dir) as vm_runtime:
            ready = Path(vm_runtime) / "ready.log"
            ready.write_bytes(b"REFUSED: guest REFUSED: program_readiness_timeout\n")
            ready.chmod(0o600)
            vm_fd = os.open(vm_runtime, qdl.DIRECTORY_FLAGS)
            try:
                record = qdl._custodian_refusal_record(attempt_dir, plan, 123, start_error, "readiness_refused",
                                                       vm_runtime_fd=vm_fd)
            finally:
                os.close(vm_fd)
        write_record(marker, record, replace=True)
        self.assertFalse(ready.exists())
        self.assertNotIn("IDENTITY_UNAVAILABLE", record["reason"])
        self.assertEqual(qdl.read_custodian_refusal_evidence(attempt_dir)["guest_readiness_reason"],
                         "program_readiness_timeout")
        write_record(marker, {**record, "guest_readiness_reason": "unrecognized_secret"}, replace=True)
        self.assertTrue(qdl.read_custodian_refusal_evidence(attempt_dir)["guest_readiness_unavailable"])
        write_record(grant_path, {"attempt_id": "different-attempt"}, replace=True)
        self.assertEqual(qdl.read_custodian_refusal_evidence(attempt_dir), {})

    def test_every_refusal_with_fakes_and_non_cgroupfs_rejection(self):
        """Exercise offline, intent-receipt, non-cgroupfs, custody, and touch-telemetry refusals with fakes."""
        with tempfile.TemporaryDirectory() as tmp:
            attempt_dir = Path(tmp) / "fixture-attempt"
            attempt_dir.mkdir(mode=0o700)
            self._check_native_refusal_evidence(attempt_dir)
            fx = _make_fake_fixture(tmp)
            env = fx["env"]
            prof = fx["profile"]
            limits = qdl.parse_desk_guardian(fx["guardian_doc"])

            for candidate in (
                {**prof, "profile_id": "wrong-desk"},
                {**prof, "backend": "docker"},
                {**prof, "trust_class": "untrusted"},
                {**prof, "credential_free": False},
                {**prof, "network_policy": {"mode": "open"}},
                {**prof, "persistence": {**prof["persistence"], "fork": True}},
                {**prof, "resources": {**prof["resources"], "vcpu": 8}},
                {**prof, "resources": {**prof["resources"], "swap_max_bytes": 1024}},
                {**prof, "image": {**prof["image"], "name": "wrong-image:0.1.0"}},
            ):
                with self.assertRaises(qdl.LaunchRefusal) as err:
                    qdl.resolve_launch_spec(candidate, guardian_limits=limits, env=env)
                self.assertEqual(err.exception.reply["code"], "DESK_PROFILE_INVALID")

            for field in ("runtime_sha256", "config_sha256"):
                tampered = deepcopy(prof)
                tampered["image"][field] = "f" * 64
                with self.assertRaises(qdl.LaunchRefusal) as err:
                    qdl.resolve_launch_spec(tampered, guardian_limits=limits, env=env)
                self.assertEqual(err.exception.reply["code"], "DESK_DIGEST_MISMATCH")

            orig_admin = fx["admin_path"].read_bytes()
            fx["admin_path"].write_bytes(orig_admin + b"tamper")
            with self.assertRaises(qdl.LaunchRefusal) as err:
                qdl.resolve_launch_spec(prof, guardian_limits=limits, env=env)
            self.assertEqual(err.exception.reply["code"], "DESK_RUNTIME_UNVERIFIED")
            fx["admin_path"].write_bytes(orig_admin)

            sym_core = Path(tmp) / "core-symlink"
            sym_core.symlink_to(fx["core_path"])
            sym_env = qdl.LaunchEnv(**{**vars(env), "core_bin_path": sym_core})
            with self.assertRaises(qdl.LaunchRefusal) as err:
                qdl.resolve_launch_spec(prof, guardian_limits=limits, env=sym_env)
            self.assertEqual(err.exception.reply["code"], "DESK_RUNTIME_UNVERIFIED")

            os.chmod(fx["core_path"], 0o777)
            with self.assertRaises(qdl.LaunchRefusal) as err:
                qdl.resolve_launch_spec(prof, guardian_limits=limits, env=env)
            self.assertEqual(err.exception.reply["code"], "DESK_RUNTIME_UNVERIFIED")
            os.chmod(fx["core_path"], 0o755)

            fake_kvm = Path(tmp) / "not-chardev"
            fake_kvm.write_bytes(b"x")
            with self.assertRaises(qdl.LaunchRefusal) as err:
                qdl.resolve_launch_spec(prof, guardian_limits=limits, env=qdl.LaunchEnv(**{**vars(env), "kvm_path": fake_kvm}))
            self.assertEqual(err.exception.reply["code"], "DESK_KVM_UNAVAILABLE")

            with self.assertRaises(qdl.LaunchRefusal) as err:
                qdl.resolve_launch_spec(prof, {"extra_devices": ["/dev/mem"]}, guardian_limits=limits, env=env)
            self.assertEqual(err.exception.reply["code"], "DESK_KVM_UNAVAILABLE")

            for bad_inspect in (
                lambda ref: {"Id": ref, "Os": "linux", "Architecture": "amd64", "Config": {"Entrypoint": ["/usr/local/bin/identity-entrypoint.sh"], "User": "10001:10001"}},
                lambda ref: {"Id": ref, "Os": "linux", "Architecture": "arm64", "Config": {"Entrypoint": ["/bin/sh"], "User": "10001:10001"}},
                lambda ref: {"Id": ref, "Os": "linux", "Architecture": "arm64", "Config": {"Entrypoint": ["/usr/local/bin/identity-entrypoint.sh"], "User": "0:0"}},
            ):
                with self.assertRaises(qdl.LaunchRefusal) as err:
                    qdl.resolve_launch_spec(prof, guardian_limits=limits, env=qdl.LaunchEnv(**{**vars(env), "docker_inspect": bad_inspect}))
                self.assertEqual(err.exception.reply["code"], "DESK_IMAGE_UNVERIFIED")

            # HIGH 3: Enrolled vm_closure in setup.json succeeds with unavailable Docker & Go binaries (docker_inspect=None)!
            no_docker_bin = Path(tmp) / "forbidden-docker"
            no_docker_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(no_docker_bin, 0o755)
            no_go_bin = Path(tmp) / "forbidden-go"
            no_go_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(no_go_bin, 0o755)
            offline_enrolled_env = qdl.LaunchEnv(
                **{**vars(env), "docker_path": no_docker_bin, "go_path": no_go_bin, "docker_inspect": None}
            )
            with qdl.resolve_launch_spec(prof, guardian_limits=limits, env=offline_enrolled_env) as off_spec:
                self.assertEqual(off_spec.runtime_sha256, prof["image"]["runtime_sha256"])

            # HIGH 3: Mandatory mke2fs and qemu-img convert (no empty build_valid_qcow2_v3 fallback)!
            ov_dir = Path(tmp) / "ov-fail-check"
            ov_dir.mkdir(mode=0o700)
            bad_tool = Path(tmp) / "fail-tool"
            bad_tool.write_text("#!/bin/sh\nexit 1\n", encoding="ascii")
            os.chmod(bad_tool, 0o755)
            ov_fd_dir = os.open(ov_dir, qdl.DIRECTORY_FLAGS)
            try:
                with self.assertRaises(qdl.LaunchRefusal) as mk_fail:
                    qdl.create_verified_private_overlay(
                        ov_fd_dir, ov_dir, 64 * 1024 * 1024, bad_tool, Path("/usr/bin/qemu-img"), ["b5-desk", "--stop"]
                    )
                self.assertEqual(mk_fail.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
                self.assertFalse((ov_dir / "private.qcow2").exists())

                with self.assertRaises(qdl.LaunchRefusal) as cv_fail:
                    qdl.create_verified_private_overlay(
                        ov_fd_dir, ov_dir, 64 * 1024 * 1024, Path("/usr/sbin/mke2fs"), bad_tool, ["b5-desk", "--stop"]
                    )
                self.assertEqual(cv_fail.exception.reply["code"], "DESK_CUSTODY_UNPROVED")
                self.assertFalse((ov_dir / "private.qcow2").exists())
            finally:
                os.close(ov_fd_dir)

            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives import serialization
            from fc_boot_owner import signing_key

            tools_priv = Ed25519PrivateKey.generate()
            (_, _, _), sign_tools = signing_key("viewpoint-tools", "tools-unit-1", tools_priv)
            tools_pub_pem = Path(tmp) / "tools-public-0644.pem"
            tools_pub_pem.write_bytes(
                tools_priv.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            )
            # HIGH 1: Public verifier PEM in mode 0o644 MUST be accepted via load_public_signer!
            os.chmod(tools_pub_pem, 0o644)

            boot_id = BOOT_ID.read_text(encoding="ascii").strip()
            attempt_id = "12345678" * 4
            attempt_dir = Path(tmp) / f"desk-{attempt_id}"
            attempt_dir.mkdir(mode=0o700)
            prof_file = Path(tmp) / "enrolled-profile.json"
            write_record(prof_file, prof)
            now_ns = time.monotonic_ns()
            grant = {
                "attempt_id": attempt_id, "boot_id": boot_id, "slot_id": "desk-0",
                "lease_id": "lease-0", "epoch": 1, "host_id": "local",
                "issued_mono_ns": str(now_ns),
                "expires_mono_ns": str(now_ns + 60_000_000_000),
            }
            claim = {
                "attempt_id": attempt_id, "boot_id": boot_id, "slot_id": "desk-0",
                "lease_id": "lease-0", "epoch": 1, "host_id": "local",
                "boot_owner": "local-user", "create_request_sha256": "c" * 64,
            }
            unsigned_intent = {
                "schema": "vp.desk_launch_intent_receipt/v1",
                "attempt_id": attempt_id, "boot_id": boot_id, "slot_id": "desk-0",
                "lease_id": "lease-0", "epoch": 1, "host_id": "local",
                "boot_owner": "local-user", "create_request_sha256": "c" * 64,
                "transaction_id": "d" * 32, "launch_token": "e" * 32,
                "begun_mono_ns": str(now_ns),
                "expires_mono_ns": str(now_ns + 30_000_000_000),
            }
            valid_intent = sign_tools(unsigned_intent)
            prod_non_cgroup_env = qdl.LaunchEnv(**{**vars(env), "allow_synthetic_cgroup_for_tests": False})

            clean_host_env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            with patch.dict(os.environ, clean_host_env, clear=True):
                # HIGH 1: Missing tools_signer in bound owner MUST refuse even a validly signed intent_receipt!
                qdl.bind_owner(
                    {
                        "cgroup_root": str(env.cgroup_root),
                        "runtime_root": str(env.runtime_root),
                        "proc_root": "/proc",
                        "profile": {"path": str(prof_file), "sha256": digest(prof)},
                    },
                    limits,
                    recovery=["b5-desk", "--stop"],
                    env=prod_non_cgroup_env,
                )
                with self.assertRaises(qdl.LaunchRefusal) as no_ts_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=valid_intent, env=env)
                self.assertEqual(no_ts_err.exception.reply["code"], "DESK_LAUNCH_INTENT_INVALID")
                (attempt_dir / "desk-never-spawned.json").unlink(missing_ok=True)

                # Bind owner WITH 0o644 public PEM tools_signer!
                qdl.bind_owner(
                    {
                        "cgroup_root": str(env.cgroup_root),
                        "runtime_root": str(env.runtime_root),
                        "proc_root": "/proc",
                        "tools_signer": {"iss": "viewpoint-tools", "kid": "tools-unit-1", "key_path": str(tools_pub_pem)},
                        "profile": {"path": str(prof_file), "sha256": digest(prof)},
                    },
                    limits,
                    recovery=["b5-desk", "--stop"],
                    env=prod_non_cgroup_env,
                )

                # Missing intent_receipt -> DESK_LAUNCH_INTENT_REQUIRED!
                with self.assertRaises(qdl.LaunchRefusal) as req_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=None, env=env)
                self.assertEqual(req_err.exception.reply["code"], "DESK_LAUNCH_INTENT_REQUIRED")
                self.assertTrue((attempt_dir / "desk-never-spawned.json").exists())
                (attempt_dir / "desk-never-spawned.json").unlink()

                # Unsigned or tampered signature -> DESK_LAUNCH_INTENT_INVALID!
                for bad_sig_intent in (
                    unsigned_intent,
                    {**valid_intent, "launch_token": "f" * 32},
                ):
                    with self.assertRaises(qdl.LaunchRefusal) as sig_err:
                        qdl.launch(grant, claim, attempt_dir, intent_receipt=bad_sig_intent, env=env)
                    self.assertEqual(sig_err.exception.reply["code"], "DESK_LAUNCH_INTENT_INVALID")
                    (attempt_dir / "desk-never-spawned.json").unlink(missing_ok=True)

                # Validly signed intent for wrong attempt_id -> DESK_LAUNCH_INTENT_INVALID!
                wrong_att_intent = sign_tools({**unsigned_intent, "attempt_id": "9" * 32})
                with self.assertRaises(qdl.LaunchRefusal) as mis_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=wrong_att_intent, env=env)
                self.assertEqual(mis_err.exception.reply["code"], "DESK_LAUNCH_INTENT_INVALID")
                (attempt_dir / "desk-never-spawned.json").unlink(missing_ok=True)

                # Expired signed intent_receipt (while grant is fresh) -> DESK_LAUNCH_INTENT_EXPIRED!
                exp_intent = sign_tools({**unsigned_intent, "begun_mono_ns": str(now_ns - 2000), "expires_mono_ns": str(now_ns - 1000)})
                with self.assertRaises(qdl.LaunchRefusal) as iexp_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=exp_intent, env=env)
                self.assertEqual(iexp_err.exception.reply["code"], "DESK_LAUNCH_INTENT_EXPIRED")
                (attempt_dir / "desk-never-spawned.json").unlink()

                # Missing journaled launch-intent.json -> DESK_LAUNCH_INTENT_INVALID!
                with self.assertRaises(qdl.LaunchRefusal) as no_j_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=valid_intent, env=prod_non_cgroup_env)
                self.assertEqual(no_j_err.exception.reply["code"], "DESK_LAUNCH_INTENT_INVALID")
                (attempt_dir / "desk-never-spawned.json").unlink(missing_ok=True)
                write_record(attempt_dir / "launch-intent.json", {"claim": claim, "intent_receipt": valid_intent}, replace=True)

                # Ordinary directory is REJECTED in production (allow_synthetic_cgroup_for_tests=False)!
                with self.assertRaises(qdl.LaunchRefusal) as cg_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=valid_intent, env=prod_non_cgroup_env)
                self.assertEqual(cg_err.exception.reply["code"], "DESK_CGROUP_INVALID")
                self.assertTrue((attempt_dir / "desk-never-spawned.json").exists())
                (attempt_dir / "desk-never-spawned.json").unlink()

                with patch.dict(os.environ, {"DISPLAY": ":0"}):
                    with self.assertRaises(qdl.LaunchRefusal) as disp_err:
                        qdl.launch(grant, claim, attempt_dir, intent_receipt=valid_intent, env=env)
                    self.assertEqual(disp_err.exception.reply["code"], "DESK_HOST_DISPLAY_FORBIDDEN")
                (attempt_dir / "desk-never-spawned.json").unlink(missing_ok=True)

                low_mem = Path(tmp) / "low-meminfo"
                low_mem.write_text(f"MemAvailable: {10 * 1024 * 1024} kB\n", encoding="ascii")
                with self.assertRaises(qdl.LaunchRefusal) as mem_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=valid_intent, env=qdl.LaunchEnv(**{**vars(env), "meminfo_path": low_mem}))
                self.assertEqual(mem_err.exception.reply["code"], "DESK_HEADROOM_INSUFFICIENT")
                (attempt_dir / "desk-never-spawned.json").unlink(missing_ok=True)

                (env.cgroup_root / "cpuset.cpus.effective").write_text("0-19\n", encoding="ascii")
                with self.assertRaises(qdl.LaunchRefusal) as cpu_err:
                    qdl.launch(grant, claim, attempt_dir, intent_receipt=valid_intent, env=env)
                self.assertEqual(cpu_err.exception.reply["code"], "DESK_CGROUP_AFFINITY_MISMATCH")
                (env.cgroup_root / "cpuset.cpus.effective").write_text("0-15\n", encoding="ascii")

            fake_inv = {
                "schema": "vp.qemu_desk_launch/v1",
                "claim": claim,
                "incarnation": "inc-missing",
                "scope": {"path": str(env.cgroup_root / f"{attempt_id}.scope"), "device": "1", "inode": "1", "invocation_id": "1" * 32},
                "members": [{"pid": 99999, "role": "runtime", "start_ticks": "10"}, {"pid": 99998, "role": "supervisor", "start_ticks": "10"}],
                "sockets": qdl.SOCKETS_SPEC,
                "overlay_path": "private.qcow2",
            }
            with self.assertRaises(qdl.LaunchRefusal) as unproved_err:
                qdl.stop(fake_inv, attempt_dir, env=env)
            self.assertEqual(unproved_err.exception.reply["code"], "DESK_CUSTODY_UNPROVED")

            obs, prob = gate.sample_touch_observer(qdl, fake_inv, attempt_dir, "live")
            self.assertIsNone(obs)
            self.assertIsNotNone(prob)

    def test_ac10_pidfd_scoped_ownership_predicates(self):
        """Verify AC-10 scoped pidfd guard rejects reserved/self/pgid/stale/out-of-scope targets before signalling."""
        boot = BOOT_ID.read_text(encoding="ascii").strip()
        safe_pid = os.getpid() + os.getpgid(0) + 50
        sent = []
        with tempfile.TemporaryDirectory() as tmp:
            scope = Path(tmp) / "att.scope"
            proc = Path(tmp) / "proc"
            scope.mkdir()
            (proc / str(safe_pid)).mkdir(parents=True)
            (proc / str(safe_pid) / "stat").write_text(f"{safe_pid} (h) S " + "0 " * 18 + "555\n", encoding="ascii")
            (scope / "cgroup.procs").write_text(f"{safe_pid}\n", encoding="ascii")
            sfd = os.open(scope, os.O_RDONLY | os.O_DIRECTORY)
            try:
                sid = (os.fstat(sfd).st_dev, os.fstat(sfd).st_ino)
                for bad in (0, 1, -1, os.getpid(), os.getpgid(0), True, False, "12", None, MagicMock(spec=int)):
                    with self.assertRaises(PermissionError):
                        qdl.ac10_checked_kill(
                            bad, signal.SIGKILL, pidfd=5, expected_ticks="555",
                            expected_boot_id=boot, scope_fd=sfd, scope_identity=sid,
                            proc_root=proc, send=lambda f, s: sent.append((f, s)),
                        )
                self.assertEqual(sent, [])
                self.assertTrue(qdl.ac10_checked_kill(
                    safe_pid, signal.SIGTERM, pidfd=5, expected_ticks="555",
                    expected_boot_id=boot, scope_fd=sfd, scope_identity=sid,
                    proc_root=proc, send=lambda f, s: sent.append((f, s)),
                ))
                self.assertEqual(sent, [(5, signal.SIGTERM)])
            finally:
                os.close(sfd)

    def test_real_cgroup_v2_unshare_urpf_custodian_qcow2_xpra_core_and_tools_wire_fence(self):
        """Drive Custodian + QCOW2 + native xpra bencode + real Core + Tools 8a00cea inside delegated cgroup v2 & unshare -Urpf."""
        with tempfile.TemporaryDirectory(prefix="b5-tools-8a00-") as tools_tmp:
            archive = read_pinned_tools_archive()
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
                tar.extractall(tools_tmp, filter="data")

            shell_runner = (
                "set -euo pipefail\n"
                'cg_rel=$(awk -F: "/^0::/{print \\$3}" /proc/self/cgroup)\n'
                'cg_dir="/sys/fs/cgroup${cg_rel}"\n'
                'mkdir "$cg_dir/runner.leaf" "$cg_dir/desks"\n'
                'echo $$ > "$cg_dir/runner.leaf/cgroup.procs"\n'
                "for c in cpuset cpu memory pids; do\n"
                '  grep -qw "$c" "$cg_dir/cgroup.controllers" && echo "+$c" > "$cg_dir/cgroup.subtree_control"\n'
                '  grep -qw "$c" "$cg_dir/desks/cgroup.controllers" && echo "+$c" > "$cg_dir/desks/cgroup.subtree_control"\n'
                "done\n"
                'exec unshare -Urpf --mount-proc "$@"\n'
            )
            host_inv_info = preflight.active_invocation()
            self.assertIsNotNone(host_inv_info, "vp-fcbootl-next.service must be active on host")
            host_inv_id = host_inv_info[0]
            clean_env = _qualification_child_env()
            done = subprocess.run(
                [
                    "systemd-run", "--user", "--scope", "--quiet", "--slice=newton-ia.slice",
                    "--expand-environment=no",
                    "-p", "Delegate=yes",
                    "-p", "AllowedCPUs=0-15",
                    "-p", "MemoryHigh=6G",
                    "-p", "MemoryMax=8G",
                    "taskset", "-c", "0-15",
                    "bash", "-c",
                    shell_runner,
                    "b5-cgroup-unshare",
                    sys.executable, "-B", "-c",
                    "import os, sys\n"
                    "cg_rel = [l[3:] for l in open('/proc/self/cgroup').read().splitlines() if l.startswith('0::/')][0]\n"
                    "desks = '/sys/fs/cgroup' + cg_rel.rsplit('/', 1)[0] + '/desks'\n"
                    "code = sys.stdin.read()\n"
                    "runner_pid = os.fork()\n"
                    "if runner_pid > 0:\n"
                    "    exit_rc = 1\n"
                    "    while True:\n"
                    "        try:\n"
                    "            wpid, wst = os.waitpid(-1, 0)\n"
                    "        except ChildProcessError:\n"
                    "            break\n"
                    "        if wpid == runner_pid:\n"
                    "            exit_rc = os.WEXITSTATUS(wst) if os.WIFEXITED(wst) else 1\n"
                    "            break\n"
                    "    raise SystemExit(exit_rc)\n"
                    "sys.argv = ['harness', sys.argv[1], sys.argv[2], sys.argv[3], desks, sys.argv[4], sys.argv[5]]\n"
                    "exec(compile(code, '<real_cgroup_unshare_harness>', 'exec'), {'__name__': '__main__'})\n",
                    str(_HEADLESS_DIR),
                    str(_TOOLS_DIR),
                    str(_REPO_ROOT),
                    str(Path(tools_tmp).resolve()),
                    host_inv_id,
                ],
                input=REAL_CGROUP_UNSHARE_HARNESS,
                capture_output=True,
                text=True,
                env=clean_env,
                timeout=120,
                check=False,
            )
            self.assertEqual(done.returncode, 0, f"STDOUT:\n{done.stdout}\nSTDERR:\n{done.stderr}")
            summary = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertTrue(summary["ok"])
            self.assertTrue(summary["qcow2_verified"])
            self.assertTrue(summary["xpra_native_bencode"])
            self.assertEqual(summary["core_live_dispatches"], 1)
            self.assertEqual(summary["core_revoked_dispatches"], 0)
            self.assertTrue(summary["descendant_reaped"])
            self.assertTrue(summary["foreign_alive"])

    def _run_enrolled_guest(self, harness):
        with tempfile.TemporaryDirectory(prefix="b5-tools-vm-") as tools_tmp:
            archive = read_pinned_tools_archive()
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
                tar.extractall(tools_tmp, filter="data")

            shell_runner = (
                "set -euo pipefail\n"
                'cg_rel=$(awk -F: "/^0::/{print \\$3}" /proc/self/cgroup)\n'
                'cg_dir="/sys/fs/cgroup${cg_rel}"\n'
                'mkdir "$cg_dir/runner.leaf" "$cg_dir/desks"\n'
                'echo $$ > "$cg_dir/runner.leaf/cgroup.procs"\n'
                "for c in cpuset cpu memory pids; do\n"
                '  grep -qw "$c" "$cg_dir/cgroup.controllers" && echo "+$c" > "$cg_dir/cgroup.subtree_control"\n'
                '  grep -qw "$c" "$cg_dir/desks/cgroup.controllers" && echo "+$c" > "$cg_dir/desks/cgroup.subtree_control"\n'
                "done\n"
                'exec "$@"\n'
            )
            clean_env = _qualification_child_env()
            done = subprocess.run(
                [
                    "systemd-run", "--user", "--scope", "--quiet", "--slice=newton-ia.slice",
                    "--expand-environment=no",
                    "-p", "Delegate=yes",
                    "-p", "AllowedCPUs=0-15",
                    "-p", "MemoryHigh=6G",
                    "-p", "MemoryMax=8G",
                    "-p", "TasksMax=1024",
                    "taskset", "-c", "0-15",
                    "bash", "-c",
                    shell_runner,
                    "b5-real-direct-qemu",
                    sys.executable, "-B", "-c",
                    "import ctypes, os, sys, traceback\n"
                    "ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)\n"
                    "cg_rel = [l[3:] for l in open('/proc/self/cgroup').read().splitlines() if l.startswith('0::/')][0]\n"
                    "desks = '/sys/fs/cgroup' + cg_rel.rsplit('/', 1)[0] + '/desks'\n"
                    "code = sys.stdin.read()\n"
                    "runner_pid = os.fork()\n"
                    "if runner_pid > 0:\n"
                    "    exit_rc = 1\n"
                    "    runner_done = False\n"
                    "    while not runner_done:\n"
                    "        try:\n"
                    "            wpid, wst = os.waitpid(-1, 0)\n"
                    "        except ChildProcessError:\n"
                    "            break\n"
                    "        if wpid == runner_pid:\n"
                    "            exit_rc = os.WEXITSTATUS(wst) if os.WIFEXITED(wst) else 1\n"
                    "            runner_done = True\n"
                    "    while True:\n"
                    "        try:\n"
                    "            wpid, _ = os.waitpid(-1, os.WNOHANG)\n"
                    "            if wpid <= 0:\n"
                    "                break\n"
                    "        except ChildProcessError:\n"
                    "            break\n"
                    "    raise SystemExit(exit_rc)\n"
                    "sys.argv = ['harness', sys.argv[1], sys.argv[2], sys.argv[3], desks, sys.argv[4]]\n"
                    "try:\n"
                    "    exec(compile(code, '<real_direct_qemu_vm_harness>', 'exec'), {'__name__': '__main__'})\n"
                    "except BaseException as exc:\n"
                    "    frames = traceback.extract_tb(exc.__traceback__)\n"
                    "    lines = [frame.lineno for frame in frames if frame.filename == '<real_direct_qemu_vm_harness>']\n"
                    "    sys.__stderr__.write(f'[HARNESS_EXC] {type(exc).__name__} lines={lines}\\n')\n"
                    "    sys.__stderr__.flush()\n"
                    "    raise SystemExit(1) from None\n",
                    str(_HEADLESS_DIR),
                    str(_TOOLS_DIR),
                    str(_REPO_ROOT),
                    str(Path(tools_tmp).resolve()),
                ],
                input=harness,
                capture_output=True,
                text=True,
                env=clean_env,
                # The full case includes deliberate expiry waits and successive
                # native births. Individual operation and authority bounds apply.
                timeout=600,
                check=False,
            )
            self.assertEqual(done.returncode, 0, f"STDOUT:\n{done.stdout}\nSTDERR:\n{done.stderr}")
            for line in done.stderr.splitlines():
                if line.startswith(("[HARNESS_STEP4] ", "[HARNESS_STEP4_CHECK] ", "[HARNESS_CUTOFF] ", "[HARNESS_FOCUS] ",
                                    "[HARNESS_RAM_PEAK] ",
                                    "[HARNESS_NATIVE_REFUSAL] ")):
                    print(line, file=sys.stderr, flush=True)
            return json.loads(done.stdout.strip().splitlines()[-1])

    def test_real_direct_qemu_enrolled_guest_spawn_gate_crash_xpra_and_input_cutoff(self):
        """Boot real qemu-system-aarch64 (-accel kvm) + enrolled guest Image/root.raw and prove Steps 1, 2, 3, 4, and 6."""
        summary = self._run_enrolled_guest(REAL_DIRECT_QEMU_VM_HARNESS)
        self.assertTrue(summary["ok"])
        self.assertTrue(summary["spawn_gate_stop_zero_births"])
        self.assertTrue(summary["spawn_gate_grant_expiry_zero_births"])
        self.assertTrue(summary["spawn_gate_intent_expiry_zero_births"])
        self.assertTrue(summary["spawn_gate_authority_tamper_refused"])
        self.assertTrue(summary["spawn_gate_disk_substitution_refused"])
        self.assertEqual(summary["guest_notepad_received"], "ALPHABETA")
        self.assertEqual(summary["queued_input_cutoffs_verified"], ["grant_expired", "desk_replaced", "control_revoked"])
        self.assertEqual(summary["run_c_reap"], {
            "release_basis": "reaped", "populated": 0, "qemu_exit_observed": True, "charge_released": True,
        })
        print("[HARNESS_RUN_C] " + json.dumps(summary["run_c_reap"], sort_keys=True), file=sys.stderr, flush=True)

    def test_real_qemu_unshare_urpf_birth_kill_points(self):
        """CRITICAL 1 & 3: Exercise real-QEMU pre-spawn, post-q.Start(), and post-ready SIGKILL under unshare -Urpf with AC-10 guards."""
        host_inv_info = preflight.active_invocation()
        self.assertIsNotNone(host_inv_info, "vp-fcbootl-next.service must be active on host")
        host_inv_id = host_inv_info[0]
        with tempfile.TemporaryDirectory(prefix="b5-tools-kp-") as tools_tmp:
            archive = read_pinned_tools_archive()
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
                tar.extractall(tools_tmp, filter="data")

            shell_runner = (
                "set -euo pipefail\n"
                'cg_rel=$(awk -F: "/^0::/{print \\$3}" /proc/self/cgroup)\n'
                'cg_dir="/sys/fs/cgroup${cg_rel}"\n'
                'mkdir "$cg_dir/runner.leaf" "$cg_dir/desks"\n'
                'echo $$ > "$cg_dir/runner.leaf/cgroup.procs"\n'
                "for c in cpuset cpu memory pids; do\n"
                '  grep -qw "$c" "$cg_dir/cgroup.controllers" && echo "+$c" > "$cg_dir/cgroup.subtree_control"\n'
                '  grep -qw "$c" "$cg_dir/desks/cgroup.controllers" && echo "+$c" > "$cg_dir/desks/cgroup.subtree_control"\n'
                "done\n"
                'exec unshare -Urpf --mount-proc "$@"\n'
            )
            clean_env = _qualification_child_env()
            done = subprocess.run(
                [
                    "systemd-run", "--user", "--scope", "--quiet", "--slice=newton-ia.slice",
                    "--expand-environment=no",
                    "-p", "Delegate=yes",
                    "-p", "AllowedCPUs=0-15",
                    "-p", "MemoryHigh=6G",
                    "-p", "MemoryMax=8G",
                    "-p", "TasksMax=1024",
                    "taskset", "-c", "0-15",
                    "bash", "-c",
                    shell_runner,
                    "b5-real-qemu-unshare-kp",
                    sys.executable, "-B", "-c",
                    "import ctypes, os, sys, traceback\n"
                    "ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)\n"
                    "cg_rel = [l[3:] for l in open('/proc/self/cgroup').read().splitlines() if l.startswith('0::/')][0]\n"
                    "desks = '/sys/fs/cgroup' + cg_rel.rsplit('/', 1)[0] + '/desks'\n"
                    "code = sys.stdin.read()\n"
                    "runner_pid = os.fork()\n"
                    "if runner_pid > 0:\n"
                    "    exit_rc = 1\n"
                    "    runner_done = False\n"
                    "    while not runner_done:\n"
                    "        try:\n"
                    "            wpid, wst = os.waitpid(-1, 0)\n"
                    "        except ChildProcessError:\n"
                    "            break\n"
                    "        if wpid == runner_pid:\n"
                    "            exit_rc = os.WEXITSTATUS(wst) if os.WIFEXITED(wst) else 1\n"
                    "            runner_done = True\n"
                    "    while True:\n"
                    "        try:\n"
                    "            wpid, _ = os.waitpid(-1, os.WNOHANG)\n"
                    "            if wpid <= 0:\n"
                    "                break\n"
                    "        except ChildProcessError:\n"
                    "            break\n"
                    "    raise SystemExit(exit_rc)\n"
                    "sys.argv = ['harness', sys.argv[1], sys.argv[2], sys.argv[3], desks, sys.argv[4], sys.argv[5]]\n"
                    "try:\n"
                    "    exec(compile(code, '<real_qemu_unshare_kill_harness>', 'exec'), {'__name__': '__main__'})\n"
                    "except BaseException as exc:\n"
                    "    frames = traceback.extract_tb(exc.__traceback__)\n"
                    "    lines = [frame.lineno for frame in frames if frame.filename == '<real_qemu_unshare_kill_harness>']\n"
                    "    sys.__stderr__.write(f'[KP_EXC] {type(exc).__name__} lines={lines}\\n')\n"
                    "    sys.__stderr__.flush()\n"
                    "    raise SystemExit(1) from None\n",
                    str(_HEADLESS_DIR),
                    str(_TOOLS_DIR),
                    str(_REPO_ROOT),
                    str(Path(tools_tmp).resolve()),
                    host_inv_id,
                ],
                input=REAL_QEMU_UNSHARE_KILL_HARNESS,
                capture_output=True,
                text=True,
                env=clean_env,
                timeout=240,
                check=False,
            )
            self.assertEqual(done.returncode, 0, f"STDOUT:\n{done.stdout}\nSTDERR:\n{done.stderr}")
            summary = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertTrue(summary["ok"])
            self.assertTrue(summary["kp1_before_spawn_unproved"])
            self.assertTrue(summary["kp2_after_qemu_start_spawning_verified_and_reaped"])
            self.assertTrue(summary["kp3_post_ready_unobserved"])
            self.assertEqual(len(summary["held_charges"]), 3)
            self.assertEqual(summary["kp1_receipt"], {
                "paused": True, "spawn_proved": False, "populated": 0, "charge_held": True,
            })
            print("[HARNESS_KILL_POINT_A] " + json.dumps(summary["kp1_receipt"], sort_keys=True),
                  file=sys.stderr, flush=True)


if __name__ == "__main__":
    unittest.main()
