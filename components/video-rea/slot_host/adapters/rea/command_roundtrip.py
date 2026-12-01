# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the adapter owner command byte-exactly inside its declared offline sandbox."""

from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
from secrets import token_hex
import shutil
import subprocess
import sys

from slot_host.runtime.binding import BindingRejected
from slot_host.runtime.live_park import LIVE_EXECUTION_PARKED

ROOT = Path(__file__).resolve().parents[5]
SURFACE = "components/video-rea/slot_host/adapters/rea"
OWNER = f"{SURFACE}/UNIT_RESULT.json"
FROZEN = f"{SURFACE}/command_roundtrip_receipt.json"
LAUNCH = ("bash", "-e", "-o", "pipefail", "-c")
SCOPE = ("systemd-run", "--user", "--scope", "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0")
SANDBOX = ("bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--unshare-net", "--tmpfs", "/tmp")
RUNNER = ("--setenv", "TMPDIR", "/tmp", "--setenv", "PYTHONPATH", "components/video-rea",
          "python3", "-B", "-m", "unittest", "-q")
SELECTIONS = (
    "slot_host.adapters.rea.tests.test_strict_portable_matrix",
    "slot_host.adapters.rea.tests.test_parked_evidence_origin",
    "slot_host.projections.tests.test_q1_exchange",
)
OFFLINE_PROFILE = "offline_fixture"
LIVE_PROFILE = "external_process"
LIMITS = {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0}
# The transient unit that systemd-run --user --scope places its command in.
SCOPE_UNIT = re.compile(r"/user\.slice/user-\d+\.slice/user@\d+\.service/app\.slice/run-r[0-9a-f]{32}\.scope")
# The dispatch record reaches the workload under this name. The workload answers on the attest line.
DISPATCH = "REA_COMMAND_ROUNDTRIP_DISPATCH"
ATTEST_LINE = b"rea.command_roundtrip.attest "
ARRIVAL_LINE = b"rea.command_roundtrip.arrival "
HANDED_OFF = object()
_GRAMMAR = re.compile(rb'[A-Za-z0-9_./="$-]+(?: [A-Za-z0-9_./="$-]+)*')
# One record of the unittest summary as TextTestRunner prints it: `Ran %d test%s in %.3fs`, with a
# canonical count, test only after 1 and no leading zero in the duration.
_RAN = re.compile(rb"Ran (0|[1-9][0-9]*) (test|tests) in (?:0|[1-9][0-9]*)\.[0-9]{3}s")
_SUMMARY = re.compile(rb"^(OK|FAILED)(?: \([^)]*\))?$")
_WRITABLE = (b"--bind", b"--rbind", b"--bind-try", b"--rbind-try")
_NONCE = re.compile(r"[0-9a-f]{32}")
# What follows the last ) of one stat record: one process state of proc_pid_stat(5), the parent pid and the
# remaining fields, each a decimal number that may carry a minus sign. One newline may close the record.
_STAT_TAIL = re.compile(rb" ([RSDZTtWXxKPI]) (0|[1-9][0-9]*)(?: -?[0-9]+)*\n?")

# Bash expands the command once at dispatch. This Python process receives those words and
# replaces itself with the launcher, preserving argv[0] even when exec resolves it through PATH.
_EXEC_SCOPE = """
import json
import os
import sys

fd, key, nonce, command, *argv = sys.argv[1:]
encoded = json.dumps({
    "nonce": nonce,
    "command": os.fsencode(command).decode("latin-1"),
    "argv": [os.fsencode(word).decode("latin-1") for word in argv],
})
with os.fdopen(int(fd), "w", encoding="ascii") as capture:
    capture.write(encoded)
os.environ[key] = encoded
try:
    os.execvpe(argv[0], argv, os.environ)
except OSError as error:
    print(f"{argv[0]}: {error.strerror}", file=sys.stderr)
    sys.exit(127 if isinstance(error, FileNotFoundError) else 126)
"""


class CommandRejected(ValueError):
    """Raised when stored owner bytes or a command cannot be replayed as written."""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


@dataclass
class Starts:
    """Processes one replay started, counted where each one starts."""

    parser: int = 0
    workload: int = 0

    def count(self) -> dict:
        return {"process_starts": self.parser + self.workload,
                "parser_starts": self.parser, "workload_starts": self.workload}


_STARTS: ContextVar[Starts | None] = ContextVar("starts", default=None)


