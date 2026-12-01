#!/usr/bin/env python3
"""Install, verify or remove a native ViewPoint release as the current user."""

import argparse
from contextlib import contextmanager
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import signal
import stat
import sys
import tarfile


ARCHES = {"x86_64": ("x64", 62), "aarch64": ("arm64", 183)}
ARCHIVE_ROOTS = {f"MetaViewer-linux-{arch}{suffix}"
                 for arch, _ in ARCHES.values() for suffix in ("", ".sha256")}
BINARIES = ("metaviewer", "resources/bin/metaviewer-core", "resources/bin/mv-daemon-adapter")
REQUIRED = {*BINARIES, "resources/app.asar", "viewpoint-install.py",
            "licenses/metaviewer/LICENSE", "licenses/metaviewer/NOTICE-EVALUATION.md"}
MANIFEST_LINE = re.compile(r"([0-9a-f]{64}) ([ *])(.+)")
LEGACY_STAGING_MARKER = "viewpoint-install/v1\n"
STAGING_MARKER = "viewpoint-install/v2\n"
PRESERVE_MARKER = "viewpoint-install/rollback-failed\n"
PUBLICATION_GUARD = "publication-pending"
PYTHON_PACKAGE = Path("resources/operator/agents/metaviewer_agents")
PYTHON_LEASE = "installation-lease.json"
# [TARGET, unit decision] Bound retained metadata and each parser read.
MAX_MEMBERS = 4096
MAX_PATH_BYTES = 1024
MAX_PATH_DEPTH = 16
MAX_MANIFEST_LINE = 67 + MAX_PATH_BYTES


class Refusal(Exception):
    def __init__(self, code, reason, retry_after=None):
        super().__init__(reason)
        self.code = code
        self.retry_after = retry_after


class ReleaseTarInfo(tarfile.TarInfo):
    def _proc_member(self, source):
        # The release builder writes GNU tar. Check extensions before tarfile
        # can allocate their payloads or follow a chain of extension headers.
        if self.type == tarfile.GNUTYPE_LONGNAME:
            if not 0 < self.size <= MAX_PATH_BYTES + 2 or getattr(source, "_release_longname", False):
                raise Refusal("ARCHIVE_LIMIT", "Package has an oversized or nested GNU long name")
            source._release_longname = True
            try:
                return super()._proc_member(source)
            finally:
                source._release_longname = False
        if (self.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE) or
                self.size < 0 or (self.type == tarfile.DIRTYPE and self.size != 0)):
            raise Refusal("INVALID_ARCHIVE", f"Unsupported package header for {self.name!r}")
        return super()._proc_member(source)


def safe_parts(name, invalid="INVALID_ARCHIVE", limit="ARCHIVE_LIMIT"):
    if len(os.fsencode(name)) > MAX_PATH_BYTES:
        raise Refusal(limit, "Package path exceeds the byte limit")
    components = name.split("/")
    if len(components) > MAX_PATH_DEPTH:
        raise Refusal(limit, "Package path exceeds the depth limit")
    if any(part in {"", ".", "..", ".git"} for part in components) or any(
        char in name for char in "\\\r\n\x00"
    ):
        raise Refusal(invalid, f"Unsafe package path {name!r}")
    return components


def extract(archive, target, bundle):
    manifest = f"{bundle}.sha256"
    seen = set()
    try:
        with tarfile.open(archive, "r|gz", tarinfo=ReleaseTarInfo) as source:
            for count, member in enumerate(source, 1):
                if count > MAX_MEMBERS:
                    raise Refusal("ARCHIVE_LIMIT", "Package has too many tar members")
                parts = safe_parts(member.name)
                root = parts[0]
                if root in ARCHIVE_ROOTS and root not in (bundle, manifest):
                    raise Refusal("WRONG_ARCHITECTURE", f"Expected {bundle}, found {root}")
                is_file = member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not member.sparse
                is_directory = member.type == tarfile.DIRTYPE
                if (member.name in seen or
                    not ((root == bundle and (len(parts) > 1 or is_directory)) or
                         (parts == [manifest] and is_file)) or
                    not (is_file or is_directory)):
                    raise Refusal("INVALID_ARCHIVE", f"Unexpected package member {member.name!r}")
                if root == manifest and member.size > MAX_MEMBERS * MAX_MANIFEST_LINE:
                    raise Refusal("MANIFEST_LIMIT", "Package manifest exceeds its byte limit")
                seen.add(member.name)
                path = target.joinpath(*parts)
                if is_directory:
                    path.mkdir(parents=True, exist_ok=True)
                    continue
                mode = member.mode & 0o7777
                if mode not in (0o644, 0o755):
                    raise Refusal("INVALID_ARCHIVE", f"Unsupported package mode for {member.name!r}")
                path.parent.mkdir(parents=True, exist_ok=True)
                with source.extractfile(member) as incoming, path.open("xb") as output:
                    shutil.copyfileobj(incoming, output)
                path.chmod(mode)
    except FileNotFoundError as error:
        raise Refusal("MISSING_ASSET", f"Archive {archive} is unavailable") from error
    except (tarfile.TarError, EOFError, FileExistsError, NotADirectoryError) as error:
        raise Refusal("INVALID_ARCHIVE", str(error)) from error


