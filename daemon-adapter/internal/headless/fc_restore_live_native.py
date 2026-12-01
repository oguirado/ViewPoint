"""Native C7 adapter using the existing rootless Tier 1 owner and rewind guest."""

import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import sys
from tempfile import NamedTemporaryFile
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from fc_boot import BOOT_ID, decode, digest, hash_bytes, sync_directory
from fc_boot_owner import read_record, record_once
from fc_boot_tier1 import (APPS, LIMIT_FILES, STARTUP, IsolationUnverified, NativeTier1, Tier1Policy, identity,
                           read_pin, require, verify_ancestor_caps)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from guest_command_runtime.image import build_initramfs
from rewind_runtime.controller import Controller
from rewind_runtime.native import reset_guest


HEADER = struct.Struct("!8sQQ")
MAGIC = b"C7POINT2"
IV, TAG = 12, 16
LIMITS = (16 << 20, 512 << 20)
POINT_FILES = ("checkpoint.state", "checkpoint.mem")


def point_nonce(seed):
    """Guest reset token, derived only inside the owner from its private point secret."""
    return hashlib.sha256(b"vp.c7.guest_nonce/v1" + seed).hexdigest()


def point_key(seed):
    return hashlib.sha256(b"vp.c7.point_seal/v1" + seed).digest()


def checked_artifact(path, *, readonly):
    stream = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
    info = os.fstat(stream.fileno())
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
            or (readonly and info.st_mode & 0o222)):
        stream.close()
        require(False, "Checkpoint artifact custody failed")
    return stream, info


def verify_sizes(sizes):
    require(all(0 < size <= limit for size, limit in zip(sizes, LIMITS, strict=True)),
            "Checkpoint size is outside its bound")


def sealed_size(sizes):
    return HEADER.size + sum(IV + size + TAG for size in sizes)


def section(index, sizes):
    """Where one sealed section starts and where its authentication tag sits."""
    start = HEADER.size + sum(IV + size + TAG for size in sizes[:index])
    return start, start + IV + sizes[index]


def seal(source, target, size, key, prefix):
    """AES-GCM under the point key. The header is additional data, so sizes are bound to bytes."""
    iv = secrets.token_bytes(IV)
    target.write(iv)
    stream = Cipher(algorithms.AES(key), modes.GCM(iv)).encryptor()
    stream.authenticate_additional_data(prefix + iv)
    while size:
        data = source.read(min(size, 1 << 20))
        require(bool(data), "Checkpoint is truncated")
        target.write(stream.update(data))
        size -= len(data)
    stream.finalize()
    target.write(stream.tag)


def unseal(source, target, size, key, prefix, checksum, bounds):
    """Stream one section back. Nothing is trusted until its tag verifies."""
    start, tag_at = bounds
    source.seek(tag_at)
    tag = source.read(TAG)
    source.seek(start)
    iv = source.read(IV)
    require(len(iv) == IV and len(tag) == TAG, "Checkpoint is truncated")
    checksum.update(iv)
    stream = Cipher(algorithms.AES(key), modes.GCM(iv, tag)).decryptor()
    stream.authenticate_additional_data(prefix + iv)
    remaining = size
    while remaining:
        data = source.read(min(remaining, 1 << 20))
        require(bool(data), "Checkpoint is truncated")
        checksum.update(data)
        target.write(stream.update(data))
        remaining -= len(data)
    try:
        stream.finalize()
    except InvalidTag as error:
        raise IsolationUnverified("Checkpoint seal is unverified") from error
    checksum.update(tag)
    source.seek(tag_at + TAG)


