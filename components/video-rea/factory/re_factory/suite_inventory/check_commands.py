# SPDX-License-Identifier: AGPL-3.0-only
"""Build the active command stream from the owner receipt universe.

Every owner under ``components/video-rea/**/UNIT_RESULT.json`` contributes the
top-level ``tests_cmd`` of its receipt. The universe is the union of the Git
index and the untracked, not-ignored files, both read with ``-z`` and with Git's
default pathspec, so a receipt is visible before it is staged. The receipt of
this checker must be in that universe.

Enumerating requires the repository top level. Below it Git rewrites the
pathspec against the prefix, so a subdirectory holding its own matching tree
could report a partial inventory that reads exactly like a complete one.

Each owner is validated before any de-duplication: one invalid owner refuses the
whole stream, so no partial inventory can be staged. A valid stream is the
sorted unique set of commands, each terminated by exactly one NUL byte, and it
is compared byte for byte with the frozen ``cmds.bin`` before dispatch.

Staging writes the stream to a sibling created exclusively for this call and
replaces the destination with it. ``destination.tmp`` is never opened, written
or removed, because another owner may hold that name; a failed stage removes
only the sibling this call created, and only while the name still holds the
inode that call created.

Staging assumes this unit owns the destination directory for the duration of a
stage. A writer that swaps a staging name between the last identity check and
``os.replace``, or between the ``lstat`` and the ``unlink`` that removes a
failed sibling, is not excluded: kinds, modes and descriptors defeat symlinks
and substitutions seen at a check, not a writer racing a check.

This module never executes a command. ``--dispatch`` refuses with
LIVE_EXECUTION_PARKED because the frozen combined-tree receipt, the host
qualification and the exact-operation retention that a live run needs are
AUSENTE.
"""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


SCHEMA = "rea.suite.active_commands/v1"
# Git's default pathspec: ``*`` crosses ``/``, so every depth is one level and
# ``components/video-rea/UNIT_RESULT.json`` itself cannot match.
PATHSPEC = "components/video-rea/**/UNIT_RESULT.json"
PREFIX = "systemd-run "
SELF_RECEIPT = "components/video-rea/factory/re_factory/suite_inventory/UNIT_RESULT.json"
# Owner pin for this checker's own receipt: staging cannot precede it.
SELF_TESTS_CMD = (
    "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0"
    " -- bash -ec 'd=components/video-rea/factory/re_factory/suite_inventory;"
    ' python3 -B -m unittest discover -s "$d" -p test_check_commands.py'
    ' && python3 -B "$d/check_commands.py"\''
)
GIT_TIMEOUT_S = 120
# Ambient overrides would change the enumerated universe or the pathspec glob.
SCRUBBED_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_LITERAL_PATHSPECS",
    "GIT_GLOB_PATHSPECS",
    "GIT_NOGLOB_PATHSPECS",
    "GIT_ICASE_PATHSPECS",
)


class Refused(Exception):
    """A refusal carries the reason code and the evidence behind it."""

    def __init__(self, code, detail):
        super().__init__(code)
        self.code = code
        self.detail = detail


class _DuplicateKey(ValueError):
    """A receipt that repeats a JSON member has no single owner command."""


class _NonJsonConstant(ValueError):
    """``NaN``, ``Infinity`` and ``-Infinity`` are not JSON values."""


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise _DuplicateKey("repeated JSON member")
    return result


def _reject_constant(name):
    raise _NonJsonConstant(name)


def _git(root, arguments):
    """Run git at root with the ambient repository overrides removed."""
    environment = {key: value for key, value in os.environ.items()
                   if key not in SCRUBBED_ENV}
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *arguments],
            capture_output=True, timeout=GIT_TIMEOUT_S, check=False, env=environment)
    except subprocess.TimeoutExpired:
        raise Refused("GIT_FAILED", "git timed out after %d s" % GIT_TIMEOUT_S)
    except OSError as exc:
        raise Refused("GIT_UNAVAILABLE", str(exc)[:160])
    if done.returncode != 0:
        detail = done.stderr.decode("utf-8", "replace").strip()[:200]
        raise Refused("GIT_FAILED", "git rc=%d: %s" % (done.returncode, detail))
    return done.stdout