def _started(kind: str):
    starts = _STARTS.get()
    if starts is not None:
        setattr(starts, kind, getattr(starts, kind) + 1)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def first_differing_offset(left: bytes, right: bytes) -> int | None:
    """Offset of the first differing byte, or None when both commands are identical."""
    if left == right:
        return None
    return next((index for index, (a, b) in enumerate(zip(left, right)) if a != b), min(len(left), len(right)))


def compare(owner: bytes, launched: bytes) -> dict:
    """Byte identity of two commands, with the digests and offset a handoff names."""
    offset = first_differing_offset(owner, launched)
    return {"equal": offset is None, "first_differing_offset": offset,
            "owner": {"bytes": len(owner), "sha256": digest(owner)},
            "launched": {"bytes": len(launched), "sha256": digest(launched)}}


def identity(owner: bytes, frozen: bytes, launched: bytes) -> dict:
    """Byte identity of the stored owner command, the pinned entry and the command that reached dispatch."""
    offsets = {"owner_frozen": first_differing_offset(owner, frozen),
               "owner_launched": first_differing_offset(owner, launched),
               "frozen_launched": first_differing_offset(frozen, launched)}
    differing = [offset for offset in offsets.values() if offset is not None]
    return {"equal": not differing, "first_differing_offset": min(differing) if differing else None,
            "owner": {"bytes": len(owner), "sha256": digest(owner)},
            "frozen": {"bytes": len(frozen), "sha256": digest(frozen)},
            "launched": {"bytes": len(launched), "sha256": digest(launched)},
            "pairs": offsets}


def _unique(pairs):
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError(f"duplicate key {key!r}")
        document[key] = value
    return document


def _reject_constant(constant):
    """NaN, Infinity and -Infinity are not JSON, wherever the decoder meets one."""
    raise ValueError(f"non-finite JSON constant {constant!r}")


# Reads one JSON value from the first character of a text and reports where it ended. Whitespace beside
# that value is not skipped, so the caller decides what may stand before and after it. Both hooks raise
# ValueError: a key that appears twice, and a constant that json would else read as a float, at any depth.
_JSON = json.JSONDecoder(object_pairs_hook=_unique, parse_constant=_reject_constant)


def decode_owner(raw: bytes) -> bytes:
    """Decode tests_cmd as the owner filter selects it: a non-empty string, taken once."""
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeDecodeError, ValueError) as error:
        raise CommandRejected("owner_undecodable", str(error)) from error
    command = document.get("tests_cmd") if type(document) is dict else None
    if type(command) is not str or not command or "\0" in command:
        raise CommandRejected("owner_command_absent", "tests_cmd must be one non-empty string without NUL")
    return command.encode("utf-8")


def frozen_receipt(raw: bytes) -> dict:
    """Retained inventory record with its own digests. A damaged record is refused."""
    try:
        receipt = json.loads(raw)
        frozen = receipt["frozen_entry"].encode("utf-8")
        launched = receipt["launched_entry"].encode("utf-8")
        agreed = (launched == frozen[1:] and len(frozen) == receipt["frozen_bytes"] == receipt["launched_bytes"] + 1
                  and digest(frozen) == receipt["frozen_sha256"] == receipt["owner_sha256_at_head"]
                  and digest(launched) == receipt["launched_sha256"]
                  and first_differing_offset(frozen, launched) == receipt["first_differing_offset"] == 0)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise CommandRejected("frozen_receipt_damaged", f"retained record unreadable: {error}") from error
    if not agreed:
        raise CommandRejected("frozen_receipt_damaged", "retained entry, launched entry or digests disagree")
    return {**receipt, "frozen": frozen, "launched": launched}


def frozen_entry(root) -> bytes:
    """The pinned suite entry, read from the retained receipt under root."""
    try:
        raw = (Path(root) / FROZEN).read_bytes()
    except OSError as error:
        raise CommandRejected("frozen_receipt_absent", f"{FROZEN}: {error.strerror}") from error
    return frozen_receipt(raw)["frozen"]