def pack_point(destination, paths, seed):
    """Publish guest state and RAM sealed under the owner's private point secret.

    The artifact carries neither guest memory nor the reset token in readable form.
    """
    temp = None
    key = point_key(bytes.fromhex(seed))
    try:
        with NamedTemporaryFile(dir=destination.parent) as output:
            temp = Path(output.name)
            with checked_artifact(paths[0], readonly=False)[0] as state, (
                    checked_artifact(paths[1], readonly=False)[0]) as memory:
                original = [os.fstat(stream.fileno()) for stream in (state, memory)]
                sizes = [info.st_size for info in original]
                verify_sizes(sizes)
                header = HEADER.pack(MAGIC, *sizes)
                output.write(header)
                for stream, initial, path in zip((state, memory), original, paths, strict=True):
                    seal(stream, output, initial.st_size, key, header)
                    require(not stream.read(1), "Checkpoint size changed")
                    fields = ("st_dev", "st_ino", "st_size", "st_ctime_ns")
                    require(all(getattr(initial, field) == getattr(os.fstat(stream.fileno()), field)
                                == getattr(path.lstat(), field) for field in fields), "Checkpoint source changed")
            output.flush()
            os.fchmod(output.fileno(), 0o400)
            os.fsync(output.fileno())
            os.link(temp, destination, follow_symlinks=False)
        sync_directory(destination.parent)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def unpack_point(source, workspace, manifest, seed):
    stream, info = checked_artifact(source, readonly=True)
    with stream:
        header = stream.read(HEADER.size)
        require(len(header) == HEADER.size, "Checkpoint header is truncated")
        magic, state_size, memory_size = HEADER.unpack(header)
        sizes = (state_size, memory_size)
        verify_sizes(sizes)
        require(magic == MAGIC and info.st_size == manifest["disk_bytes"] == sealed_size(sizes),
                "Checkpoint framing differs from Mark")
        checksum = hashlib.sha256(header)
        unpacked = []
        try:
            for index, (name, size) in enumerate(zip(POINT_FILES, sizes, strict=True)):
                with (workspace / name).open("xb") as target:
                    unpacked.append(target)
                    unseal(stream, target, size, point_key(bytes.fromhex(seed)), header, checksum,
                           section(index, sizes))
                    target.flush()
                    os.fchmod(target.fileno(), 0o400)
            named = source.lstat()
            require(not stream.read(1) and checksum.hexdigest() == manifest["disk_sha256"]
                    and (info.st_dev, info.st_ino, info.st_ctime_ns) ==
                    (named.st_dev, named.st_ino, named.st_ctime_ns), "Checkpoint bytes differ from Mark")
        except BaseException:
            # Nothing this call decrypted stays beside the VMM, whichever section or check failed.
            for target in reversed(unpacked):
                target.close()
                (workspace / target.name).unlink()
            raise


def runtime_artifacts(config, profile, pins):
    """Verify the registered runtime inputs without opening a socket or creating a VM leaf."""
    require(set(config) == {"artifacts", "sandbox", "leaf_caps"}, "C7 runtime inputs are incomplete")
    artifacts, image = config["artifacts"], profile["image"]
    require(set(artifacts) == {"firecracker", "kernel", "broker", "busybox", "config"},
            "C7 artifact inputs are incomplete")
    resources = profile["resources"]
    require((resources["guest_memory_mib"], resources["vcpu"], resources["memory_max_bytes"],
             resources["pids_max"], resources["swap_max_bytes"], resources["disk_bytes"],
             profile["required_isolation"]) == (256, 1, 512 << 20, 64, 0, 0, "vm"),
            "Profile does not match the native C7 cell")
    require(pins["outer_scope_cap_bytes"] == resources["memory_max_bytes"], "C7 scope pin differs")
    engine = read_pin(artifacts["firecracker"], image["runtime_sha256"])
    kernel = read_pin(artifacts["kernel"], image["kernel_sha256"])
    broker = read_pin(artifacts["broker"], image["guest_init_sha256"])
    busybox = read_pin(artifacts["busybox"]["path"], artifacts["busybox"]["sha256"])
    initrd = build_initramfs(broker, busybox)
    require(hash_bytes(initrd) == image["image_sha256"], "C7 derived image pin differs")
    read_pin(artifacts["config"], image["config_sha256"], 1 << 20)
    sandbox = read_pin(config["sandbox"]["path"], config["sandbox"]["sha256"], 8 << 20)
    guardian = Path(pins["guardian_path"])
    require(guardian.resolve(strict=True) == guardian and guardian.is_file(), "C7 guardian is unavailable")
    if pins.get("guardian_digest_mode") == "raw-sha256":
        read_pin(guardian, pins["guardian_sha256"], 1 << 20)
    else:
        require(digest(decode(guardian.read_bytes())) == pins["guardian_sha256"], "C7 guardian pin differs")
    return digest(profile), sandbox, {"firecracker": engine, "Image": kernel, "initrd": initrd}