def _decode_path(chunk):
    """Decode one NUL field of ``git ls-files -z`` into a repository path."""
    try:
        path = chunk.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("NON_CANONICAL_PATH", "receipt path is not UTF-8")
    control = [index for index, byte in enumerate(chunk) if byte < 0x20 or byte == 0x7f]
    if (not path or path.startswith("/") or path.startswith("./") or "\\" in path
            or control or ".." in path.split("/")):
        raise Refused("NON_CANONICAL_PATH", "receipt path %r is not canonical" % path[:120])
    return path


def receipt_paths(root):
    """Return the sorted union of indexed and untracked receipt paths.

    The top level is established before anything is enumerated. Below it Git
    rewrites the pathspec against the prefix, so a subdirectory holding its own
    matching tree could report a partial inventory that reads exactly like a
    complete one.

    The index alone hides a receipt that the owner has not staged yet, which is
    why both legs run. ``--exclude-standard`` keeps ignored files out, and
    ``-z`` keeps any path byte from being reinterpreted as a separator.
    """
    prefix = _git(root, ("rev-parse", "--show-prefix")).decode("utf-8", "replace").strip()
    if prefix:
        raise Refused("ROOT_NOT_TOP_LEVEL",
                      "%s is below the repository root at %r" % (Path(root).name, prefix))
    universe = {}
    for leg, arguments in (("tracked", ("--cached",)),
                           ("untracked", ("--others", "--exclude-standard"))):
        for chunk in _git(root, ("ls-files", "-z", *arguments, "--", PATHSPEC)).split(b"\0"):
            if not chunk:
                continue
            path = _decode_path(chunk)
            universe.setdefault(path, leg)
    return tuple(sorted(universe, key=lambda path: path.encode("utf-8"))), universe


def first_control_byte(raw):
    """Return the offset of the first byte that would break a NUL stream."""
    for index, byte in enumerate(raw):
        if byte < 0x20 or byte == 0x7f:
            return index, byte
    return None


def validate_command(value):
    """Validate one top-level ``tests_cmd`` value before it reaches the stream."""
    if not isinstance(value, str):
        return None, "BAD_TYPE", "tests_cmd is %s" % type(value).__name__
    try:
        raw = value.encode("utf-8")
    except UnicodeEncodeError:
        return None, "NOT_UTF8_COMMAND", "tests_cmd has an unpaired surrogate"
    bad = first_control_byte(raw)
    if bad is not None:
        return None, "CONTROL_BYTE", "byte 0x%02x at offset %d" % (bad[1], bad[0])
    if not value.startswith(PREFIX):
        return None, "BAD_PREFIX", "tests_cmd does not start with %r" % PREFIX
    return value, None, None


def validate_receipt(raw):
    """Validate one receipt's bytes, returning its command or the first problem."""
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                              parse_constant=_reject_constant)
    except UnicodeDecodeError as exc:
        return None, "NOT_UTF8_RECEIPT", "receipt is not UTF-8 at byte %d" % exc.start
    except _DuplicateKey:
        return None, "DUPLICATE_KEY", "receipt repeats a JSON member"
    except _NonJsonConstant:
        return None, "INVALID_JSON", "receipt carries a non-JSON constant"
    except (ValueError, RecursionError):
        return None, "INVALID_JSON", "receipt is not valid JSON"
    if not isinstance(document, dict):
        return None, "INVALID_JSON", "receipt is not a JSON object"
    if "tests_cmd" not in document:
        return None, "MISSING_KEY", "receipt has no tests_cmd"
    return validate_command(document["tests_cmd"])


def _empty_entry(stream):
    """Return the offset and number of the first empty field, or ``None``."""
    offset = 0
    for entry, field in enumerate(stream.split(b"\0")[:-1], start=1):
        if not field:
            return offset, entry
        offset += len(field) + 1
    return None