def words(command: bytes, *, cwd, env=None) -> tuple[bytes, ...]:
    """Argv that bash builds from a plain command, obtained without running that command.

    The grammar is refused before Bash starts. The Bash run that only expands the command is a parser start.
    """
    if not _GRAMMAR.fullmatch(command):
        raise CommandRejected("command_grammar", "expected single-spaced plain or double-quoted words")
    done = subprocess.run([*LAUNCH, b'set -- ' + command + b'\nprintf "%s\\0" "$@"'], cwd=cwd, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, check=False)
    _started("parser")
    if done.returncode != 0:
        raise CommandRejected("command_grammar", done.stderr.decode("utf-8", "replace").strip())
    return tuple(done.stdout.split(b"\0")[:-1])


def offline_command(root) -> tuple[bytes, ...]:
    """The only admitted command: scoped memory, read-only root, private network and the frozen selections."""
    root = os.fsencode(root)
    tests = b"/".join((root, SURFACE.encode("utf-8"), b"tests"))
    return tuple(word if type(word) is bytes else word.encode("utf-8") for word in (
        *SCOPE, *SANDBOX, "--ro-bind", root, root, "--bind", tests, tests, "--chdir", root, *RUNNER, *SELECTIONS))


def _differing_word(left, right, label) -> str | None:
    """None when left carries exactly the words of right, else the first word that differs."""
    index = next((i for i, (a, b) in enumerate(zip_longest(left, right)) if a != b), None)
    if index is None:
        return None
    if index >= len(left):
        return f"{label} ended"
    return f"{label} word {index}: {left[index]!r}"


def _relaxation(argv):
    """First way a scoped sandbox command leaves the offline fixture profile, or None."""
    sandbox = argv[len(SCOPE) + 1:]
    binds = [sandbox[index:index + 3] for index in range(len(sandbox))]
    if b"--unshare-net" not in sandbox:
        return "network namespace is shared"
    if any(bind[0] in _WRITABLE and bind[1:] == (b"/", b"/") for bind in binds):
        return "root filesystem is writable"
    if (b"--ro-bind", b"/", b"/") not in binds:
        return "root filesystem is not bound read-only"
    return None


def _requested(execution_profile):
    if execution_profile != OFFLINE_PROFILE:
        raise BindingRejected("profile_not_admitted",
                              f"requested {execution_profile!r} but admitted {OFFLINE_PROFILE!r}")


def admit_argv(argv, *, root, execution_profile=OFFLINE_PROFILE):
    """Admit only the offline sandbox command. Refuse every other profile before a process starts."""
    _requested(execution_profile)
    expected = offline_command(root)
    if argv[:len(SCOPE) + 1] != expected[:len(SCOPE) + 1]:
        raise BindingRejected("profile_not_admitted", _differing_word(argv, expected, "command"))
    relaxed = _relaxation(argv)
    if relaxed is not None:
        raise BindingRejected("availability_parked", f"{LIVE_EXECUTION_PARKED}: {relaxed}")
    if argv != expected:
        raise BindingRejected("profile_not_admitted", _differing_word(argv, expected, "command"))
    return expected


def admit(command: bytes, *, root, execution_profile=OFFLINE_PROFILE, env=None):
    """The profile request is answered before the command reaches any other program."""
    _requested(execution_profile)
    return admit_argv(words(command, cwd=root, env=env), root=root, execution_profile=execution_profile)


@dataclass(frozen=True)
class Launch:
    """Command bytes, launch result and any argv and nonce captured at the scope exec boundary."""

    command: bytes
    rc: int
    output: bytes
    argv: tuple[bytes, ...] | None = None
    nonce: str | None = None


@dataclass(frozen=True)
class Dispatch:
    command: bytes
    argv: tuple[bytes, ...]
    nonce: str


def _valid_nonce(nonce):
    return type(nonce) is str and _NONCE.fullmatch(nonce) is not None


def _decode_dispatch(record) -> Dispatch:
    try:
        document = json.loads(record, object_pairs_hook=_unique)
        nonce = document["nonce"]
        command = document["command"].encode("latin-1")
        argv = document["argv"]
        if not _valid_nonce(nonce) or type(argv) is not list or not argv or not argv[0]:
            raise ValueError("expected a nonce and non-empty argv")
        argv = tuple(word.encode("latin-1") for word in argv)
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise CommandRejected("dispatch_record_damaged", f"dispatch record unreadable: {error}") from error
    return Dispatch(command, argv, nonce)


def handed_off(environ=None) -> Dispatch | None:
    """The dispatch record this process was handed, or None when the dispatcher left none."""
    record = (os.environ if environ is None else environ).get(DISPATCH)
    return None if record is None else _decode_dispatch(record)


