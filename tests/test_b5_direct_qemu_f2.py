"""Round-2 regression and negative-control suite for W-B5-DIRECT-QEMU-F2 (2 CRITICAL and 5 HIGH findings)."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout, suppress
from dataclasses import replace
import hashlib
import hmac
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from b5_host_fixtures import require_closure_manifest, require_notepad_enrollment

ROOT = Path(os.environ.get("VP_B5_TARGET_ROOT", Path(__file__).resolve().parents[1])).resolve()
HEADLESS_DIR = ROOT / "daemon-adapter/internal/headless"
TOOLS_DIR = ROOT / "daemon-adapter/tools"
AGENTS_DIR = ROOT / "agents"
MCP_DIR = ROOT / "hackathon/mcp"
VP_DIRECT_DIR = ROOT / "components/vp-direct"

for _entry in (
    str(HEADLESS_DIR),
    str(TOOLS_DIR),
    str(AGENTS_DIR),
    str(MCP_DIR),
    str(VP_DIRECT_DIR),
    os.environ.get("VP_PYDEPS"),
):
    if _entry and os.path.isdir(_entry) and _entry not in sys.path:
        sys.path.insert(0, _entry)

# Pre-review fix (P-RC3-CIFIX high): import-time deps (fc_boot -> rfc8785,
# qemu_desk_launch, cryptography) must not mask the fixture-absence skip.
# When the pinned Tools fixture is absent, a missing headless runtime is
# still a skip (class setUpClass guard), not a collection error. When the
# fixture IS present, a missing runtime remains a hard error.
_FIXTURE_ENV_PRESENT = bool(
    os.environ.get("VP_TOOLS_REPO") or os.environ.get("VP_TOOLS_ARCHIVE_FILE")
)
try:
    import b5_desk_driver as driver
    import b5_desk_preflight as preflight
    import b5_qualification as qualification
    from b5_tools_fixture import read_pinned_tools_archive
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from fc_boot import BOOT_ID, canonical, decode, digest, hash_bytes, write_record
    from fc_boot_owner import read_record, signing_key
    import qemu_desk_launch as qdl
    _HEAVY_IMPORT_ERROR: ModuleNotFoundError | None = None
except ModuleNotFoundError as _exc:
    if _FIXTURE_ENV_PRESENT:
        raise
    _HEAVY_IMPORT_ERROR = _exc
    driver = None  # type: ignore[assignment]
    preflight = None  # type: ignore[assignment]
    qualification = None  # type: ignore[assignment]
    qdl = None  # type: ignore[assignment]
    read_pinned_tools_archive = None  # type: ignore[assignment]
    serialization = None  # type: ignore[assignment]
    Ed25519PrivateKey = None  # type: ignore[assignment]
    BOOT_ID = None  # type: ignore[assignment]
    canonical = decode = digest = hash_bytes = write_record = None  # type: ignore[assignment]
    read_record = signing_key = None  # type: ignore[assignment]


DOCUMENTED_AARCH64_ROW = (
    "| QEMU system binary & machine flags | `qemu/bin/qemu-system-aarch64` with "
    "`-machine virt-8.2,accel=kvm,gic-version=host -cpu host,pmu=off` and "
    "`virtio-blk-device` / `virtio-serial-device` | `qemu/bin/qemu-system-x86_64` with "
    "`-machine q35,accel=kvm -cpu host` (or `microvm`) and `virtio-blk-pci` / "
    "`virtio-serial-pci` [TARGET] | Encoded in `vp.srf_vm_resolved_plan/v1` `qemu` block; "
    "`srf-vm-entry` validates the resolved argv against the plan. |"
)

BASE_CLOSURE_CACHE = (
    qdl.DEFAULT_CLOSURE_CACHE_ROOT / "164081061468f263"
    if _HEAVY_IMPORT_ERROR is None
    else Path("/nonexistent-f2-closure-cache")
)


def _pidfd_kill_quiet(pid: int) -> None:
    if type(pid) is not int or pid <= 1 or pid == os.getpid() or pid == os.getpgid(0):
        return
    with suppress(OSError):
        pfd = os.pidfd_open(pid, 0)
        try:
            signal.pidfd_send_signal(pfd, signal.SIGKILL)
        finally:
            os.close(pfd)


def _file_pin(path: Path) -> dict:
    st = path.lstat()
    return {
        "path": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "device": str(st.st_dev),
        "inode": str(st.st_ino),
        "size_bytes": int(st.st_size),
    }


def _build_valid_qcow2(path: Path, virtual_bytes: int = 64 * 1024 * 1024) -> dict:
    buf = bytearray(196608)
    buf[0:4] = b"QFI\xfb"
    struct.pack_into(">I", buf, 4, 3)
    struct.pack_into(">Q", buf, 8, 0)
    struct.pack_into(">I", buf, 16, 0)
    struct.pack_into(">I", buf, 20, 16)
    struct.pack_into(">Q", buf, 24, virtual_bytes)
    struct.pack_into(">I", buf, 32, 0)
    struct.pack_into(">I", buf, 36, 1)
    struct.pack_into(">Q", buf, 40, 65536)
    struct.pack_into(">Q", buf, 48, 131072)
    struct.pack_into(">I", buf, 56, 1)
    struct.pack_into(">I", buf, 96, 4)
    struct.pack_into(">I", buf, 100, 104)
    path.write_bytes(bytes(buf))
    os.chmod(path, 0o600)
    st = path.lstat()
    return {
        "path": str(path),
        "format": "qcow2",
        "size_bytes": virtual_bytes,
        "device": str(st.st_dev),
        "inode": str(st.st_ino),
        "header_sha256": hashlib.sha256(bytes(buf[:65536])).hexdigest(),
    }


def _srf_write_frame(sock: socket.socket, ftype: int, stream_id: int, payload: bytes = b"") -> None:
    hdr = b"VMA1" + struct.pack(">BII", ftype, stream_id, len(payload))
    sock.sendall(hdr + payload)


def _srf_read_frame(sock: socket.socket) -> tuple[int, int, bytes]:
    hdr = bytearray()
    while len(hdr) < 13:
        chunk = sock.recv(13 - len(hdr))
        if not chunk:
            raise EOFError("unexpected EOF reading VMA1 frame header")
        hdr.extend(chunk)
    if bytes(hdr[:4]) != b"VMA1":
        raise ValueError(f"bad VMA1 magic: {bytes(hdr[:4])!r}")
    ftype, stream_id, length = struct.unpack(">BII", bytes(hdr[4:]))
    body = bytearray()
    while len(body) < length:
        chunk = sock.recv(length - len(body))
        if not chunk:
            raise EOFError("unexpected EOF reading VMA1 frame payload")
        body.extend(chunk)
    return ftype, stream_id, bytes(body)


class B5DirectQemuF2RegressionTests(unittest.TestCase):
    scratch_dir: Path
    closure_dir: Path
    entry_bin: Path
    fake_qemu_bin: Path
    tools_extract_dir: Path

    @classmethod
    def setUpClass(cls) -> None:
        if not (os.environ.get("VP_TOOLS_REPO") or os.environ.get("VP_TOOLS_ARCHIVE_FILE")):
            raise unittest.SkipTest("Pinned Tools fixture requires VP_TOOLS_REPO or VP_TOOLS_ARCHIVE_FILE")
        mf = require_closure_manifest(cls(), BASE_CLOSURE_CACHE / "closure-manifest.json")
        cls_cache_parent = (Path.home() / ".cache" / "b5f2-cls").resolve()
        cls_cache_parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        os.chmod(cls_cache_parent, 0o700)
        build = cls.enterClassContext(tempfile.TemporaryDirectory(prefix="s-", dir=str(cls_cache_parent)))
        work = Path(build).resolve()
        os.chmod(work, 0o700)
        # The nested VM agent socket must fit the kernel AF_UNIX pathname limit.
        cls.scratch_dir = Path(tempfile.mkdtemp(prefix="f2-", dir="/dev/shm"))
        cls.addClassCleanup(shutil.rmtree, cls.scratch_dir)
        cls.enterClassContext(patch.dict(os.environ, {"TMPDIR": str(cls.scratch_dir)}))

        # Compile this revision's OpenSuperficies binaries deterministically from ROOT/components/OpenSuperficies.
        cl = work / "closure"
        (cl / "bin").mkdir(parents=True, mode=0o755)
        for sub in ("guest", "qemu"):
            shutil.copytree(BASE_CLOSURE_CACHE / sub, cl / sub, symlinks=False, copy_function=os.link)
        go_env = {
            **os.environ,
            "PATH": f"/usr/local/go/bin:{os.environ.get('PATH', '/usr/bin:/bin')}",
            "CGO_ENABLED": "0",
        }
        os_src = ROOT / "components/OpenSuperficies"
        for bname in ("srf-vm-entry", "srf-identity-surface", "srf-identity-admin"):
            out_p = cl / "bin" / bname
            subprocess.run(
                ["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-buildid=", "-o", str(out_p), f"./cmd/{bname}"],
                cwd=str(os_src),
                env=go_env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=90,
                check=True,
            )
            os.chmod(out_p, 0o755)

        for bname in ("srf-vm-entry", "srf-identity-surface", "srf-identity-admin"):
            rel = f"bin/{bname}"
            mf["files"][rel] = hashlib.sha256((cl / rel).read_bytes()).hexdigest()
        (cl / "closure-manifest.json").write_bytes(canonical(mf) + b"\n")
        cls.closure_dir = cl
        cls.entry_bin = cl / "bin" / "srf-vm-entry"

        fq_src_dir = work / "fakeqemu"
        fq_src_dir.mkdir(mode=0o700)
        (fq_src_dir / "go.mod").write_text("module fakeqemu\n\ngo 1.22\n", encoding="utf-8")
        (fq_src_dir / "main.go").write_text(
            """package main

import (
\t"encoding/binary"
\t"encoding/json"
\t"io"
\t"net"
\t"os"
\t"path/filepath"
\t"time"
)

func mustListen(p string) net.Listener {
\tl, err := net.Listen("unix", p)
\tif err != nil {
\t\tos.Exit(2)
\t}
\treturn l
}