def compare_stream(actual, expected):
    """Compare two streams byte for byte, naming the first structural defect.

    Every refusal reports both the byte offset and the entry, so a malformed
    stream is describable without the file that produced it.
    """
    if actual == expected:
        return None
    if not actual.endswith(b"\0"):
        return "STREAM_TERMINATOR_MISSING", (
            "stream ends at offset %d in entry %d without a NUL terminator"
            % (len(actual), actual.count(b"\0") + 1))
    if not expected.endswith(b"\0"):
        return "STREAM_TERMINATOR_MISSING", (
            "expected stream ends at offset %d in entry %d without a NUL terminator"
            % (len(expected), expected.count(b"\0") + 1))
    for side, stream in (("stream", actual), ("expected", expected)):
        empty = _empty_entry(stream)
        if empty is not None:
            return "STREAM_EMPTY_ENTRY", (
                "%s holds an empty entry %d at offset %d" % (side, empty[1], empty[0]))
    limit = min(len(actual), len(expected))
    offset = next((index for index in range(limit) if actual[index] != expected[index]), limit)
    entry = actual.count(b"\0", 0, offset) + 1
    if offset == len(actual):
        return "STREAM_MISMATCH", (
            "stream ends at offset %d in entry %d, the expected stream does not"
            % (offset, entry))
    if offset == len(expected):
        return "STREAM_MISMATCH", (
            "expected stream ends at offset %d, the stream continues in entry %d"
            % (offset, entry))
    return "STREAM_MISMATCH", "byte 0x%02x differs from 0x%02x at offset %d in entry %d" % (
        actual[offset], expected[offset], offset, entry)


def build_stream(root, expected=None):
    """Collect, validate, de-duplicate and compare; never execute a command."""
    report = {
        "schema": SCHEMA,
        "status": "REFUSED",
        "reason": "UNKNOWN",
        "receipts": 0,
        "commands": 0,
        "stream_bytes": 0,
        "stream_sha256": None,
        "paths": [],
        "legs": {},
        "problems": [],
        "detail": None,
        "expected": None,
        "stream": None,
    }

    def refuse(reason, owner=None, code=None, detail=None):
        report["reason"] = reason
        report["detail"] = detail
        if owner is not None:
            report["problems"].append({"owner": owner, "code": code, "detail": detail})
        return report

    try:
        paths, legs = receipt_paths(root)
    except Refused as exc:
        return refuse(exc.code, detail=exc.detail)
    report["receipts"] = len(paths)
    report["paths"] = list(paths)
    report["legs"] = dict(legs)
    if not paths:
        return refuse("NO_RECEIPTS")

    commands = []
    for path in paths:
        target = Path(root) / path
        if target.is_symlink():
            report["problems"].append(
                {"owner": path, "code": "SYMLINK_RECEIPT", "detail": "receipt is a symlink"})
            continue
        if not target.is_file():
            report["problems"].append(
                {"owner": path, "code": "NOT_A_FILE", "detail": "receipt is not a regular file"})
            continue
        try:
            raw = target.read_bytes()
        except OSError as exc:
            report["problems"].append(
                {"owner": path, "code": "UNREADABLE_RECEIPT", "detail": str(exc)[:160]})
            continue
        command, code, detail = validate_receipt(raw)
        if code is not None:
            report["problems"].append({"owner": path, "code": code, "detail": detail})
            continue
        commands.append((path, command))

    # An invalid owner refuses the run before de-duplication can hide it.
    if report["problems"]:
        return refuse("INVALID_OWNER")
    if SELF_RECEIPT not in legs:
        return refuse("OWN_RECEIPT_ABSENT", detail="%s is not in the universe" % SELF_RECEIPT)
    own = dict(commands)[SELF_RECEIPT]
    if own != SELF_TESTS_CMD:
        return refuse("OWN_COMMAND_MISMATCH", owner=SELF_RECEIPT, code="OWN_COMMAND_MISMATCH")

    unique = sorted({command.encode("utf-8") for _, command in commands})
    stream = b"".join(entry + b"\0" for entry in unique)
    report["commands"] = len(unique)
    report["stream_bytes"] = len(stream)
    report["stream_sha256"] = hashlib.sha256(stream).hexdigest()
    report["stream"] = stream

    if expected is not None:
        report["expected"] = {"bytes": len(expected),
                              "sha256": hashlib.sha256(expected).hexdigest()}
        problem = compare_stream(stream, expected)
        if problem is not None:
            report["stream"] = None
            return refuse(problem[0], detail=problem[1])

    report["status"] = "PASS"
    report["reason"] = "OK"
    return report