def manifest_entries(path):
    expected = {}
    try:
        with path.open("rb") as stream:
            while line := stream.readline(MAX_MANIFEST_LINE + 1):
                if len(line) > MAX_MANIFEST_LINE or len(expected) == MAX_MEMBERS:
                    raise Refusal("MANIFEST_LIMIT", "Package manifest exceeds its line or entry limit")
                match = MANIFEST_LINE.fullmatch(line.decode("utf-8").removesuffix("\n"))
                if match is None:
                    raise Refusal("INVALID_MANIFEST", "Invalid package manifest record")
                digest, marker, name = match.groups()
                safe_parts(name, "INVALID_MANIFEST", "MANIFEST_LIMIT")
                if name in expected:
                    raise Refusal("INVALID_MANIFEST", f"Duplicate package manifest entry {name!r}")
                expected[name] = (digest, 0o755 if marker == "*" else 0o644)
    except UnicodeError as error:
        raise Refusal("INVALID_MANIFEST", "Package manifest is not UTF-8") from error
    if missing := REQUIRED - expected.keys():
        raise Refusal("MISSING_ASSET", f"Manifest omits {', '.join(sorted(missing))}")
    return expected


def owned_directory(path):
    if path.is_symlink():
        return False
    metadata = path.stat()
    return (stat.S_ISDIR(metadata.st_mode) and metadata.st_uid == os.geteuid() and
            stat.S_IMODE(metadata.st_mode) == 0o700)


def has_unexpected_entries(root, names):
    with os.scandir(root) as entries:
        return any(entry.name not in names for entry in entries)


def inventory(root, directories):
    with os.scandir(root) as entries:
        for entry in entries:
            path = Path(entry.path)
            if path in directories and entry.is_dir(follow_symlinks=False):
                yield from inventory(path, directories)
            else:
                yield path


def verify(root, bundle, machine, *, contents=True):
    manifest = root / f"{bundle}.sha256"
    payload = root / bundle
    if (not owned_directory(root) or payload.is_symlink() or manifest.is_symlink() or
         has_unexpected_entries(root, {bundle, manifest.name})):
        raise Refusal("UNOWNED_PREFIX", f"Unexpected files or permissions in {root}")
    if not (payload.is_dir() and manifest.is_file()):
        raise Refusal("MISSING_ASSET", "Bundle directory or manifest is missing")
    expected = manifest_entries(manifest)
    directories = {payload / parent for name in expected for parent in Path(name).parents}
    actual = set()
    for path in inventory(payload, directories):
        relative = path.relative_to(payload).as_posix()
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or relative not in expected:
            raise Refusal("UNOWNED_PREFIX", f"Unexpected installed entry {relative!r}")
        actual.add(relative)
        if contents:
            checksum, mode = expected[relative]
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if metadata.st_mode & 0o7777 != mode or checksum != digest:
                raise Refusal("MANIFEST_MISMATCH", f"Bytes or mode differ for {relative!r}")
    if contents:
        if missing := expected.keys() - actual:
            raise Refusal("MISSING_ASSET", f"Package omits {', '.join(sorted(missing))}")
        for name in BINARIES:
            with (payload / name).open("rb") as binary:
                header = binary.read(20)
            if (expected[name][1] != 0o755 or header[:7] != b"\x7fELF\x02\x01\x01" or
                header[16:18] not in (b"\x02\x00", b"\x03\x00") or
                header[18:20] != machine.to_bytes(2, "little")):
                raise Refusal("WRONG_ARCHITECTURE", f"{name} does not match {bundle}")


def live_team_process(process):
    try:
        with (process / "status").open() as stream:
            fields = dict(line.split(":", 1) for line in stream if ":" in line)
    except (FileNotFoundError, ProcessLookupError):
        if not process.exists():
            return False
        raise Refusal("PROCESS_CHECK_INCONCLUSIVE", f"Missing process {process.name} status",
                      "when the process is inspectable or has exited")
    except OSError as error:
        raise Refusal("PROCESS_CHECK_INCONCLUSIVE", f"Cannot read process {process.name} status",
                      "when the process is inspectable or has exited") from error
    try:
        return (str(os.geteuid()) in fields["Uid"].split() and
                fields.get("Kthread", "").strip() != "1" and
                not (fields["State"].split()[0] in {"Z", "X"} and fields["Threads"].strip() == "1"))
    except (KeyError, IndexError) as error:
        raise Refusal("PROCESS_CHECK_INCONCLUSIVE", f"Incomplete process {process.name} status",
                      "when the process is inspectable or has exited") from error