func main() {
\tvrt := os.Getenv("HOME")
\t_ = os.WriteFile(filepath.Join(vrt, "qemu-started.marker"), []byte("1"), 0600)
\tfastExitP := filepath.Join(vrt, "guest-fast-exit.flag")
\tquitP := filepath.Join(vrt, "guest-quit.flag")
\tholdP := filepath.Join(vrt, "guest-hold.flag")
\trecvP := filepath.Join(vrt, "guest-received.marker")
\tgo func() {
\t\tfor {
\t\t\tif _, err := os.Lstat(quitP); err == nil {
\t\t\t\tos.Exit(0)
\t\t\t}
\t\t\ttime.Sleep(15 * time.Millisecond)
\t\t}
\t}()
\tctlL := mustListen(filepath.Join(vrt, "control.sock"))
\tagtL := mustListen(filepath.Join(vrt, "agent.sock"))
\tviwL := mustListen(filepath.Join(vrt, "view.sock"))
\tctlC, err := ctlL.Accept()
\tif err != nil {
\t\tos.Exit(3)
\t}
\tagtC, err := agtL.Accept()
\tif err != nil {
\t\tos.Exit(3)
\t}
\tviwC, err := viwL.Accept()
\tif err != nil {
\t\tos.Exit(3)
\t}
\tdefer viwC.Close()
\tbuf := make([]byte, 4096)
\t_, _ = ctlC.Read(buf)
\tif _, err := os.Lstat(fastExitP); err == nil {
\t\t_ = ctlC.Close()
\t\t_ = agtC.Close()
\t\treturn
\t}
\t_, _ = ctlC.Write([]byte("SRF1 OUT xpra layer up\\nSRF1 OUT PROGRAM_READY {\\"windows\\":[]}\\n"))
\tvar hdr [13]byte
\tvar staged []byte
\tvar stagedStream uint32
\tsend := func(ft byte, sid uint32, payload []byte) {
\t\tvar outHdr [13]byte
\t\tcopy(outHdr[:4], "VMA1")
\t\toutHdr[4] = ft
\t\tbinary.BigEndian.PutUint32(outHdr[5:9], sid)
\t\tbinary.BigEndian.PutUint32(outHdr[9:13], uint32(len(payload)))
\t\t_, _ = agtC.Write(append(outHdr[:], payload...))
\t}
\tfor {
\t\tif _, err := io.ReadFull(agtC, hdr[:]); err != nil {
\t\t\treturn
\t\t}
\t\tif string(hdr[:4]) != "VMA1" {
\t\t\treturn
\t\t}
\t\tft := hdr[4]
\t\tsid := binary.BigEndian.Uint32(hdr[5:9])
\t\tpayload := make([]byte, binary.BigEndian.Uint32(hdr[9:13]))
\t\tif _, err := io.ReadFull(agtC, payload); err != nil {
\t\t\treturn
\t\t}
\t\tswitch ft {
\t\tcase 11: // TInputStage
\t\t\tvar input struct { Stdin []byte `json:"stdin"` }
\t\t\tif json.Unmarshal(payload, &input) != nil {
\t\t\t\treturn
\t\t\t}
\t\t\tstaged, stagedStream = input.Stdin, sid
\t\t\tsend(12, sid, nil) // TInputReady
\t\tcase 13: // TInputCommit
\t\t\tif stagedStream != sid || len(payload) != 1 {
\t\t\t\treturn
\t\t\t}
\t\t\tif payload[0] == 1 {
\t\t\t\t_ = os.WriteFile(recvP, staged, 0600)
\t\t\t\tfor {
\t\t\t\t\tif _, err := os.Lstat(holdP); os.IsNotExist(err) {
\t\t\t\t\t\tbreak
\t\t\t\t\t}
\t\t\t\t\ttime.Sleep(10 * time.Millisecond)
\t\t\t\t}
\t\t\t\tsend(6, sid, []byte(`{"rc":0}`))
\t\t\t}
\t\t\tstaged, stagedStream = nil, 0
\t\t}
\t}
}
""",
            encoding="utf-8",
        )
        cls.fake_qemu_bin = work / "fake-srf-qemu"
        subprocess.run(
            ["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-buildid=", "-o", str(cls.fake_qemu_bin), "."],
            cwd=str(fq_src_dir),
            env=go_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        os.chmod(cls.fake_qemu_bin, 0o755)

        # Extract pinned Tools archive once for QemuDesk custody tests.
        archive = read_pinned_tools_archive()
        tx_dir = work / "tools-archive"
        tx_dir.mkdir(mode=0o700)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            tar.extractall(tx_dir, filter="data")
        cls.tools_extract_dir = tx_dir
        for p in (str(tx_dir), str(tx_dir / "tests")):
            if p not in sys.path:
                sys.path.insert(0, p)

    def tearDown(self) -> None:
        qdl.reset_bound_owner()

    def _prepare_native_plan_fixture(
        self,
        ws: Path,
        *,
        run_id: str,
        qemu_script_body: str = "#!/bin/sh\nexit 0\n",
        loader_source_bin: Path | None = None,
        binary_pad_bytes: int = 0,
        grant_ttl_ns: int = 60_000_000_000,
        intent_ttl_ns: int = 60_000_000_000,
    ) -> tuple[Path, Path, dict, dict]:
        boot_id = BOOT_ID.read_text(encoding="ascii").strip()
        att_id = f"a-{run_id[:8]}"
        incarnation = f"inc-{att_id}-01"
        inv_id = "2" * 32
        tx_id = "3" * 32
        launch_token = "4" * 32
        gate_hmac_key = "ab" * 32
        control_secret = "cd" * 32

        att_dir = ws / f"desk-{run_id}"
        att_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        rt_dir = ws / "runtime" / att_id
        vmrt_dir = rt_dir / "capsule" / "vmrt"
        vmrt_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        shm_dir = rt_dir / "shm"
        shm_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        view_dir = rt_dir / "capsule" / "view"
        view_dir.mkdir(parents=True, mode=0o700, exist_ok=True)

        cg_line = next(
            line for line in Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines()
            if line.startswith("0::/")
        )
        current_scope = Path("/sys/fs/cgroup") / cg_line.removeprefix("0::/")
        delegated = os.environ.get("VP_B5_TEST_CGROUP")
        if delegated:
            cg_root = Path(delegated)
            self.assertEqual(cg_root.parent, current_scope.parent)
            scope_dir = cg_root / f"native-{run_id[:8]}.scope"
            scope_dir.mkdir()
            self.addCleanup(scope_dir.rmdir)
            allowed_pids = []
        else:
            scope_dir = current_scope
            cg_root = scope_dir.parent
            allowed_pids = [int(pid) for pid in (scope_dir / "cgroup.procs").read_text().split()]
            self.assertTrue(all(pid > 1 for pid in allowed_pids), "Native control needs a delegated test cgroup")
        s_st = scope_dir.lstat()

        guest_dir = ws / "guest"
        guest_dir.mkdir(mode=0o755, exist_ok=True)
        img_p = guest_dir / "Image"
        root_p = guest_dir / "root.raw"
        img_p.write_bytes(b"guest-kernel-image-fixture\n")
        root_p.write_bytes(b"guest-rootfs-fixture\n" + (b"\x00" * 4096))
        img_sha = hashlib.sha256(img_p.read_bytes()).hexdigest()
        root_sha = hashlib.sha256(root_p.read_bytes()).hexdigest()
        mf_p = guest_dir / "MANIFEST.sha256"
        mf_p.write_text(f"{img_sha}  Image\n{root_sha}  root.raw\n", encoding="ascii")

        qemu_dir = ws / "qemu"
        (qemu_dir / "lib").mkdir(parents=True, mode=0o755, exist_ok=True)
        (qemu_dir / "bin").mkdir(parents=True, mode=0o755, exist_ok=True)
        (qemu_dir / "share" / "qemu").mkdir(parents=True, mode=0o755, exist_ok=True)

        loader_p = qemu_dir / "lib" / "ld-linux-aarch64.so.1"
        if loader_source_bin is not None:
            shutil.copyfile(loader_source_bin, loader_p)
        else:
            loader_p.write_text(qemu_script_body, encoding="utf-8")
        os.chmod(loader_p, 0o755)
        qbin_p = qemu_dir / "bin" / "qemu-system-aarch64"
        qbin_p.write_bytes(b"#!/bin/sh\nexit 0\n" + (b"\x00" * binary_pad_bytes))
        os.chmod(qbin_p, 0o755)

        disk_meta = _build_valid_qcow2(rt_dir / "private.qcow2")
        ldr_pin = _file_pin(loader_p)
        qbin_pin = _file_pin(qbin_p)
        entry_pin = _file_pin(self.entry_bin)

        now_ns = time.monotonic_ns()
        grant_exp_s = str(now_ns + grant_ttl_ns)
        intent_exp_s = str(now_ns + intent_ttl_ns)

        t_priv = Ed25519PrivateKey.generate()
        _, sign_tools = signing_key("viewpoint-tools", "tools-f2", t_priv)
        claim = {
            "attempt_id": att_id,
            "boot_id": boot_id,
            "boot_owner": "local-user",
            "create_request_sha256": "c" * 64,
            "epoch": 1,
            "host_id": "local",
            "lease_id": "lease-f2",
            "slot_id": "desk-f2",
        }
        intent_receipt = sign_tools({
            "schema": "vp.desk_launch_intent_receipt/v1",
            "attempt_id": att_id,
            "boot_id": boot_id,
            "create_request_sha256": "c" * 64,
            "transaction_id": tx_id,
            "launch_token": launch_token,
            "begun_mono_ns": str(now_ns - 1_000_000),
            "expires_mono_ns": intent_exp_s,
        })
        intent_path = att_dir / "launch-intent.json"
        write_record(intent_path, {"claim": claim, "intent_receipt": intent_receipt}, replace=True)
        intent_sha = digest(intent_receipt)

        kvm_st = os.stat("/dev/kvm")
        profile_disk_p = rt_dir / "private.qcow2"
        expected_qemu_argv = [
            str(loader_p),
            "--inhibit-cache",
            "--library-path",
            str(qemu_dir / "lib"),
            "--argv0",
            "qemu-system-aarch64",
            str(qbin_p),
            "-machine",
            "virt-8.2,accel=kvm,gic-version=host",
            "-cpu",
            "host,pmu=off",
            "-smp",
            "4",
            "-m",
            "6144",
            "-nodefaults",
            "-no-user-config",
            "-display",
            "none",
            "-monitor",
            "none",
            "-sandbox",
            "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny",
            "-L",
            str(qemu_dir / "share" / "qemu"),
            "-kernel",
            "/proc/self/fd/5",
            "-append",
            "console=ttyAMA0 root=PARTUUID=c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001 ro init=/init",
            "-add-fd",
            f"fd=6,set=1,opaque={profile_disk_p}",
            "-add-fd",
            f"fd=7,set=1,opaque={profile_disk_p}",
            "-drive",
            "file=/dev/fdset/1,if=none,format=qcow2,id=profile",
            "-device",
            "virtio-blk-device,drive=profile",
            "-add-fd",
            f"fd=8,set=2,opaque={root_p}",
            "-drive",
            "file=/dev/fdset/2,if=none,format=raw,readonly=on,id=root",
            "-device",
            "virtio-blk-device,drive=root",
            "-device",
            "virtio-serial-device",
            "-chardev",
            f"socket,id=control,path={vmrt_dir / 'control.sock'},server=on,wait=off",
            "-device",
            "virtserialport,chardev=control,name=opensuperficies.control",
            "-chardev",
            f"socket,id=agent,path={vmrt_dir / 'agent.sock'},server=on,wait=off",
            "-device",
            "virtserialport,chardev=agent,name=opensuperficies.agent",
            "-chardev",
            f"socket,id=view,path={vmrt_dir / 'view.sock'},server=on,wait=off",
            "-device",
            "virtserialport,chardev=view,name=opensuperficies.view",
        ]
        plan_path = ws / "direct-vm-plan.json"
        kvm_gid = str(qdl._lookup_kvm_group_gid() or kvm_st.st_gid)
        expected_entry_argv = [
            str(self.entry_bin), "--native-vm-capsule", "srf-vm-f2",
            "--resolved-plan", str(plan_path), "--scope", str(scope_dir),
            "--writable-disk", str(profile_disk_p), "--profile-dir", str(rt_dir / "capsule"),
            "--view-dir", str(view_dir), "--kvm-gid", kvm_gid,
            "--env", "SRF_PROGRAM=notepad-vm", "--env", "SRF_WINDOWS=1",
            "--env", 'SRF_TILES=[{"id":"w1","x":0,"y":0,"w":1280,"h":900}]',
            "--env", "SRF_GUEST_CPUS=4", "--env", "SRF_GUEST_MEM_MIB=6144",
            "--env", "SRF_PROFILE_DISK_MIB=64", "--env", "NO_AT_BRIDGE=1",
        ]

        scope_obj = {
            "path": str(scope_dir),
            "device": str(s_st.st_dev),
            "inode": str(s_st.st_ino),
            "invocation_id": inv_id,
        }
        plan_doc = {
            "schema": "vp.srf_vm_resolved_plan/v1",
            "program_id": "notepad-vm",
            "capsule_name": "srf-vm-f2",
            "arch": "aarch64",
            "source_image_id": "sha256:" + ("1" * 64),
            "boot_id": boot_id,
            "attempt_id": att_id,
            "incarnation": incarnation,
            "kvm_gid": kvm_gid,
            "guest_cpus": 4,
            "guest_mem_mib": 6144,
            "profile_disk_mib": 64,
            "scope": scope_obj,
            "guest_dir": str(guest_dir),
            "guest_digests": {
                "Image": img_sha,
                "root.raw": root_sha,
                "MANIFEST.sha256": hashlib.sha256(mf_p.read_bytes()).hexdigest(),
            },
            "guest_files": {
                "Image": _file_pin(img_p),
                "root.raw": _file_pin(root_p),
                "MANIFEST.sha256": _file_pin(mf_p),
            },
            "qemu": {
                "loader_path": ldr_pin["path"],
                "loader_sha256": ldr_pin["sha256"],
                "loader_device": ldr_pin["device"],
                "loader_inode": ldr_pin["inode"],
                "loader_size_bytes": ldr_pin["size_bytes"],
                "library_path": str(qemu_dir / "lib"),
                "binary_path": qbin_pin["path"],
                "binary_sha256": qbin_pin["sha256"],
                "binary_device": qbin_pin["device"],
                "binary_inode": qbin_pin["inode"],
                "binary_size_bytes": qbin_pin["size_bytes"],
                "data_dir": str(qemu_dir / "share" / "qemu"),
            },
            "entry_binary": entry_pin,
            "writable_disk": disk_meta,
            "runtime_dir": str(vmrt_dir),
            "view_socket": str(view_dir / "xpra.sock"),
            "ready_log": str(vmrt_dir / "ready.log"),
            "holders_path": str(vmrt_dir / "vm-holders.json"),
            "exit_path": str(vmrt_dir / "vm-exit.json"),
            "spawn_gate": {
                "lock_path": str(att_dir / "spawn-gate.lock"),
                "outcome_path": str(att_dir / "spawn-gate-outcome.json"),
                "stop_fences": [
                    str(att_dir / "stop-request.json"),
                    str(att_dir / "desk-stop-fenced.json"),
                ],
                "grant_expires_mono_ns": grant_exp_s,
                "intent_expires_mono_ns": intent_exp_s,
                "intent_journal_path": str(intent_path),
                "intent_transaction_id": tx_id,
                "intent_receipt_sha256": intent_sha,
                "launch_token": launch_token,
                "gate_hmac_key": gate_hmac_key,
                "pause_ready_path": "",
                "pause_release_path": "",
                "after_start_ready_path": "",
                "after_start_release_path": "",
            },
            "input_gate": {
                "lock_path": str(att_dir / "input-gate.lock"),
                "evidence_path": str(att_dir / "guest-input-gate.json"),
                "active_incarnation_path": str(ws / f"active-desk-incarnation-desk-{att_id}.json"),
                "core_session_dir": "",
                "pause_arm_path": str(att_dir / "input-pause-at-delivery.json"),
                "pause_ready_path": str(att_dir / "input-delivery-paused.json"),
                "pause_release_path": str(att_dir / "input-delivery-release.json"),
            },
            "expected_entry_argv": expected_entry_argv,
            "expected_qemu_argv": expected_qemu_argv,
            "allowed_scope_pids": allowed_pids,
        }

        rt_st = rt_dir.lstat()
        shm_st = shm_dir.lstat()
        cap_st = (rt_dir / "capsule").lstat()
        custody_doc = {
            "schema": "vp.qemu_desk_custody/v2",
            "phase": "birthing",
            "run_id": run_id,
            "tools_invocation_id": inv_id,
            "boot_id": boot_id,
            "attempt_id": att_id,
            "claim": claim,
            "incarnation": incarnation,
            "intent_transaction_id": tx_id,
            "intent_receipt_sha256": intent_sha,
            "launch_token": launch_token,
            "gate_hmac_key": gate_hmac_key,
            "control_secret": control_secret,
            "probe_token": "ef" * 16,
            "cgroup_root": str(cg_root),
            "cgroup_mount_root": str(cg_root),
            "runtime_root": str(ws / "runtime"),
            "proc_root": "/proc",
            "real_cgroupfs": False,
            "scope": scope_obj,
            "runtime": {"path": str(rt_dir), "device": str(rt_st.st_dev), "inode": str(rt_st.st_ino)},
            "shm": {"path": str(shm_dir), "device": str(shm_st.st_dev), "inode": str(shm_st.st_ino)},
            "capsule_dir": {"path": str(rt_dir / "capsule"), "device": str(cap_st.st_dev), "inode": str(cap_st.st_ino)},
        }
        custody_doc["custody_hmac"] = hmac.new(
            bytes.fromhex(control_secret), canonical(custody_doc), hashlib.sha256
        ).hexdigest()
        write_record(att_dir / "desk-custody.json", custody_doc, replace=True)
        # The production attempt header carries the run and the Tools InvocationID; the native
        # birth join requires it next to the authenticated custody record.
        write_record(
            att_dir / "attempt.json",
            {"run": att_dir.name[len("desk-"):], "tools_invocation_id": inv_id},
            replace=True,
        )
        active_path = Path(plan_doc["input_gate"]["active_incarnation_path"])
        write_record(active_path, {
            "attempt_id": att_id, "boot_id": boot_id, "incarnation": incarnation,
            "slot_id": claim["slot_id"], "logical_desk_id": "slot-" + claim["slot_id"],
            "launch_receipt_sha256": "a" * 64,
        }, replace=True)
        Path(str(active_path) + ".lock").touch(mode=0o600)
        write_record(plan_path, plan_doc, replace=True)
        return att_dir, plan_path, plan_doc, custody_doc

    def _native_argv(self, plan):
        argv = plan["expected_entry_argv"]
        if not os.environ.get("VP_B5_TEST_CGROUP"):
            return argv
        return [
            "/bin/sh", "-ec",
            'printf "%s\n" "$$" > "$1/cgroup.procs"; shift; exec "$@"',
            "native-scope", plan["scope"]["path"], *argv,
        ]

    def test_c1_closed_desk_rejects_unauthenticated_never_started_and_retains_charge(self) -> None:
        """CRITICAL 1: closed_desk rejects inventory-free launch.json + unsigned desk-never-spawned.json, while real gate closure settles."""
        setup_path = qualification.qualification_setup_path()
        require_notepad_enrollment(self, qdl, setup_path)
        import test_vp_qemu_desk as tools_desk
        from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
        from tools import vp_fc_wire as wire

        td = tools_desk.QemuDesk()
        td.setUp()
        try:
            fx = td.fx
            fx.boot = BOOT_ID.read_text(encoding="ascii").strip()
            fx.now = time.monotonic_ns()
            ws = Path(td.root) / "f2-c1"
            ws.mkdir(mode=0o700)

            real_setup = decode(setup_path.read_bytes())
            setup_p = ws / "setup.json"
            mf_sha = hashlib.sha256((self.closure_dir / "closure-manifest.json").read_bytes()).hexdigest()
            setup_p.write_bytes(canonical({
                "schema": "metaviewer-arm64-setup/v1",
                "source_commit": real_setup.get("source_commit", "05fa54989083e131b9257da301e9d50e0c910d75"),
                "source_root": real_setup["source_root"],
                "vm_image": "sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37",
                "vm_closure": {"path": str(self.closure_dir), "manifest_sha256": mf_sha},
                "python": real_setup["python"],
                "native": {
                    "srf-identity-admin": {"path": str(self.closure_dir / "bin/srf-identity-admin"), "sha256": hash_bytes((self.closure_dir / "bin/srf-identity-admin").read_bytes())},
                    "srf-identity-surface": {"path": str(self.closure_dir / "bin/srf-identity-surface"), "sha256": hash_bytes((self.closure_dir / "bin/srf-identity-surface").read_bytes())},
                },
                "package": real_setup["package"],
            }) + b"\n")
            os.chmod(setup_p, 0o600)
            enrolled = qdl.measure_notepad_vm_profile(
                setup_path=setup_p,
                closure_dir=self.closure_dir,
                env=qdl.LaunchEnv(setup_path=setup_p, closure_dir=self.closure_dir),
            )["candidate_profile"]
            guardian_doc = decode(qdl.DEFAULT_GUARDIAN_PATH.read_bytes())
            guardian_limits = qdl.parse_desk_guardian(guardian_doc)
            guardian_jcs = wire.digest(guardian_doc)
            pin = wire.digest(enrolled)
            td.profile = enrolled
            td.pin = pin
            td.policy = guardian_limits

            prof_p = ws / "profile.json"
            guard_p = ws / "guardian.json"
            write_record(prof_p, enrolled)
            write_record(guard_p, guardian_doc)

            fx.config["profiles"] = {
                pin: {
                    **fx.pins(enrolled),
                    "guardian_path": str(guard_p),
                    "guardian_sha256": guardian_jcs,
                    "outer_scope_cap_bytes": guardian_limits["memory_max"],
                }
            }
            demand = dict.fromkeys(tools_desk.scale.DIMENSIONS, 0)
            demand.update(cpu_slots=16, disk_bytes=1024 ** 3, disk_inodes=4, pids=256, seat_slots=1)
            fx.now = time.monotonic_ns()
            fx.config["grant_ttl_ns"] = 180_000_000_000
            fx.config["accepted_grant_ttl_ns"] = [180_000_000_000]
            non_cg = Path(fx.cgroups)
            non_cg.mkdir(parents=True, mode=0o700, exist_ok=True)
            fx.config["cgroup_root"] = str(non_cg)
            fx.config["runtime_root"] = str(fx.runtime)
            td.slot = tools_desk.scale.Slot("desk-c1-1", "xpra", pin, demand)
            slot2 = tools_desk.scale.Slot("desk-c1-2", "xpra", pin, demand)
            td.headroom = replace(td.headroom, boot_id=fx.boot, sampled_mono_ns=fx.now, vision_slots=2)
            fx.service = fx.make_service()
            orig_exec = fx.service.execute
            fx.service.execute = lambda *a, **kw: (setattr(fx, "now", max(fx.now, time.monotonic_ns())), orig_exec(*a, **kw))[1]
            orig_rel = fx.service.release
            fx.service.release = lambda *a, **kw: (setattr(fx, "now", max(fx.now, time.monotonic_ns())), orig_rel(*a, **kw))[1]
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
            # The Tools server and prof_p belong to this test. Bind its READY
            # witness to that fixture instead of observing the installed service.
            inv_id = "a" * 32
            self.enterContext(patch.object(preflight, "active_invocation", return_value=(inv_id, 1)))
            self.enterContext(patch.object(preflight, "DESK_PROFILE_SHA256", pin))
            ready_line = json.dumps({
                "front": "Tools",
                "what": "fcbootl-next",
                "event": "READY",
                "socket": str(fx.endpoint),
                "unit": preflight.UNIT.removesuffix(".service"),
                "revision": preflight.TOOLS_REVISION,
                "invocation_id": inv_id,
                "desk": True,
                "profiles": [pin],
            }) + "\n"
            ledger.write_text(ready_line, encoding="utf-8")
            os.chmod(ledger, 0o600)

            adap_p = ws / "real_gate_c1_adapter.py"
            adap_p.write_text(
                "from pathlib import Path\n"
                "import qemu_desk_launch as _qdl\n"
                "def _env():\n"
                f"    return _qdl.LaunchEnv(cgroup_root=Path({str(non_cg)!r}), runtime_root=Path({str(fx.runtime)!r}), allow_synthetic_cgroup_for_tests=False)\n"
                "def bind_owner(config, policy_limits=None, *, config_path=None, recovery=None, retry=None):\n"
                "    return _qdl.bind_owner(config, policy_limits, config_path=config_path, recovery=recovery, retry=retry, env=_env())\n"
                "def recover_custody_inventory(grant, claim, attempt_dir):\n"
                "    return _qdl.recover_custody_inventory(grant, claim, attempt_dir, env=_env())\n"
                "def launch(grant, claim, attempt_dir, *, intent_receipt=None):\n"
                "    return _qdl.launch(grant, claim, attempt_dir, intent_receipt=intent_receipt, env=_env())\n"
                "def stop(inventory, attempt_dir):\n"
                "    return _qdl.stop(inventory, attempt_dir, env=_env())\n"
                "def observe(inventory, attempt_dir):\n"
                "    return _qdl.observe(inventory, attempt_dir, env=_env())\n",
                encoding="utf-8",
            )
            owner_cfg = ws / "owner.json"
            write_record(owner_cfg, {
                "mode": "TOOLS_SOCKET",
                "host_id": fx.config["host_id"],
                "socket_path": str(fx.endpoint),
                "contract_root": str(wire.SCHEMA_ROOT),
                "journal_root": str(journal),
                "live_lines": str(ledger),
                "cgroup_root": str(non_cg),
                "runtime_root": str(fx.runtime),
                "evidence_root": str(fx.evidence),
                "proc_root": "/proc",
                "verify_runtime_pins": False,
                "tools_signer": {"iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1], "key_path": str(fx.private_keys["tools"][1])},
                "main_signer": {"iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1], "key_path": str(fx.private_keys["main"][0])},
                "profile": {"path": str(prof_p), "sha256": pin},
                "guardian": {"path": str(guard_p), "sha256": guardian_jcs, "digest_mode": "jcs-sha256"},
                "adapter": {"path": str(adap_p), "sha256": hash_bytes(adap_p.read_bytes())},
            })

            def call_drv(r_id: str, mode: str) -> tuple[int, dict]:
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    rc = driver.main(["--inside-owner", "--config", str(owner_cfg), "--run-id", r_id, mode, "--live-lines", str(ledger)])
                self.assertEqual(err.getvalue(), "")
                return rc, json.loads(out.getvalue())

            with td.server():
                # 1. Charge real Tools grant/claim/launch-intent and run real gate pre-birth failure; overwrite with unauthenticated records -> MUST refuse!
                run_forged = "1" * 32
                cfg_obj, j_root = driver.owner_config(str(owner_cfg))
                t_key, m_key, _ = driver.load_signers(cfg_obj)
                cust1 = driver.DeskCustody(
                    driver.DeskContract(cfg_obj["contract_root"]),
                    cfg_obj["socket_path"],
                    host_id=cfg_obj["host_id"],
                    tools_key=t_key,
                    main_key=m_key,
                    journal_root=j_root,
                    clock=lambda: time.monotonic_ns(),
                    recovery=driver.command(str(owner_cfg), run_forged, "--replay"),
                )
                att1 = driver.prepare_attempt(j_root, run_forged)
                tx1 = driver.transactions(run_forged)
                ltx1 = driver.launch_transactions(run_forged)
                led1 = driver.Ledger(str(ledger), run_forged)
                led1_id = led1.checked(led1.path.lstat())
                adm_body1 = cust1.admission_body(enrolled, pin, tx1["grant"])
                hdr1 = {
                    "run": run_forged,
                    "transactions": tx1,
                    "admission_sha256": digest(adm_body1),
                    "owner_sha256": driver.owner_identity(cfg_obj),
                    "tools_revision": preflight.TOOLS_REVISION,
                    "ledger": {"path": str(led1.path), **led1_id},
                    "resource": f"vm-desk:{enrolled['profile_id']}",
                    "tools_invocation_id": inv_id,
                }
                write_record(att1 / "attempt.json", hdr1, replace=True)
                led1.identity = led1_id
                write_record(att1 / "live-lines.json", {"path": str(led1.path), "identity": led1_id}, replace=True)
                led1.emit(
                    "START",
                    resource=hdr1["resource"],
                    committed=False,
                    admission_request_id=tx1["grant"],
                    admission_sha256=hdr1["admission_sha256"],
                    profile_sha256=pin,
                )
                grant1 = cust1.reserve(enrolled, pin, tx1["grant"])
                write_record(att1 / "grant.json", grant1, replace=True)
                create1, _ = cust1.claim(grant1, enrolled, tx1["claim"])
                write_record(att1 / "create.json", create1, replace=True)
                claim1 = driver.claim_body(grant1, create1)
                write_record(att1 / "claim.json", claim1, replace=True)
                driver.record_start(led1, grant1)
                intent_rec1 = cust1.begin_desk_launch(grant1, create1, ltx1["begin_desk_launch"])
                write_record(att1 / "launch-intent.json", {"claim": claim1, "intent_receipt": intent_rec1}, replace=True)
                qdl.bind_owner(
                    cfg_obj,
                    guardian_limits,
                    config_path=str(owner_cfg),
                    env=qdl.LaunchEnv(cgroup_root=non_cg, runtime_root=Path(fx.runtime), allow_synthetic_cgroup_for_tests=False),
                )
                with self.assertRaises(qdl.LaunchRefusal):
                    qdl.launch(
                        grant1,
                        claim1,
                        att1,
                        intent_receipt=intent_rec1,
                        env=qdl.LaunchEnv(cgroup_root=non_cg, runtime_root=Path(fx.runtime), allow_synthetic_cgroup_for_tests=False),
                    )
                self.assertGreater(fx.total_charge(), 0)
                tok1 = intent_rec1["launch_token"]
                # Replace closure with inventory-free launch.json + unsigned/partial desk-never-spawned.json (exact F1 bypass).
                write_record(
                    att1 / "desk-never-spawned.json",
                    {"schema": "vp.qemu_desk_never_spawned/v1", "gate_closed": True, "spawned": False, "launch_token": tok1},
                    replace=True,
                )
                write_record(
                    att1 / "launch.json",
                    {"inventory": None, "evidence_ref": None, "fenced_launch_token": tok1},
                    replace=True,
                )
                rc_s1, rep_s1 = call_drv(run_forged, "--stop")
                self.assertNotEqual(rc_s1, 0, f"closed_desk accepted unauthenticated never_started proof: {rep_s1}")
                self.assertEqual(rep_s1["code"], "DESK_CUSTODY_UNPROVED")
                held_after_forged = fx.total_charge()
                self.assertGreater(held_after_forged, 0)

                # 2. Untampered real gate pre-birth closure settles cleanly with release_basis == "never_started".
                ledger2 = ws / "LIVE_LINES_2.jsonl"
                ledger2.write_text(ready_line, encoding="utf-8")
                os.chmod(ledger2, 0o600)
                write_record(owner_cfg, {**read_record(owner_cfg), "live_lines": str(ledger2)}, replace=True)
                run_real = "2" * 32
                out2, err2 = io.StringIO(), io.StringIO()
                with redirect_stdout(out2), redirect_stderr(err2):
                    rc_o2 = driver.main(["--inside-owner", "--config", str(owner_cfg), "--run-id", run_real, "--open", "--live-lines", str(ledger2)])
                self.assertNotEqual(rc_o2, 0)
                self.assertTrue((journal / f"desk-{run_real}" / "launch-intent.json").is_file(),
                                json.loads(out2.getvalue()).get("code"))
                self.assertFalse(
                    driver.verified_never_spawned(journal / f"desk-{run_real}", run_id=run_real, main_key=None),
                    "verified_never_spawned must fail closed when main_key is omitted",
                )
                out2s, err2s = io.StringIO(), io.StringIO()
                with redirect_stdout(out2s), redirect_stderr(err2s):
                    rc_s2 = driver.main(["--inside-owner", "--config", str(owner_cfg), "--run-id", run_real, "--stop", "--live-lines", str(ledger2)])
                rep_s2 = json.loads(out2s.getvalue())
                self.assertEqual((rc_s2, rep_s2["outcome"], rep_s2["release_basis"]), (0, "stopped", "never_started"))
                self.assertEqual(fx.total_charge(), held_after_forged)
        finally:
            td.doCleanups()

    def test_c2_spawn_gate_late_expiry_after_prebirth_fsync_and_preheader_stop_fence(self) -> None:
        """CRITICAL 2: grant/intent deadlines sampled AFTER pre-birth fsync + command prep, and --stop fences pre-header owner.lock."""
        with tempfile.TemporaryDirectory(prefix="b5-f2-c2-", dir=str(self.scratch_dir)) as tmp:
            ws = Path(tmp).resolve()
            os.chmod(ws, 0o700)

            for exp_kind in ("grant_expired", "intent_expired"):
                sub_ws = ws / exp_kind
                sub_ws.mkdir(mode=0o700)
                att_dir, plan_path, plan_doc, custody_doc = self._prepare_native_plan_fixture(
                    sub_ws,
                    run_id=("a" if exp_kind == "grant_expired" else "b") * 32,
                    loader_source_bin=self.fake_qemu_bin,
                    binary_pad_bytes=0,
                    grant_ttl_ns=350_000_000 if exp_kind == "grant_expired" else 60_000_000_000,
                    intent_ttl_ns=350_000_000 if exp_kind == "intent_expired" else 60_000_000_000,
                )
                vmrt_c2 = Path(plan_doc["runtime_dir"])
                (vmrt_c2 / "guest-fast-exit.flag").write_text("1", encoding="ascii")
                marker = vmrt_c2 / "qemu-started.marker"
                write_record(att_dir / "pause-after-prebirth.json", {"pause": True}, replace=True)

                def _release_after_deadline(d: Path = att_dir) -> None:
                    for _ in range(30):
                        if (d / "after-prebirth-paused.json").is_file():
                            time.sleep(0.42)
                            write_record(d / "after-prebirth-release.json", {"release": True}, replace=True)
                            return
                        time.sleep(0.005)

                rel_thread = threading.Thread(target=_release_after_deadline, daemon=True)
                rel_thread.start()
                proc = subprocess.run(
                    self._native_argv(plan_doc),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                rel_thread.join(timeout=2)
                self.assertFalse(
                    marker.exists(),
                    f"QEMU started despite {exp_kind} passing before q.Start()! rc={proc.returncode}",
                )
                self.assertEqual(proc.returncode, 4, proc.stderr)
                self.assertTrue((att_dir / "after-prebirth-paused.json").is_file(), proc.stderr)
                outcome = read_record(att_dir / "spawn-gate-outcome.json")
                self.assertEqual(
                    (outcome.get("gate_closed"), outcome.get("spawned"), outcome.get("reason"), outcome.get("pre_birth_persisted")),
                    (True, False, exp_kind, True),
                    f"Expected post-fsync closed {exp_kind} outcome: {outcome}",
                )
                self.assertTrue((att_dir / "pre-birth-holders.json").is_file())
                self.assertTrue((att_dir / "closed-holders.json").is_file())
                holders_closed = read_record(Path(plan_doc["holders_path"]))
                self.assertTrue(qdl._verify_closed_spawn_gate_outcome(outcome, custody_doc, holders_closed))

            # Part B: Concurrent --stop while --open holds owner.lock BEFORE attempt.json exists MUST NOT hit OWNER_BUSY!
            schema_root = next(self.tools_extract_dir.rglob("qemu-v1")).parent
            t_priv = Ed25519PrivateKey.generate()
            m_priv = Ed25519PrivateKey.generate()
            t_pub = ws / "tools-pub.pem"
            t_pub.write_bytes(
                t_priv.public_key().public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            )
            os.chmod(t_pub, 0o644)
            m_key = ws / "main-priv.pem"
            m_key.write_bytes(
                m_priv.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )
            os.chmod(m_key, 0o600)
            journal = ws / "journal-prehdr"
            journal.mkdir(mode=0o700)
            ledger = ws / "LIVE_LINES.jsonl"
            ledger.touch()
            os.chmod(ledger, 0o600)
            run_pre = "c" * 32
            att_pre = journal / f"desk-{run_pre}"
            att_pre.mkdir(mode=0o700)
            owner_cfg = ws / "owner.json"
            write_record(owner_cfg, {
                "mode": "TOOLS_SOCKET",
                "host_id": "local",
                "socket_path": str(ws / "tools.sock"),
                "contract_root": str(schema_root),
                "journal_root": str(journal),
                "live_lines": str(ledger),
                "cgroup_root": str(ws),
                "runtime_root": str(ws),
                "evidence_root": str(ws),
                "tools_signer": {"iss": "viewpoint-tools", "kid": "tools-1", "key_path": str(t_pub)},
                "main_signer": {"iss": "viewpoint-main", "kid": "main-1", "key_path": str(m_key)},
                "profile": {"path": str(ws / "p"), "sha256": "0" * 64},
                "guardian": {"path": str(ws / "g"), "sha256": "0" * 64},
            })
            locked_evt = threading.Event()
            fenced_while_locked = {"ok": False}

            def _preheader_open_holder() -> None:
                with driver.owned(att_pre):
                    locked_evt.set()
                    for _ in range(300):
                        if (att_pre / "stop-request.json").is_file():
                            fenced_while_locked["ok"] = True
                            return
                        time.sleep(0.01)

            holder_th = threading.Thread(target=_preheader_open_holder, daemon=True)
            holder_th.start()
            self.assertTrue(locked_evt.wait(timeout=3.0))
            out_s, err_s = io.StringIO(), io.StringIO()
            with redirect_stdout(out_s), redirect_stderr(err_s):
                rc_s = driver.main([
                    "--inside-owner", "--config", str(owner_cfg), "--run-id", run_pre, "--stop", "--live-lines", str(ledger),
                ])
            holder_th.join(timeout=5.0)
            body_s = json.loads(out_s.getvalue())
            self.assertTrue(
                fenced_while_locked["ok"],
                f"--stop failed to fence stop-request.json while pre-header owner.lock was held: {body_s}",
            )
            self.assertNotEqual(body_s.get("code"), "OWNER_BUSY", f"--stop hit OWNER_BUSY before attempt.json: {body_s}")
            self.assertTrue((att_pre / "stop-request.json").is_file())

    def test_h1_native_boundary_rejects_whitespace_receipt_and_joins_durable_custody(self) -> None:
        """HIGH 1: native srf-vm-entry rejects whitespace-padded intent_receipt and stale InvocationID vs desk-custody.json before q.Start()."""
        with tempfile.TemporaryDirectory(prefix="b5-f2-h1-", dir=str(self.scratch_dir)) as tmp:
            ws = Path(tmp).resolve()
            os.chmod(ws, 0o700)

            # Case A: Surrounding whitespace around intent_receipt in launch-intent.json (trimmed SHA-256 unchanged!).
            ws_a = ws / "whitespace"
            ws_a.mkdir(mode=0o700)
            att_a, plan_path_a, plan_a, _ = self._prepare_native_plan_fixture(
                ws_a,
                run_id="d" * 32,
                loader_source_bin=self.fake_qemu_bin,
            )
            vmrt_a = Path(plan_a["runtime_dir"])
            (vmrt_a / "guest-fast-exit.flag").write_text("1", encoding="ascii")
            marker_a = vmrt_a / "qemu-started.marker"
            j_raw = (att_a / "launch-intent.json").read_text(encoding="utf-8")
            padded = j_raw.replace('"intent_receipt":{', '"intent_receipt":  {', 1)
            padded = padded.rstrip("\n")[:-1] + "  }\n"
            (att_a / "launch-intent.json").write_text(padded, encoding="utf-8")
            os.chmod(att_a / "launch-intent.json", 0o600)
            proc_a = subprocess.run(
                self._native_argv(plan_a),
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
            )
            self.assertFalse(marker_a.exists(), "QEMU started despite non-canonical whitespace-padded intent_receipt!")
            self.assertEqual(proc_a.returncode, 6, proc_a.stderr)
            self.assertIn("launch-intent journal is not canonical RFC 8785 JCS", proc_a.stderr)

            # Case B: Canonical launch-intent.json, but plan.Scope.InvocationID disagrees with durable desk-custody.json!
            ws_b = ws / "stale-inv"
            ws_b.mkdir(mode=0o700)
            _, plan_path_b, plan_b, _ = self._prepare_native_plan_fixture(
                ws_b,
                run_id="e" * 32,
                loader_source_bin=self.fake_qemu_bin,
            )
            vmrt_b = Path(plan_b["runtime_dir"])
            (vmrt_b / "guest-fast-exit.flag").write_text("1", encoding="ascii")
            marker_b = vmrt_b / "qemu-started.marker"
            plan_b["scope"]["invocation_id"] = "f" * 32
            write_record(plan_path_b, plan_b, replace=True)
            proc_b = subprocess.run(
                self._native_argv(plan_b),
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
            )
            self.assertFalse(marker_b.exists(), "QEMU started despite stale InvocationID vs durable desk-custody.json!")
            self.assertEqual(proc_b.returncode, 6, proc_b.stderr)
            self.assertIn("resolved plan disagrees with durable desk-custody.json bindings", proc_b.stderr)

    def test_h2_python_recovery_uses_dirfd_on_pathname_swap_and_retire_scope_rejects_unproved_enoent(self) -> None:
        """HIGH 2: --retire-scope rejects unproved ENOENT, and Python interrupted-birth recovery acts strictly via scope_fd under pathname swap."""
        with tempfile.TemporaryDirectory(prefix="b5-f2-h2-", dir=str(self.scratch_dir)) as tmp:
            ws = Path(tmp).resolve()
            os.chmod(ws, 0o700)

            # Part A: srf-vm-entry --retire-scope on absent scope WITHOUT scope-populated-zero.json MUST fail closed!
            _, plan_path, plan_doc, _ = self._prepare_native_plan_fixture(
                ws / "enoent",
                run_id="5" * 32,
                qemu_script_body="#!/bin/sh\nexit 0\n",
            )
            missing_scope = ws / "enoent-missing.scope"
            plan_doc["scope"]["path"] = str(missing_scope)
            write_record(plan_path, plan_doc, replace=True)
            ret_proc = subprocess.run(
                [str(self.entry_bin), "--retire-scope", "--resolved-plan", str(plan_path)],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
            )
            self.assertNotEqual(ret_proc.returncode, 0, "--retire-scope succeeded on ENOENT without scope-populated-zero.json!")

            # Part B: Concurrent mid-recovery pathname swap under unshare -Urpf with a live foreign sibling!
            inner_code = r"""