def _write_sibling(descriptor, stream):
    """Write the whole validated stream to the sibling descriptor."""
    offset = 0
    while offset < len(stream):
        written = os.write(descriptor, stream[offset:])
        if not written:
            raise OSError("the sibling write made no progress")
        offset += written


def _read_sibling(sibling, identity):
    """Read the closed sibling through a descriptor that must be its own inode."""
    descriptor = os.open(sibling, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        present = os.fstat(descriptor)
        if (present.st_dev, present.st_ino) != identity:
            raise OSError("sibling is not the file this call wrote")
        chunks = []
        while True:
            chunk = os.read(descriptor, 1 << 16)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
    finally:
        os.close(descriptor)


def _require_closed_sibling(sibling, destination, stream, identity):
    """Require the closed sibling to be this call's file, distinct and exact.

    The name outlives the descriptor, so it is re-read without following a final
    symlink: the entry must still be the inode recorded when the file was
    created, it must be a regular file, it must not be the destination's own
    inode, and the bytes read through a descriptor on that same inode must be
    the validated stream byte for byte.
    """
    present = sibling.lstat()
    if (present.st_dev, present.st_ino) != identity:
        raise OSError("sibling is not the file this call wrote")
    if not stat.S_ISREG(present.st_mode):
        raise OSError("sibling is not a regular file")
    try:
        published = destination.lstat()
    except FileNotFoundError:
        published = None
    if published is not None and (published.st_dev, published.st_ino) == identity:
        raise OSError("sibling and destination are one inode")
    if _read_sibling(sibling, identity) != stream:
        raise OSError("sibling does not hold the validated stream")


def _sibling_mode(destination):
    """The mode to publish with: the destination's own, or a plain create's."""
    try:
        return destination.stat().st_mode & 0o7777
    except OSError:
        mask = os.umask(0o022)
        os.umask(mask)
        return 0o666 & ~mask


def _publish_mode(sibling, identity, mode):
    """Apply the publication mode through a descriptor that must be this inode.

    The sibling has owner read and write permissions through the write and
    the read-back. Once the bytes match, apply the publication mode through
    a descriptor whose ``fstat`` proves the same inode. Close it before replace.
    """
    descriptor = os.open(sibling, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        present = os.fstat(descriptor)
        if (present.st_dev, present.st_ino) != identity:
            raise OSError("sibling is not the file this call wrote")
        os.fchmod(descriptor, mode)
    finally:
        os.close(descriptor)


def _discard_sibling(sibling, identity):
    """Remove the sibling only while the name still is the file this call made.

    Returns why the name was kept, or ``None`` once the listing is restored.
    """
    if identity is None:
        return "the file this call created was not identified"
    try:
        present = sibling.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return str(exc)[:80]
    if (present.st_dev, present.st_ino) != identity:
        return "the name is no longer the file this call created"
    try:
        sibling.unlink()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return str(exc)[:80]
    return None


def stage(report, target):
    """Stage the validated stream through an exclusive sibling, then replace.

    The sibling is created with ``O_EXCL`` under a name unique to this call, so
    ``destination.tmp`` keeps its other owner and only the file created here is
    ever removed. After recording the new inode, set its private mode to
    ``0o600`` on the creation descriptor so the write and closed-path read-back
    can run even if the umask masked owner permissions. Apply the publication
    mode after the byte comparison and close that descriptor before replace.

    The replace happens only once the closed path is shown to carry the exact
    stream. That check and the replace are two syscalls, so this function
    assumes the destination directory is owned by this unit while it runs; a
    substitution seen at a check is refused and left to its owner, and one made
    after the last check is not detected.
    """
    if report.get("status") != "PASS" or not isinstance(report.get("stream"), bytes):
        raise Refused("NOT_STAGED", "no validated stream to stage")
    stream = report["stream"]
    destination = Path(target)
    mode = _sibling_mode(destination)
    try:
        descriptor, name = tempfile.mkstemp(prefix=destination.name + ".",
                                           suffix=".stage.tmp", dir=str(destination.parent))
    except OSError as exc:
        raise Refused("WRITE_FAILED", str(exc)[:160]) from None
    sibling = Path(name)
    identity = None
    try:
        try:
            present = os.fstat(descriptor)
            identity = (present.st_dev, present.st_ino)
            os.fchmod(descriptor, 0o600)
            _write_sibling(descriptor, stream)
        finally:
            os.close(descriptor)
        _require_closed_sibling(sibling, destination, stream, identity)
        _publish_mode(sibling, identity, mode)
        os.replace(sibling, destination)
    except OSError as exc:
        detail = str(exc)[:160]
        kept = _discard_sibling(sibling, identity)
        if kept:
            detail = "%s; sibling kept: %s" % (detail, kept)
        raise Refused("WRITE_FAILED", detail[:240]) from None
    except BaseException:
        _discard_sibling(sibling, identity)
        raise
    return destination


def public_report(report):
    """Return the JSON-safe view: the stream itself stays out of the receipt."""
    return {key: report[key] for key in report if key != "stream"}


def refusal_report(reason, owner=None, code=None, detail=None):
    """A refusal raised before the universe is read keeps one report shape."""
    report = {"schema": SCHEMA, "status": "REFUSED", "reason": reason, "receipts": 0,
              "commands": 0, "stream_bytes": 0, "stream_sha256": None, "paths": [],
              "legs": {}, "problems": [], "detail": detail, "expected": None, "stream": None}
    if owner is not None:
        report["problems"].append({"owner": owner, "code": code, "detail": detail})
    return report


def emit(report, as_json):
    """Print the receipt, its diagnostics, and return the process status."""
    if as_json:
        print(json.dumps(public_report(report), indent=2, sort_keys=True))
    elif report["status"] == "PASS":
        print("PASS schema=%s receipts=%d commands=%d bytes=%d sha256=%s" % (
            SCHEMA, report["receipts"], report["commands"], report["stream_bytes"],
            report["stream_sha256"]))
    else:
        print("REFUSED reason=%s receipts=%d problems=%d" % (
            report["reason"], report["receipts"], len(report["problems"])))
    printed = set()
    for problem in report["problems"]:
        sys.stderr.write("check_commands: %s %s: %s\n" % (
            problem["owner"], problem["code"], problem["detail"]))
        printed.add(problem["detail"])
    if report["detail"] and report["detail"] not in printed:
        sys.stderr.write("check_commands: %s: %s\n" % (report["reason"], report["detail"]))
    return 0 if report["status"] == "PASS" else 2


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Validate every owner receipt and build the active command stream.")
    parser.add_argument("--root", default=None, help="repository root (default: the cwd)")
    parser.add_argument("--expected", default=None, help="frozen cmds.bin to compare with")
    parser.add_argument("--write", default=None, help="stage the validated stream here")
    parser.add_argument("--dispatch", action="store_true",
                        help="refused: live dispatch has no admitted gate")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    arguments = parser.parse_args(argv)

    if arguments.dispatch:
        return emit(refusal_report(
            "LIVE_EXECUTION_PARKED", SELF_RECEIPT, "LIVE_EXECUTION_PARKED",
            "frozen combined-tree receipt and host qualification are AUSENTE"), arguments.json)

    root = Path(arguments.root).resolve() if arguments.root else Path.cwd()
    expected = None
    if arguments.expected is not None:
        try:
            expected = Path(arguments.expected).read_bytes()
        except OSError as exc:
            return emit(refusal_report("EXPECTED_UNREADABLE", str(arguments.expected),
                                       "EXPECTED_UNREADABLE", str(exc)[:160]), arguments.json)

    report = build_stream(root, expected)

    if report["status"] == "PASS" and arguments.write is not None:
        try:
            stage(report, arguments.write)
            report["staged"] = str(arguments.write)
        except Refused as exc:
            report["status"] = "REFUSED"
            report["reason"] = exc.code
            report["detail"] = exc.detail
            report["problems"].append(
                {"owner": str(arguments.write), "code": exc.code, "detail": exc.detail})

    return emit(report, arguments.json)


if __name__ == "__main__":
    sys.exit(main())