def uses_path(path, root):
    return path == root or path.startswith(root + "/")


def process_fields(process, field):
    # [TARGET] Bound the procfs read and refuse mutation on an incomplete witness.
    limit = 2 << 20
    with (process / field).open("rb") as stream:
        data = stream.read(limit + 1)
    if field == "environ" and not data:
        return []
    if len(data) > limit or not data.endswith(b"\0"):
        raise OSError(f"Incomplete {field} witness")
    return [os.fsdecode(value) for value in data[:-1].split(b"\0")]


def python_uses_prefix(process, cwd, roots, legacy_roots):
    argv = iter(process_fields(process, "cmdline")[1:])
    mode = None
    use_environment = True
    argument = ""
    for arg in argv:
        if arg == "--":
            path = next(argv, "")
            break
        match = re.fullmatch(r"-([bBdEhiIOPqRsSuvVx]*)([cm])(.*)", arg)
        if arg == "-" or match:
            flags, mode, value = match.groups() if match else ("", "-", "")
            use_environment &= not any(flag in flags for flag in "EI")
            argument = (value or next(argv, "")) if mode in {"c", "m"} else ""
            break
        if re.fullmatch(r"-[bBdEhiIOPqRsSuvVx]+", arg):
            use_environment &= not any(flag in arg for flag in "EI")
        if arg in {"-W", "-X", "--check-hash-based-pycs"}:
            next(argv, None)
        elif not arg.startswith("-"):
            path = arg
            break
    else:
        mode = "-"  # No script argument leaves Python reading stdin.

    def under_root(path, roots):
        absolute = os.path.normpath(os.path.join(cwd, path))
        resolved = os.path.realpath(absolute)
        return any(uses_path(absolute, root) or uses_path(resolved, root) for root in roots)

    if mode is None and path and under_root(path, roots):
        return True
    if not legacy_roots or mode == "c" and argument == RECOVERY_BOOTSTRAP:
        return False
    if use_environment:
        for value in process_fields(process, "environ"):
            if value.startswith("PYTHONPATH="):
                paths = value.removeprefix("PYTHONPATH=").split(os.pathsep)
                if any(under_root(path, legacy_roots) for path in paths):
                    if mode == "m" and argument.partition(".")[0] == PYTHON_PACKAGE.name:
                        return True
                    raise OSError("External Python entry point can import the legacy installation")
    if mode is not None:
        # A module, command or stdin entry point can import through runtime search paths.
        raise OSError("Legacy Python ownership is inconclusive")
    return False


def python_package(assembly):
    host = ARCHES.get(platform.machine())
    if host:
        return assembly / f"MetaViewer-linux-{host[0]}" / PYTHON_PACKAGE
    return assembly / PYTHON_PACKAGE


@contextmanager
def hold_python_lease(assembly):
    lease_path = python_package(assembly) / PYTHON_LEASE
    try:
        lease = os.open(lease_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        yield  # Assets built before the lease use the process inspection below.
        return
    try:
        if not stat.S_ISREG(os.fstat(lease).st_mode):
            raise Refusal("PROCESS_CHECK_INCONCLUSIVE", f"Invalid Python lease at {assembly}")
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refusal("RESIDUAL_SERVICE", f"A Python process still uses {assembly}",
                          "after the process exits") from error
        yield
    finally:
        os.close(lease)


def require_quiet(prefix, *, previous_prefix=None):
    """Witness process ownership without stopping any process."""
    root = str(prefix)
    with hold_python_lease(prefix):
        pass
    roots = (root, str(previous_prefix)) if previous_prefix else (root,)
    legacy_roots = ()
    for assembly in (prefix, prefix / "payload"):
        package = python_package(assembly)
        if package.is_dir() and not os.path.lexists(package / PYTHON_LEASE):
            legacy_roots = roots
            break
    with os.scandir(Path("/proc")) as processes:
        for entry in processes:
            if not entry.name.isdecimal() or int(entry.name) == os.getpid():
                continue
            process = Path(entry.path)
            if not live_team_process(process):
                continue
            try:
                exe, cwd = (os.readlink(process / field).removesuffix(" (deleted)")
                            for field in ("exe", "cwd"))
                active = uses_path(exe, root) or uses_path(cwd, root)
                if not active and re.fullmatch(r"python(?:[0-9]+(?:\.[0-9]+)*t?)?",
                                                Path(exe).name):
                    active = python_uses_prefix(process, cwd, roots, legacy_roots)
            except OSError as error:
                if not live_team_process(process):
                    continue
                raise Refusal("PROCESS_CHECK_INCONCLUSIVE",
                              f"Cannot inspect process {process.name} for {prefix}",
                              "when the process is inspectable or has exited") from error
            if active:
                raise Refusal("RESIDUAL_SERVICE",
                              f"Process {process.name} still uses {prefix}",
                              "after the process exits")


def rename_at2(first, second, flags):
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    if rename(-100, os.fsencode(first), -100, os.fsencode(second), flags) != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number))


