"""Start a private Tools authority and a headless Core for each G02 lane."""

from contextlib import contextmanager
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

REPO = Path(__file__).resolve().parents[2]
RUNNER = REPO / "docs/b5/G02_RUN.sh"
PREFLIGHT = REPO / "daemon-adapter/tools/b5_desk_preflight.py"
PROFILE_MEMORY = REPO / "docs/b5/notepad-vm-memory.json"
MEMORY_ENROLLMENT_SHA256 = "2704065ab40d17a5cf0ffb723723ca1e671d3b10f007b9bcfb13585ddc01f85d"
TOOLS_REVISION = "8a00cea74ce8bdd4032d0bc30b86c0c076221208"
TOOLS_ARCHIVE_SHA256 = "fc60edc043cdbbd8ef72f32b4083dc4eaf457df68a71559b6290edcdfefdd10f"
ACCEPTANCE_SHA256 = "c30a61702e8043c3c1fe78d4eb36ede5639f38aecf7efb074d4f6fdf312613f2"
PROFILE_SEED_SHA256 = "942363a2ecc10ae2a5b97c5fca7fd430df97e166cbcf2b0dc559fc8e735f8145"
GIB = 1024**3
MIB = 1024**2
FLOOR = 32 * GIB
CGROUP_ROOT = Path("/sys/fs/cgroup")
MEMORY = ("-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0")
LANES = ("cli", "mcp")
INCUMBENT_UNITS = ("vp-fcbootl.service", "vp-fcbootl-next.service")
INCUMBENT_SOCKETS = ("vp-fcbootl.socket", "vp-fcbootl-next.socket")
ATTACH_KEYS = ("MV_CORE_CONFIG", "MV_CORE_SOCKET", "MV_CORE_INSTANCE", "XDG_RUNTIME_DIR",
               "MV_SESSION", "MV_AGENT", "MV_AGENT_INSTANCE", "MV_DESK_OWNER_CONFIG",
               "MV_DESK_INSIDE_OWNER", "MV_DESK_EXTRA_PYTHONPATH")


class Refusal(Exception):
    """Carry a bounded cause and structured facts to the entry point."""

    def __init__(self, code, reason, **facts):
        super().__init__(reason)
        self.code, self.facts = code, facts


def emit(stage, **facts):
    """Publish one stage record without letting a closed boundary change the outcome."""
    try:
        print(json.dumps({"stage": stage, **facts}, sort_keys=True), flush=True)
    except OSError:
        pass


def write(path, data, *, replace=False):
    fd, pending = tempfile.mkstemp(prefix=".g02-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(pending, path)
        else:
            os.link(pending, path)
    finally:
        Path(pending).unlink(missing_ok=replace)
    sync_directory(path.parent)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def locked_directory(path, *, busy_code="G02_AUTHORITY_UNSETTLED"):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError("The authority lock directory is not owner-controlled.")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refusal(busy_code, "Another private authority holds the scope lock.") from None
        yield
    finally:
        os.close(fd)


def sha(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise Refusal("G02_PREFLIGHT_UNVERIFIED", "A private package input must be a regular file.")
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_bounded(path, limit=262_144):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise Refusal("G02_PREFLIGHT_UNVERIFIED", "A private record must be a regular file.")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise Refusal("G02_EVIDENCE_OVERSIZED", "A private record exceeds its read limit.")
    return data


def qualified_contracts(setup, repo=REPO):
    """Keep the enrolled path only while the worktree contract bytes agree."""
    def manifest(directory):
        if not directory.is_absolute() or directory.resolve(strict=True) != directory or not directory.is_dir():
            raise ValueError("The contract tree has no canonical directory.")
        entries = {}
        def scan(parent):
            for path in parent.iterdir():
                mode = path.lstat().st_mode
                if stat.S_ISDIR(mode):
                    scan(path)
                elif stat.S_ISREG(mode):
                    entries[path.relative_to(directory)] = hashlib.sha256(read_bounded(path)).digest()
                else:
                    raise ValueError("The contract tree contains a non-regular file.")

        scan(directory)
        if not entries:
            raise ValueError("The contract tree is empty.")
        return entries

    try:
        canonical = Path(setup["source_root"]) / "contracts/v0.2"
        if manifest(repo / "contracts/v0.2") != manifest(canonical):
            raise ValueError("The contract trees differ.")
    except (OSError, KeyError, TypeError, ValueError, Refusal):
        raise Refusal("DESK_RUNTIME_UNVERIFIED",
                      "The worktree and enrolled contract trees could not be verified byte for byte.") from None
    return canonical


def capacity(*, reservation=None, meminfo=Path("/proc/meminfo"), shm=Path("/dev/shm")):
    available = None
    try:
        with meminfo.open(encoding="ascii") as stream:
            for line in stream:
                if line.startswith("MemAvailable:"):
                    available = int(line.split()[1]) * 1024
                    break
    except (OSError, UnicodeError, ValueError, IndexError):
        raise Refusal("G02_HOST_LIMIT", "The host MemAvailable sample is unreadable.") from None
    if available is None:
        raise Refusal("G02_HOST_LIMIT", "A unique host MemAvailable sample is required.")
    shared = os.statvfs(shm)
    if (available < 25 * GIB or shared.f_blocks <= 0
            or 100 * (shared.f_blocks - shared.f_bavail) > 60 * shared.f_blocks):
        raise Refusal("G02_HOST_LIMIT", "Host memory or shared-memory use crossed the safety limit.",
                      available_bytes=available)
    if reservation is not None and available < FLOOR + reservation:
        raise Refusal("CAPACITY_BELOW_FLOOR", "Host MemAvailable is below the Tools floor plus reservation.",
                      available_bytes=available, floor_bytes=FLOOR, reservation_bytes=reservation)
    return available


def quiescent_unit(unit, *, timeout=5):
    """Require a positive systemd observation of an inactive, unbound unit."""
    properties = {"LoadState", "ActiveState", "SubState", "ControlGroup", "Job"}
    if not unit.endswith(".socket"):
        properties.add("MainPID")
    try:
        result = subprocess.run(
            ["/usr/bin/systemctl", "--user", "show",
             *(f"--property={name}" for name in sorted(properties)), unit],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False,
        )
        rows = [line.split("=", 1) for line in result.stdout.splitlines()]
        fields = dict(rows)
        if result.returncode or len(rows) != len(properties) or fields.keys() != properties:
            raise ValueError("Invalid systemd state")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise Refusal("G02_ADMISSION_ACCOUNTING_UNPROVED",
                      "The provider unit state could not be verified.", unit=unit) from None
    state = f"{fields['LoadState']}/{fields['ActiveState']}"
    if (state not in {"loaded/inactive", "not-found/inactive"} or fields["SubState"] != "dead"
            or fields["ControlGroup"] or fields["Job"]
            or ("MainPID" in fields and fields["MainPID"] != "0")):
        raise Refusal("G02_ADMISSION_ACCOUNTING_UNPROVED",
                      "A provider without shared accounting may still issue or hold reservations.",
                      unit=unit, state=state)
    return state


def wait_for_quiescent_unit(unit, *, timeout=5):
    """Allow systemd to finish collecting an owned transient service."""
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        try:
            quiescent_unit(unit, timeout=remaining)
            return True
        except Refusal:
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))


def reconcile_incumbent(endpoint=None):
    """Require verified absence of issuers outside the private admission ledger."""
    if endpoint is not None:
        home = Path("/run/user") / str(os.getuid()) / "viewpoint-tools"
        if Path(endpoint).resolve() in {home / "fcbootl.sock", home / "fcbootl-next.sock"}:
            raise Refusal("G02_ADMISSION_ACCOUNTING_UNPROVED",
                          "The candidate endpoint is an incumbent Tools socket.", socket=str(endpoint))
    return {unit: quiescent_unit(unit) for unit in (*INCUMBENT_UNITS, *INCUMBENT_SOCKETS)}


def require_invocation(unit, invocation, active_invocation):
    active = active_invocation(unit)
    if not active or active[0] != invocation:
        raise Refusal("TOOLS_NEXT_INVOCATION_CHANGED", "The private service invocation changed.")


def ocr_binary():
    candidate = os.environ.get("G02_OCR") or "tesseract"
    resolved = candidate if os.sep in candidate else shutil.which(candidate)
    if not resolved or not Path(resolved).is_file():
        raise Refusal("G02_ATTACHMENT_INCOMPLETE", "No qualified OCR binary is available (set G02_OCR).")
    return resolved


def stack_root(repo):
    candidates = [parent / "b5-private-stack" for parent in repo.parents
                  if (parent / "b5-private-stack/layer-proof-1202-head/setup.json").is_file()]
    if len(candidates) != 1:
        raise Refusal("G02_PRIVATE_PACKAGE_UNAVAILABLE", "A unique qualified private package is required.")
    return candidates[0].resolve(strict=True)


def pythonpath(stack, runtime=None):
    paths = [REPO / part for part in ("daemon-adapter/internal/headless", "daemon-adapter/tools",
                                     "agents", "hackathon/mcp", "components/vp-direct")]
    if runtime:
        paths[:0] = [runtime, runtime / "tools-export"]
    return os.pathsep.join(map(str, [*paths, stack / "pydeps"]))


def require_profile_pins(measured, seed, candidate):
    """Require the seed profile and the remeasured candidate to match their pins."""
    if (measured["baseline_profile_jcs_sha256"] != seed
            or measured["candidate_profile_jcs_sha256"] != candidate):
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The private seed or remeasured profile differs from its pin.")


def memory_enrollment():
    payload = read_bounded(PROFILE_MEMORY)
    if hashlib.sha256(payload).hexdigest() != MEMORY_ENROLLMENT_SHA256:
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The private memory enrollment differs from its qualified record.")
    enrollment = json.loads(payload)
    digests = ("profile_sha256", "closure_manifest_sha256", "runtime_sha256", "config_sha256",
               "guardian_sha256", "qualification_log_sha256")
    if (not isinstance(enrollment, dict) or enrollment.get("profile_id") != "notepad-vm"
            or enrollment.get("counter") != "cgroup-v2/memory.peak"
            or any(not re.fullmatch(r"[0-9a-f]{64}", str(enrollment.get(key))) for key in digests)
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(enrollment.get("image_id")))
            or any(type(enrollment.get(key)) is not int or enrollment[key] <= 0
                   for key in ("peak_bytes", "margin_bytes", "guest_memory_mib", "scope_cap_bytes"))
            or enrollment["peak_bytes"] > enrollment["scope_cap_bytes"]
            or memory_reservation(enrollment) != enrollment["scope_cap_bytes"]):
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The private profile memory enrollment is invalid.")
    return enrollment