import os, shutil, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path
headless_dir, tools_dir, scratch_base = sys.argv[1:4]
for p in (headless_dir, tools_dir, os.environ.get("VP_PYDEPS")):
    if p and os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)
from fc_boot import BOOT_ID, write_record
import qemu_desk_launch as qdl

boot_id = BOOT_ID.read_text(encoding="ascii").strip()
with tempfile.TemporaryDirectory(prefix="b5-f2-h2-ns-", dir=scratch_base) as ns_tmp:
    base = Path(ns_tmp).resolve()
    cg = base / "cgroups"
    rt_root = base / "runtime"
    cg.mkdir(mode=0o755)
    rt_root.mkdir(mode=0o700)
    att_id = "6" * 32
    att_dir = base / f"desk-{att_id}"
    att_dir.mkdir(mode=0o700)
    scope = cg / f"{att_id}.scope"
    scope.mkdir(mode=0o755)
    owned_sleeper = subprocess.Popen(
        [sys.executable, "-B", "-c", "import time; time.sleep(60)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    owned_pfd = os.pidfd_open(owned_sleeper.pid, 0)
    for leaf, val in (("cgroup.procs", f"{owned_sleeper.pid}\n"), ("cgroup.events", "populated 1\nfrozen 0\n"), ("cgroup.freeze", "0\n"), ("cgroup.kill", "0\n")):
        (scope / leaf).write_text(val, encoding="ascii")
    orig_fd = os.open(scope, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)

    foreign_sleeper = subprocess.Popen(
        [sys.executable, "-B", "-c", "import time; time.sleep(60)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    foreign_pfd = os.pidfd_open(foreign_sleeper.pid, 0)
    foreign_standby = cg / "foreign-standby.scope"
    foreign_standby.mkdir(mode=0o755)
    (foreign_standby / "cgroup.procs").write_text(f"{foreign_sleeper.pid}\n", encoding="ascii")
    (foreign_standby / "cgroup.events").write_text("populated 1\nfrozen 0\n", encoding="ascii")
    (foreign_standby / "cgroup.freeze").write_text("0\n", encoding="ascii")
    (foreign_standby / "cgroup.kill").write_text("0\n", encoding="ascii")

    rt = rt_root / att_id
    cap = rt / "capsule"
    (cap / "vmrt").mkdir(parents=True, mode=0o700)
    shm = rt / "shm"
    shm.mkdir(mode=0o700)
    s_st, rt_st, shm_st, cap_st = scope.lstat(), rt.lstat(), shm.lstat(), cap.lstat()
    claim = {"attempt_id": att_id, "boot_id": boot_id, "slot_id": "desk-0", "lease_id": "l-0", "epoch": 1, "host_id": "local", "boot_owner": "local-user", "create_request_sha256": "c" * 64}
    grant = {**claim, "issued_mono_ns": "1", "expires_mono_ns": "9999999999999999999"}
    secret = "ab" * 32
    birthing = {
        "schema": "vp.qemu_desk_custody/v2",
        "phase": "birthing",
        "run_id": att_id,
        "tools_invocation_id": "2" * 32,
        "boot_id": boot_id,
        "attempt_id": att_id,
        "claim": claim,
        "incarnation": "inc-h2",
        "intent_transaction_id": "d" * 32,
        "intent_receipt_sha256": "e" * 64,
        "launch_token": "f" * 32,
        "gate_hmac_key": "12" * 32,
        "control_secret": secret,
        "probe_token": "34" * 16,
        "cgroup_root": str(cg),
        "cgroup_mount_root": str(cg),
        "runtime_root": str(rt_root),
        "proc_root": "/proc",
        "real_cgroupfs": False,
        "scope": {"path": str(scope), "device": str(s_st.st_dev), "inode": str(s_st.st_ino), "invocation_id": "2" * 32},
        "runtime": {"path": str(rt), "device": str(rt_st.st_dev), "inode": str(rt_st.st_ino)},
        "shm": {"path": str(shm), "device": str(shm_st.st_dev), "inode": str(shm_st.st_ino)},
        "capsule_dir": {"path": str(cap), "device": str(cap_st.st_dev), "inode": str(cap_st.st_ino)},
    }
    birthing["custody_hmac"] = qdl._custody_seal(secret, birthing)
    write_record(att_dir / "desk-custody.json", birthing, replace=True)
    # Production attempt header: run and Tools InvocationID joined to the custody record.
    write_record(att_dir / "attempt.json", {"run": att_id, "tools_invocation_id": "2" * 32}, replace=True)

    swapped = {"done": False}
    freeze_watch = scope / "cgroup.freeze"
    def _swap_on_freeze():
        deadline_sw = time.monotonic() + 3.0
        while time.monotonic() < deadline_sw:
            try:
                if freeze_watch.read_text(encoding="ascii").strip() == "1":
                    os.rename(scope, cg / "displaced-owned.scope")
                    os.rename(foreign_standby, scope)
                    swapped["done"] = True
                    return
            except OSError:
                pass

    th = threading.Thread(target=_swap_on_freeze, daemon=True)
    th.start()
    env = qdl.LaunchEnv(cgroup_root=cg, cgroup_mount_root=cg, runtime_root=rt_root, proc_root=Path("/proc"), allow_synthetic_cgroup_for_tests=True)
    try:
        try:
            qdl.recover_custody_inventory(grant, claim, att_dir, env=env)
        except qdl.LaunchRefusal:
            pass
        th.join(timeout=2)
        owned_sleeper.wait(timeout=5)
        foreign_kill = (scope / "cgroup.kill").read_text(encoding="ascii").strip() if (scope / "cgroup.kill").exists() else "MISSING"
        foreign_alive = foreign_sleeper.poll() is None
        print(f"SWAPPED={swapped['done']} FOREIGN_KILL={foreign_kill} FOREIGN_ALIVE={foreign_alive}")
        if not swapped["done"] or foreign_kill != "0" or not foreign_alive or not scope.is_dir():
            raise SystemExit(1)
    finally:
        os.close(orig_fd)
        for pfd, proc_s in ((foreign_pfd, foreign_sleeper), (owned_pfd, owned_sleeper)):
            try:
                if proc_s.poll() is None:
                    signal.pidfd_send_signal(pfd, signal.SIGKILL)
            except OSError:
                pass
            os.close(pfd)
            proc_s.wait(timeout=5)
"""
            ns_proc = subprocess.run(
                ["unshare", "-Urpf", "--mount-proc", sys.executable, "-B", "-c", inner_code, str(HEADLESS_DIR), str(TOOLS_DIR), str(ws)],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(
                ns_proc.returncode,
                0,
                f"Python recovery mutated substituted foreign scope on pathname swap: stdout={ns_proc.stdout!r} stderr={ns_proc.stderr!r}",
            )

    def test_h3_per_slot_incarnation_authoritative_core_state_and_handoff_authorized_vs_delivered(self) -> None:
        """HIGH 3: per-slot active incarnation, fail-closed Core lease state at srf-vm-entry handoff, and authorized vs delivered counts."""
        with tempfile.TemporaryDirectory(prefix="h3-", dir=str(self.scratch_dir)) as tmp:
            ws = Path(tmp).resolve()
            os.chmod(ws, 0o700)

            # 1. Boot real compiled srf-vm-entry against a static SRF1 guest peer and test fail-closed Core state + authorized vs delivered!
            att_dir, plan_path, plan_doc, _ = self._prepare_native_plan_fixture(
                ws / "e",
                run_id="7" * 32,
                loader_source_bin=self.fake_qemu_bin,
            )
            vmrt_p = Path(plan_doc["runtime_dir"])
            guest_hold = vmrt_p / "guest-hold.flag"
            guest_quit = vmrt_p / "guest-quit.flag"
            guest_received = vmrt_p / "guest-received.marker"
            sess_dir = ws / "core-session"
            (sess_dir / "events").mkdir(parents=True, mode=0o700)
            os.chmod(sess_dir, 0o700)
            write_record(sess_dir / "checkpoint.json", {
                "schema": "metaviewer.checkpoint/v1",
                "count": 1,
                "tail": "a" * 64,
                "archive": "b" * 64,
                "genesis": "c" * 64,
            })
            # Write CORRUPT events/1.json -> fbfb03fb5 failed open; HEAD MUST fail closed!
            (sess_dir / "events" / "1.json").write_text("{corrupt-event", encoding="utf-8")
            os.chmod(sess_dir / "events" / "1.json", 0o600)
            lock = Path(plan_doc["input_gate"]["active_incarnation_path"] + ".lock").stat()
            (sess_dir / "delivery-fence-bound").write_text(f"{lock.st_dev}:{lock.st_ino}\n")
            os.chmod(sess_dir / "delivery-fence-bound", 0o600)
            plan_doc["input_gate"]["core_session_dir"] = str(sess_dir)
            write_record(plan_path, plan_doc, replace=True)

            entry_proc = subprocess.Popen(
                self._native_argv(plan_doc),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            try:
                vm_agent_sock = Path(plan_doc["runtime_dir"]) / "vm-agent.sock"
                for _ in range(200):
                    if vm_agent_sock.exists():
                        break
                    time.sleep(0.02)
                if not vm_agent_sock.exists():
                    qerr_p = Path(plan_doc["runtime_dir"]) / "qemu.err"
                    qerr_txt = qerr_p.read_text(encoding="utf-8", errors="replace") if qerr_p.exists() else ""
                    ep_rc = entry_proc.poll()
                    ep_out = entry_proc.stdout.read() if ep_rc is not None and entry_proc.stdout else ""
                    ep_err = entry_proc.stderr.read() if ep_rc is not None and entry_proc.stderr else ""
                    self.fail(f"srf-vm-entry did not publish vm-agent.sock: rc={ep_rc} out={ep_out!r} err={ep_err!r} qerr={qerr_txt!r}")
                time.sleep(0.05)

                def _send_mutating_type(text_bytes: bytes) -> dict:
                    open_doc = {
                        "argv": ["xdotool", "type", "--clearmodifiers", "--delay", "0", "--file", "-"],
                        "stdin_cap": 8000,
                        "timeout_ms": 5000,
                    }
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli_s:
                        cli_s.settimeout(8.0)
                        cli_s.connect(str(vm_agent_sock))
                        _srf_write_frame(cli_s, 1, 1, json.dumps(open_doc).encode("utf-8"))
                        _srf_write_frame(cli_s, 2, 1, text_bytes)
                        _srf_write_frame(cli_s, 3, 1, b"")
                        while True:
                            ft, _, body = _srf_read_frame(cli_s)
                            if ft == 6:
                                return json.loads(body.decode("utf-8"))

                # Corrupt Core event MUST refuse input with zero guest frames!
                bad_exit = _send_mutating_type(b"BAD")
                self.assertNotEqual(bad_exit.get("rc"), 0, f"srf-vm-entry failed open on corrupt Core events/1.json: {bad_exit}")
                self.assertFalse(guest_received.exists(), "Guest received frame despite corrupt Core session state!")

                # Valid Core lease + guest hold -> authorized_mutating_opens == 1 while delivered_mutating_opens == 0 until TExit(0)!
                write_record(
                    sess_dir / "events" / "1.json",
                    {
                        "schema": "metaviewer.event/v1",
                        "state": {
                            "surfaces": {"surf-1": {"agent_controlled": True, "live": True}},
                            "leases": {"surf-1": "prop-1"},
                            "pending": {"prop-1": {"dispatched": True, "unknown": False}},
                            "draining": {},
                            "human_roles": [],
                            "role_switches": {},
                        },
                    },
                    replace=True,
                )
                guest_hold.write_text("1", encoding="ascii")
                shim_res: dict[str, dict] = {}
                th_shim = threading.Thread(
                    target=lambda: shim_res.setdefault("exit", _send_mutating_type(b"OK")),
                    daemon=True,
                )
                th_shim.start()
                for _ in range(200):
                    if guest_received.exists():
                        break
                    time.sleep(0.01)
                self.assertTrue(guest_received.exists(), shim_res)
                self.assertEqual(guest_received.read_bytes(), b"OK")
                time.sleep(0.03)
                gate_mid = read_record(Path(plan_doc["input_gate"]["evidence_path"]))
                self.assertEqual(
                    (gate_mid.get("authorized_mutating_opens"), gate_mid.get("delivered_mutating_opens")),
                    (1, 0),
                    f"Gate recorded delivered before guest TExit: {gate_mid}",
                )
                guest_hold.unlink()
                th_shim.join(timeout=5)
                self.assertEqual(shim_res["exit"]["rc"], 0)
                gate_end = read_record(Path(plan_doc["input_gate"]["evidence_path"]))
                self.assertEqual((gate_end["authorized_mutating_opens"], gate_end["delivered_mutating_opens"]), (1, 1))
            finally:
                guest_quit.write_text("1", encoding="ascii")
                with suppress(Exception):
                    entry_proc.wait(timeout=5)
                if entry_proc.poll() is None:
                    _pidfd_kill_quiet(entry_proc.pid)
                    with suppress(Exception):
                        entry_proc.wait(timeout=3)
                for pipe_f in (entry_proc.stdout, entry_proc.stderr):
                    if pipe_f is not None:
                        with suppress(Exception):
                            pipe_f.close()

            # 2. Per-slot active-incarnation isolation and authoritative activation API.
            self.assertTrue(
                hasattr(qdl, "activate_desk_incarnation"),
                "qemu_desk_launch lacks authoritative activate_desk_incarnation()",
            )
            l1 = ws / "LIVE_LINES_1.jsonl"
            l2 = ws / "LIVE_LINES_2.jsonl"
            l1.write_text("{}\n", encoding="utf-8")
            l2.write_text("{}\n", encoding="utf-8")
            id1 = qdl._resolve_logical_desk_id(ws / "desk-1", {"slot_id": "s1"}, bound_cfg={"live_lines": str(l1)})
            id2 = qdl._resolve_logical_desk_id(ws / "desk-2", {"slot_id": "s2"}, bound_cfg={"live_lines": str(l2)})
            self.assertNotEqual(id1, id2)

    def test_h4_public_boundaries_normalize_owner_launch_transport_timeout_and_mcp_to_r34(self) -> None:
        """HIGH 4: launch_owner, _qemu_desk timeout, CLI mvctl capsule, and MCP tool_capsule preserve r34 fields + run_id."""
        from control.adapters_core import NativeCoreTransport
        import fc_boot_owner
        import vp_mcp.vp_mcp as vp_mcp

        with tempfile.TemporaryDirectory(prefix="b5-f2-h4-", dir=str(self.scratch_dir)) as tmp:
            ws = Path(tmp).resolve()
            os.chmod(ws, 0o700)

            # 1. launch_owner must suppress systemd-run stderr and emit canonical r34 JSON on stdout.
            fake_bin = ws / "fake-bin"
            fake_bin.mkdir(mode=0o700)
            fake_srun = fake_bin / "systemd-run"
            fake_srun.write_text("#!/bin/sh\necho 'systemd-run bus failure leak' >&2\nexit 1\n", encoding="ascii")
            os.chmod(fake_srun, 0o700)
            run_id = "8" * 32
            orig_path = os.environ.get("PATH", "")
            out_lo, err_lo = io.StringIO(), io.StringIO()
            os.environ["PATH"] = f"{fake_bin}:{orig_path}"
            try:
                with redirect_stdout(out_lo), redirect_stderr(err_lo):
                    rc_lo = fc_boot_owner.launch_owner([
                        sys.executable, "-B", str(TOOLS_DIR / "b5_desk_driver.py"),
                        "--config", str(ws / "owner.json"), "--run-id", run_id, "--inside-owner", "--open",
                    ])
            finally:
                os.environ["PATH"] = orig_path
            self.assertNotEqual(rc_lo, 0)
            self.assertEqual(err_lo.getvalue(), "")
            self.assertTrue(out_lo.getvalue().strip(), "launch_owner emitted empty stdout instead of r34 JSON")
            lo_doc = json.loads(out_lo.getvalue())
            self.assertEqual((lo_doc["outcome"], lo_doc["run"]), ("refused", run_id))
            self.assertIn("retry_on", lo_doc)
            self.assertNotIn("--inside-owner", lo_doc["next_command"]["argv"])

            # 2. _qemu_desk real subprocess TimeoutExpired includes retry_on + same-run next_command.
            journal = ws / "journal"
            journal.mkdir(mode=0o700)
            ledger = ws / "LIVE_LINES.jsonl"
            ledger.write_text("{}\n", encoding="utf-8")
            os.chmod(ledger, 0o600)
            owner_cfg = ws / "owner.json"
            write_record(owner_cfg, {"journal_root": str(journal), "live_lines": str(ledger)})

            class _DummyClient:
                local = {"endpoint": {"instance": "agent-1"}}

            slow_bin = ws / "slow-bin"
            slow_bin.mkdir(mode=0o700)
            slow_srun = slow_bin / "systemd-run"
            slow_srun.write_text("#!/bin/sh\nsleep 5.5\nexit 0\n", encoding="ascii")
            os.chmod(slow_srun, 0o700)
            transport = NativeCoreTransport(_DummyClient(), timeout_ms=100, desk_owner_config=str(owner_cfg))
            saved_inside = os.environ.pop("MV_DESK_INSIDE_OWNER", None)
            os.environ["PATH"] = f"{slow_bin}:{orig_path}"
            try:
                out_to = transport._qemu_desk({"request_id": "h4-timeout-req", "args": {"op": "add", "kind": "vm"}})
            finally:
                os.environ["PATH"] = orig_path
                if saved_inside is not None:
                    os.environ["MV_DESK_INSIDE_OWNER"] = saved_inside
            to_ev = json.loads(Path(out_to.evidence[0]["path"]).read_bytes().decode("utf-8"))
            self.assertIn("retry_on", to_ev, f"Adapter timeout r34 omitted retry_on: {to_ev}")
            self.assertEqual(to_ev["run"], hashlib.sha256(b"qemu-desk-add:h4-timeout-req").hexdigest()[:32])

            # 3. CLI mvctl capsule endpoint failure emits full r34 JSON (not bare {"code": "endpoint_error"}).
            xdg_rt = ws / "xdg"
            (xdg_rt / "metaviewer").mkdir(parents=True, mode=0o700)
            dead_sock = xdg_rt / "metaviewer" / "core.sock"
            s_tmp = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s_tmp.bind(str(dead_sock))
            s_tmp.close()
            core_cfg = ws / "core-config.json"
            core_cfg.write_text(json.dumps({
                "session_id": "sess-h4",
                "core": {"endpoint": {"component": "core", "instance": "core-1"}, "hello": {"component": "core", "dependencies": []}},
                "peers": [{"endpoint": {"component": "agent", "instance": "agent-1"}, "hello": {"component": "agent", "dependencies": []}}],
            }), encoding="utf-8")
            req_p = ws / "cli-req.json"
            req_p.write_text(json.dumps({
                "schema": "vp.control.req/v1",
                "request_id": "h4-cli-dead",
                "op": "vp_capsule_call",
                "context": {"caller": "agent", "agent_instance": "agent-1", "session_id": "sess-h4"},
                "args": {"op": "add", "kind": "vm", "mode": "agent", "profile_id": "notepad-vm"},
                "dry_run": False,
            }), encoding="utf-8")
            cli_proc = subprocess.run(
                [
                    sys.executable, "-B", "-m", "metaviewer_agents.mvctl", "capsule",
                    "--config", str(core_cfg), "--socket", str(dead_sock),
                    "--session-id", "sess-h4", "--agent-instance", "agent-1", "--core-instance", "core-1",
                    "--timeout-ms", "5000", "--max-line-bytes", "65536", "--max-reply-bytes", "65536",
                    "--json-arg", str(req_p),
                ],
                env={
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                    "PYTHONPATH": f"{AGENTS_DIR}:{ROOT}",
                    "XDG_RUNTIME_DIR": str(xdg_rt),
                    "MV_CORE_CONFIG": str(core_cfg),
                    "MV_DESK_OWNER_CONFIG": str(owner_cfg),
                },
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False,
            )
            self.assertNotEqual(cli_proc.returncode, 0)
            self.assertEqual(cli_proc.stderr, "")
            cli_doc = json.loads(cli_proc.stdout)
            for req_field in ("reason", "retry_after", "retry_on", "run", "next_command"):
                self.assertIn(req_field, cli_doc, f"CLI transport error omitted r34 field {req_field}: {cli_doc}")
            self.assertEqual(cli_doc["run"], hashlib.sha256(b"qemu-desk-add:h4-cli-dead").hexdigest()[:32])

            # 4. MCP tool_capsule non-JSON mvctl reply emits full r34 JSON + _meta (not bare {"code": "UNCERTAIN_OUTCOME"}).
            attach_env = ws / "attach.env"
            attach_env.write_text(
                f"MV_CORE_CONFIG={core_cfg}\nXDG_RUNTIME_DIR={xdg_rt}\nMV_DESK_OWNER_CONFIG={owner_cfg}\n",
                encoding="utf-8",
            )
            sess_file = ws / "mcp-session.json"
            sess_file.write_text(json.dumps({"repo": str(ROOT), "attach_env": str(attach_env), "capsules": []}), encoding="utf-8")
            srv = vp_mcp.ViewpointServer(vp_mcp.load_session_file(str(sess_file)), runner=lambda *_: (2, "non-json-reply", ""))
            mcp_text, mcp_err, mcp_meta = srv.tool_capsule({
                "session_id": "sess-h4",
                "request_id": "h4-mcp-nonjson",
                "op": "add",
                "kind": "vm",
                "mode": "agent",
                "profile_id": "notepad-vm",
            })
            self.assertTrue(mcp_err)
            mcp_doc = json.loads(mcp_text)
            for req_field in ("reason", "retry_after", "retry_on", "run", "next_command"):
                self.assertIn(req_field, mcp_doc, f"MCP capsule failure omitted r34 field {req_field}: {mcp_doc}")
            self.assertIsNotNone(mcp_meta)
            self.assertEqual(mcp_meta["viewpoint/r34_refusal"]["run"], hashlib.sha256(b"qemu-desk-add:h4-mcp-nonjson").hexdigest()[:32])

    def test_h5_unpatched_preflight_custody_pins_and_architecture_row_contrast(self) -> None:
        """Check the real preflight against the pinned private baseline and scope invocation."""
        test_qdl_src = (ROOT / "daemon-adapter/internal/headless/test_qemu_desk_launch.py").read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"preflight\.(?:DESK_PROFILE_SHA256|TOOLS_REVISION|REL3_REVISION)\s*=", test_qdl_src),
            "test_qemu_desk_launch.py still monkey-patches preflight profile or Tools revision pins!",
        )

        with tempfile.TemporaryDirectory(prefix="b5-f2-h5-", dir=str(self.scratch_dir)) as tmp:
            ws = Path(tmp).resolve()
            os.chmod(ws, 0o700)
            fail_bin = ws / "fail-bin"
            fail_bin.write_text("#!/bin/sh\nexit 97\n", encoding="ascii")
            os.chmod(fail_bin, 0o755)

            measured = qualification.measure_profile(docker_path=fail_bin, go_path=fail_bin)
            self.assertEqual(measured["candidate_profile_jcs_sha256"], qualification.PRIVATE_BASELINE_SHA256)
            unit = Path(Path("/proc/self/cgroup").read_text(encoding="ascii").strip()).name
            self.assertTrue(unit.endswith(".scope"), "Run this suite in its own systemd scope")
            private_runtime = runpy.run_path(str(ROOT / "docs/b5/g02_private_runtime.py"))
            scoped_path = ws / "b5_desk_preflight.py"
            scoped_path.write_bytes(private_runtime["preflight_for"](unit, qualification.PRIVATE_BASELINE_SHA256))
            spec = importlib.util.spec_from_file_location("scoped_preflight", scoped_path)
            scoped_preflight = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(scoped_preflight)

            host_xdg = Path(f"/run/user/{os.getuid()}")
            orig_xdg = os.environ.get("XDG_RUNTIME_DIR")
            if (host_xdg / "bus").exists() and (not orig_xdg or not (Path(orig_xdg) / "bus").exists()):
                os.environ["XDG_RUNTIME_DIR"] = str(host_xdg)
            try:
                active_inv = scoped_preflight.active_invocation()
                self.assertIsNotNone(active_inv, "The test scope must have an active systemd invocation")
                sock_p = ws / "tools.sock"
                srv_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                srv_sock.bind(str(sock_p))
                os.chmod(sock_p, 0o600)
                srv_sock.listen(1)
                try:
                    ledger = ws / "LIVE_LINES.jsonl"
                    ledger.write_text(
                        json.dumps({
                            "front": "Tools",
                            "what": "fcbootl-next",
                            "event": "READY",
                            "socket": str(sock_p),
                            "unit": scoped_preflight.UNIT,
                            "revision": scoped_preflight.TOOLS_REVISION,
                            "invocation_id": active_inv[0],
                            "desk": True,
                            "profiles": [scoped_preflight.DESK_PROFILE_SHA256],
                        }) + "\n",
                        encoding="utf-8",
                    )
                    os.chmod(ledger, 0o600)
                    self.assertIsNone(scoped_preflight.check_tools(ledger, sock_p))
                    publication = json.loads(ledger.read_text())
                    publication["profiles"] = ["0" * 64]
                    ledger.write_text(json.dumps(publication) + "\n")
                    self.assertEqual(scoped_preflight.check_tools(ledger, sock_p)[0], "TOOLS_NEXT_READY_RECORD_ABSENT")
                finally:
                    srv_sock.close()
            finally:
                if orig_xdg is None:
                    os.environ.pop("XDG_RUNTIME_DIR", None)
                else:
                    os.environ["XDG_RUNTIME_DIR"] = orig_xdg

        doc_text = (ROOT / "docs/DIRECT_QEMU_DESK_CLOSURE.md").read_text(encoding="utf-8")
        self.assertIn(DOCUMENTED_AARCH64_ROW, doc_text)
        qemu_argv_str = " ".join(measured["resolved_spec"]["canonical_config"]["capsule_launch"]["direct_qemu_argv"])
        for token in (
            "qemu/bin/qemu-system-aarch64",
            "-machine virt-8.2,accel=kvm,gic-version=host",
            "-cpu host,pmu=off",
            "virtio-blk-device",
            "virtio-serial-device",
        ):
            self.assertIn(token, qemu_argv_str)
        sys.stderr.write(f"\nARCHITECTURE_ACCEPTANCE_ROW: {DOCUMENTED_AARCH64_ROW}\n")


if __name__ == "__main__":
    unittest.main()