def _run(args, *, cwd, env, timeout, **options):
    done = subprocess.run([*LAUNCH, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False, timeout=timeout, **options)
    _started("workload")
    return done


def _launch_scope(command, *, cwd, env, timeout) -> Launch:
    nonce = token_hex(16)
    script = b'exec "$0" -I -B -c "$1" "$2" "$3" "$4" "$5" ' + command
    # The parent reads its private capture after exit. Only the environment record crosses bwrap.
    with os.fdopen(os.memfd_create("rea-command-roundtrip"), "rb") as capture:
        fd = capture.fileno()
        done = _run([script, sys.executable, _EXEC_SCOPE, str(fd), DISPATCH, nonce, command],
                    cwd=cwd, env=env, timeout=timeout, pass_fds=(fd,))
        capture.seek(0)
        try:
            record = _decode_dispatch(capture.read())
        except CommandRejected:
            return Launch(command, done.returncode, done.stdout)
    if record.command != command or record.nonce != nonce:
        return Launch(command, done.returncode, done.stdout)
    return Launch(command, done.returncode, done.stdout, record.argv, nonce)


def launch(command: bytes, *, cwd, env=None, timeout=None) -> Launch:
    """Dispatch through Bash. Scope commands capture the exact argv passed to exec."""
    handed = dict(os.environ if env is None else env)
    handed.pop(DISPATCH, None)
    executable = command.partition(b" ")[0].strip(b'"')
    if os.path.basename(executable) == b"systemd-run" and _GRAMMAR.fullmatch(command):
        return _launch_scope(command, cwd=cwd, env=handed, timeout=timeout)

    # Other launch forms are diagnostic only and carry no scope handoff or nonce.
    try:
        argv = words(command, cwd=cwd, env=env)
    except CommandRejected:
        argv = None
    done = _run([command], cwd=cwd, env=handed, timeout=timeout)
    return Launch(command, done.returncode, done.stdout, argv)


def dispatch_difference(command, argv, expected_command: bytes, expected_argv) -> str | None:
    """First way a captured dispatch differs from the shell command bytes and argv it should carry, or None."""
    if not isinstance(command, bytes) or command != expected_command:
        offset = first_differing_offset(expected_command, command) if isinstance(command, bytes) else None
        return f"shell command byte {offset}" if offset is not None else "shell command bytes not captured"
    if argv != expected_argv:
        return _differing_word(argv, expected_argv, "dispatch") if argv is not None else "dispatch argv not captured"
    return None


def _lines(output: bytes) -> list:
    """Records of an output, split on byte LF only. Each loses one trailing CR when it has one."""
    return [line[:-1] if line.endswith(b"\r") else line for line in output.split(b"\n")]


def _ran(line: bytes):
    """The match of one summary record, or None for any other line."""
    match = _RAN.fullmatch(line)
    if match is not None and match[2] != (b"test" if match[1] == b"1" else b"tests"):
        return None
    return match


def _terminal(launched: Launch) -> tuple[dict, bool]:
    """Read the test outcome and require one non-empty run with a bare OK terminal.

    Records are the non-empty lines of the output. One valid Ran line and a bare OK must be its last
    two records, so no output interrupts them or follows them. A count this interpreter declines to
    convert to an int states no count: the report says null and the run is not credited.
    """
    lines = [line for line in _lines(launched.output) if line]
    stages = [index for index, line in enumerate(lines) if _ran(line)]
    try:
        tests_run = int(_ran(lines[stages[-1]])[1]) if stages else 0
    except ValueError:
        # A decimal count above the conversion limit of sys.set_int_max_str_digits(). The record is
        # still one unittest prints, so stages keeps it and tests_run reports no count rather than 0.
        tests_run = None
    verdicts = [line for line in lines if _SUMMARY.fullmatch(line)]
    terminal = lines[-1].decode("utf-8", "replace") if lines else None
    passing = (launched.rc == 0 and tests_run is not None and tests_run > 0 and len(stages) == 1
               and verdicts == [b"OK"] and lines[stages[0] + 1:] == [b"OK"]
               and not any(line.startswith(b"FAILED") for line in lines))
    return {"rc": launched.rc, "tests_run": tests_run, "terminal": terminal, "stages": len(stages)}, passing


def _reported(output: bytes, prefix: bytes) -> list:
    """One report per record that opens with the prefix, or UNREADABLE where the rest is not one JSON object.

    After _lines removed the optional CR, the object opens at the first byte after the prefix and ends at the
    last byte of the record. It is ASCII alone: no space, tab, second value or other encoding stands beside it.
    It is JSON alone: a key that appears twice, or NaN, Infinity or -Infinity at any depth, leaves UNREADABLE.
    """
    reports = []
    for line in _lines(output):
        if line.startswith(prefix):
            try:
                text = line[len(prefix):].decode("ascii")
                report, end = _JSON.raw_decode(text)
                if type(report) is not dict or end != len(text):
                    raise ValueError("the record is not one JSON object")
                reports.append(report)
            except ValueError:
                reports.append({"status": "UNREADABLE"})
    return reports


def _report() -> dict:
    return {"schema": "rea.command_roundtrip/v2", "scope": OFFLINE_PROFILE, "status": None, "reason": None,
            "detail": None, "identity": None, "dispatch": None, "nonce": None, "process_starts": 0, "parser_starts": 0,
            "workload_starts": 0, "rc": None, "tests_run": 0, "terminal": None, "stages": 0, "credited": False,
            "live_status": LIVE_EXECUTION_PARKED, "live_admission_receipt": "AUSENTE"}


def _replay(raw, *, root, candidate, execution_profile, launcher) -> dict:
    """Refuse before any process starts where no process is needed, then dispatch once."""
    report = _report()
    try:
        owner = decode_owner(raw)
        frozen = frozen_entry(root)
        launched = owner if candidate is None else candidate
        report["identity"] = identity(owner, frozen, launched)
        if not report["identity"]["equal"]:
            return {**report, "status": "COMMAND_BYTES_DIFFER"}
        argv = admit(launched, root=root, execution_profile=execution_profile)
        if launcher is launch and sandbox_ancestor() is not None:
            return {**report, "status": "REFUSED", "reason": "nested_sandbox"}
    except (CommandRejected, BindingRejected) as refusal:
        return {**report, "status": "REFUSED", "reason": refusal.reason, "detail": refusal.detail}
    receipt = launcher(launched, cwd=root)
    report["nonce"] = getattr(receipt, "nonce", None)
    # Retain the inner verdict even when the outer receipt itself disagrees.
    report["in_situ"] = _reported(receipt.output, ATTEST_LINE)
    report["dispatch"] = dispatch_difference(getattr(receipt, "command", None), getattr(receipt, "argv", None),
                                             launched, argv)
    if report["dispatch"] is not None:
        return {**report, "status": "DISPATCH_RECEIPT_DIFFERS", "detail": report["dispatch"]}
    counted, passing = _terminal(receipt)
    if not passing:
        return {**report, **counted, "status": "TESTS_FAILED" if receipt.rc == 0 else "LAUNCH_FAILED"}
    if not _matching_attestation(receipt, report["in_situ"], argv=argv):
        return {**report, **counted, "status": "ATTESTATION_UNVERIFIED"}
    return {**report, **counted, "status": "PASS", "credited": True}


def replay(raw: bytes, *, root, candidate: bytes | None = None, execution_profile=OFFLINE_PROFILE, launcher=launch):
    """Credit one replay only when the stored owner, the pinned entry and the dispatched command are the
    same bytes, the admitted profile is offline, and one matching in-situ attestation and a bare OK are present.

    parser_starts counts the Bash runs that only expand a command. workload_starts counts the dispatches
    of the admitted workload. process_starts is their sum. All three are taken at the spawn sites, so a
    process this module did not start itself, such as one an injected launcher makes, is not counted.
    """
    starts = Starts()
    token = _STARTS.set(starts)
    try:
        report = _replay(raw, root=root, candidate=candidate, execution_profile=execution_profile, launcher=launcher)
    finally:
        _STARTS.reset(token)
    return {**report, **starts.count()}


def _proc_record(pid, name) -> bytes:
    """One record of a visible process, read whole: its cmdline or its stat line."""
    with open(f"/proc/{pid}/{name}", "rb") as handle:
        return handle.read()


def _argv(pid):
    return tuple(_proc_record(pid, "cmdline").split(b"\0")[:-1])


def _parent(pid) -> int:
    """Parent pid from the stat record of pid, which must name pid and parse as one stat line.

    comm may hold spaces, parentheses and a newline, so the fields follow the record's last ). The record
    is refused unless it opens with pid and the comm delimiter, and unless one process state and a
    nonnegative decimal parent follow that parenthesis, with only decimal fields and at most one closing
    newline after them. A malformed record therefore never ends the walk nor hands it another process to
    read.
    """
    head, closed, tail = _proc_record(pid, "stat").rpartition(b")")
    match = _STAT_TAIL.fullmatch(tail)
    if not closed or not head.startswith(b"%d (" % pid) or match is None:
        raise ValueError(f"stat record of process {pid} is not one stat line")
    return int(match[2])


def sandbox_ancestor():
    """Find bubblewrap argv, return None after a complete walk, or refuse unreadable ancestry.

    The walk reads the cmdline and the stat of this process and of every ancestor, pid 1 included, and
    validates each stat before it is used: the record names the process that was asked for, its comm is
    delimited, its state is one process state, its parent is a nonnegative decimal, and decimal fields and
    at most one closing newline are all that follow. A process whose cmdline runs bwrap is reported only
    once its own stat passed. Otherwise the walk stops only where a stat names parent 0: the last process
    visible from here, which is bwrap itself in a sandbox with its own process namespace. A record that
    cannot be read or parsed, or a chain that returns to a process it already left, is refused.
    """
    pid, seen = os.getpid(), set()
    try:
        while True:
            if pid in seen:
                raise ValueError(f"process {pid} is its own ancestor")
            seen.add(pid)
            argv = _argv(pid)
            parent = _parent(pid)
            if argv and os.path.basename(argv[0]) == b"bwrap":
                return argv
            if parent == 0:
                return None
            pid = parent
    except (OSError, IndexError, ValueError) as error:
        raise CommandRejected("sandbox_ancestry_unreadable", "could not read process ancestry") from error


def _cgroup():
    with open("/proc/self/cgroup") as handle:
        return next((line[3:].strip() for line in handle if line.startswith("0::")), None)


def isolation() -> dict:
    """Passive readback of the network namespace, the root mount mode, the scope unit and its limits."""
    try:
        with open("/proc/net/dev", "rb") as handle:
            interfaces = sorted(line.split(b":")[0].strip() for line in handle.read().splitlines() if b":" in line)
        namespace = interfaces == [b"lo"]
    except OSError:
        namespace = None
    try:
        scope = _cgroup()
    except OSError:
        scope = None
    memory = {name: _limit(scope, name) for name in LIMITS}
    return {"network_namespace": namespace, "root_read_only": bool(os.statvfs("/").f_flag & os.ST_RDONLY),
            "scope": scope, "memory": memory}


def _limit(scope, name):
    """One memory limit of the scope, or None when its cgroup path or file cannot be read."""
    if not scope:
        return None
    try:
        with open(f"/sys/fs/cgroup{scope}/{name}") as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return None


def user_scope(scope) -> bool:
    """True for the cgroup of a transient unit that systemd-run --user --scope created."""
    return type(scope) is str and SCOPE_UNIT.fullmatch(scope) is not None


def offline_sandbox(observed: dict) -> bool:
    """True only for a private network namespace, a read-only root, the systemd-run user scope and its limits."""
    if type(observed) is not dict:
        return False
    memory = observed.get("memory")
    return (observed.get("network_namespace") is True and observed.get("root_read_only") is True
            and type(memory) is dict and memory == LIMITS and all(type(value) is int for value in memory.values())
            and user_scope(observed.get("scope")))


def arrival() -> dict:
    """What this process can see of how it was started: its argv, the scope unit and the isolation readbacks."""
    return {"argv": [word.decode("latin-1") for word in _argv(os.getpid())], **isolation()}


def _words(words) -> dict:
    return {"words": len(words), "sha256": digest(b"\0".join(words))}


def _dispatch_summary(command, argv) -> dict:
    return {"command": {"bytes": len(command), "sha256": digest(command)}, "argv": _words(argv)}


def _matching_attestation(launched, reports, *, argv) -> bool:
    if len(reports) != 1 or type(reports[0]) is not dict or not _valid_nonce(launched.nonce):
        return False
    record = reports[0]
    if (record.get("status") != "ATTESTED" or record.get("schema") != "rea.command_roundtrip/v2"
            or record.get("scope") != OFFLINE_PROFILE or record.get("nonce") != launched.nonce
            or record.get("owner_sha256") != digest(launched.command)
            or record.get("command_sha256") != digest(launched.command)
            or record.get("dispatch") != _dispatch_summary(launched.command, argv)
            or not offline_sandbox(record.get("sandbox"))):
        return False
    sandbox = argv[len(SCOPE):]
    runner = argv[argv.index(b"python3"):]
    arrival = record.get("arrival")
    if arrival == {"sandbox": _words(sandbox), "runner": _words(runner)}:
        return True
    resolved = shutil.which(os.fsdecode(sandbox[0]))
    return resolved is not None and arrival == {
        "sandbox": _words((os.fsencode(resolved), *sandbox[1:])), "runner": _words(runner)}


def credit(launched: Launch, *, root=ROOT) -> dict:
    """Award credit only to the pinned offline argv with a passing terminal and one matching attestation."""
    counted, passing = _terminal(launched)
    argv = offline_command(root)
    credited = (passing and launched.command == frozen_entry(root) and launched.argv == argv
                and _matching_attestation(launched, _reported(launched.output, ATTEST_LINE), argv=argv))
    return {**counted, "credited": credited}


def _executable(observed, word):
    """systemd-run starts its command with argv[0] set to the path it resolved, so that path is the word."""
    resolved = shutil.which(os.fsdecode(word))
    if observed == word or (resolved is not None and observed == os.fsencode(resolved)):
        return None
    return f"sandbox executable: {observed!r}"


def attest(raw: bytes, *, root, record=HANDED_OFF) -> dict:
    """Compare the owner command with the dispatch record and with the sandbox this process runs in.

    A dispatched systemd-run --scope replaces itself with its command, so no process inside the sandbox
    holds the launcher words. They are read from the record the dispatcher handed over, and by their
    effects: the transient user scope and its three memory limits. Without a record the outer launcher
    is unverified and the verdict stays short of ATTESTED. No process is started.
    """
    report = {**_report(), "owner_sha256": None, "command_sha256": None}
    try:
        owner = decode_owner(raw)
        report["owner_sha256"] = digest(owner)
        frozen = frozen_entry(root)
        if owner != frozen:
            return {**report, "status": "COMMAND_BYTES_DIFFER",
                    "detail": f"owner byte {first_differing_offset(owner, frozen)}"}
        if record is HANDED_OFF:
            record = handed_off()
        ancestor = sandbox_ancestor()
    except (CommandRejected, BindingRejected) as refusal:
        return {**report, "status": "REFUSED", "reason": refusal.reason, "detail": refusal.detail}
    if ancestor is None:
        return {**report, "status": "NOT_LAUNCHED_BY_OWNER_COMMAND"}
    argv = offline_command(root)
    sandbox = argv[len(SCOPE):]
    runner = argv[argv.index(b"python3"):]
    own = _argv(os.getpid())
    report["arrival"] = {"sandbox": _words(ancestor), "runner": _words(own)}
    differs = (_executable(ancestor[0], sandbox[0])
               or _differing_word(ancestor[1:], sandbox[1:], "sandbox")
               or _differing_word(own, runner, "runner"))
    if differs:
        return {**report, "status": "LAUNCHED_COMMAND_DIFFERS", "detail": differs}
    observed = isolation()
    if not offline_sandbox(observed):
        return {**report, "status": "SANDBOX_NOT_OFFLINE", "sandbox": observed}
    if record is None:
        return {**report, "status": "DISPATCH_UNRECORDED", "sandbox": observed}
    report["nonce"] = record.nonce
    differs = dispatch_difference(record.command, record.argv, owner, argv)
    if differs:
        return {**report, "status": "LAUNCHED_COMMAND_DIFFERS", "detail": differs, "sandbox": observed}
    if not _valid_nonce(record.nonce):
        return {**report, "status": "REFUSED", "reason": "dispatch_record_damaged", "sandbox": observed}
    return {**report, "status": "ATTESTED", "sandbox": observed, "command_sha256": digest(record.command),
            "dispatch": _dispatch_summary(record.command, record.argv)}


if __name__ == "__main__":
    if sys.argv[1:] == ["--arrival"]:
        print(ARRIVAL_LINE.decode("ascii") + json.dumps({**arrival(), "dispatch": os.environ.get(DISPATCH)}))
    else:
        outcome = replay((ROOT / OWNER).read_bytes(), root=ROOT)
        print(json.dumps(outcome))
        raise SystemExit(0 if outcome["status"] == "PASS" else 1)