def exchange(first, second):
    rename_at2(first, second, 2)  # RENAME_EXCHANGE


def clear_stage(stage):
    if not os.path.lexists(stage):
        return
    marker = stage / "owner"
    if not owned_directory(stage):
        raise Refusal("UNOWNED_PREFIX", f"Refusing to remove unrecognized staging state {stage}")
    if (marker.is_symlink() or not marker.is_file() or
            has_unexpected_entries(stage, {"owner", "payload", PUBLICATION_GUARD})):
        raise Refusal("UNOWNED_PREFIX", f"Refusing to remove unrecognized staging state {stage}")
    with marker.open("rb") as stream:
        owner = stream.read(len(PRESERVE_MARKER) + 1).decode("ascii", errors="replace")
    payload = stage / "payload"
    # A legacy payload may already contain an original moved without a guard.
    if (owner == PRESERVE_MARKER or os.path.lexists(stage / PUBLICATION_GUARD) or
            (owner == LEGACY_STAGING_MARKER and os.path.lexists(payload))):
        raise Refusal("INSTALL_STATE_UNCERTAIN", f"Preserved installation at {stage}")
    if owner not in {STAGING_MARKER, LEGACY_STAGING_MARKER}:
        raise Refusal("UNOWNED_PREFIX", f"Refusing to remove unrecognized staging state {stage}")
    require_quiet(stage)
    if os.path.lexists(payload):
        if not owned_directory(payload):
            raise Refusal("UNOWNED_PREFIX", f"Refusing to remove unrecognized staging payload {payload}")
        with hold_python_lease(payload):
            shutil.rmtree(payload)
    marker.unlink()
    stage.rmdir()


@contextmanager
def finish_without_interrupt():
    signals = (signal.SIGINT, signal.SIGTERM)
    handlers = [signal.getsignal(sig) for sig in signals]
    try:
        for sig in signals:
            signal.signal(sig, signal.SIG_IGN)
        yield
    finally:
        for sig, handler in zip(signals, handlers):
            signal.signal(sig, handler)


@contextmanager
def staging(stage, prefix, command, installed):
    stage.mkdir(mode=0o700)
    marker = stage / "owner"
    try:
        with marker.open("x", encoding="ascii") as stream:
            stream.write(STAGING_MARKER)
    except BaseException:
        with finish_without_interrupt():
            require_quiet(stage)
            marker.unlink(missing_ok=True)
            stage.rmdir()
        raise
    try:
        yield stage / "payload"
    except BaseException:
        with finish_without_interrupt():
            clear_stage(stage)
        raise
    else:
        with finish_without_interrupt():
            try:
                payload = stage / "payload"
                with hold_python_lease(prefix if installed else payload):
                    publish(prefix, payload, command, installed)
            except BaseException as error:
                if not isinstance(error, Refusal) or error.code != "INSTALL_STATE_UNCERTAIN":
                    clear_stage(stage)
                raise
            try:
                clear_stage(stage)
            except (OSError, Refusal) as error:
                raise Refusal("INSTALL_CLEANUP_PENDING", f"Change committed at {prefix}: {error}",
                              getattr(error, "retry_after", None) or
                              "when staging can be safely cleared") from error


def publish(prefix, payload, command, installed):
    if not installed:
        require_quiet(payload.parent)
        try:
            rename_at2(payload, prefix, 1)  # RENAME_NOREPLACE
        except FileExistsError as error:
            raise Refusal("FRESH_PREFIX_REQUIRED", f"Destination {prefix} is occupied") from error
        return

    original = prefix.stat()
    move = os.rename if command == "uninstall" else exchange
    guard = payload.parent / PUBLICATION_GUARD
    # Arm cleanup protection before the original can move into staging.
    guard.touch(mode=0o600, exist_ok=False)
    try:
        move(prefix, payload)
        require_quiet(payload.parent, previous_prefix=prefix)
    except BaseException:
        try:
            if payload.exists() and os.path.samestat(payload.stat(), original):
                move(payload, prefix)
            if not os.path.samestat(prefix.stat(), original):
                raise OSError("the original installation is missing from the prefix")
            guard.unlink()
        except OSError as error:
            raise Refusal("INSTALL_STATE_UNCERTAIN", f"Cannot restore {prefix}: {error}") from error
        raise
    try:
        guard.unlink()
    except OSError as error:
        raise Refusal("INSTALL_STATE_UNCERTAIN", f"Cannot finalize publication at {prefix}: {error}") from error