def memory_reservation(enrollment):
    lower_bound = max(enrollment["peak_bytes"], enrollment["guest_memory_mib"] * MIB)
    return ((lower_bound + enrollment["margin_bytes"] + MIB - 1) // MIB) * MIB


def memory_profile(profile, guardian_limits, enrollment):
    """Bind the measured reservation to the seed guardian's reclaim ratio."""
    reservation = memory_reservation(enrollment)
    # The watermark keeps the seed guardian's ratio, so it can land below the
    # configured guest RAM. The receipt records that measured gap; the
    # derivation is unchanged here because a different guardian re-enrolls the
    # qualified profile.
    watermark = reservation * guardian_limits["memory_high"] // guardian_limits["memory_max"]
    if reservation > guardian_limits["memory_max"] or not 0 < watermark < reservation:
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The measured reservation would exceed the qualified guardian.")
    return (
        {**profile, "resources": {**profile["resources"], "memory_max_bytes": reservation,
                                  "guest_memory_mib": enrollment["guest_memory_mib"]}},
        {**guardian_limits, "memory_max": reservation, "memory_high": watermark},
    )


def qualified_package(stack, executables):
    core = executables["metaviewer_core"]
    adapter = executables["mv_daemon_adapter"]
    return stack / "qualified-packages" / f"{core}-{adapter}"


def prepare(stack, receipt):
    sys.path[:0] = pythonpath(stack).split(os.pathsep)
    import b5_qualification as qualification
    import qemu_desk_launch as qdl

    pins = stack / "layer-proof-1202-head"
    package = qualified_package(stack, qualification.SOURCE_EXECUTABLE_SHA256)
    for role, name in (("metaviewer_core", "metaviewer-core"), ("mv_daemon_adapter", "mv-daemon-adapter")):
        if sha(package / "resources/bin" / name) != qualification.SOURCE_EXECUTABLE_SHA256[role]:
            raise Refusal("DESK_RUNTIME_UNVERIFIED", "A private package binary differs from its pin.")
    setup = qdl.decode(read_bounded(pins / "setup.json"))
    setup["package"]["app"]["path"] = str(package / "metaviewer")
    setup["source_root"] = str(REPO)
    setup["source_commit"] = qualification.verify_source_revision(REPO)
    closure = stack / "layer-proof-1202/closure"
    setup["vm_closure"]["path"] = str(closure)
    for helper in ("srf-identity-admin", "srf-identity-surface"):
        setup["native"][helper]["path"] = str(closure / "bin" / helper)
    contracts_dir = qualified_contracts(setup)
    setup_path = receipt / "setup.json"
    write(setup_path, qdl.canonical(setup))
    # Bind the measured launch digest to this snapshot’s contract path.
    env = qdl.LaunchEnv(setup_path=setup_path, contracts_dir=contracts_dir)
    profile, guardian = pins / "profile.json", stack / "guardian.json"
    measured = qdl.measure_notepad_vm_profile(profile_path=profile, guardian_path=guardian, env=env)
    require_profile_pins(measured, PROFILE_SEED_SHA256, qualification.PRIVATE_BASELINE_SHA256)
    baseline = measured["candidate_profile"]
    guardian_doc = qdl.decode(read_bounded(guardian))
    if qdl.digest(guardian_doc) != baseline["guardian_policy_sha256"]:
        raise Refusal("DESK_GUARDIAN_POLICY_MISMATCH", "The private seed guardian differs from its pin.")
    enrollment = memory_enrollment()
    profile, guardian_doc = memory_profile(baseline, qdl.parse_desk_guardian(guardian_doc), enrollment)
    guardian = receipt / "guardian.json"
    write(guardian, qdl.canonical(guardian_doc))
    seed = receipt / "profile-seed.json"
    write(seed, qdl.canonical(profile))
    measured = qdl.measure_notepad_vm_profile(profile_path=seed, guardian_path=guardian, env=env)
    require_profile_pins(measured, qdl.digest(profile), enrollment["profile_sha256"])
    candidate = receipt / "profile.json"
    write(candidate, qdl.canonical(measured["candidate_profile"]))
    measured = qdl.measure_notepad_vm_profile(profile_path=candidate, guardian_path=guardian, env=env)
    qualification.verify_package_closure(measured, profile_sha256=enrollment["profile_sha256"])
    boot_identity = ("image_id", "closure_manifest_sha256", "runtime_sha256", "config_sha256")
    if (any(measured[key] != enrollment[key] for key in boot_identity)
            or measured["guardian_jcs_sha256"] != enrollment["guardian_sha256"]):
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The requested desk differs from the configuration used to measure RAM.")
    # The private package carries public provenance data pinned by the approved profile.
    source = read_bounded(pins / "credential-provenance.json")
    if qdl.digest(qdl.decode(source)) != measured["candidate_profile"]["credential_provenance"]["sha256"]:
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The private credential provenance differs from its pin.")
    write(receipt / "credential-provenance.json", source)
    facts = {key: measured[key] for key in ("image_id", "closure_manifest_sha256", "runtime_sha256",
                                           "config_sha256", "candidate_profile_jcs_sha256")}
    write(receipt / "profile-measurement.json", qdl.canonical(facts) + b"\n")
    reservation = memory_reservation(enrollment)
    guest_bytes = enrollment["guest_memory_mib"] * MIB
    write(receipt / "memory-reservation.json", qdl.canonical({
        **enrollment, **facts, "floor_bytes": FLOOR, "reservation_bytes": reservation,
        "guardian_sha256": measured["guardian_jcs_sha256"],
        "admission_threshold_bytes": FLOOR + reservation,
        "watermark_bytes": guardian_doc["memory_high"], "guest_bytes": guest_bytes,
        "watermark_covers_guest": guardian_doc["memory_high"] >= guest_bytes,
    }) + b"\n")
    emit("pins_verified", **facts)
    return reservation


def tools_export(archive, runtime):
    dest = runtime / "tools-export"
    dest.mkdir()
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != TOOLS_ARCHIVE_SHA256:
            raise Refusal("TOOLS_NEXT_PIN_MISMATCH", "The private Tools archive differs from its pin.")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:") as source:
            source.extractall(dest, filter="data")
    (dest / ".git").mkdir()
    write(dest / ".git/HEAD", (TOOLS_REVISION + "\n").encode("ascii"))


def cgroup_events(scope):
    events = dict(line.split() for line in read_bounded(scope / "cgroup.events", 4096).splitlines())
    if any(events.get(field) not in (b"0", b"1") for field in (b"populated", b"frozen")):
        raise ValueError("Incomplete cgroup events")
    return events


@contextmanager
def frozen_scope(scope, identity):
    fd = os.open(scope, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    pinned = Path("/proc/self/fd") / str(fd)
    try:
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) != identity:
            raise ValueError("Custody cgroup identity changed")
        control = pinned / "cgroup.freeze"
        if read_bounded(control, 32).strip() != b"0":
            raise ValueError("Custody cgroup already has a freezer owner")
        control.write_text("1", encoding="ascii")
        try:
            deadline = time.monotonic() + 2
            while cgroup_events(pinned)[b"frozen"] != b"1":
                if time.monotonic() >= deadline:
                    raise TimeoutError("Custody cgroup did not freeze")
                time.sleep(0.01)
            yield pinned
        finally:
            control.write_text("0", encoding="ascii")
    finally:
        os.close(fd)


# Well inside the five second Tools exchange of the desk driver.
REGISTRATION_SETTLE_SECONDS = 1.5


@contextmanager
def settled_frozen_scope(scope, identity, members, *, settle=REGISTRATION_SETTLE_SECONDS):
    """Freeze the desk scope at an instant it holds exactly the sealed members.

    Pinned Tools registers a launch only when the frozen scope's processes are
    the sealed inventory, and it journals a refusal, so the born desk can then
    never be registered or released. A member may briefly run a child, for
    example a helper polling an external command. Such a child is not a member,
    so the scope is thawed and frozen again until no child is present. The
    window is bounded. After it, the scope stays frozen as observed and Tools
    refuses a membership that never settled, as it did before.
    """
    if not members or any(type(pid) is not int for pid in members):
        raise ValueError("Desk launch members are not process identifiers")
    deadline = time.monotonic() + settle
    while True:
        with frozen_scope(scope, identity) as pinned:
            procs = {int(raw) for raw in read_bounded(pinned / "cgroup.procs", 65536).split()}
            if procs == members or time.monotonic() >= deadline:
                yield pinned
                return
        time.sleep(0.005)


class ScopedReferenceObserver:
    """Observe the frozen desk subtree and the delegated unit that contains it."""

    def __init__(self, root, proc, custody=None):
        self.root, self.proc = root, proc
        self.custody = root if custody is None else custody
        info = root.stat(follow_symlinks=False)
        self.identity = (info.st_dev, info.st_ino)
        self.custodian = os.getpid()
        self.custodian_identity = self.process_identity(self.custodian)

    def process_identity(self, pid):
        directory = self.proc / str(pid)
        head, sep, tail = read_bounded(directory / "stat", 8192).rpartition(b") ")
        fields = tail.split()
        if not sep or not head.startswith(f"{pid} (".encode()) or len(fields) <= 19 or not fields[19].isdigit():
            raise ValueError("Unproved process start time")
        group = read_bounded(directory / "cgroup", 8192).strip()
        if not group.startswith(b"0::/") or b"\n" in group:
            raise ValueError("Unproved unified cgroup membership")
        return fields[19], group

    def _walk(self, directory, scope, *, skip=None):
        pending, members = [(directory, scope)], {}
        visited = 0
        while pending:
            path, group = pending.pop()
            visited += 1
            if visited > 1024 or read_bounded(path / "cgroup.type", 32).strip() != b"domain":
                raise ValueError("Unproved cgroup subtree")
            for entry in path.iterdir():
                if not stat.S_ISDIR(entry.stat(follow_symlinks=False).st_mode):
                    continue
                if skip is not None and path == directory and entry == skip:
                    continue
                pending.append((entry, group / entry.name))
            for raw in read_bounded(path / "cgroup.procs", 65536).split():
                pid = int(raw)
                if pid in members or pid < 2 or len(members) >= 4096:
                    raise ValueError("Unproved cgroup process inventory")
                identity = self.process_identity(pid)
                if identity[1] != b"0::/" + os.fsencode(group.relative_to(CGROUP_ROOT)):
                    raise ValueError("Process moved during custody observation")
                members[pid] = identity
        return members

    def members(self, directory, scope):
        """Inventory the frozen subtree the fence pins."""
        return self._walk(directory, scope)

    def enclosing(self):
        """Inventory the delegated unit outside the frozen subtree.

        The desk subtree is not the whole custody domain. A member can migrate
        into a neighbouring leaf of the delegated unit and keep a protected
        descriptor or mapping there, so those leaves are read as well. They are
        not frozen, because the custodian lives among them; `inspect` therefore
        compares two inventories before it accepts the observation.
        """
        if self.custody == self.root:
            return {}
        return self._walk(self.custody, self.custody, skip=self.root)

    def references(self, pid, targets):
        process = self.proc / str(pid)
        tasks = process / "task"
        threads = {entry.name for entry in tasks.iterdir()}
        for tid in sorted(threads):
            with os.scandir(tasks / tid / "fd") as descriptors:
                for descriptor in descriptors:
                    entry = descriptor.stat()
                    if (entry.st_dev, entry.st_ino) in targets:
                        return "fd", entry.st_dev, entry.st_ino
        # maps exposes the kernel's device and inode even for an unlinked file
        # whose map_files link cannot be followed by an unprivileged observer.
        for line in read_bounded(process / "maps", 2 * MIB).splitlines():
            _, _, _, device, inode = line.split(None, 5)[:5]
            if int(inode):
                major, minor = device.split(b":")
                target = os.makedev(int(major, 16), int(minor, 16)), int(inode)
                if target in targets:
                    return "maps", *target
        if not threads or threads != {entry.name for entry in tasks.iterdir()}:
            raise ValueError("Process threads changed during custody observation")
        return None

    def inspect(self, targets):
        try:
            if self.process_identity(self.custodian) != self.custodian_identity:
                raise ValueError("Custodian identity changed")
            group = b"0::/" + os.fsencode(self.root.relative_to(CGROUP_ROOT))
            custody_group = self.custodian_identity[1]
            if custody_group == group or custody_group.startswith(group + b"/"):
                raise ValueError("The custodian must remain outside the frozen subtree")
            with frozen_scope(self.root, self.identity) as pinned:
                members = self.members(pinned, self.root)
                enclosing = self.enclosing()
                matched = None
                for pid in (*members, *enclosing, self.custodian):
                    found = self.references(pid, targets)
                    if found is not None and matched is None:
                        source, device, inode = found
                        matched = {"state": "held", "pid": pid, "source": source, "device": device, "inode": inode}
                events = cgroup_events(pinned)
                root_now = self.root.stat(follow_symlinks=False)
                if (members != self.members(pinned, self.root)
                        or enclosing != self.enclosing()
                        or self.process_identity(self.custodian) != self.custodian_identity
                        or (root_now.st_dev, root_now.st_ino) != self.identity
                        or events[b"frozen"] != b"1" or (events[b"populated"] == b"1") != bool(members)):
                    raise ValueError("Custody observation changed")
                return matched or {"state": "clear"}
        except (OSError, ValueError, Refusal) as error:
            return {"state": "unknown", "errno": getattr(error, "errno", None)}


def scoped_desk_fence(base, state, desks, work):
    # Keep the archive's inventory, journal and endpoint checks. The custody
    # domain is the whole delegated unit: desks are born inside `desks`, and the
    # MAIN custodian runs in the neighbouring `runner` leaf, which
    # `delegated_desks` creates for it. Only `desks` is frozen, because freezing
    # the custodian would stop the observer itself. The other leaves are
    # enumerated unfrozen and re-read before the observation is accepted.
    class ScopedDeskFence(base):
        @contextmanager
        def registration(self, launch):
            scope = self.cgroup_root / (launch["claim"]["attempt_id"] + ".scope")
            identity = tuple(int(launch["scope"][field]) for field in ("device", "inode"))
            members = {row["pid"] for row in launch["members"]}
            with settled_frozen_scope(scope, identity, members), super().registration(launch) as proved:
                yield proved

        def _inodes_referenced(self, targets):
            return self.observer.inspect(targets)["state"] != "clear"

    fence = ScopedDeskFence(state, desks, work, uid=os.getuid())
    fence.observer = ScopedReferenceObserver(fence.cgroup_root, fence.proc,
                                            custody=fence.cgroup_root.parent)
    return fence


def require_custody_visibility(fence, directory):
    """Exercise the release observer on a child acquiring a private inode."""
    hold = (
        "import os, sys\n"
        "with open(sys.argv[1] + '/cgroup.procs', 'w') as group: group.write(str(os.getpid()))\n"
        "fd = os.open(sys.argv[2], os.O_RDONLY | os.O_CLOEXEC)\n"
        "os.write(1, b'1')\n"
        "os.read(0, 1)\n"
        "os.close(fd)\n"
    )
    with tempfile.TemporaryDirectory(dir=directory) as path:
        probe = Path(path) / "closure-probe"
        write(probe, b"x")
        info = probe.stat()
        targets = {(info.st_dev, info.st_ino)}
        scope = fence.cgroup_root / "visibility-probe.scope"
        scope.mkdir()
        try:
            with subprocess.Popen([sys.executable, "-IB", "-c", hold, str(scope), str(probe)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as child:
                try:
                    ready = select.select([child.stdout], [], [], 5)[0] and child.stdout.read(1) == b"1"
                    held = fence.observer.inspect(targets) if ready else {"state": "unknown"}
                finally:
                    try:
                        child.communicate(b"1", timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.communicate()
                matched = held == {"state": "held", "pid": child.pid, "source": "fd",
                                   "device": info.st_dev, "inode": info.st_ino}
                clear = fence.observer.inspect(targets) if child.returncode == 0 else {"state": "unknown"}
        finally:
            scope.rmdir()
    return {"device": info.st_dev, "inode": info.st_ino, "held_observation": held,
            "released_observation": clear, "inode_matched": matched,
            "clear_after_release": clear["state"] == "clear"}


def require_host_custody(fence, verify_host_proc, directory, receipt, *, record="custody-visibility.json"):
    visibility = {"verifier": "delegated-cgroup-fd-and-maps", "host_pid_namespace": False}
    try:
        try:
            verify_host_proc(fence.proc)
            visibility["host_pid_namespace"] = True
            visibility.update(require_custody_visibility(fence, directory))
        finally:
            write(receipt / record, (json.dumps(visibility, sort_keys=True) + "\n").encode(),
                  replace=record != "custody-visibility.json")
    except (OSError, ValueError, Refusal):
        raise Refusal("G02_CUSTODY_VISIBILITY_UNPROVED",
                      "The private custody domain or the full host process view could not be verified.") from None
    if not visibility["inode_matched"] or not visibility["clear_after_release"]:
        raise Refusal("G02_CUSTODY_VISIBILITY_UNPROVED",
                      "The scoped custody verifier could not match the held inode and prove clearance.")


def preflight_for(unit, profile_sha256):
    source = read_bounded(PREFLIGHT).decode("utf-8")
    for key, value in (("UNIT", unit), ("TOOLS_REVISION", TOOLS_REVISION), ("DESK_PROFILE_SHA256", profile_sha256)):
        source, count = re.subn(rf"^{key} = .+$", f"{key} = {value!r}", source, flags=re.MULTILINE)
        if count != 1:
            raise Refusal("TOOLS_NEXT_PIN_MISMATCH", "The private preflight pin could not be selected.")
    return source.encode("utf-8")


def transient(unit, stack, receipt, runtime, action, parts, *, log):
    private = action in ("core", "settle")
    env = {"PYTHONPATH": pythonpath(stack, runtime if private else None), "VP_PYDEPS": str(stack / "pydeps"),
           "G02_RUNTIME_ROOT": str(runtime), "G02_OCR": ocr_binary()}
    if "DBUS_SESSION_BUS_ADDRESS" in os.environ:
        env["DBUS_SESSION_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]
    if os.environ.get("G02_CU_VM") == "1":
        env["G02_CU_VM"] = "1"
    command = ["systemd-run", "--user", "--wait", "--collect", "--quiet", "--expand-environment=no",
               f"--unit={unit}", "--slice=newton-ia.slice", *MEMORY, "-p", "Type=exec",
               "-p", "KillMode=mixed", "-p", "TimeoutStopSec=150s",
               "-p", "AllowedCPUs=0-15", "-p", f"StandardOutput=append:{log}",
               "-p", "StandardError=journal"]
    if private:
        command += ["-p", "PrivateTmp=yes", "-p", "TemporaryFileSystem=/dev/shm:size=12G,mode=1777",
                    "-p", f"BindReadOnlyPaths={runtime / PREFLIGHT.name}:{PREFLIGHT}"]
    elif action in ("authority", "recover"):
        # The verifier sees host identities while the desk subtree is frozen.
        command += ["-p", "Delegate=yes", "-p", f"RuntimeDirectory={runtime.name}",
                    "-p", "RuntimeDirectoryMode=0700", "-p", "RuntimeDirectoryPreserve=yes"]
    else:
        raise Refusal("G02_ATTACHMENT_INCOMPLETE", "Unknown private unit action.")
    command += [f"--setenv={key}={value}" for key, value in env.items()]
    command += ["--", "env", "-u", "DISPLAY", "-u", "WAYLAND_DISPLAY",
                sys.executable, "-B", __file__, action, str(stack), str(receipt), *parts]
    return wait_unit(command, unit, timeout=550 if private else 1150)


def wait_unit(command, unit, *, timeout, output=subprocess.DEVNULL, env=None):
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output,
                          stderr=output, env=env) as client:
        try:
            while client.poll() is None:
                capacity()
                if time.monotonic() >= deadline:
                    raise Refusal("G02_RUNTIME_TIMEOUT", "The owned transient unit exceeded its deadline.")
                time.sleep(0.25)
            return client.returncode
        except BaseException:
            subprocess.run(["systemctl", "--user", "stop", unit], stdout=output, stderr=output,
                           timeout=150 if unit.endswith(".service") else 95, check=False)
            try:
                client.wait(timeout=10)
            except subprocess.TimeoutExpired:
                client.kill()
            raise


def delegated_desks(unit):
    relative = None
    try:
        with open("/proc/self/cgroup", encoding="ascii") as stream:
            for line in stream:
                if line.startswith("0::/"):
                    relative = line[4:].strip()
                    break
    except (OSError, UnicodeError):
        raise Refusal("G02_CUSTODY_UNPROVED", "The authority cgroup membership is unreadable.") from None
    if not relative:
        raise Refusal("G02_CUSTODY_UNPROVED", "A unique unified cgroup membership is required.")
    cgroup = CGROUP_ROOT / relative
    if cgroup.name != unit:
        raise Refusal("G02_CUSTODY_UNPROVED", "The authority is outside its delegated transient unit.")
    runner, desks = (cgroup / name for name in ("runner", "desks"))
    try:
        for directory in (runner, desks):
            directory.mkdir()
        (runner / "cgroup.procs").write_text(str(os.getpid()), encoding="ascii")
        for directory in (cgroup, desks):
            controllers = read_bounded(directory / "cgroup.controllers", 4096).split()
            if not {b"cpu", b"cpuset", b"memory", b"pids"} <= set(controllers):
                raise Refusal("G02_CUSTODY_UNPROVED", "The private delegation lacks a required controller.")
            (directory / "cgroup.subtree_control").write_text("+cpu +cpuset +memory +pids", encoding="ascii")
    except OSError:
        raise Refusal("G02_CUSTODY_UNPROVED", "The private delegation cannot be read or configured.") from None
    return desks


def key_record(path, issuer, public=None):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

    key = Ed25519PrivateKey.generate()
    write(path, key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    pub = key.public_key()
    if public is not None:
        write(public, pub.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    kid = hashlib.sha256(pub.public_bytes(Encoding.Raw, PublicFormat.Raw)).hexdigest()
    return {"iss": issuer, "kid": kid, "key_path": str(public or path)}


def provider_source(package, receipt, contracts_dir):
    bins = package / "resources/bin"
    return f"""from pathlib import Path
import qemu_desk_launch as _provider
from qemu_desk_launch import *
from qemu_desk_launch import (
    _core_connect_role, _core_send_envelope, _desk_delivery_fence, _exclusive_file_lock,
    _fs_magic, _open_verified_file, _resolve_logical_desk_id, _verify_custody_record,
)

def bind_owner(config, policy_limits=None, *, config_path=None, recovery=None, retry=None):
    _provider.bind_owner(config, policy_limits, config_path=config_path, recovery=recovery, retry=retry,
        env=_provider.LaunchEnv(setup_path=Path({str(receipt / 'setup.json')!r}),
            contracts_dir=Path({str(contracts_dir)!r}),
            core_bin_path=Path({str(bins / 'metaviewer-core')!r}),
            shm_base=Path(config.get("shm_root", "/dev/shm")),
            daemon_adapter_bin_path=Path({str(bins / 'mv-daemon-adapter')!r}), startup_timeout_s=60.0))
""".encode()


def refusal_facts(record):
    """Keep the typed lane outcome without exporting the lane's authority."""
    if not isinstance(record, dict):
        return None
    refusal = record if "code" in record else record.get("refusal")
    if not isinstance(refusal, dict):
        return None
    code = refusal.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z_0-9]{0,63}", code):
        return None
    run_id = refusal.get("run")
    if run_id is not None and (not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{32}", run_id)):
        return None
    return {"run": run_id, "lane_code": code}


def terminal_facts(directory, limit=262_144):
    """Read a lane's last bounded refusal without unbounded input reads."""
    try:
        fd = os.open(directory / "cycle.log",
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - limit))
            tail = stream.read(limit)
    except OSError:
        return None
    for line in reversed(tail.splitlines()[-64:]):
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        facts = refusal_facts(record)
        if facts:
            step = record.get("step")
            if isinstance(step, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", step):
                facts["runner_step"] = step
            return facts
    return None


def terminal_refusal(receipt):
    try:
        record = json.loads(read_bounded(receipt / "terminal-refusal.json", 65_536))
    except (OSError, ValueError, RecursionError, Refusal):
        return None
    if not isinstance(record, dict) or record.get("lane") not in LANES:
        return None
    facts = refusal_facts({**record, "code": record.get("lane_code")})
    if facts is None:
        return None
    step = record.get("runner_step")
    if isinstance(step, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", step):
        facts["runner_step"] = step
    return {**facts, "lane": record["lane"]}


def ledger_open_runs(path, limit=1_048_576):
    """Return the run keys whose START has no END, from a bounded ledger read."""
    try:
        with path.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH)
            remaining = limit
            open_runs = set()
            while line := stream.readline(remaining + 1):
                remaining -= len(line)
                if remaining < 0 or not line.endswith(b"\n"):
                    return None
                row = json.loads(line)
                if not isinstance(row, dict):
                    return None
                if row.get("event") not in {"START", "END"}:
                    continue
                owner = (row.get("front"), row.get("what"), row.get("run") or row.get("run_id") or row.get("at"))
                if row["event"] == "START" and owner not in open_runs:
                    open_runs.add(owner)
                elif row["event"] == "END" and owner in open_runs:
                    open_runs.remove(owner)
                else:
                    return None
            return open_runs
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def authority(stack, receipt, runtime, unit, lanes, trace):
    trace.stage = "lock_authority_receipt"
    with locked_directory(receipt):
        if os.path.lexists(receipt / "preflight-refusal.json"):
            raise Refusal("G02_PREFLIGHT_UNVERIFIED", "This private receipt is already closed to startup.")
        serving = threading.Event()
        try:
            return authority_cycle(stack, receipt, runtime, unit, lanes, serving, trace)
        except Exception as error:
            # A listener can issue grants only after the durable serving boundary.
            if not serving.is_set():
                refusal = trace.describe(error, "G02_PREFLIGHT_UNVERIFIED",
                                         "The private runtime preflight could not be verified.")
                raise record_preflight_refusal(receipt, lanes, refusal) from None
            raise


def authority_cycle(stack, receipt, runtime, unit, lanes, serving, trace):
    trace.stage = "verify_tools_archive"
    tools_export(stack / "tools-8a00cea.tar", runtime)
    trace.stage = "load_pinned_tools"
    enrollment = memory_enrollment()
    write(runtime / PREFLIGHT.name, preflight_for(unit, enrollment["profile_sha256"]))
    sys.path[:0] = pythonpath(stack, runtime).split(os.pathsep)
    importlib.invalidate_caches()
    from tools import vp_fc_transport as transport
    from tools import vp_fc_wire as wire
    from tools.vp_fc_custody import HostDeskFence, host_pid_visibility
    from b5_desk_preflight import active_invocation, check_tools, DESK_PROFILE_SHA256
    from b5_qualification import SOURCE_EXECUTABLE_SHA256

    if wire.repo_revision() != TOOLS_REVISION:
        raise Refusal("TOOLS_NEXT_PIN_MISMATCH", "The running private Tools revision differs from its pin.")
    trace.stage = "verify_authority_invocation"
    invocation = os.environ.get("INVOCATION_ID")
    require_invocation(unit, invocation, active_invocation)

    def record(path, value):
        write(path, wire.canonical(value) + b"\n")

    trace.stage = "configure_delegated_custody"
    desks = delegated_desks(unit)
    ledger_root, evidence, work = (runtime / name for name in ("authority", "evidence", "rt"))
    for path in (ledger_root, evidence, work):
        path.mkdir(mode=0o700)
    fences = ledger_root / "desk-fences"
    fences.mkdir(mode=0o700)
    fence = scoped_desk_fence(HostDeskFence, fences, desks, work)
    trace.stage = "verify_custody_visibility"
    require_host_custody(fence, host_pid_visibility, runtime, receipt)
    trace.stage = "verify_enrolled_profile"
    endpoint, guardian, profile = runtime / "tools.sock", receipt / "guardian.json", receipt / "profile.json"
    profile_doc = wire.decode(read_bounded(profile))
    reservation = memory_reservation(enrollment)
    if (wire.digest(profile_doc) != DESK_PROFILE_SHA256
            or profile_doc["resources"]["memory_max_bytes"] != reservation):
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The private profile differs from its measured enrollment.")
    guardian_hash = profile_doc["guardian_policy_sha256"]
    guardian_doc = wire.decode(read_bounded(guardian))
    if wire.digest(guardian_doc) != guardian_hash or guardian_doc["memory_max"] != reservation:
        raise Refusal("DESK_GUARDIAN_POLICY_MISMATCH", "The private guardian differs from its measured enrollment.")
    trace.stage = "reconcile_admission"
    candidate_admission(stack / "receipts", receipt, unit, invocation,
                        reservation=reservation, endpoint=endpoint)
    # The durable claim excludes every other private authority until verified
    # settlement. Pinned Tools requires its RAM store under its own ledger.
    trace.stage = "create_authority_ram_store"
    ram = ledger_root / "ram-admission"
    ram.mkdir(mode=0o700)
    config = {
        "socket_path": str(endpoint), "ledger_root": str(ledger_root),
        "host_id": unit.removesuffix(".service"), "evidence_root": str(evidence), "cgroup_root": str(desks),
        "runtime_root": str(work), "floor_bytes": FLOOR,
        "profiles": {DESK_PROFILE_SHA256: {
            "guardian_path": str(guardian), "guardian_sha256": guardian_hash, "guardian_digest_mode": "jcs-sha256",
            "outer_scope_cap_bytes": reservation, "overhead_bytes": 0,
            "credential_provenance": profile_doc["credential_provenance"],
            "provenance_path": str(receipt / "credential-provenance.json"), "tier": 1,
        }},
        "qemu_cutover": {"schema_bundle_sha256": wire.QEMU_BUNDLE_SHA256,
                        "acceptance_ref": {"id": "B5-LAYER-BUILT_ACCEPTANCE.json", "sha256": ACCEPTANCE_SHA256}},
        "wholegate_bytes": 0, "desk_launch_enabled": True, "drain_timeout_seconds": 30,
    }
    trace.stage = "write_tools_cutover"
    cutover = runtime / "cutover.json"
    record(cutover, transport.cutover_record(config, ledger_root, ram.stat(),
                                            transport.admission_paths(str(ram), qemu=True)))
    config.update(cutover_path=str(cutover), cutover_sha256=sha(cutover))
    trace.stage = "provision_signers"
    tools_signer = key_record(ledger_root / transport.LOCAL_SIGNER_FILE, "viewpoint-tools",
                              receipt / "tools-signer.pub.pem")
    main_signer = key_record(ledger_root / transport.LOCAL_WITNESS_FILE, transport.LOCAL_ID)
    trace.stage = "write_tools_configuration"
    config_path, provider = runtime / "tools-config.json", runtime / "desk-provider.py"
    record(config_path, config)
    setup = wire.decode(read_bounded(receipt / "setup.json"))
    contracts_dir = qualified_contracts(setup)
    write(provider, provider_source(qualified_package(stack, SOURCE_EXECUTABLE_SHA256),
                                    receipt, contracts_dir))
    os.environ["MV_RAM_ADMISSION_DIR"] = str(ram)
    trace.stage = "recheck_admission"
    require_invocation(unit, invocation, active_invocation)
    reconcile_incumbent(endpoint)
    trace.stage = "start_tools_server"
    with transport.configured_server(config_path, desk_fence=fence) as server:
        trace.stage = "verify_tools_readiness"
        server.timeout = 0.2
        identity = server.admission.identity()
        if (identity["revision"] != TOOLS_REVISION
                or not all(identity[key] for key in ("ready", "desk_enabled", "desk_launch_enabled"))):
            raise Refusal("TOOLS_NEXT_NOT_READY", "The private Tools authority is not ready.")
        require_invocation(unit, invocation, active_invocation)
        headroom = server.admission.desk_capacity.headroom
        fence_observation = {"at": None}

        def guarded_headroom():
            # Pinned Tools samples this while holding the RAM transaction lock,
            # so the fence must not fork for every allocation. One observation
            # covers a short window and is retaken when the window expires.
            # Incumbent absence is established durably at admission; it is not
            # re-read here, where a systemd round trip would hold the lock.
            now = time.monotonic()
            if fence_observation["at"] is None or now - fence_observation["at"] >= 0.5:
                try:
                    require_invocation(unit, invocation, active_invocation)
                except Refusal as error:
                    FailureTrace(receipt, "authority", "admission_invocation_fence").report(error, lanes)
                    raise ValueError("The admission authority changed.") from error
                fence_observation["at"] = now
            return headroom()

        server.admission.desk_capacity.headroom = guarded_headroom
        ready = {"front": "Tools", "what": "fcbootl-next", "event": "READY", "socket": str(endpoint),
                 "unit": config["host_id"], "revision": TOOLS_REVISION, "invocation_id": invocation,
                 "desk": True, "profiles": [DESK_PROFILE_SHA256]}
        record(receipt / "authority-serving.json", {"unit": unit, "invocation_id": invocation})
        serving.set()
        emit("tools_ready", unit=unit, invocation_id=invocation, revision=TOOLS_REVISION)
        stopping = threading.Event()
        dispatch_failed = threading.Event()

        def serve():
            try:
                while not stopping.is_set():
                    server.handle_request()
            except Exception as error:
                dispatch_failed.set()
                FailureTrace(receipt, "authority", "serve_tools_requests").report(error, lanes)

        thread = threading.Thread(target=serve)
        passed, failed, settled = True, [], False
        reservations = reserved_kib = units = open_runs = None
        recorded = False

        def record_outcome(cause=None):
            """Publish one bound disposition for a served authority.

            A cycle that fails while it settles still owes the next candidate a
            record it can reconcile, so the disposition is written on every
            exit from this section and never twice.
            """
            nonlocal recorded
            if recorded:
                return
            facts = {"unit": unit, "invocation_id": invocation, "settled": settled,
                     "reservations": reservations, "reserved_kib": reserved_kib,
                     "open_runs": None if open_runs is None else len(open_runs)}
            if cause is not None:
                facts["cause_code"] = cause
            record(receipt / "authority-outcome.json", facts)
            recorded = True

        def charges():
            with server.admission.store.transaction() as (db, *_):
                return server.admission.store.charges(db)

        def run_lanes():
            nonlocal passed, reservations, reserved_kib, units, open_runs
            for lane in lanes:
                trace.stage = f"prepare_{lane}_receipt"
                directory = receipt / lane
                directory.mkdir()
                ledger = directory / "LIVE_LINES.jsonl"
                write(ledger, b"")
                with ledger.open("ab") as stream:
                    fcntl.flock(stream, fcntl.LOCK_EX)
                    stream.write(wire.canonical(ready) + b"\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                trace.stage = f"verify_{lane}_tools_ready"
                problem = check_tools(ledger, endpoint)
                if problem:
                    raise Refusal(*problem)
                journal = directory / "journal"
                journal.mkdir()
                record(directory / "owner.json", {
                    "mode": "TOOLS_SOCKET", "host_id": config["host_id"], "socket_path": str(endpoint),
                    "contract_root": str(wire.SCHEMA_ROOT), "journal_root": str(journal), "live_lines": str(ledger),
                    "cgroup_root": str(desks), "runtime_root": str(work), "evidence_root": str(evidence),
                    "tools_signer": tools_signer, "main_signer": main_signer,
                    "profile": {"path": str(profile), "sha256": DESK_PROFILE_SHA256},
                    "guardian": {"path": str(guardian), "sha256": guardian_hash, "digest_mode": "jcs-sha256"},
                    "adapter": {"path": str(provider), "sha256": sha(provider)},
                })
                trace.stage = f"wait_{lane}_core_service"
                worker = f"{config['host_id']}-{lane}.service"
                scope_log = directory / "scope.log"
                write(scope_log, b"")
                rc = transient(worker, stack, receipt, runtime, "core", [unit, lane],
                               log=scope_log)
                emit("cycle_exit", lane=lane, rc=rc)
                passed = passed and rc == 0
                facts = terminal_facts(directory) if rc else None
                if rc:
                    if facts is None:
                        facts = {"run": None, "lane_code": "G02_PRIVATE_LANE_REFUSED"}
                    failed.append({"lane": lane, **facts})
                    trace.report(Refusal(facts["lane_code"], "The private Core service exited with a failure.",
                                         lane=lane, service_rc=rc, **facts), lanes)
                trace.stage = f"verify_{lane}_settlement"
                reserved_kib, reservations, units = charges()
                emit("tools_residual", lane=lane, reserved_kib=reserved_kib, reservations=reservations, units=units)
                open_runs = ledger_open_runs(ledger)
                if open_runs != set() or any(type(value) is not int or value != 0
                                             for value in (reserved_kib, reservations, units)):
                    trace.report(Refusal("G02_AUTHORITY_UNSETTLED",
                                         "The lane still has an unresolved run or reservation.",
                                         lane=lane, open_runs=None if open_runs is None else len(open_runs)), lanes)
                    if not rc:
                        failed.append({"lane": lane, "run": None, "lane_code": "G02_AUTHORITY_UNSETTLED"})
                    return False
            return bool(lanes)

        try:
            trace.stage = "start_tools_dispatch"
            thread.start()
            try:
                lanes_closed = run_lanes()
            finally:
                stopping.set()
                thread.join(timeout=15)
                if thread.is_alive():
                    trace.stage = "stop_tools_dispatch"
                    raise Refusal("G02_RUNTIME_TIMEOUT", "The private Tools server did not stop in time.")
            if dispatch_failed.is_set():
                trace.stage = "serve_tools_requests"
                raise Refusal("G02_PRIVATE_RUNTIME_REFUSED", "The private Tools request loop failed.")
            trace.stage = "record_authority_outcome"
            if failed:
                record(receipt / "terminal-refusal.json", failed[0])
            if lanes_closed:
                trace.stage = "verify_delegated_desk_closure"
                scope = desks.stat(follow_symlinks=False)
                if ((scope.st_dev, scope.st_ino) == fence.observer.identity
                        and cgroup_events(desks)[b"populated"] == b"0"):
                    record(receipt / "admission-desks-empty.json", {
                        "unit": unit, "invocation_id": invocation, "populated": 0})
                    settled = True
                else:
                    trace.report(Refusal("G02_AUTHORITY_UNSETTLED",
                                         "The delegated desk cgroup did not prove empty custody."), lanes)
            trace.stage = "record_authority_outcome"
            record_outcome()
            if settled:
                trace.stage = "export_settlement_evidence"
                try:
                    export_evidence(evidence, receipt / "evidence")
                except Refusal as error:
                    record(receipt / "export-refusal.json", {"code": error.code, "reason": str(error)})
                    raise
                record(receipt / "authority-settled.json", {"unit": unit, "invocation_id": invocation,
                                                            "reservations": reservations})
            return 0 if passed and settled else 1
        except BaseException as error:
            # Keep the refusal; only the durable disposition is added to it.
            try:
                record_outcome(getattr(error, "code", type(error).__name__))
            except OSError:
                pass
            raise


def admission_claim(claim):
    """Read the durable admission claim; None when absent, {} when unreadable."""
    if not os.path.lexists(claim):
        return None
    try:
        record = json.loads(read_bounded(claim, 4_096))
    except (OSError, ValueError, RecursionError, Refusal):
        return {}
    if (isinstance(record, dict)
            and re.fullmatch(r"b5-g02-[a-f0-9]{8}\.service", str(record.get("unit")))
            and re.fullmatch(r"[a-f0-9]{32}", str(record.get("invocation_id")))
            and re.fullmatch(r"g02-[a-z0-9_]{8}", str(record.get("receipt")))):
        return record
    return {}


def prior_claim_closed(receipt, owner):
    """Prove that a prior claim could never serve or completed its settlement."""
    try:
        quiescent_unit(owner["unit"])
        directory = receipt.lstat()
        if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
                or stat.S_IMODE(directory.st_mode) != 0o700):
            return False
        start = {"unit": owner["unit"]}
        if not verified_runtime_cleanup(receipt, start):
            return False
        if before_serving(receipt):
            return True
        outcome = settled_desk_outcome(receipt, start)
        return outcome is not None and outcome["invocation_id"] == owner["invocation_id"]
    except (OSError, Refusal):
        return False


def release_claim(receipts, receipt, binding):
    """Release the admission claim this receipt's own authority left behind.

    The launcher observes the owned unit gone before it cleans the runtime, so
    it owns the only claim this receipt can hold. It applies the same closure
    rule a later candidate applies, and it never touches another receipt's
    claim. A busy admission lock leaves the claim for the next candidate.
    """
    directory = receipts / ".g02-admission"
    claim = directory / "active.json"
    try:
        with locked_directory(directory, busy_code="G02_ADMISSION_ACCOUNTING_UNPROVED"):
            owner = admission_claim(claim)
            if (not owner or owner.get("receipt") != receipt.name
                    or owner.get("unit") != binding["unit"]
                    or not prior_claim_closed(receipt, owner)):
                return False
            claim.unlink()
            sync_directory(directory)
            return True
    except (OSError, Refusal):
        return False


def candidate_admission(receipts, receipt, unit, invocation, *, reservation, endpoint):
    """Serialize claims and admission telemetry, leaving a durable owner during service."""
    directory = receipts / ".g02-admission"
    claim = directory / "active.json"
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        sync_directory(receipts)
    except OSError as error:
        raise Refusal("G02_ADMISSION_ACCOUNTING_UNPROVED",
                      "The admission claim directory is unusable.",
                      path=str(directory), errno=error.errno) from None
    with locked_directory(directory, busy_code="G02_ADMISSION_ACCOUNTING_UNPROVED"):
        mode = stat.S_IMODE(directory.stat().st_mode)
        if mode != 0o700:
            raise Refusal("G02_ADMISSION_ACCOUNTING_UNPROVED",
                          "The admission claim directory is not owner-controlled.",
                          path=str(directory), mode=oct(mode))
        owner = admission_claim(claim)
        if owner is not None and not owner:
            raise Refusal("G02_ADMISSION_ACCOUNTING_UNPROVED",
                          "The admission claim cannot be read or reconciled.", claim=str(claim))
        if owner:
            holder = receipts / owner["receipt"]
            if not prior_claim_closed(holder, owner):
                raise Refusal("G02_ADMISSION_ACCOUNTING_UNPROVED",
                              "The previous private authority still holds the admission claim.",
                              unit=owner["unit"], invocation_id=owner["invocation_id"],
                              holder_receipt=str(holder), claim=str(claim))
        try:
            units = reconcile_incumbent(endpoint)
        except Refusal as error:
            write(receipt / "incumbent-reconciliation.json", (json.dumps(
                {"state": "unproved", "code": error.code, **error.facts}, sort_keys=True) + "\n").encode())
            raise
        available = capacity(reservation=reservation)
        write(receipt / "incumbent-reconciliation.json", (json.dumps(
            {"state": "absent", "units": units, "available_bytes": available}, sort_keys=True) + "\n").encode())
        if owner:
            write(receipt / "admission-takeover.json", (json.dumps(
                {**owner, "claim": str(claim)}, sort_keys=True) + "\n").encode())
        binding = {"unit": unit, "invocation_id": invocation}
        write(claim, (json.dumps({**binding, "receipt": receipt.name}, sort_keys=True) + "\n").encode(),
              replace=owner is not None)


def export_evidence(source, target):
    """Publish the bounded flat evidence atomically, or leave no partial copy."""
    names = []
    with os.scandir(source) as files:
        for leaf in files:
            if len(names) >= 128 or not leaf.is_file(follow_symlinks=False):
                raise Refusal("G02_EVIDENCE_OVERSIZED", "The private evidence store cannot be exported within its bounds.")
            names.append(leaf.name)
    staging = target.with_name(target.name + ".partial")
    staging.mkdir(mode=0o700)
    try:
        for name in sorted(names):
            write(staging / name, read_bounded(source / name))
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    os.replace(staging, target)
    sync_directory(target.parent)


def attach_environment(stack, receipt, runtime, lane, unit, wire):
    directory = receipt / lane
    core_run = runtime / lane
    core_run.mkdir()
    session = f"{unit.removesuffix('.service')}-{lane}"
    version = (REPO / "VERSION").read_text(encoding="ascii").strip()
    from b5_qualification import verify_source_revision

    snapshot_commit = verify_source_revision(REPO)

    def registration(component):
        return {"endpoint": {"component": component, "instance": f"{component}-{session}"},
                "hello": {"schema": "hello/v0.2", "contract_version": "v0.2", "component": component,
                          "component_version": version if component == "core" else "0.1.1",
                          "component_commit": snapshot_commit, "dependencies": []}}

    core, agent, ui, daemon = map(registration, ("core", "agent", "ui", "daemon"))
    auth = directory / "core-config.json"
    write(auth, wire.canonical({"session_id": session, "core": core, "peers": [agent, ui, daemon]}) + b"\n")
    return {**os.environ, "G02_ROOT": str(REPO), "G02_MODE": "private", "G02_STATE": str(directory),
            "G02_PRIVATE_SETUP": str(receipt / "setup.json"), "G02_LIVE_LINES": str(directory / "LIVE_LINES.jsonl"),
            "MV_DESK_OWNER_CONFIG": str(directory / "owner.json"), "MV_DESK_INSIDE_OWNER": "1",
            "MV_CORE_CONFIG": str(auth), "XDG_RUNTIME_DIR": str(core_run),
            "XDG_STATE_HOME": str(directory / "core-state"), "MV_CONTRACT_DIR": str(REPO / "contracts"),
            "MV_CORE_SOCKET": str(core_run / "metaviewer/core.sock"), "MV_SESSION": session,
            "MV_CORE_INSTANCE": core["endpoint"]["instance"], "MV_AGENT": agent["endpoint"]["instance"],
            "MV_AGENT_INSTANCE": agent["endpoint"]["instance"], "MV_DESK_EXTRA_PYTHONPATH": pythonpath(stack, runtime)}


def publish_attach(directory, env, wire):
    attach = directory / "attach.env"
    write(attach, "".join(f"{key}={shlex.quote(env[key])}\n" for key in ATTACH_KEYS).encode())
    mcp = directory / "mcp-session.json"
    write(mcp, wire.canonical({"repo": str(REPO), "attach_env": str(attach), "capsules": []}) + b"\n")
    env["VP_MCP_SESSION"] = str(mcp)


def await_core(process, path):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and process.poll() is None:
        if path.is_socket():
            return
        time.sleep(0.05)
    raise Refusal("G02_CORE_UNAVAILABLE", "The private Core did not publish its socket.", core_rc=process.poll())


def retire_child(process, pidfd):
    if process.poll() is None:
        signal.pidfd_send_signal(pidfd, signal.SIGTERM)
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            signal.pidfd_send_signal(pidfd, signal.SIGKILL)
            process.wait(10)


def run_settlement(argv, env):
    """Run one bounded settlement command and decode its single reply.

    The driver can fail, print nothing, print a diagnostic or exceed its
    deadline. None of those may replace the lane's own refusal, so a reply that
    cannot be decoded is reported as absent instead of raising through the
    caller's finally block.
    """
    try:
        result = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=70, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, None
    document = None
    if len(result.stdout) <= 65_536:
        try:
            document = json.loads(result.stdout)
        except (ValueError, RecursionError):
            document = None
    return (document if isinstance(document, dict) else None), result.returncode


SETTLEMENT_STEPS = 3


def same_run_command(document, run_id, owner, ledger):
    """Accept only the original run's own driver stop or replay as the next settlement step."""
    command = document.get("next_command") if isinstance(document, dict) else None
    argv = command.get("argv") if isinstance(command, dict) else None
    driver = str(REPO / "daemon-adapter/tools/b5_desk_driver.py")
    if (not isinstance(argv, list) or not all(isinstance(item, str) for item in argv) or len(argv) < 8
            or argv[:7] != [sys.executable, "-B", driver, "--config", str(owner), "--run-id", run_id]
            or argv[7] not in ("--stop", "--replay")):
        return None
    rest = argv[8:]
    allowed = {"--live-lines": lambda value: value == str(ledger),
               "--desk-transaction": lambda value: re.fullmatch(r"[a-f0-9]{32}", value) is not None}
    seen = set()
    while rest:
        if len(rest) < 2 or rest[0] not in allowed or rest[0] in seen or not allowed[rest[0]](rest[1]):
            return None
        seen.add(rest[0])
        rest = rest[2:]
    return argv


def settle_lane(directory, env, *, intent="settlement-intent.json", outcome="settlement.json"):
    """Stop an interrupted lane's own outstanding run while Tools is reachable.

    The stop may answer with the same run's replay (a dispatched grant whose
    reply was not saved). That emitted command is followed, bounded, so the
    run settles exactly once while its authority still serves it.
    """
    from b5_desk_driver import FRONT, WHAT

    ledger = directory / "LIVE_LINES.jsonl"
    owner = directory / "owner.json"
    pending = ledger_open_runs(ledger)
    if pending == set():
        return
    if pending is None or len(pending) != 1:
        raise Refusal("G02_RECOVERY_UNBOUND", "The private ledger did not identify one outstanding run.")
    front, what, run_id = pending.pop()
    if (front, what) != (FRONT, WHAT) or not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise Refusal("G02_RECOVERY_UNBOUND", "The private ledger did not bind an owned desk run.")
    argv = [sys.executable, "-B", str(REPO / "daemon-adapter/tools/b5_desk_driver.py"), "--config",
            str(owner), "--run-id", run_id, "--stop", "--live-lines", str(ledger)]
    replace = outcome != "settlement.json"
    write(directory / intent, (json.dumps({"run": run_id}, sort_keys=True) + "\n").encode(), replace=replace)
    issued, closed, rc = [], False, None
    while argv is not None and argv not in issued and len(issued) < SETTLEMENT_STEPS:
        issued.append(argv)
        document, rc = run_settlement(argv, env)
        closed = document is not None and document.get("run") == run_id and ledger_open_runs(ledger) == set()
        if closed or document is None or document.get("run") != run_id:
            break
        argv = same_run_command(document, run_id, owner, ledger)
    record = {"run": run_id, "rc": rc, "closed": closed}
    if replace:
        record["steps"] = [step[7] for step in issued]
    write(directory / outcome, (json.dumps(record, sort_keys=True) + "\n").encode(), replace=replace)
    if not closed:
        raise Refusal("G02_AUTHORITY_UNSETTLED", "The original desk run could not be retired.", run=run_id)


def qualified_core(setup, expected):
    """Resolve the lane Core from the qualified package and bind it to its pin."""
    executable = Path(setup["package"]["app"]["path"]).parent / "resources/bin/metaviewer-core"
    if sha(executable) != expected:
        raise Refusal("DESK_RUNTIME_UNVERIFIED", "The private Core differs from its qualified digest.")
    return executable


def core_lane(stack, receipt, runtime, unit, lane, trace):
    trace.stage = "import_core_dependencies"
    from tools import vp_fc_wire as wire
    from b5_qualification import SOURCE_EXECUTABLE_SHA256

    directory = receipt / lane
    trace.stage = "prepare_core_attachment"
    env = attach_environment(stack, receipt, runtime, lane, unit, wire)
    trace.stage = "verify_core_binary"
    executable = qualified_core(wire.decode(read_bounded(receipt / "setup.json")),
                                SOURCE_EXECUTABLE_SHA256["metaviewer_core"])
    trace.stage = "start_core"
    with (directory / "core.log").open("xb") as output:
        core = subprocess.Popen([str(executable)], env=env,
                                stdin=subprocess.DEVNULL, stdout=output, stderr=output)
    pidfd = None
    try:
        pidfd = os.pidfd_open(core.pid)
        trace.stage = "wait_for_core_socket"
        await_core(core, Path(env["MV_CORE_SOCKET"]))
        trace.stage = "publish_core_attachment"
        publish_attach(directory, env, wire)
        emit("core_ready", lane=lane, session=env["MV_SESSION"], agent=env["MV_AGENT"])
        cycle = directory / "cycle.log"
        scope = f"{unit.removesuffix('.service')}-{lane}-runner.scope"
        try:
            trace.stage = "run_lane_cycle"
            with cycle.open("xb") as output:
                command = ["systemd-run", "--user", "--scope", "-q", "--slice=newton-ia.slice",
                           f"--unit={scope}", *MEMORY, "-p", "TimeoutStopSec=85s", "--", "bash", str(RUNNER), lane]
                rc = wait_unit(command, scope, timeout=500, output=output, env=env)
            if rc:
                facts = terminal_facts(directory) or {}
                trace.report(Refusal(facts.pop("lane_code", "G02_PRIVATE_LANE_REFUSED"),
                                     "The private runner refused the cycle.", runner_rc=rc, **facts), [lane])
            return rc
        except Exception as error:
            trace.report(error, [lane])
            raise
        finally:
            with trace.cleanup("settle_lane"):
                settle_lane(directory, env)
    finally:
        with trace.cleanup("retire_core"):
            if pidfd is None:
                core.kill()
                core.wait(timeout=10)
            else:
                try:
                    retire_child(core, pidfd)
                finally:
                    os.close(pidfd)


def computer_use_config():
    sys.path.insert(0, str(REPO / "agents"))
    from metaviewer_agents.perception.desk_computer_use import (
        DeskComputerUseRefused, evidence_directory, goal_word, launcher_directory, planner_identity,
    )

    goal = os.environ.get("G02_CU_VM_GOAL", "")
    local = Path.home() / ".local"
    enrolled = local / "share/metaviewer/cu-vm/muse"
    default_planner = enrolled if os.path.lexists(enrolled) else local / "bin/muse"
    runtime = os.environ.get("XDG_RUNTIME_DIR", str(Path("/run/user") / str(os.getuid())))
    try:
        goal_word(goal)
        output = evidence_directory(Path(os.environ.get("G02_CU_VM_EVIDENCE", "")))
        planner = Path(os.environ.get("G02_CU_VM_MUSE", str(default_planner)))
        identity = planner_identity(planner)
        launcher = launcher_directory(Path(runtime))
    except DeskComputerUseRefused as error:
        raise Refusal(error.code, str(error)) from None
    return {"goal": goal, "evidence": str(output), "planner": str(planner), "planner_identity": identity,
            "launcher": str(launcher)}


def launch(lanes, *, computer_use=False):
    os.environ.pop("G02_CU_VM", None)
    stack = stack_root(REPO)
    receipt = Path(tempfile.mkdtemp(prefix="g02-", dir=stack / "receipts"))
    trace = FailureTrace(receipt, "launcher", "probe_host_capacity")
    emit("g02_receipts", path=str(receipt), lanes=lanes)
    try:
        capacity()
        trace.stage = "prepare_qualified_package"
        reservation = prepare(stack, receipt)
        trace.stage = "verify_reservation_capacity"
        available = capacity(reservation=reservation)
        trace.stage = "resolve_ocr"
        ocr_binary()
        if computer_use:
            trace.stage = "verify_computer_use_configuration"
            write(receipt / "cu-vm.json", (json.dumps(computer_use_config()) + "\n").encode())
            os.environ["G02_CU_VM"] = "1"
        emit("capacity_verified", available_bytes=available, floor_bytes=FLOOR,
             reservation_bytes=reservation)
    except Exception as error:
        refusal = trace.describe(error, "G02_PREFLIGHT_UNVERIFIED",
                                 "The private runtime preflight could not be verified.")
        trace.report(refusal, lanes)
        raise record_preflight_refusal(receipt, lanes, refusal) from None
    label = "b5-g02-" + secrets.token_hex(4)
    unit = label + ".service"
    runtime = runtime_path(unit)
    log = receipt / "private-stack.log"
    binding = {"unit": unit}
    trace.stage = "bind_authority_start"
    try:
        write(log, b"")
        write(receipt / "authority-start.json", (json.dumps(binding) + "\n").encode())
    except Exception as error:
        refusal = trace.describe(error, "G02_PREFLIGHT_UNVERIFIED",
                                 "The launcher could not persist the authority start binding.")
        trace.report(refusal, lanes)
        raise record_preflight_refusal(receipt, lanes, refusal) from None
    failure, settle_error = None, None
    trace.stage = "wait_for_authority_service"
    try:
        rc = transient(unit, stack, receipt, runtime, "authority", [unit, *lanes], log=log)
    except Exception as error:
        failure = trace.describe(error, "G02_PRIVATE_RUNTIME_REFUSED",
                                 "The owned authority did not complete its evidence check.")
        trace.report(failure, lanes)
        rc = 1
    try:
        with locked_directory(receipt):
            reached_serving = os.path.lexists(receipt / "authority-serving.json")
            preflight = before_serving(receipt)
            if rc and not reached_serving and preflight is None:
                # The authority also holds this lock and may serve only before
                # a startup refusal is published. Seal the receipt against late starts.
                record_preflight_refusal(receipt, lanes, failure or Refusal(
                    "G02_PRIVATE_RUNTIME_REFUSED", "The private authority exited during startup."))
                preflight = before_serving(receipt)
            outcome = settled_desk_outcome(receipt, binding)
            exported = exported_settlement(receipt, outcome)
            # Service collection alone says nothing about grants or evidence.
            cleaned = False
            if preflight is not None or exported:
                trace.stage = "verify_authority_quiescence"
                if wait_for_quiescent_unit(unit):
                    trace.stage = "clean_authority_runtime"
                    cleaned = clean_runtime(receipt, runtime, binding)
            else:
                trace.stage = "verify_authority_settlement"
            if cleaned:
                release_claim(receipt.parent, receipt, binding)
    except (OSError, Refusal) as error:
        preflight, outcome, exported, cleaned = None, None, False, False
        settle_error = getattr(error, "code", type(error).__name__)

    if not rc and exported and cleaned:
        return 0
    if not cleaned:
        trace.report(Refusal("G02_AUTHORITY_UNSETTLED",
                             "The launcher could not verify settlement, unit quiescence or runtime cleanup.",
                             settled=False, service_rc=rc), lanes)
    terminal = terminal_refusal(receipt) or {}
    export = settlement_record(receipt, "export-refusal.json") or {}
    cause = ((preflight or {}).get("code") or (refusal_facts(export) or {}).get("lane_code")
             or terminal.get("lane_code") or (failure.code if failure else None) or settle_error)
    settled = (preflight is not None or outcome is not None) and cleaned
    if settled:
        code = cause or "G02_PRIVATE_CYCLE_REFUSED"
        reason = ((preflight or {}).get("reason") or (str(failure) if failure else None)
                  or "The private stack did not close every requested cycle.")
    else:
        code = "G02_AUTHORITY_UNSETTLED"
        reason = "The private authority could not prove settlement and complete its required cleanup."
    facts = {**terminal, "receipts": str(receipt), "settled": settled, "service_rc": rc}
    if preflight and preflight["code"] == "G02_ADMISSION_ACCOUNTING_UNPROVED":
        for key in ("unit", "invocation_id", "holder_receipt", "claim", "state", "socket"):
            if isinstance(preflight.get(key), str):
                facts[key] = preflight[key]
    if not settled:
        if os.path.lexists(runtime):
            facts.update(runtime=str(runtime), custody="retained")
        if cause:
            facts["cause_code"] = cause
    if preflight is not None:
        facts.update({key: preflight[key] for key in ("failure_stage", "failure_type", "errno")
                      if key in preflight})
    trace.stage = "authority_result"
    refusal = Refusal(code, reason, **facts)
    trace.report(refusal, lanes)
    raise refusal


def runtime_path(unit):
    return Path("/run/user") / str(os.getuid()) / unit.removesuffix(".service")


def clean_runtime(receipt, runtime, binding):
    try:
        info = runtime.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            return False
        shutil.rmtree(runtime)
        sync_directory(runtime.parent)
        write(receipt / "runtime-cleaned.json", (json.dumps(binding) + "\n").encode())
    except FileNotFoundError:
        return False
    except OSError:
        try:
            if os.path.lexists(runtime):
                write(receipt / "cleanup-incomplete.json", (json.dumps({"runtime": str(runtime)}) + "\n").encode())
        except OSError:
            pass
        return False
    return True


def refusal_document(error, lanes):
    argv = ["bash", str(RUNNER), "--private", *(lanes or ["cli"])]
    retry_on = "qualified_evidence_changed"
    if "receipts" in error.facts:
        argv = ["bash", str(RUNNER), "--private", "--status", error.facts["receipts"]]
        retry_on = "original_custody_evidence_changed" if error.facts.get("settled") is False else "receipt_status"
        if error.facts.get("settled") is False and error.facts.get("custody") == "retained":
            # Retained custody is adopted by the supported recovery, never edited by hand.
            argv = ["bash", str(RUNNER), "--private", "--recover", error.facts["receipts"]]
    return {"outcome": "refused", "code": error.code, "reason": str(error), "retry_after": None,
            "retry_on": retry_on, "run": None, **error.facts,
            "next_command": {"argv": argv, "scope": "after_required_evidence"}}


def settlement_record(receipt, name):
    """Read one bounded settlement record the private authority published."""
    try:
        record = json.loads(read_bounded(receipt / name, 65_536))
    except (OSError, ValueError, RecursionError, Refusal):
        return None
    return record if isinstance(record, dict) else None


def boundary_refusal(error, code, reason):
    if isinstance(error, Refusal):
        return error
    reply = getattr(error, "reply", None)
    if isinstance(reply, dict):
        facts = refusal_facts(reply)
        public_reason = reply.get("reason")
        if (facts and isinstance(public_reason, str) and 0 < len(public_reason) <= 256
                and public_reason.isprintable() and "/" not in public_reason):
            return Refusal(facts["lane_code"], public_reason)
    return Refusal(code, reason)


class FailureTrace:
    """Keep the current step and publish a redacted diagnostic in the receipt."""

    def __init__(self, receipt, actor, stage, *, lane=None):
        self.receipt, self.actor, self.stage, self.lane = receipt, actor, stage, lane

    def describe(self, error, code, reason):
        if (self.stage == "start_tools_server" and type(error) is ValueError
                and error.args == ("common-root cutover proof unavailable",)):
            reason = "The private Tools server rejected the common-root cutover proof."
        refusal = boundary_refusal(error, code, reason)
        refusal.facts.setdefault("failure_stage", self.stage)
        if not isinstance(error, Refusal):
            failure_type = type(error).__name__
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", failure_type):
                refusal.facts["failure_type"] = failure_type
        if isinstance(error, OSError) and type(error.errno) is int:
            refusal.facts["errno"] = error.errno
        return refusal

    def persist(self, refusal, lanes):
        refusal.facts.setdefault("failure_stage", self.stage)
        refusal.facts.setdefault("receipts", str(self.receipt))
        if self.lane is not None:
            refusal.facts.setdefault("lane", self.lane)
        document = refusal_document(refusal, lanes)
        try:
            directory = self.receipt / self.lane if self.lane else self.receipt
            path = directory / f"{self.actor}-failure-{self.stage}.json"
            write(path, (json.dumps(document, sort_keys=True) + "\n").encode())
        except FileExistsError:
            pass
        except OSError as error:
            document["diagnostic_write_errno"] = error.errno
        return document

    def report(self, error, lanes):
        refusal = self.describe(error, "G02_PRIVATE_RUNTIME_REFUSED",
                                "The private runtime could not complete its evidence check.")
        line = json.dumps(self.persist(refusal, lanes), sort_keys=True)
        if self.actor == "launcher":
            # A user scope inherits the caller's terminal instead of service stderr.
            try:
                subprocess.run(["systemd-cat", "-t", "g02-private", "-p", "err"],
                               input=line + "\n", text=True, timeout=2, check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            try:
                print(line, file=sys.stderr, flush=True)
            except OSError:
                pass

    @contextmanager
    def cleanup(self, stage):
        previous, self.stage = self.stage, stage
        # A failed cleanup owns the diagnostic. A completed cleanup preserves
        # the failed step that brought the caller into its finally block.
        yield
        self.stage = previous


def record_preflight_refusal(receipt, lanes, error):
    refusal = boundary_refusal(error, "G02_PREFLIGHT_UNVERIFIED", "The private runtime preflight could not be verified.")
    refusal.facts["receipts"] = str(receipt)
    document = refusal_document(refusal, lanes)
    write(receipt / "preflight-refusal.json", (json.dumps(document, sort_keys=True) + "\n").encode())
    return refusal


def preflight_record(receipt):
    record = settlement_record(receipt, "preflight-refusal.json")
    if (record and record.get("outcome") == "refused" and refusal_facts(record)
            and "run" in record and record["run"] is None and isinstance(record.get("reason"), str)
            and "retry_after" in record and isinstance(record.get("next_command"), dict)):
        return record
    return None


def before_serving(receipt):
    if any(os.path.lexists(receipt / name) for name in (
            "authority-serving.json", "authority-outcome.json", "admission-desks-empty.json",
            "authority-settled.json")):
        return None
    return preflight_record(receipt)


def verified_runtime_cleanup(receipt, started):
    return (started is not None and re.fullmatch(r"b5-g02-[a-f0-9]{8}\.service", str(started.get("unit")))
            and started == settlement_record(receipt, "authority-start.json")
            and started == settlement_record(receipt, "runtime-cleaned.json")
            and not os.path.lexists(receipt / "cleanup-incomplete.json")
            and not os.path.lexists(runtime_path(started["unit"])))


def settled_outcome(record):
    if (record and record.get("settled") is True
            and re.fullmatch(r"b5-g02-[a-f0-9]{8}\.service", str(record.get("unit")))
            and re.fullmatch(r"[a-f0-9]{32}", str(record.get("invocation_id")))
            and all(type(record.get(key)) is int and record[key] == 0
                    for key in ("reservations", "reserved_kib", "open_runs"))):
        return record
    return None


def settled_desk_outcome(receipt, started):
    outcome = settled_outcome(settlement_record(receipt, "authority-outcome.json"))
    if outcome is None:
        return recovered_desk_outcome(receipt, started)
    binding = {"unit": outcome["unit"], "invocation_id": outcome["invocation_id"]}
    if (started != {"unit": outcome["unit"]}
            or started != settlement_record(receipt, "authority-start.json")
            or binding != settlement_record(receipt, "authority-serving.json")):
        return None
    empty = settlement_record(receipt, "admission-desks-empty.json")
    if (empty is not None and type(empty.get("populated")) is int
            and empty == {**binding, "populated": 0}):
        return outcome
    return None


def recovered_desk_outcome(receipt, started):
    """Accept settlement proved by a recovery that adopted the original authority.

    The original serving binding and its unsettled outcome stay as written. The
    recovery invocation must bind that exact original, prove the delegated desk
    scope empty, and publish zero reservations and zero open runs. The returned
    outcome names the adopted (original) invocation, which the admission claim holds.
    """
    original = settlement_record(receipt, "authority-outcome.json")
    serving = settlement_record(receipt, "authority-serving.json")
    start = settlement_record(receipt, RECOVERY_START)
    if (not isinstance(original, dict) or original.get("settled") is not False or not isinstance(serving, dict)
            or set(serving) != {"unit", "invocation_id"} or not isinstance(start, dict)):
        return None
    unit, adopted = serving["unit"], serving["invocation_id"]
    if (not re.fullmatch(r"b5-g02-[a-f0-9]{8}\.service", str(unit))
            or not re.fullmatch(r"[a-f0-9]{32}", str(adopted))
            or (original.get("unit"), original.get("invocation_id")) != (unit, adopted)
            or started != {"unit": unit} or started != settlement_record(receipt, "authority-start.json")
            or (start.get("unit"), start.get("adopts_invocation_id")) != (unit, adopted)):
        return None
    rserving = settlement_record(receipt, "recovery-serving.json")
    if not isinstance(rserving, dict) or set(rserving) != {"unit", "invocation_id", "adopts_invocation_id"}:
        return None
    invocation = rserving["invocation_id"]
    if (rserving["unit"] != unit or rserving["adopts_invocation_id"] != adopted or invocation == adopted
            or not re.fullmatch(r"[a-f0-9]{32}", str(invocation))):
        return None
    outcome = settled_outcome(settlement_record(receipt, "recovery-outcome.json"))
    if (outcome is None or (outcome["unit"], outcome["invocation_id"]) != (unit, invocation)
            or outcome.get("adopts_invocation_id") != adopted):
        return None
    empty = settlement_record(receipt, "recovery-desks-empty.json")
    if (empty is None or type(empty.get("populated")) is not int
            or empty != {"unit": unit, "invocation_id": invocation, "populated": 0}):
        return None
    return {**outcome, "invocation_id": adopted, "recovery_invocation_id": invocation, "recovered": True}


def exported_settlement(receipt, outcome):
    if outcome is None:
        return False
    if outcome.get("recovered") is True:
        record = settlement_record(receipt, "recovery-settled.json")
        return (record is not None and type(record.get("reservations")) is int
                and record == {"unit": outcome["unit"], "invocation_id": outcome["recovery_invocation_id"],
                               "adopts_invocation_id": outcome["invocation_id"],
                               "reservations": outcome["reservations"]})
    record = settlement_record(receipt, "authority-settled.json")
    return (record is not None and type(record.get("reservations")) is int
            and all(record.get(key) == outcome[key] for key in ("unit", "invocation_id", "reservations")))


def status(path):
    try:
        receipt = Path(path).resolve(strict=True)
    except OSError:
        raise Refusal("G02_RECOVERY_UNBOUND", "The path does not identify a private cycle receipt.")
    if receipt.parent != stack_root(REPO) / "receipts" or not re.fullmatch(r"g02-[a-z0-9_]{8}", receipt.name):
        raise Refusal("G02_RECOVERY_UNBOUND", "The path does not identify a private cycle receipt.")
    facts = terminal_refusal(receipt) or {}
    outcome = settlement_record(receipt, "authority-outcome.json")
    started = settlement_record(receipt, "authority-start.json")
    cleaned = verified_runtime_cleanup(receipt, started)
    if (before_serving(receipt) is not None
            and (cleaned or not any(os.path.lexists(receipt / name) for name in (
                "authority-start.json", "runtime-cleaned.json", "cleanup-incomplete.json")))):
        emit("settlement_status", receipts=str(receipt), settled=True, custody="none", evidence=False,
             reason="The receipt records a preflight refusal before desk admission.")
        return 0
    settled = settled_desk_outcome(receipt, started) if cleaned else None
    if settled is not None:
        extra = ({"recovered": True, "recovery_invocation_id": settled["recovery_invocation_id"]}
                 if settled.get("recovered") else {})
        emit("settlement_status", receipts=str(receipt), settled=True, unit=settled["unit"],
             invocation_id=settled["invocation_id"], reservations=settled["reservations"],
             open_runs=settled["open_runs"], evidence=exported_settlement(receipt, settled), **extra, **facts)
        return 0
    if started and re.fullmatch(r"b5-g02-[a-f0-9]{8}\.service", str(started.get("unit"))):
        runtime = runtime_path(started["unit"])
        if os.path.lexists(runtime):
            facts.update(custody="retained", runtime=str(runtime))
    export = settlement_record(receipt, "export-refusal.json") or {}
    cause = ((refusal_facts(export) or {}).get("lane_code") or facts.get("lane_code")
             or (outcome or {}).get("cause_code"))
    if cause:
        facts["cause_code"] = cause
    note = "The private receipt does not yet prove custody settlement and runtime cleanup."
    document = refusal_document(Refusal("G02_AUTHORITY_UNSETTLED", note, receipts=str(receipt),
                                        settled=False, **facts), [])
    if outcome is not None:
        document.update({key: outcome[key] for key in ("unit", "invocation_id", "reservations",
                                                       "reserved_kib", "open_runs") if key in outcome})
    print(json.dumps(document, sort_keys=True), file=sys.stderr)
    return 1


RECOVERY_START = "recovery-start.json"
# The launcher runs without the driver's import path; the driver's FRONT and WHAT.
DESK_LEDGER_OWNER = ("MAIN", "SCALER-B5")


def bound_receipt(path):
    """Resolve a private cycle receipt path, or refuse before reading any receipt."""
    try:
        receipt = Path(path).resolve(strict=True)
    except OSError:
        raise Refusal("G02_RECOVERY_UNBOUND", "The path does not identify a private cycle receipt.") from None
    if receipt.parent != stack_root(REPO) / "receipts" or not re.fullmatch(r"g02-[a-z0-9_]{8}", receipt.name):
        raise Refusal("G02_RECOVERY_UNBOUND", "The path does not identify a private cycle receipt.")
    return receipt


def inconsistent(reason, receipt, **facts):
    return Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", reason, receipts=str(receipt), **facts)


def private_directory(path):
    info = path.lstat()
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700


def ledger_rows_of(path, limit=1_048_576):
    """Return the bounded, locked rows of one lane ledger, or None when it is not readable whole."""
    try:
        with path.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH)
            data = stream.read(limit + 1)
    except OSError:
        return None
    if len(data) > limit or (data and not data.endswith(b"\n")):
        return None
    try:
        rows = [json.loads(line) for line in data.splitlines()]
    except (ValueError, RecursionError):
        return None
    return rows if all(isinstance(row, dict) for row in rows) else None


def lane_recovery_evidence(receipt, lane, unit, adopted):
    """Bind one lane's outstanding run to its own attempt, ledger and original authority."""
    FRONT, WHAT = DESK_LEDGER_OWNER

    directory = receipt / lane
    ledger = directory / "LIVE_LINES.jsonl"
    owner = settlement_record(directory, "owner.json")
    rows = ledger_rows_of(ledger)
    pending = ledger_open_runs(ledger)
    if owner is None or rows is None or pending is None:
        raise inconsistent("The lane owner or ledger cannot be read whole.", receipt, lane=lane)
    host = unit.removesuffix(".service")
    ready = [row for row in rows if row.get("front") == "Tools" and row.get("event") == "READY"]
    if (not ready or ready[0].get("unit") != host or ready[0].get("invocation_id") != adopted
            or owner.get("live_lines") != str(ledger) or owner.get("host_id") != host
            or owner.get("journal_root") != str(directory / "journal")):
        raise inconsistent("The lane ledger or owner is not bound to the adopted authority.", receipt, lane=lane)
    runs = {}
    for front, what, run_id in pending:
        if (front, what) != (FRONT, WHAT) or not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{32}", run_id):
            raise inconsistent("The lane ledger holds an open run this receipt does not own.", receipt, lane=lane)
        attempt = directory / "journal" / f"desk-{run_id}"
        header = settlement_record(attempt, "attempt.json")
        info = ledger.stat()
        if (header is None or header.get("run") != run_id
                or header.get("tools_invocation_id") not in (None, adopted)
                or header.get("ledger") != {"device": str(info.st_dev), "inode": str(info.st_ino), "path": str(ledger)}):
            raise inconsistent("The open run's attempt does not bind this ledger and authority.", receipt,
                               lane=lane, run=run_id)
        runs[run_id] = lane
    if len(runs) > 1:
        raise inconsistent("A lane holds more than one open run.", receipt, lane=lane)
    started = {row.get("run") for row in rows if row.get("event") == "START"}
    return runs, started


def recovery_evidence(receipt):
    """Prove the receipt is an unsettled, served, stopped authority this recovery may adopt."""
    started = settlement_record(receipt, "authority-start.json")
    serving = settlement_record(receipt, "authority-serving.json")
    original = settlement_record(receipt, "authority-outcome.json")
    if (not isinstance(started, dict) or set(started) != {"unit"}
            or not re.fullmatch(r"b5-g02-[a-f0-9]{8}\.service", str(started.get("unit")))):
        raise inconsistent("The receipt has no authority start binding.", receipt)
    unit = started["unit"]
    if (not isinstance(serving, dict) or set(serving) != {"unit", "invocation_id"} or serving["unit"] != unit
            or not re.fullmatch(r"[a-f0-9]{32}", str(serving["invocation_id"]))):
        raise inconsistent("The receipt has no served authority binding.", receipt, unit=unit)
    adopted = serving["invocation_id"]
    if (not isinstance(original, dict) or original.get("settled") is not False
            or (original.get("unit"), original.get("invocation_id")) != (unit, adopted)):
        raise inconsistent("The authority outcome is not an unsettled record of the served invocation.",
                           receipt, unit=unit)
    for name in ("preflight-refusal.json", "runtime-cleaned.json", "cleanup-incomplete.json", "authority-settled.json"):
        if os.path.lexists(receipt / name):
            raise inconsistent("The receipt already records a closure this recovery cannot adopt.", receipt,
                               unit=unit, record=name)
    runtime = runtime_path(unit)
    try:
        config = settlement_record(runtime, "tools-config.json")
        retained = (private_directory(runtime)
                    and all(private_directory(runtime / name) for name in ("authority", "evidence", "rt"))
                    and config is not None and config.get("host_id") == unit.removesuffix(".service")
                    and config.get("ledger_root") == str(runtime / "authority")
                    and config.get("socket_path") == str(runtime / "tools.sock")
                    and config.get("cutover_path") == str(runtime / "cutover.json")
                    and config.get("cutover_sha256") == sha(runtime / "cutover.json")
                    and os.path.lexists(runtime / "authority/fcbootl.sqlite3"))
    except (OSError, Refusal):
        retained = False
    if not retained:
        raise inconsistent("The retained authority runtime is missing or not owner-controlled.", receipt,
                           unit=unit, runtime=str(runtime))
    claim = admission_claim(receipt.parent / ".g02-admission/active.json")
    if claim != {"unit": unit, "invocation_id": adopted, "receipt": receipt.name}:
        raise inconsistent("The admission claim does not name this receipt's served authority.", receipt, unit=unit)
    lanes, runs, starts = [], {}, {}
    for lane in LANES:
        if os.path.lexists(receipt / lane):
            lanes.append(lane)
            lane_runs, starts[lane] = lane_recovery_evidence(receipt, lane, unit, adopted)
            runs.update(lane_runs)
    if not lanes:
        raise inconsistent("The served receipt has no lane to settle.", receipt, unit=unit)
    terminal = terminal_refusal(receipt)
    if (terminal and terminal.get("run") and terminal["run"] not in runs
            and terminal["run"] not in starts.get(terminal["lane"], set())):
        raise inconsistent("The terminal refusal names a run its lane never started.", receipt, unit=unit)
    count = original.get("open_runs")
    if type(count) is int and count > len(runs):
        raise inconsistent("The ledgers hold fewer open runs than the authority recorded.", receipt, unit=unit)
    binding = {"unit": unit, "adopts_invocation_id": adopted, "lanes": lanes,
               "runs": {run_id: lane for run_id, lane in sorted(runs.items())}}
    prior = settlement_record(receipt, RECOVERY_START)
    if os.path.lexists(receipt / RECOVERY_START):
        # A repeated recovery adopts the same runs; any it already closed stay closed.
        if (not isinstance(prior, dict) or {key: prior.get(key) for key in ("unit", "adopts_invocation_id", "lanes")}
                != {key: binding[key] for key in ("unit", "adopts_invocation_id", "lanes")}
                or not isinstance(prior.get("runs"), dict) or not set(binding["runs"]) <= set(prior["runs"])
                or any(run_id not in starts.get(lane, set()) for run_id, lane in prior["runs"].items())):
            raise inconsistent("A previous recovery adopted different evidence.", receipt, unit=unit)
        return prior
    return binding


def recover(path):
    """Restart a stopped authority on its own durable state and settle its runs once.

    Idempotent: a receipt whose settlement is already proved starts nothing and
    only releases the admission claim it still holds. Missing or inconsistent
    evidence refuses before any unit starts.
    """
    receipt = bound_receipt(path)
    stack = stack_root(REPO)
    with locked_directory(receipt):
        started = settlement_record(receipt, "authority-start.json")
        outcome = settled_desk_outcome(receipt, started) if isinstance(started, dict) else None
        done = outcome is not None and exported_settlement(receipt, outcome)
        if not done:
            evidence = recovery_evidence(receipt)
            if not os.path.lexists(receipt / RECOVERY_START):
                write(receipt / RECOVERY_START, (json.dumps(evidence, sort_keys=True) + "\n").encode())
    unit = started["unit"]
    runtime = runtime_path(unit)
    binding = {"unit": unit}
    if not done:
        quiescent_unit(unit)
        capacity()
        log = receipt / "recovery-stack.log"
        if not os.path.lexists(log):
            write(log, b"")
        emit("g02_recovery", receipts=str(receipt), unit=unit,
             adopts_invocation_id=evidence["adopts_invocation_id"], runs=evidence["runs"])
        try:
            rc = transient(unit, stack, receipt, runtime, "recover", [unit, *evidence["lanes"]], log=log)
        except Refusal as error:
            rc = error.code
        emit("recovery_exit", rc=rc)
    with locked_directory(receipt):
        outcome = settled_desk_outcome(receipt, binding)
        proved = outcome is not None and exported_settlement(receipt, outcome)
        cleaned = verified_runtime_cleanup(receipt, binding)
        if proved and not cleaned and wait_for_quiescent_unit(unit):
            cleaned = clean_runtime(receipt, runtime, binding)
        if not (proved and cleaned):
            raise Refusal("G02_AUTHORITY_UNSETTLED",
                          "The recovered authority could not prove settlement and complete its cleanup.",
                          receipts=str(receipt), settled=False,
                          custody="retained" if os.path.lexists(runtime) else "unproved", unit=unit)
    # The claim is released only by the same closure rule a later candidate applies.
    release_claim(receipt.parent, receipt, binding)
    claim = admission_claim(receipt.parent / ".g02-admission/active.json")
    emit("admission_claim", released=not (claim and claim.get("receipt") == receipt.name),
         holder=claim.get("receipt") if claim else None)
    return status(str(receipt))


def recovery_authority(stack, receipt, runtime, unit, lanes, trace):
    trace.stage = "lock_recovery_receipt"
    with locked_directory(receipt):
        binding = settlement_record(receipt, RECOVERY_START)
        if (not isinstance(binding, dict) or binding.get("unit") != unit or binding.get("lanes") != lanes
                or not isinstance(binding.get("runs"), dict)):
            raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", "The recovery start does not bind this unit.")
        return recovery_cycle(stack, receipt, runtime, unit, lanes, binding, trace)


def recovery_cycle(stack, receipt, runtime, unit, lanes, binding, trace):
    adopted = binding["adopts_invocation_id"]
    trace.stage = "verify_tools_archive"
    # The extracted copy is not trusted across the stop: extract the pinned archive again.
    shutil.rmtree(runtime / "tools-export")
    tools_export(stack / "tools-8a00cea.tar", runtime)
    trace.stage = "load_pinned_tools"
    enrollment = memory_enrollment()
    if read_bounded(runtime / PREFLIGHT.name) != preflight_for(unit, enrollment["profile_sha256"]):
        raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", "The retained private preflight differs from its pin.")
    sys.path[:0] = pythonpath(stack, runtime).split(os.pathsep)
    importlib.invalidate_caches()
    from tools import vp_fc_transport as transport
    from tools import vp_fc_wire as wire
    from tools.vp_fc_custody import HostDeskFence, host_pid_visibility
    from b5_desk_preflight import active_invocation, check_tools, DESK_PROFILE_SHA256

    if wire.repo_revision() != TOOLS_REVISION:
        raise Refusal("TOOLS_NEXT_PIN_MISMATCH", "The running private Tools revision differs from its pin.")
    trace.stage = "verify_recovery_invocation"
    invocation = os.environ.get("INVOCATION_ID")
    require_invocation(unit, invocation, active_invocation)
    if invocation == adopted:
        raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", "The recovery runs under the adopted invocation.")

    def record(name, value):
        write(receipt / name, wire.canonical(value) + b"\n", replace=True)

    trace.stage = "adopt_delegated_custody"
    desks = delegated_desks(unit)
    ledger_root, evidence, work = (runtime / name for name in ("authority", "evidence", "rt"))
    fences = ledger_root / "desk-fences"
    if not all(private_directory(path) for path in (ledger_root, evidence, work, fences)):
        raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", "The retained authority state is not owner-controlled.")
    fence = scoped_desk_fence(HostDeskFence, fences, desks, work)
    trace.stage = "verify_custody_visibility"
    require_host_custody(fence, host_pid_visibility, runtime, receipt, record="recovery-custody-visibility.json")
    trace.stage = "verify_enrolled_profile"
    endpoint, guardian, profile = runtime / "tools.sock", receipt / "guardian.json", receipt / "profile.json"
    profile_doc = wire.decode(read_bounded(profile))
    reservation = memory_reservation(enrollment)
    if (wire.digest(profile_doc) != DESK_PROFILE_SHA256
            or profile_doc["resources"]["memory_max_bytes"] != reservation):
        raise Refusal("DESK_PROFILE_UNQUALIFIED", "The private profile differs from its measured enrollment.")
    guardian_hash = profile_doc["guardian_policy_sha256"]
    guardian_doc = wire.decode(read_bounded(guardian))
    if wire.digest(guardian_doc) != guardian_hash or guardian_doc["memory_max"] != reservation:
        raise Refusal("DESK_GUARDIAN_POLICY_MISMATCH", "The private guardian differs from its measured enrollment.")
    trace.stage = "adopt_tools_configuration"
    config_path, provider = runtime / "tools-config.json", runtime / "desk-provider.py"
    config = wire.decode(read_bounded(config_path))
    expected = {"socket_path": str(endpoint), "ledger_root": str(ledger_root), "host_id": unit.removesuffix(".service"),
                "evidence_root": str(evidence), "cgroup_root": str(desks), "runtime_root": str(work),
                "floor_bytes": FLOOR, "cutover_path": str(runtime / "cutover.json"),
                "cutover_sha256": sha(runtime / "cutover.json")}
    profile_config = config.get("profiles", {}).get(DESK_PROFILE_SHA256, {})
    if ({key: config.get(key) for key in expected} != expected
            or profile_config.get("guardian_path") != str(guardian)
            or profile_config.get("guardian_sha256") != guardian_hash
            or profile_config.get("outer_scope_cap_bytes") != reservation):
        raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", "The retained Tools configuration differs from the receipt.")
    signer_public = read_bounded(receipt / "tools-signer.pub.pem")
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key
    signer = load_pem_private_key(read_bounded(ledger_root / transport.LOCAL_SIGNER_FILE), None)
    if signer.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo) != signer_public:
        raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", "The retained Tools signer differs from the receipt.")
    for lane in lanes:
        owner = wire.decode(read_bounded(receipt / lane / "owner.json"))
        if (owner.get("socket_path") != str(endpoint) or owner.get("adapter", {}).get("sha256") != sha(provider)
                or owner.get("tools_signer", {}).get("key_path") != str(receipt / "tools-signer.pub.pem")):
            raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT", "A lane owner does not bind the retained authority.")
    trace.stage = "verify_admission_claim"
    claims = receipt.parent / ".g02-admission"
    with locked_directory(claims, busy_code="G02_ADMISSION_ACCOUNTING_UNPROVED"):
        if admission_claim(claims / "active.json") != {"unit": unit, "invocation_id": adopted,
                                                       "receipt": receipt.name}:
            raise Refusal("G02_RECOVERY_EVIDENCE_INCONSISTENT",
                          "The admission claim no longer names this receipt's authority.")
    reconcile_incumbent(endpoint)
    capacity()
    os.environ["MV_RAM_ADMISSION_DIR"] = str(ledger_root / "ram-admission")
    trace.stage = "recheck_admission"
    require_invocation(unit, invocation, active_invocation)
    trace.stage = "start_adopted_tools_server"
    with transport.configured_server(config_path, desk_fence=fence) as server:
        trace.stage = "verify_tools_readiness"
        server.timeout = 0.2
        identity = server.admission.identity()
        if (identity["revision"] != TOOLS_REVISION
                or not all(identity[key] for key in ("ready", "desk_enabled", "desk_launch_enabled"))):
            raise Refusal("TOOLS_NEXT_NOT_READY", "The adopted private Tools authority is not ready.")
        require_invocation(unit, invocation, active_invocation)
        record("recovery-serving.json", {"unit": unit, "invocation_id": invocation, "adopts_invocation_id": adopted})
        emit("tools_recovered", unit=unit, invocation_id=invocation, adopts_invocation_id=adopted)
        stopping, dispatch_failed = threading.Event(), threading.Event()

        def serve():
            try:
                while not stopping.is_set():
                    server.handle_request()
            except Exception as error:
                dispatch_failed.set()
                FailureTrace(receipt, "recover", "serve_tools_requests").report(error, lanes)

        def charges():
            with server.admission.store.transaction() as (db, *_):
                return server.admission.store.charges(db)

        ready = {"front": "Tools", "what": "fcbootl-next", "event": "READY", "socket": str(endpoint),
                 "unit": config["host_id"], "revision": TOOLS_REVISION, "invocation_id": invocation,
                 "desk": True, "profiles": [DESK_PROFILE_SHA256]}
        thread = threading.Thread(target=serve)
        thread.start()
        closed = {}
        try:
            for lane in lanes:
                directory = receipt / lane
                ledger = directory / "LIVE_LINES.jsonl"
                if ledger_open_runs(ledger) == set():
                    continue
                trace.stage = f"publish_{lane}_recovered_ready"
                # The adopted authority publishes its own READY, as every serving authority does.
                with ledger.open("ab") as stream:
                    fcntl.flock(stream, fcntl.LOCK_EX)
                    stream.write(wire.canonical(ready) + b"\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                problem = check_tools(ledger, endpoint)
                if problem:
                    raise Refusal(*problem)
                trace.stage = f"settle_{lane}_adopted_run"
                worker = f"{config['host_id']}-{lane}-recover.service"
                log = directory / "recovery-scope.log"
                if not os.path.lexists(log):
                    write(log, b"")
                rc = transient(worker, stack, receipt, runtime, "settle", [unit, lane], log=log)
                closed[lane] = rc == 0 and ledger_open_runs(ledger) == set()
                emit("recovery_lane", lane=lane, rc=rc, closed=closed[lane])
        finally:
            stopping.set()
            thread.join(timeout=15)
        if thread.is_alive():
            raise Refusal("G02_RUNTIME_TIMEOUT", "The adopted Tools server did not stop in time.")
        if dispatch_failed.is_set():
            raise Refusal("G02_PRIVATE_RUNTIME_REFUSED", "The adopted Tools request loop failed.")
        trace.stage = "verify_recovered_settlement"
        reserved_kib, reservations, units = charges()
        open_runs = 0
        for lane in lanes:
            pending = ledger_open_runs(receipt / lane / "LIVE_LINES.jsonl")
            open_runs = None if pending is None or open_runs is None else open_runs + len(pending)
        scope = desks.stat(follow_symlinks=False)
        empty = ((scope.st_dev, scope.st_ino) == fence.observer.identity
                 and cgroup_events(desks)[b"populated"] == b"0")
        settled = (empty and open_runs == 0 and units == 0
                   and all(type(value) is int and value == 0 for value in (reserved_kib, reservations)))
        if empty:
            record("recovery-desks-empty.json", {"unit": unit, "invocation_id": invocation, "populated": 0})
        record("recovery-outcome.json", {
            "unit": unit, "invocation_id": invocation, "adopts_invocation_id": adopted, "settled": settled,
            "reservations": reservations, "reserved_kib": reserved_kib, "open_runs": open_runs,
            "runs": binding["runs"]})
        emit("recovery_residual", reservations=reservations, reserved_kib=reserved_kib, units=units,
             open_runs=open_runs, settled=settled)
        if not settled:
            return 1
        trace.stage = "export_settlement_evidence"
        target = receipt / "evidence"
        if not os.path.lexists(target):
            export_evidence(evidence, target)
        record("recovery-settled.json", {"unit": unit, "invocation_id": invocation, "adopts_invocation_id": adopted,
                                         "reservations": reservations})
        return 0


def recovery_settle(receipt, lane, trace):
    """Run inside the lane's private unit: settle its adopted run through the emitted same-run commands."""
    trace.stage = "settle_adopted_run"
    settle_lane(receipt / lane, dict(os.environ), intent="recovery-settlement-intent.json",
                outcome="recovery-settlement.json")
    return 0


def main():
    os.umask(0o077)
    def interrupted(*_):
        raise Refusal("G02_RUNTIME_INTERRUPTED", "The owned private runtime was interrupted.")

    signal.signal(signal.SIGTERM, interrupted)
    internal = sys.argv[1:2] in (["authority"], ["core"], ["recover"], ["settle"])
    lanes = []
    trace = None
    try:
        if internal:
            if len(sys.argv[1:]) < 5:
                raise Refusal("G02_ATTACHMENT_INCOMPLETE",
                              "The internal action requires a unit and at least one lane.")
            action, stack, receipt, unit, *lanes = sys.argv[1:]
            stack, receipt = Path(stack), Path(receipt)
            if not re.fullmatch(r"b5-g02-[a-f0-9]{8}\.service", unit):
                raise Refusal("G02_ATTACHMENT_INCOMPLETE", "Invalid private unit identity.")
            if (any(lane not in LANES for lane in lanes) or len(set(lanes)) != len(lanes)
                    or (action in ("core", "settle") and len(lanes) != 1)):
                raise Refusal("G02_ATTACHMENT_INCOMPLETE", "Invalid private lane.")
            if (stack != stack_root(REPO) or receipt.parent != stack / "receipts"
                    or not re.fullmatch(r"g02-[a-z0-9_]{8}", receipt.name)):
                raise Refusal("G02_RECOVERY_UNBOUND", "The path does not identify a private cycle receipt.")
            trace = FailureTrace(receipt, action, "read_runtime_attachment",
                                 lane=lanes[0] if action in ("core", "settle") else None)
            runtime = Path(os.environ["G02_RUNTIME_ROOT"])
            if action == "authority":
                return authority(stack, receipt, runtime, unit, lanes, trace)
            if action == "recover":
                return recovery_authority(stack, receipt, runtime, unit, lanes, trace)
            if action == "settle":
                return recovery_settle(receipt, lanes[0], trace)
            return core_lane(stack, receipt, runtime, unit, lanes[0], trace)
        if len(sys.argv) == 3 and sys.argv[1] == "--status":
            return status(sys.argv[2])
        if len(sys.argv) == 3 and sys.argv[1] == "--recover":
            return recover(sys.argv[2])
        computer_use = sys.argv[1:2] == ["--cu-vm"]
        selected = sys.argv[2:] if computer_use else sys.argv[1:]
        if not (1 <= len(selected) <= len(LANES)) or len(set(selected)) != len(selected) or any(
                lane not in LANES for lane in selected):
            raise Refusal("G02_ATTACHMENT_INCOMPLETE", "Select one or both distinct private lanes: cli and mcp.")
        lanes = selected
        return launch(lanes, computer_use=True) if computer_use else launch(lanes)
    except Exception as error:
        code = "G02_PRIVATE_RUNTIME_REFUSED"
        reason = "The private runtime could not complete its evidence check."
        if trace is None:
            document = refusal_document(boundary_refusal(error, code, reason), lanes)
        else:
            document = trace.persist(trace.describe(error, code, reason), lanes)
    print(json.dumps(document, sort_keys=True), file=sys.stderr, flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
