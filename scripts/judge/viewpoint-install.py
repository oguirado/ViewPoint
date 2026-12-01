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


def require_quiet(prefix):
    """Witness process ownership without stopping any process."""
    root = str(prefix)
    with os.scandir(Path("/proc")) as processes:
        for entry in processes:
            if not entry.name.isdecimal() or int(entry.name) == os.getpid():
                continue
            process = Path(entry.path)
            if not live_team_process(process):
                continue
            for field in ("exe", "cwd"):
                try:
                    path = os.readlink(process / field).removesuffix(" (deleted)")
                except OSError as error:
                    if not live_team_process(process):
                        break
                    raise Refusal("PROCESS_CHECK_INCONCLUSIVE",
                                  f"Cannot inspect process {process.name} {field} for {prefix}",
                                  "when the process is inspectable or has exited") from error
                if path == root or path.startswith(root + "/"):
                    raise Refusal("RESIDUAL_SERVICE",
                                  f"Process {process.name} still uses {prefix}",
                                  "after the process exits")


def exchange(first, second):
    # Linux renameat2(RENAME_EXCHANGE) commits a reinstall in one operation.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    if rename(-100, os.fsencode(first), -100, os.fsencode(second), 2) != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number))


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
                publish(prefix, stage / "payload", command, installed)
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
        os.rename(payload, prefix)
        return

    original = prefix.stat()
    move = os.rename if command == "uninstall" else exchange
    guard = payload.parent / PUBLICATION_GUARD
    # Arm cleanup protection before the original can move into staging.
    guard.touch(mode=0o600, exist_ok=False)
    try:
        move(prefix, payload)
        require_quiet(payload.parent)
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