def stage_path(prefix):
    return prefix.with_name(f".{prefix.name}.viewpoint-stage")


def require_distinct_destination(prefix, stage, original):
    try:
        names = {original, original.resolve()}
        protected = names | {stage_path(path) for path in names if path.name}
        protected |= {path.resolve() for path in protected}
    except RuntimeError as error:
        raise Refusal("FRESH_PREFIX_REQUIRED", "Cannot resolve the original installation or staging") from error
    for path in (prefix, stage):
        for reserved in protected:
            if path.is_relative_to(reserved) or reserved.is_relative_to(path):
                raise Refusal("FRESH_PREFIX_REQUIRED", "Recovery destination overlaps the original installation")


def lifecycle(command, prefix, archive, bundle, machine, *, fresh_from=None):
    if prefix.name in {"", ".", ".."} or any(
        os.path.lexists(path / ".git") for path in (prefix, *prefix.parents)
    ):
        raise Refusal("UNOWNED_PREFIX", "Choose a directory outside any Git checkout")
    stage = stage_path(prefix)
    if fresh_from is not None:
        # A nested override must be refused before creating its parents.
        require_distinct_destination(prefix, stage, fresh_from)
    if command == "install":
        prefix.parent.mkdir(parents=True, exist_ok=True)
    elif not prefix.parent.exists():
        if command == "uninstall":
            return "UNINSTALLED"
        raise Refusal("NOT_INSTALLED", f"No installation at {prefix}")
    lock = os.open(prefix.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refusal("INSTALL_BUSY", f"Another operation holds {prefix.parent}",
                          "after the other operation finishes") from error
        installed = os.path.lexists(prefix)
        if fresh_from is not None:
            require_distinct_destination(prefix, stage, fresh_from)
            if installed or os.path.lexists(stage):
                raise Refusal("FRESH_PREFIX_REQUIRED", f"Recovery destination or staging is occupied at {prefix}")
        if command == "doctor":
            if not installed:
                raise Refusal("NOT_INSTALLED", f"No installation at {prefix}")
            if os.path.lexists(stage):
                raise Refusal("INCOMPLETE_INSTALL", "A previous operation left staging state")
            verify(prefix, bundle, machine)
            return "VERIFIED"
        with finish_without_interrupt():
            clear_stage(stage)
        if installed:
            require_quiet(prefix)
            verify(prefix, bundle, machine, contents=False)
        elif command == "uninstall":
            return "UNINSTALLED"
        with staging(stage, prefix, command, installed) as payload:
            if command == "install":
                payload.mkdir(mode=0o700)
                extract(archive, payload, bundle)
                verify(payload, bundle, machine)
                if installed:
                    require_quiet(prefix)
        if command == "uninstall":
            return "UNINSTALLED"
        return "REINSTALLED" if installed else "INSTALLED"
    finally:
        os.close(lock)


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


class InstallerArguments(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("INVALID_ARGUMENTS", message)


RECOVERY_BOOTSTRAP = """\
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shlex
import stat
import subprocess
import sys
import tempfile

archive, alternate, *args = sys.argv[1:]
retry = shlex.join([*sys.orig_argv[:4], "", alternate, *args])

def refuse(reason, retry_after="when VIEWPOINT_ARCHIVE and VIEWPOINT_ARCHIVE_SHA256 identify a trusted native release"):
    print(json.dumps({
        "ok": False, "code": "RECOVERY_BOOTSTRAP_FAILED",
        "reason": reason,
        "retry_after": retry_after,
        "next_command": retry,
    }))
    sys.exit(1)

def execute_installer(installer, args, inherited=()):
    with tempfile.TemporaryFile() as response:
        result = subprocess.run([sys.executable, "-I", "-", *args], input=installer,
                                stdout=response, stderr=subprocess.DEVNULL, pass_fds=inherited)
        response.seek(0)
        return result.returncode, response.read(limit + 1)

def archive_member(snapshot, name, maximum):
    with subprocess.Popen(["/usr/bin/tar", "--force-local", "-xOf", snapshot, "--", name],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as tar:
        with tar.stdout as stream:
            data = stream.read(maximum + 1)
        if tar.wait() or len(data) > maximum or not data:
            refuse("The verified archive did not supply a bounded " + name)
    return data

def stage_path(path):
    return path.with_name(f".{path.name}.viewpoint-stage")

def disjoint(path, protected):
    return all(not path.is_relative_to(item) and not item.is_relative_to(path)
               for item in protected)

def fresh_recovery(snapshot, installer, alternate):
    original = Path(alternate)
    named = original.parent.resolve() / original.name
    protected = {named, named.resolve()}
    protected |= {stage_path(path) for path in protected if path.name}
    protected |= {path.resolve() for path in protected}
    parents = [(Path.home() / directory).resolve()
               for directory in (".local/opt", ".local/share/viewpoint-recovery")]
    override = os.environ.get("VIEWPOINT_PREFIX")
    destination = None
    if override:
        override = Path(override)
        destination = override.parent.resolve() / override.name
        if (not destination.name or not disjoint(destination, protected)
                or not disjoint(stage_path(destination), protected)):
            # Let the installer issue its standard typed refusal for an unsafe override.
            return execute_installer(installer, ["install", "--prefix", str(destination),
                                                 "--fresh-from", alternate, str(snapshot)])

    states = [parent / ".viewpoint-recovery-state" for parent in parents]
    state = next((path for path in states if disjoint(path, protected)
                  and (destination is None or disjoint(path, {destination, stage_path(destination)}))), None)
    if state is None:
        refuse("No disjoint location for the recovery reservation",
               "when the user's local data directories provide a disjoint reservation location")
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        metadata = os.fstat(lock)
        if metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
            refuse("Recovery reservation directory must be private",
                   "when the reservation directory is owned by the current user and private")
        fcntl.flock(lock, fcntl.LOCK_EX)
        slot = hashlib.sha256(os.fsencode(alternate)).hexdigest()
        key = hashlib.sha256(os.fsencode(str(destination) if destination else "")).hexdigest()
        record = state / f"{expected}-{slot}-{key}"
        if os.path.lexists(record):
            fd = os.open(record, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                details = os.fstat(stream.fileno())
                owned = (stat.S_ISREG(details.st_mode) and details.st_uid == os.geteuid()
                         and stat.S_IMODE(details.st_mode) == 0o600)
                raw = stream.read(limit + 1) if owned else b""
            if not raw or len(raw) > limit:
                refuse("Invalid recovery reservation", "when the reservation can be verified")
            reserved = Path(os.fsdecode(raw))
            if (not reserved.is_absolute() or reserved == reserved.parent
                    or reserved.parent.resolve() != reserved.parent
                    or not disjoint(reserved, protected | {state})
                    or not disjoint(stage_path(reserved), protected | {state})
                    or destination is not None and reserved != destination):
                refuse("Recovery reservation no longer identifies a disjoint destination",
                       "when the reserved destination is disjoint again")
            destination = reserved
            if os.path.lexists(destination):
                original_entry = destination.lstat()
                if not stat.S_ISDIR(original_entry.st_mode):
                    refuse("Recovery destination changed after reservation",
                           "when the reserved installation can be verified")
                name = f"MetaViewer-linux-{arch}.sha256"
                # [TARGET] The release's bounded manifest fits within 5 MiB.
                maximum = 5 << 20
                manifest = archive_member(snapshot, name, maximum)
                fd = os.open(destination / name, os.O_RDONLY | os.O_CLOEXEC
                             | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream:
                    if (not stat.S_ISREG(os.fstat(stream.fileno()).st_mode)
                            or stream.read(maximum + 1) != manifest):
                        refuse("Recovery destination no longer contains the pinned release",
                               "when the reserved installation matches the pinned release")
                rc, output = execute_installer(installer, ["doctor", "--prefix", str(destination)], (lock,))
                if (not valid_result(rc, "doctor", output) or rc
                        or not os.path.samestat(original_entry, destination.lstat())):
                    refuse("The reserved recovery installation could not be verified",
                           "when the reserved installation is stable and verifies")
                status = json.loads(output)
                status["code"] = "INSTALLED"
                return 0, json.dumps(status).encode() + b"\\n"
            if os.path.lexists(stage_path(destination)):
                refuse("Recovery staging remains at the reserved destination",
                       "when the previous recovery finishes or its staging can be verified")
        else:
            if destination is None:
                label = f"viewpoint-recovery-{expected[:16]}-{slot[:16]}"
                for parent in parents:
                    for name in (label, f"{label}-{secrets.token_hex(8)}"):
                        candidate = parent / name
                        if all(not os.path.lexists(path) and disjoint(path, protected | {state})
                               for path in (candidate, stage_path(candidate))):
                            destination = candidate
                            break
                    if destination:
                        break
            if not destination:
                refuse("No disjoint unused installation destination under the user's local data directories",
                       "when a disjoint unused installation destination is available")
            if not any(os.path.lexists(path) for path in (destination, stage_path(destination))):
                # Reserve the destination before publication so even a lost child reply can be replayed.
                with tempfile.NamedTemporaryFile(dir=state) as temporary:
                    temporary.write(os.fsencode(destination))
                    temporary.flush()
                    os.fsync(temporary.fileno())
                    os.link(temporary.name, record, follow_symlinks=False)
                    os.fsync(lock)
        return execute_installer(installer, ["install", "--prefix", str(destination),
                                             "--fresh-from", alternate, str(snapshot)], (lock,))
    finally:
        os.close(lock)

def valid_result(result, operation, output):
    if len(output) > limit:
        return False
    if operation == "--help":
        return result == 0 and output.startswith(b"usage: ")
    try:
        status = json.loads(output)
    except (ValueError, RecursionError):
        return False
    if not isinstance(status, dict):
        return False
    if result == 1 and status.get("ok") is False:
        return all(isinstance(status.get(key), str) and status[key]
                   for key in ("code", "reason", "retry_after", "next_command"))
    outcomes = {
        "install": ("INSTALLED", "REINSTALLED"),
        "doctor": ("VERIFIED",),
        "uninstall": ("UNINSTALLED",),
    }
    return (result == 0 and status.get("ok") is True and
            status.get("code") in outcomes.get(operation, ()) and
            status.get("architecture") == arch and
            isinstance(status.get("prefix"), str) and bool(status["prefix"]))

archive = archive or os.environ.get("VIEWPOINT_ARCHIVE")
expected = os.environ.get("VIEWPOINT_ARCHIVE_SHA256", "")
arch = {"x86_64": "x64", "aarch64": "arm64"}.get(platform.machine())
if not archive or not arch or not args or not re.fullmatch("[0-9a-f]{64}", expected):
    refuse("Recovery requires a native release archive and its trusted SHA-256")
member = f"MetaViewer-linux-{arch}/viewpoint-install.py"
# [TARGET, unit decision] Match the G01 bootstrap size cap.
limit = 64 * 1024
operation = args[0]
try:
    with tempfile.TemporaryDirectory(prefix="viewpoint-recovery-") as directory:
        snapshot = Path(directory) / f"metaviewer-linux-{arch}.tar.gz"
        digest = hashlib.sha256()
        # [TARGET, unit decision] Bound the private snapshot to 1 GiB.
        remaining = 1 << 30
        fd = os.open(archive, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source, snapshot.open("xb") as verified:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                refuse("Recovery archive is not a regular file")
            while chunk := source.read(1 << 20):
                remaining -= len(chunk)
                if remaining < 0:
                    refuse("Recovery archive exceeds the snapshot limit")
                digest.update(chunk)
                verified.write(chunk)
        if digest.hexdigest() != expected:
            refuse("Recovery archive SHA-256 differs from the trusted digest")
        installer = archive_member(snapshot, member, limit)
        if alternate and operation == "install":
            status, output = fresh_recovery(snapshot, installer, alternate)
        else:
            child_args = [*args, str(snapshot)] if operation == "install" else args
            status, output = execute_installer(installer, child_args)
except (OSError, RuntimeError, ValueError):
    refuse("Recovery could not read the archive or execute its verified installer")
if not valid_result(status, operation, output):
    refuse("The verified archive did not supply a working native installer result")
sys.stdout.buffer.write(output)
sys.exit(status)
"""


PREFIX_DIAGNOSTIC = """\
import json
import os
from pathlib import Path
import stat
import sys

def kind(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "uninspectable"
    if stat.S_ISLNK(mode):
        return "symlink"
    return "directory" if stat.S_ISDIR(mode) else "other"

prefix = Path(sys.argv[1])
stage = prefix.with_name(f".{prefix.name}.viewpoint-stage") if prefix.name else None
print(json.dumps({
    "ok": True, "code": "PREFIX_INSPECTED", "prefix": str(prefix),
    "prefix_type": kind(prefix), "stage_type": kind(stage) if stage else "unavailable",
    "publication_pending": bool(stage and kind(stage) == "directory"
                                 and os.path.lexists(stage / "publication-pending")),
}))
"""


def recovery(error, args, host):
    archive = str(args.archive.absolute()) if args and args.archive else ""
    prefix = args.prefix.absolute() if args else None
    command = args.command if args else None
    retry_after = error.retry_after or "after resolving the condition described in reason"
    alternate = str(args.fresh_from) if args and args.fresh_from else ""
    if (error.code in {"NOT_INSTALLED", "ARCHIVE_REQUIRED"} or
            command == "install" and error.code in {
                "ARCHIVE_LIMIT", "INVALID_ARCHIVE", "INVALID_MANIFEST", "MANIFEST_LIMIT",
                "MANIFEST_MISMATCH", "MISSING_ASSET", "WRONG_ARCHITECTURE",
            }):
        command = "install"
        archive = ""
        retry_after = "when VIEWPOINT_ARCHIVE and VIEWPOINT_ARCHIVE_SHA256 identify a trusted native release"
    if command == "doctor" and error.code in {"MANIFEST_MISMATCH", "INVALID_MANIFEST",
                                               "MANIFEST_LIMIT", "MISSING_ASSET", "WRONG_ARCHITECTURE"}:
        command = "install"
        alternate = str(prefix)
        retry_after = "when the trusted native release archive and its SHA-256 are available for a fresh prefix"
    if error.code in {"UNOWNED_PREFIX", "INSTALL_STATE_UNCERTAIN"} and command == "install":
        alternate = alternate or str(prefix)
        retry_after = "when the trusted native release archive and its SHA-256 are available for a fresh prefix"
    elif error.code in {"UNOWNED_PREFIX", "INSTALL_STATE_UNCERTAIN", "INCOMPLETE_INSTALL"}:
        retry_after = "when the original prefix and staging ownership can be verified"
        return retry_after, shlex.join(["python3", "-I", "-c", PREFIX_DIAGNOSTIC, str(prefix)])
    if error.code == "FRESH_PREFIX_REQUIRED":
        alternate = alternate or str(prefix)
        retry_after = "when a disjoint unused destination can be selected automatically"
    if error.code == "INSTALL_IO":
        retry_after = "when the path and filesystem error in reason are resolved"
    guard = ""
    if error.code == "ROOT_FORBIDDEN":
        guard = 'test "$(id -u)" -ne 0 && '
        retry_after = "when run by the unprivileged installation owner"
    if host is None:
        guard += 'test "$(uname -s)" = Linux && case "$(uname -m)" in x86_64|aarch64) true;; *) false;; esac && '
        retry_after = "when run on native Linux x64 or ARM64 with the matching release archive"

    # A verified bootstrap child initially sees the private snapshot, which is
    # removed after it exits. Subsequent refusals must use the release input again.
    source = archive if command == "install" and sys.argv[0] != "-" and not alternate else ""
    if command != "install":
        alternate = ""
    original = alternate or str(prefix)
    retry = [command, "--prefix", original] if command else ["--help"]
    entry = ["python3", "-I", "-c", RECOVERY_BOOTSTRAP, source, alternate, *retry]
    if error.code == "FRESH_PREFIX_REQUIRED":
        entry[:0] = ["/usr/bin/env", "-u", "VIEWPOINT_PREFIX"]
    return retry_after, guard + shlex.join(entry)


def main():
    parser = InstallerArguments(
        description=__doc__,
        epilog="Run the archive's viewpoint-install.py with the native release tarball. "
               "Use the same prefix for doctor and uninstall.",
    )
    parser.add_argument("command", choices=("install", "doctor", "uninstall"))
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--prefix", type=Path, default=Path.home() / ".local/opt/viewpoint")
    parser.add_argument("--fresh-from", type=Path, help=argparse.SUPPRESS)
    args = None
    host = ARCHES.get(platform.machine()) if sys.platform == "linux" else None
    signal.signal(signal.SIGTERM, interrupted)
    try:
        args = parser.parse_intermixed_args()
        if args.command == "install" and not args.archive:
            raise Refusal("ARCHIVE_REQUIRED", "install requires a release archive")
        if args.command != "install" and args.archive:
            raise Refusal("UNEXPECTED_ARCHIVE", "doctor and uninstall take only a prefix")
        if args.command != "install" and args.fresh_from is not None:
            raise Refusal("INVALID_ARGUMENTS", "Fresh recovery requires an install operation")
        prefix = args.prefix.absolute()
        archive = args.archive.absolute() if args.archive else None
        prefix = prefix.parent.resolve() / prefix.name
        if host is None:
            raise Refusal("WRONG_ARCHITECTURE", "The installer requires native Linux x64 or ARM64")
        if os.geteuid() == 0:
            raise Refusal("ROOT_FORBIDDEN", "Run this installer as your unprivileged user")
        arch, machine = host
        fresh_from = (args.fresh_from.parent.resolve() / args.fresh_from.name
                      if args.fresh_from is not None else None)
        code = lifecycle(args.command, prefix, archive, f"MetaViewer-linux-{arch}", machine,
                         fresh_from=fresh_from)
    except (Refusal, KeyboardInterrupt, OSError, UnicodeError) as error:
        if isinstance(error, KeyboardInterrupt):
            error = Refusal("INSTALL_INTERRUPTED", "Installation operation was interrupted",
                            "after interruption")
        if not isinstance(error, Refusal):
            error = Refusal("INSTALL_IO", str(error))
        retry_after, next_command = recovery(error, args, host)
        print(json.dumps({"ok": False, "code": error.code, "reason": str(error),
                          "retry_after": retry_after, "next_command": next_command}))
        return 1
    print(json.dumps({"ok": True, "code": code, "prefix": str(prefix), "architecture": arch}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