class Runtime:
    def __init__(self, config, service, profile, pins, evidence):
        artifacts = runtime_artifacts(config, profile, pins)
        cgroup = Path(service["cgroup_root"])
        caps = config["leaf_caps"]
        require(set(caps) == set(LIMIT_FILES) and caps["memory.max"] == str(512 << 20)
                and caps["memory.swap.max"] == "0" and caps["pids.max"] == "64",
                "C7 leaf limits are unverified")
        self.policy = Tier1Policy({
            "guardian": {"cgroup": str(cgroup), "caps": {name: (cgroup / name).read_text().strip()
                                                        for name in LIMIT_FILES},
                         "cpuset_cpus_effective": (cgroup / "cpuset.cpus.effective").read_text().strip()},
            "cgroup_root": str(cgroup), "runtime_root": service["runtime_root"],
            "evidence_root": str(evidence), "leaf_caps": caps,
        })
        self.policy.held = artifacts
        probe = self.prepare({"boot_id": BOOT_ID.read_text().strip(), "attempt_id": "preflight-c7",
                              "lease_id": "preflight-c7"}, None)
        probe.preflight()
        verify_ancestor_caps(probe.scope, caps)

    def prepare(self, grant, journal):
        return NativeC7(self.policy, grant, journal)


class NativeC7(NativeTier1):
    def __init__(self, policy, grant, journal):
        super().__init__(policy, grant, journal)
        self.stream = None
        self.epoch = 0
        self.nonces = set()
        self.job_id = None
        self.seed = None
        self.owner_tag = "actor-c7"
        self.guest_controller = Controller({"owner_id": self.owner_tag}, native=self)

    def attach_guest(self, generation, deadline):
        self.harness.wait_socket(self.vsock, self.process, deadline)
        self.vsock_seen = True
        session = secrets.token_hex(24)
        binding = {"workload_id": "workload-c7", "owner_id": self.owner_tag, "session_id": session,
                   "reservation_id": "reservation-" + session, "generation": generation,
                   "authority_epoch": generation}
        while True:
            try:
                with self.peer(self.vsock, deadline) as channel:
                    ack = self.harness.exchange(channel, f"CONNECT {self.harness.PORT}", deadline)
                    require(re.fullmatch(r"OK [1-9][0-9]{0,9}", ack) is not None, "C7 vsock refused")
                    self.stream, _ = reset_guest(channel.dup(), self.nonce, binding, self.nonces, deadline)
                break
            except (OSError, RuntimeError):
                time.sleep(min(0.02, self.harness.remaining(deadline)))
        self.epoch = generation
        self.guest_controller.current = binding
        self.guest_controller.phase = "ready"

    def launch(self, point, seed):
        require(isinstance(seed, str) and re.fullmatch(r"[0-9a-f]{64}", seed), "C7 point secret is malformed")
        # The owner journal supplies the point secret. A restored guest keeps
        # the token of its first boot, so both derive from the same secret.
        self.seed = seed
        self.nonce = point_nonce(bytes.fromhex(seed))
        deadline = time.monotonic() + STARTUP
        self.before_boot()
        paths = [self.workspace / name for name in POINT_FILES]
        try:
            if point is not None:
                # The seal is proved while no VMM exists. A point that fails here leaves an
                # attempt that never started, and that closure needs no socket inventory.
                require(re.fullmatch(r"c7-[0-9a-f]{32}", point["id"]), "Unbound C7 checkpoint path")
                manifest = read_record(self.evidence / (point["id"] + ".json"))
                require(digest(manifest) == point["sha256"], "Checkpoint manifest differs from Mark")
                unpack_point(self.evidence / (point["id"] + ".disk"), self.workspace, manifest, seed)
                require(time.monotonic_ns() < int(self.grant["expires_mono_ns"]), "C7 restore grant expired")
            self._spawn(deadline)
            self.harness.wait_socket(self.api, self.process, deadline)
            self.api_seen = True
            self.check_vmm(before_instance=True)
            require(time.monotonic_ns() < int(self.grant["expires_mono_ns"]), "C7 launch grant expired")
            self.vsock_requested = True
            if point is None:
                self.configure("/machine-config", {"mem_size_mib": 256, "vcpu_count": 1}, deadline)
                self.configure("/boot-source", {"kernel_image_path": APPS["Image"], "initrd_path": APPS["initrd"],
                                               "boot_args": f"console=ttyS0 panic=1 rdinit=/init mv_rewind=1 mv_nonce={self.nonce}"},
                               deadline)
                self.configure("/vsock", {"guest_cid": 3, "uds_path": "/workspace/vsock.sock"}, deadline)
                require(time.monotonic_ns() < int(self.grant["expires_mono_ns"]), "C7 launch grant expired")
                self.boot_requested = True
                self.configure("/actions", {"action_type": "InstanceStart"}, deadline)
                generation = 1
            else:
                self.boot_requested = True
                self.configure("/snapshot/load", {
                    "snapshot_path": "/workspace/" + POINT_FILES[0],
                    "mem_backend": {"backend_type": "File", "backend_path": "/workspace/" + POINT_FILES[1]},
                    "resume_vm": False, "vsock_override": {"uds_path": "/workspace/vsock.sock"},
                }, deadline)
                require(time.monotonic_ns() < int(self.grant["expires_mono_ns"]), "C7 restore grant expired")
                self.configure("/vm", {"state": "Resumed"}, deadline, method="PATCH")
                generation = 3 if self.grant["admission_request_id"].endswith("-old") else 4
            self.attach_guest(generation, deadline)
            record_once(self.journal / "isolation.json", self.check_vmm())
        finally:
            self.remove_point_files(paths)

    def remove_point_files(self, paths):
        require(identity(self.workspace) == self.workspace_id, "C7 workspace changed identity")
        for path in paths:
            if os.path.lexists(path):
                require(stat.S_ISREG(path.lstat().st_mode), "C7 checkpoint file changed type")
                path.unlink()

    def record(self, op, stage, details=None):
        if op == "run":
            record_once(self.journal / f"{self.job_id}-{stage}.json", details)
        else:
            require(op == "owner" and stage == "uncertain", "Unexpected C7 job event")
            record_once(self.journal / f"{self.job_id}-uncertain.json", {})

    def run_fixed(self, command):
        self.verify_dispatch()
        require(time.monotonic_ns() < int(self.grant["expires_mono_ns"]), "C7 command grant expired")
        suffix = secrets.token_hex(16)
        self.job_id = "job-" + suffix
        result = self.guest_controller.run({
            "schema": "guest_command_request/v0.2", "request_id": "request-" + suffix, "op": "run",
            "params": {"workload_id": "workload-c7", "generation": self.epoch, "job_id": self.job_id,
                       "command_utf8": command, "cwd": "", "timeout_ms": 2000, "stdin_b64": ""},
        })
        terminal = result["terminal"]
        require(terminal["cause"] == "exit" and terminal["exit_code"] == 0
                and terminal["output_complete"] is True and not result["stderr"], "C7 guest command failed")
        return result

    def act(self, value):
        require(re.fullmatch(r"[0-9a-f]{64}", value), "Invalid C7 marker")
        result = self.run_fixed(f"printf '%s' '{value}' > c7-marker")
        require(not result["stdout"], "Unexpected C7 write response")

    def read(self):
        result = self.run_fixed("cat c7-marker")
        value = result["stdout"].decode("ascii")
        require(re.fullmatch(r"[0-9a-f]{64}", value), "Invalid C7 readback")
        return {"value": value, "observation_id": digest([self.grant["attempt_id"], self.epoch,
                                                         result["terminal"], value])}

    def close_stream(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None

    def quiesced(self, deadline):
        """Wait until the guest command stream is fenced, so the snapshot freezes an idle guest."""
        with (self.workspace / "console").open("rb") as console:
            console.seek(0, os.SEEK_END)
            self.close_stream()
            while not console.readline(4096).startswith(b"rewind_fenced counter="):
                time.sleep(min(0.02, self.harness.remaining(deadline)))

    def mark(self, destination):
        self.verify_dispatch()
        paths = [self.workspace / name for name in POINT_FILES]
        deadline = time.monotonic() + STARTUP
        self.quiesced(deadline)
        self.configure("/vm", {"state": "Paused"}, deadline, method="PATCH")
        try:
            self.configure("/snapshot/create", {"snapshot_type": "Full", "snapshot_path": "/workspace/" + POINT_FILES[0],
                                                "mem_file_path": "/workspace/" + POINT_FILES[1]}, deadline)
            pack_point(destination, paths, self.seed)
        finally:
            self.remove_point_files(paths)
            self.configure("/vm", {"state": "Resumed"}, deadline, method="PATCH")
        self.attach_guest(2, deadline)

    def retire(self):
        self.close_stream()
        return super().retire()