def lifecycle(command, prefix, archive, bundle, machine):
    if prefix.name in {"", ".", ".."} or any(
        os.path.lexists(path / ".git") for path in (prefix, *prefix.parents)
    ):
        raise Refusal("UNOWNED_PREFIX", "Choose a directory outside any Git checkout")
    if command == "install":
        prefix.parent.mkdir(parents=True, exist_ok=True)
    elif not prefix.parent.exists():
        if command == "uninstall":
            return "UNINSTALLED"
        raise Refusal("NOT_INSTALLED", f"No installation at {prefix}")
    stage = prefix.with_name(f".{prefix.name}.viewpoint-stage")
    lock = os.open(prefix.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refusal("INSTALL_BUSY", f"Another operation holds {prefix.parent}",
                          "after the other operation finishes") from error
        installed = os.path.lexists(prefix)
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
import json
import os
import platform
import shlex
import subprocess
import sys
import tempfile

archive, *args = sys.argv[1:]
retry = shlex.join([*sys.orig_argv[:4], "", *args])

def refuse():
    print(json.dumps({
        "ok": False, "code": "RECOVERY_BOOTSTRAP_FAILED",
        "reason": "The selected archive did not supply a working native installer result",
        "retry_after": "when VIEWPOINT_ARCHIVE points to a verified native release archive",
        "next_command": retry,
    }))
    sys.exit(1)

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
        return ("retry_after" in status and
                all(isinstance(status.get(key), str) and status[key]
                    for key in ("code", "reason", "next_command")))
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
arch = {"x86_64": "x64", "aarch64": "arm64"}.get(platform.machine())
if not archive or not arch or not args:
    refuse()
member = f"MetaViewer-linux-{arch}/viewpoint-install.py"
# [TARGET, unit decision] Match the G01 bootstrap size cap.
limit = 64 * 1024
try:
    with subprocess.Popen(["tar", "--force-local", "-xOf", archive, "--", member],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as tar:
        with tar.stdout as stream:
            installer = stream.read(limit + 1)
        status = tar.wait()
except OSError:
    refuse()
if status or len(installer) > limit or not installer.strip():
    refuse()
operation = args[0]
child_args = [*args, archive] if operation == "install" else args
try:
    with tempfile.TemporaryFile() as response:
        result = subprocess.run([sys.executable, "-I", "-", *child_args], input=installer,
                                stdout=response, stderr=subprocess.DEVNULL)
        response.seek(0)
        output = response.read(limit + 1)
except OSError:
    refuse()
if not valid_result(result.returncode, operation, output):
    refuse()
sys.stdout.buffer.write(output)
sys.exit(result.returncode)
"""


def recovery(error, args, host):
    archive = shlex.quote(str(args.archive.absolute())) if args and args.archive else None
    source = archive
    archive_env = '"${VIEWPOINT_ARCHIVE:?provide the verified native release archive}"'
    prefix = shlex.quote(str(args.prefix.absolute())) if args else None
    command = args.command if args else None
    retry_after = error.retry_after
    if (error.code in {"NOT_INSTALLED", "INCOMPLETE_INSTALL", "ARCHIVE_REQUIRED"} or
            command == "install" and error.code in {
                "ARCHIVE_LIMIT", "INVALID_ARCHIVE", "INVALID_MANIFEST", "MANIFEST_LIMIT",
                "MANIFEST_MISMATCH", "MISSING_ASSET", "WRONG_ARCHITECTURE",
            }):
        command = "install"
        archive = archive_env
        retry_after = "when VIEWPOINT_ARCHIVE is a verified release archive for the target host"
    if error.code in {"UNOWNED_PREFIX", "INSTALL_STATE_UNCERTAIN"} and command == "install":
        prefix = '"${VIEWPOINT_PREFIX:?provide an unused prefix outside a Git checkout}"'
        retry_after = "when VIEWPOINT_PREFIX is an unused location outside a Git checkout"
    elif error.code in {"UNOWNED_PREFIX", "INSTALL_STATE_UNCERTAIN"}:
        retry_after = "when the original prefix and staging ownership can be verified"
    if error.code == "INSTALL_IO":
        retry_after = "when the path and filesystem error in reason are resolved"
    if error.code == "UNEXPECTED_ARCHIVE":
        archive = None

    guard = ""
    if error.code == "ROOT_FORBIDDEN":
        guard = 'test "$(id -u)" -ne 0 && '
        retry_after = "when run by the unprivileged installation owner"
    if host is None:
        guard += 'test "$(uname -s)" = Linux && case "$(uname -m)" in x86_64|aarch64) true;; *) false;; esac && '
        retry_after = "when run on native Linux x64 or ARM64 with the matching release archive"

    entry = shlex.join(["python3", "-I", str(Path(sys.argv[0]).absolute())])
    if sys.argv[0] == "-":
        if archive or source or not args or host is None:
            bootstrap = shlex.join(["python3", "-I", "-c", RECOVERY_BOOTSTRAP])
            source = shlex.quote("") if archive == archive_env or source is None else source
            entry = f"{bootstrap} {source}"
            archive = None
        else:
            member = f"MetaViewer-linux-{host[0]}/viewpoint-install.py"
            entry = shlex.join(["python3", "-I", str(args.prefix.absolute() / member)])
    retry = f"{command} --prefix {prefix}" if command else "--help"
    if archive and command == "install":
        retry += f" {archive}"
    return retry_after, f"{guard}{entry} {retry}"


def main():
    parser = InstallerArguments(
        description=__doc__,
        epilog="Run the archive's viewpoint-install.py with the native release tarball. "
               "Use the same prefix for doctor and uninstall.",
    )
    parser.add_argument("command", choices=("install", "doctor", "uninstall"))
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--prefix", type=Path, default=Path.home() / ".local/opt/viewpoint")
    args = None
    host = ARCHES.get(platform.machine()) if sys.platform == "linux" else None
    signal.signal(signal.SIGTERM, interrupted)
    try:
        args = parser.parse_intermixed_args()
        if args.command == "install" and not args.archive:
            raise Refusal("ARCHIVE_REQUIRED", "install requires a release archive")
        if args.command != "install" and args.archive:
            raise Refusal("UNEXPECTED_ARCHIVE", "doctor and uninstall take only a prefix")
        prefix = args.prefix.absolute()
        archive = args.archive.absolute() if args.archive else None
        prefix = prefix.parent.resolve() / prefix.name
        if host is None:
            raise Refusal("WRONG_ARCHITECTURE", "The installer requires native Linux x64 or ARM64")
        if os.geteuid() == 0:
            raise Refusal("ROOT_FORBIDDEN", "Run this installer as your unprivileged user")
        arch, machine = host
        code = lifecycle(args.command, prefix, archive, f"MetaViewer-linux-{arch}", machine)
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
