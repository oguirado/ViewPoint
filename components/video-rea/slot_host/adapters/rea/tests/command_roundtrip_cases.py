# SPDX-License-Identifier: AGPL-3.0-only
"""Owner command roundtrip cases. A module the frozen owner command selects collects them."""

from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from slot_host.adapters.rea import command_roundtrip as roundtrip
from slot_host.runtime.binding import BindingRejected

ROOT = roundtrip.ROOT
SCOPE = roundtrip.SCOPE
NONCE = "1" * 32
FOREIGN_NONCE = "2" * 32
FROZEN_SHA256 = "07edfc16e6a894814c963f8c03443db7c25394d82b9619448b3b8a6cef8171fb"
LAUNCHED_SHA256 = "46c5cb4a79d92ee4eed919263be8dd3789eed264883dec186288bd84f7c4242a"
FROZEN_MEMBER = {"bytes": 543, "sha256": FROZEN_SHA256}
LAUNCHED_MEMBER = {"bytes": 542, "sha256": LAUNCHED_SHA256}
PAIR_SAME = {"equal": True, "first_differing_offset": None, "owner": FROZEN_MEMBER, "launched": FROZEN_MEMBER}
PAIR_TRUNCATED = {"equal": False, "first_differing_offset": 0, "owner": FROZEN_MEMBER, "launched": LAUNCHED_MEMBER}
IDENTICAL = {**PAIR_SAME, "frozen": FROZEN_MEMBER, "pairs": {"owner_frozen": None, "owner_launched": None,
                                                              "frozen_launched": None}}
TRUNCATED = {**PAIR_TRUNCATED, "frozen": FROZEN_MEMBER, "pairs": {"owner_frozen": None, "owner_launched": 0,
                                                                   "frozen_launched": 0}}
PARKED = {"live_status": "LIVE_EXECUTION_PARKED", "live_admission_receipt": "AUSENTE"}
COUNTED = ("status", "reason", "process_starts", "parser_starts", "workload_starts", "rc", "tests_run", "terminal",
           "stages", "credited", *PARKED)
PASSING = b"Ran 3 tests in 0.001s\n\nOK\n"
SKIPPED = b"Ran 3 tests in 0.001s\n\nOK (skipped=1)\n"
CONSUMER = b"head -c 1 >/dev/null"
# The suite reader: every dispatched command inherits the stream that feeds `read`.
READER = r"""stream=$1 record=$2 isolate=$3 consume=$4
: > "$record"
while IFS= read -r -d '' c; do
  printf '%s\0' "$c" >> "$record"
  [ "$c" != "$consume" ] || if [ "$isolate" = 1 ]; then
    bash -c "$c" </dev/null >/dev/null 2>&1
  else
    bash -c "$c" >/dev/null 2>&1
  fi
done < "$stream"
"""
SCOPE_PATH = "/user.slice/user-1000.slice/user@1000.service/app.slice/run-r" + "a" * 32 + ".scope"
SCOPE_MEMORY = {"memory.high": 6442450944, "memory.max": 8589934592, "memory.swap.max": 0}
OFFLINE = {"network_namespace": True, "root_read_only": True, "scope": SCOPE_PATH,
           "memory": SCOPE_MEMORY}
FIXTURE_BWRAP = "/usr/bin/bwrap"
# The description tests that a word containing a space survives the dispatch.
CAPTURE_WORDS = (*SCOPE, "--setenv=PYTHONPATH=components/video-rea", "--description=roundtrip boundary capture",
                 "python3", "-B", "-m", "slot_host.adapters.rea.command_roundtrip", "--arrival")
CAPTURE = b" ".join(b'"' + word.encode("utf-8") + b'"' if " " in word else word.encode("utf-8")
                    for word in CAPTURE_WORDS)
EXEC_ARGV_LINE = b"rea.command_roundtrip.exec_argv "
EXEC_ARGV_PROBE = f"""
import json
import os
import sys

def observe_exec(event, args):
    if event == "os.exec":
        attempt = [os.fsencode(args[0]).hex(), [os.fsencode(word).hex() for word in args[1]]]
        print({EXEC_ARGV_LINE.decode("ascii")!r} + json.dumps(attempt), file=sys.stderr, flush=True)

sys.addaudithook(observe_exec)
"""
SCOPE_LAUNCHER = """
import json
import os
from pathlib import Path
import sys

runtime = Path(os.environ["XDG_RUNTIME_DIR"])
bus = runtime / "bus"
if os.environ["DBUS_SESSION_BUS_ADDRESS"] != f"unix:path={bus}":
    raise SystemExit("fixture user bus address differs")
with bus.open("x", encoding="ascii") as pending:
    json.dump(sys.argv[1:], pending)
os.execv(sys.executable, [sys.executable, "-IB", str(runtime / "scope-manager.py")])
"""
SCOPE_MANAGER = f"""
import json
import os
from pathlib import Path
import sys

runtime = Path(os.environ["XDG_RUNTIME_DIR"])
bus = runtime / "bus"
if os.environ["DBUS_SESSION_BUS_ADDRESS"] != f"unix:path={{bus}}":
    raise SystemExit("fixture user bus address differs")
try:
    message = bus.read_text(encoding="ascii")
except FileNotFoundError:
    raise SystemExit("fixture user bus has no pending request")
bus.unlink()
request = json.loads(message)
runner_start = request.index("python3")
runner = request[runner_start:]
properties = dict(request[i + 1].split("=", 1) for i, word in enumerate(request[:runner_start]) if word == "-p")
with (runtime / "consumed").open("a+", encoding="ascii") as requests:
    requests.seek(0)
    index = sum(1 for _ in requests)
    requests.write(message + "\\n")
scope = {SCOPE_PATH!r}.replace("a" * 32, f"{{index:032x}}")
state = runtime / Path(scope).name
state.mkdir()
limits = {{"MemoryHigh": "memory.high", "MemoryMax": "memory.max", "MemorySwapMax": "memory.swap.max"}}
for prop, name in limits.items():
    value = properties[prop]
    limit = int(value[:-1]) << 30 if value.endswith("G") else int(value)
    (state / name).write_text(str(limit), encoding="ascii")

print({roundtrip.ARRIVAL_LINE.decode("ascii")!r} + json.dumps({{
    "argv": [sys.executable, *runner[1:]],
    "scope": scope,
    "memory": {{name: int((state / name).read_text(encoding="ascii")) for name in limits.values()}},
    "network_namespace": False,
    "root_read_only": False,
    "dispatch": os.environ.get({roundtrip.DISPATCH!r}),
}}))
"""
NO_PROCESS = dict(side_effect=AssertionError("refusal started a process"))
# A hermetic launch chain uses fixture PIDs for the runner, its shell and the terminal process.
RUNNER_PID = 31336
SHELL = 31337
INIT_PID = 1


def refuse(command, *, cwd):
    raise AssertionError(f"refused replay launched {command[:32]!r}")


def outcome(status, *, reason=None, starts=(0, 0), rc=None, tests=0, terminal=None, stages=0, credited=False):
    """The counted fields of a replay report. starts is (parser, workload)."""
    return {"status": status, "reason": reason, "process_starts": sum(starts), "parser_starts": starts[0],
            "workload_starts": starts[1], "rc": rc, "tests_run": tests, "terminal": terminal, "stages": stages,
            "credited": credited, **PARKED}


def against(command: bytes, offset: int) -> dict:
    """Identity of a decoded owner that differs from the pinned entry at offset."""
    member = {"bytes": len(command), "sha256": roundtrip.digest(command)}
    return {"equal": False, "first_differing_offset": offset, "owner": member, "frozen": FROZEN_MEMBER,
            "launched": member, "pairs": {"owner_frozen": offset, "owner_launched": None, "frozen_launched": offset}}


def expansion(command: bytes) -> list:
    """The only Bash run a refusal may need: the one that expands a command without running it."""
    return [*roundtrip.LAUNCH, b"set -- " + command + b'\nprintf "%s\\0" "$@"']


def attestation_line(report):
    return roundtrip.ATTEST_LINE + json.dumps(report).encode("ascii") + b"\n"


class Observer:
    """Every process started while active, seen by wrapping subprocess.Popen around a whole call."""

    def __init__(self):
        self.calls = []
        real = subprocess.Popen

        def spy(*args, **kwargs):
            self.calls.append(args[0] if args else kwargs["args"])
            return real(*args, **kwargs)

        self._patch = patch("subprocess.Popen", side_effect=spy)

    def __enter__(self):
        self._patch.start()
        return self

    def __exit__(self, *exception):
        self._patch.stop()


def stat_record(pid: int, parent: int) -> bytes:
    """A stat record whose comm holds a space and a parenthesis, as a real comm may."""
    return b"%d (a comm with a ) and a space) S %d %d %d 0" % (pid, parent, pid, pid)


def cmdline(argv):
    return b"\0".join(argv) + b"\0"


def ancestry(final: bytes) -> dict:
    """Records of a fixture runner, one shell, and a terminal process whose one word is final."""
    def record(pid, argv, parent):
        return {"cmdline": cmdline(argv), "stat": stat_record(pid, parent)}
    return {RUNNER_PID: record(RUNNER_PID, (b"python3", b"-B", b"-m", b"unittest"), SHELL),
            SHELL: record(SHELL, (b"/bin/bash", b"-c", b"unit"), INIT_PID),
            INIT_PID: record(INIT_PID, (final,), 0)}


class Proc:
    """Hermetic /proc: the records of every visible pid, and the reads the code under test made.

    A record that is None is denied. A record or a pid that is absent does not exist. A walk that asks for a
    33rd record did not stop and fails the test.
    """

    def __init__(self, records: dict):
        self.records, self.reads = records, []

    def __call__(self, pid, name):
        self.reads.append((pid, name))
        if len(self.reads) > 32:
            raise AssertionError("the walk did not stop")
        try:
            record = self.records[pid][name]
        except KeyError:
            raise FileNotFoundError(2, "No such file or directory", f"/proc/{pid}/{name}") from None
        if record is None:
            raise PermissionError(13, "Permission denied", f"/proc/{pid}/{name}")
        return record


def read_isolation(observed, path, mode="r"):
    if path == "/proc/net/dev" and mode == "rb":
        interfaces = b"lo: 0\n" if observed["network_namespace"] else b"lo: 0\neth0: 0\n"
        return BytesIO(interfaces)
    if path == "/proc/self/cgroup" and mode == "r":
        return StringIO(f"0::{observed['scope']}\n")
    for name, value in observed["memory"].items():
        if path == f"/sys/fs/cgroup{observed['scope']}/{name}" and mode == "r":
            if value is None:
                raise FileNotFoundError(path)
            return StringIO(f"{value}\n")
    raise AssertionError(f"unexpected isolation read: {path} ({mode})")


class RoundtripCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (ROOT / roundtrip.OWNER).read_bytes()
        cls.owner = roundtrip.decode_owner(cls.raw)
        cls.receipt = roundtrip.frozen_receipt((ROOT / roundtrip.FROZEN).read_bytes())

    def owner_document(self, command: bytes) -> bytes:
        document = json.loads(self.raw)
        document["tests_cmd"] = command.decode("utf-8")
        return json.dumps(document).encode("utf-8")

    def counted(self, report):
        return {name: report[name] for name in COUNTED}

    def scratch(self) -> Path:
        """An empty root for a retained receipt that pins another command."""
        holder = TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        (root / roundtrip.FROZEN).parent.mkdir(parents=True)
        return root

    def pin(self, root: Path, command: bytes) -> Path:
        """Store under root a retained receipt whose frozen entry is command.

        The retained-record shape only admits an entry whose first byte differs from its second.
        """
        self.assertEqual(roundtrip.first_differing_offset(command, command[1:]), 0)
        entry = {"frozen_entry": command.decode("utf-8"), "frozen_bytes": len(command),
                 "frozen_sha256": roundtrip.digest(command), "launched_entry": command[1:].decode("utf-8"),
                 "launched_bytes": len(command) - 1, "launched_sha256": roundtrip.digest(command[1:]),
                 "first_differing_offset": 0, "owner_sha256_at_head": roundtrip.digest(command),
                 "owner_bytes_at_head": len(command)}
        (root / roundtrip.FROZEN).write_bytes(
            json.dumps({"schema": "rea.command_roundtrip_receipt/v1", **entry}).encode("utf-8"))
        return root

    def read_entries(self, command: bytes, *, isolate: bool) -> list[bytes]:
        with TemporaryDirectory() as scratch:
            stream, record = Path(scratch) / "stream", Path(scratch) / "record"
            stream.write_bytes(CONSUMER + b"\0" + command + b"\0")
            subprocess.run(["bash", "-c", READER, "reader", str(stream), str(record),
                            "1" if isolate else "0", CONSUMER.decode("utf-8")],
                           stdin=subprocess.DEVNULL, check=True)
            return record.read_bytes().split(b"\0")[:-1]

    def settled(self, *, ancestor, own, observed, record=None, raw=None):
        """Run the verifier over independent proc records, mount flags and cgroup files."""
        records = ancestry(b"systemd")
        records[RUNNER_PID]["cmdline"] = cmdline(own)
        if ancestor is not None:
            records[SHELL]["cmdline"] = cmdline(ancestor)
        root_flags = os.ST_RDONLY if observed["root_read_only"] else 0
        with (patch.object(roundtrip, "_proc_record", Proc(records)),
              patch.object(roundtrip.os, "getpid", return_value=RUNNER_PID),
              patch.object(roundtrip, "open", create=True,
                           side_effect=lambda path, mode="r": read_isolation(observed, path, mode)),
              patch.object(roundtrip.os, "statvfs", return_value=SimpleNamespace(f_flag=root_flags)),
              patch.object(roundtrip.shutil, "which", side_effect={"bwrap": FIXTURE_BWRAP}.get),
              patch("subprocess.Popen", **NO_PROCESS) as spawn):
            report = roundtrip.attest(self.raw if raw is None else raw, root=ROOT, record=record)
        spawn.assert_not_called()
        return report

    def owner_words(self):
        words = shlex.split(self.receipt["frozen"].decode("ascii"))
        return tuple(os.fsencode(word.replace("$PWD", str(ROOT))) for word in words)

    def inner_report(self, record):
        argv = roundtrip.offline_command(ROOT)
        return self.settled(ancestor=argv[len(SCOPE):], own=argv[argv.index(b"python3"):],
                            observed=OFFLINE, record=record)

    def refused_ancestry(self, records: dict, reads: list):
        """replay and attest, with the default launcher, over hermetic records the walk must refuse.

        The scope dispatch is a double that fails the test, so each call must stop at the unreadable record.
        """
        proc = Proc(records)
        with (patch.object(roundtrip, "_proc_record", proc),
              patch.object(roundtrip.os, "getpid", return_value=RUNNER_PID),
              patch.object(roundtrip, "_launch_scope", **NO_PROCESS) as launch_scope):
            report = roundtrip.replay(self.raw, root=ROOT)
            attested = roundtrip.attest(self.raw, root=ROOT, record=None)
        launch_scope.assert_not_called()
        self.assertEqual(self.counted(report),
                         outcome("REFUSED", reason="sandbox_ancestry_unreadable", starts=(1, 0)))
        self.assertEqual((attested["status"], attested["reason"]), ("REFUSED", "sandbox_ancestry_unreadable"))
        # attest refuses on the same records as replay.
        self.assertEqual(proc.reads, reads * 2)

    def test_frozen_suite_entry_is_the_decoded_owner_string(self):
        frozen = self.receipt["frozen"]
        self.assertEqual((len(frozen), roundtrip.digest(frozen)),
                         (self.receipt["frozen_bytes"], self.receipt["frozen_sha256"]))
        self.assertEqual(frozen, self.owner)
        self.assertEqual((self.receipt["owner_sha256_at_head"], self.receipt["owner_bytes_at_head"]),
                         (self.receipt["frozen_sha256"], self.receipt["frozen_bytes"]))
        self.assertEqual(roundtrip.compare(frozen, self.owner), PAIR_SAME)

    def test_owner_command_is_admitted_only_as_the_offline_sandbox(self):
        argv = roundtrip.offline_command(ROOT)
        self.assertEqual(argv[:len(SCOPE)], tuple(word.encode("utf-8") for word in SCOPE))
        self.assertEqual(argv[len(SCOPE):len(SCOPE) + 7],
                         (b"bwrap", b"--ro-bind", b"/", b"/", b"--dev", b"/dev", b"--unshare-net"))
        self.assertEqual(argv[-3:], tuple(word.encode("utf-8") for word in roundtrip.SELECTIONS))
        self.assertEqual(argv.count(b"--ro-bind"), 2)
        self.assertEqual([argv[index + 1] for index, word in enumerate(argv) if word == b"--bind"], [
            b"/".join((os.fsencode(ROOT), b"components/video-rea/slot_host/adapters/rea/tests"))])
        with patch("subprocess.Popen", **NO_PROCESS):
            self.assertEqual(roundtrip.admit_argv(argv, root=ROOT), argv)
            self.assertEqual(roundtrip.offline_command(ROOT), argv)
            roundtrip.decode_owner(self.raw)
            roundtrip.compare(self.owner, self.receipt["frozen"])
            roundtrip.frozen_entry(ROOT)
            roundtrip.identity(self.owner, self.receipt["frozen"], self.owner)

    def test_launched_sandbox_is_the_owner_command(self):
        argv = roundtrip.offline_command(ROOT)
        # Read this process, its parent and its cgroup directly, apart from the code under test.
        with open("/proc/self/cmdline", "rb") as handle:
            launched = tuple(handle.read().split(b"\0")[:-1])
        with open(f"/proc/{os.getppid()}/comm") as handle:
            inside = handle.read().strip() == "bwrap"
        with open("/proc/self/cgroup") as handle:
            scope = next(line[3:].strip() for line in handle if line.startswith("0::"))
        record = roundtrip.handed_off()
        if not inside:
            expected = "NOT_LAUNCHED_BY_OWNER_COMMAND"
        elif launched != argv[argv.index(b"python3"):]:
            expected = "LAUNCHED_COMMAND_DIFFERS"
        else:
            # A suite dispatcher leaves no record. A dispatch through launch() hands one over.
            expected = "ATTESTED" if record is not None else "DISPATCH_UNRECORDED"
        with Observer() as seen:
            report = roundtrip.attest(self.raw, root=ROOT)
        if inside:
            # Keep the inner verdict visible even if the assertion below fails.
            print(attestation_line(report).decode("ascii").rstrip("\n"), file=sys.stderr)
        self.assertEqual(seen.calls, [])
        self.assertEqual(report["status"], expected, report)
        self.assertEqual({name: report[name] for name in ("schema", "scope", "owner_sha256", "process_starts",
                                                          "parser_starts", "workload_starts", *PARKED)},
                         {"schema": "rea.command_roundtrip/v2", "scope": "offline_fixture",
                          "owner_sha256": FROZEN_SHA256, "process_starts": 0, "parser_starts": 0,
                          "workload_starts": 0, **PARKED})
        if inside:
            self.assertTrue(re.fullmatch(
                r"/user\.slice/user-\d+\.slice/user@\d+\.service/app\.slice/run-r[0-9a-f]{32}\.scope", scope), scope)
            with open(f"/proc/{os.getppid()}/cmdline", "rb") as handle:
                ancestor = tuple(handle.read().split(b"\0")[:-1])
            self.assertEqual(roundtrip.sandbox_ancestor(), ancestor)
            self.assertEqual(report["arrival"], {
                "sandbox": {"words": len(ancestor), "sha256": roundtrip.digest(b"\0".join(ancestor))},
                "runner": {"words": len(launched), "sha256": roundtrip.digest(b"\0".join(launched))}})
        if expected in ("ATTESTED", "DISPATCH_UNRECORDED"):
            # The frozen selection arrived: bwrap with its 30 words, then python3, unittest -q and three selections.
            self.assertEqual((len(ancestor), len(launched)), (31, 8))
            self.assertEqual(report["sandbox"], {"network_namespace": True, "root_read_only": True,
                                                 "scope": scope, "memory": roundtrip.LIMITS})
        if expected == "ATTESTED":
            self.assertEqual((record.command, record.argv), (self.owner, argv))
            self.assertRegex(record.nonce, r"^[0-9a-f]{32}$")
            self.assertEqual(report["nonce"], record.nonce)
            self.assertEqual(report["command_sha256"], FROZEN_SHA256)
            self.assertEqual(report["dispatch"], {"command": FROZEN_MEMBER,
                                                  "argv": {"words": 40, "sha256": roundtrip.digest(b"\0".join(argv))}})
        else:
            self.assertIsNone(report["command_sha256"])
            self.assertIsNone(report["dispatch"])
    def test_dispatch_expansion_is_the_owner_words(self):
        argv = roundtrip.offline_command(ROOT)
        echoed = roundtrip.launch(b"echo " + self.owner, cwd=ROOT)
        # The receipt captures the shell command bytes and the argv bash built from them.
        self.assertEqual((echoed.command, echoed.argv), (b"echo " + self.owner, (b"echo", *argv)))
        self.assertEqual((echoed.rc, echoed.output.rstrip(b"\n")), (0, b" ".join(argv)))
        self.assertEqual(roundtrip.credit(echoed), {
            "rc": 0, "tests_run": 0, "terminal": b" ".join(argv).decode("utf-8"), "stages": 0, "credited": False,
        })

    def test_replay_credits_the_identical_passing_command(self):
        calls = []
        argv = roundtrip.offline_command(ROOT)
        in_situ = self.inner_report(roundtrip.Dispatch(self.owner, argv, NONCE))

        def launcher(command, *, cwd):
            calls.append((command, cwd))
            return roundtrip.Launch(command, 0, attestation_line(in_situ) + PASSING, argv, NONCE)

        # The double starts nothing, so the module's own count is the one parser Bash of admission.
        with Observer() as seen:
            report = roundtrip.replay(self.raw, root=ROOT, launcher=launcher)
        self.assertEqual(calls, [(self.owner, ROOT)])
        self.assertEqual(seen.calls, [expansion(self.owner)])
        self.assertEqual(self.counted(report), outcome("PASS", starts=(1, 0), rc=0, tests=3, terminal="OK", stages=1,
                                                       credited=True))
        self.assertEqual(report["identity"], IDENTICAL)
        self.assertIsNone(report["dispatch"])
        self.assertEqual((report["nonce"], report["in_situ"]), (NONCE, [in_situ]))
        self.assertEqual(in_situ["status"], "ATTESTED")
        self.assertEqual((report["schema"], report["scope"]), ("rea.command_roundtrip/v2", "offline_fixture"))

    def test_passing_terminal_without_one_matching_attestation_earns_no_credit(self):
        argv = roundtrip.offline_command(ROOT)
        valid = self.inner_report(roundtrip.Dispatch(self.owner, argv, NONCE))
        line = attestation_line(valid)
        for label, output, nonce in (
            ("missing", b"", NONCE),
            ("malformed", roundtrip.ATTEST_LINE + b"invalid\n", NONCE),
            ("duplicate", line + line, NONCE),
            ("malformed duplicate", line + roundtrip.ATTEST_LINE + b"invalid\n", NONCE),
            ("foreign nonce", attestation_line(valid | {"nonce": FOREIGN_NONCE}), NONCE),
            ("absent launch nonce", line, None),
            ("missing attest nonce", attestation_line(valid | {"nonce": None}), NONCE),
            ("other command", attestation_line(valid | {"command_sha256": LAUNCHED_SHA256}), NONCE),
            ("other dispatch", attestation_line(valid | {"dispatch": valid["dispatch"] | {"argv": {}}}), NONCE),
            ("other sandbox", attestation_line(valid | {"sandbox": OFFLINE | {"network_namespace": False}}), NONCE),
            ("other arrival", attestation_line(valid | {"arrival": valid["arrival"] | {"sandbox": {}}}), NONCE),
            ("not attested", attestation_line(valid | {"status": "DISPATCH_UNRECORDED"}), NONCE),
            ("inner mismatch", attestation_line(valid | {"status": "LAUNCHED_COMMAND_DIFFERS"}), NONCE),
        ):
            with self.subTest(attestation=label):
                receipt = roundtrip.Launch(self.owner, 0, output + PASSING, argv, nonce)
                report = roundtrip.replay(self.raw, root=ROOT, launcher=lambda command, *, cwd: receipt)
                self.assertEqual(self.counted(report), outcome("ATTESTATION_UNVERIFIED", starts=(1, 0),
                                                               rc=0, tests=3, terminal="OK", stages=1))
                self.assertIs(roundtrip.credit(receipt)["credited"], False)

    def test_replay_dispatches_once_through_an_ordinary_final_ancestor(self):
        argv = roundtrip.offline_command(ROOT)
        proc = Proc(ancestry(b"/sbin/init"))
        line = attestation_line(self.inner_report(roundtrip.Dispatch(self.owner, argv, NONCE)))
        # The default launcher. Only the scope dispatch is a double, so nothing starts but the one Bash.
        with (patch.object(roundtrip, "_proc_record", proc),
              patch.object(roundtrip.os, "getpid", return_value=RUNNER_PID),
              patch.object(roundtrip, "_launch_scope",
                           return_value=roundtrip.Launch(self.owner, 0, line + PASSING, argv, NONCE)) as launch_scope):
            report = roundtrip.replay(self.raw, root=ROOT)
        # Both records of every process on the way were read, pid 1 included, up to its parent 0.
        self.assertEqual(proc.reads, [(pid, name) for pid in proc.records for name in ("cmdline", "stat")])
        self.assertEqual(launch_scope.call_count, 1)
        self.assertEqual((launch_scope.call_args.args, launch_scope.call_args.kwargs["cwd"]), ((self.owner,), ROOT))
        self.assertEqual(self.counted(report), outcome("PASS", starts=(1, 0), rc=0, tests=3, terminal="OK", stages=1,
                                                       credited=True))

    def test_replay_refuses_a_real_nested_sandbox_before_dispatch(self):
        argv = roundtrip.offline_command(ROOT)
        sandbox = argv[len(SCOPE):argv.index(b"python3")]
        ordinary = ancestry(b"/sbin/init")
        this = [(RUNNER_PID, name) for name in ("cmdline", "stat")]
        for label, records, reads in (
            # Only the executable of pid 1 differs from the ordinary chain. Its stat is read and must name
            # pid 1 before the bwrap is reported. Its parent is not followed.
            ("bwrap is the final process", ordinary | {1: ordinary[1] | {"cmdline": b"/usr/bin/bwrap\0"}},
             this + [(SHELL, "cmdline"), (SHELL, "stat"), (1, "cmdline"), (1, "stat")]),
            # The chain of the frozen owner command: bwrap runs the suite below the host's pid 1.
            ("bwrap below the final process",
             ordinary | {SHELL: ordinary[SHELL] | {"cmdline": b"\0".join(sandbox) + b"\0"}},
             this + [(SHELL, "cmdline"), (SHELL, "stat")]),
        ):
            with self.subTest(nested=label):
                proc = Proc(records)
                with (patch.object(roundtrip, "_proc_record", proc),
                      patch.object(roundtrip.os, "getpid", return_value=RUNNER_PID),
                      patch.object(roundtrip, "_run", side_effect=AssertionError("nested dispatch")) as run,
                      patch.object(roundtrip, "_launch_scope", **NO_PROCESS) as launch_scope):
                    report = roundtrip.replay(self.raw, root=ROOT)
                run.assert_not_called()
                self.assertEqual(launch_scope.call_count, 0)
                self.assertEqual(proc.reads, reads)
                self.assertEqual(self.counted(report), outcome("REFUSED", reason="nested_sandbox", starts=(1, 0)))

    def test_replay_refuses_unreadable_sandbox_ancestry_before_dispatch(self):
        with (patch.object(roundtrip, "_argv", side_effect=PermissionError("cannot read /proc cmdline")),
              patch.object(roundtrip, "_launch_scope", **NO_PROCESS) as launch_scope):
            report = roundtrip.replay(self.raw, root=ROOT)
            attested = roundtrip.attest(self.raw, root=ROOT, record=None)
        launch_scope.assert_not_called()
        self.assertEqual(self.counted(report),
                         outcome("REFUSED", reason="sandbox_ancestry_unreadable", starts=(1, 0)))
        self.assertEqual((attested["status"], attested["reason"]), ("REFUSED", "sandbox_ancestry_unreadable"))
        ordinary = ancestry(b"/sbin/init")
        this = [(RUNNER_PID, name) for name in ("cmdline", "stat")]
        up_to_shell = this + [(SHELL, "cmdline"), (SHELL, "stat")]
        for label, records, reads in (
            # A final process that cannot be read is not an ordinary one.
            ("final stat denied", ordinary | {1: ordinary[1] | {"stat": None}},
             up_to_shell + [(1, "cmdline"), (1, "stat")]),
            ("final stat absent", ordinary | {1: {"cmdline": ordinary[1]["cmdline"]}},
             up_to_shell + [(1, "cmdline"), (1, "stat")]),
            ("final cmdline denied", ordinary | {1: ordinary[1] | {"cmdline": None}}, up_to_shell + [(1, "cmdline")]),
            # The same final bwrap as the nested sandbox, with only its stat missing.
            ("final bwrap stat denied",
             ordinary | {1: ordinary[1] | {"cmdline": b"/usr/bin/bwrap\0", "stat": None}},
             up_to_shell + [(1, "cmdline"), (1, "stat")]),
            ("parent gone", {pid: record for pid, record in ordinary.items() if pid != SHELL},
             this + [(SHELL, "cmdline")]),
        ):
            with self.subTest(unreadable=label):
                self.refused_ancestry(records, reads)

    def test_replay_refuses_a_cyclic_or_malformed_ancestry_before_dispatch(self):
        ordinary = ancestry(b"/sbin/init")
        this = [(RUNNER_PID, name) for name in ("cmdline", "stat")]
        up_to_shell = this + [(SHELL, "cmdline"), (SHELL, "stat")]
        # The second visit of a process is refused before that process is read again.
        for label, records in (
            ("cycle: a process is its own parent", ordinary | {SHELL: ordinary[SHELL] | {"stat": stat_record(SHELL, SHELL)}}),
            ("cycle: two processes name each other",
             ordinary | {SHELL: ordinary[SHELL] | {"stat": stat_record(SHELL, RUNNER_PID)}}),
        ):
            with self.subTest(ancestry=label):
                self.refused_ancestry(records, up_to_shell)
        final = up_to_shell + [(1, "cmdline"), (1, "stat")]
        for label, record, reads in (
            ("no closing parenthesis", b"1 (systemd S 0 1 1 0", final),
            ("no parent field", b"1 (systemd) S", final),
            ("parent not a number", b"1 (systemd) S pid 1 1 0", final),
            # Only decimal fields and at most one closing newline follow the parent.
            ("text after the numeric fields", b"1 (systemd) S 0 1 1 0\nextra line\n", final),
            # A parent below 0 names no process. The record is refused before anything asks for it.
            ("negative parent", b"1 (systemd) S -1 1 1 0", final),
        ):
            with self.subTest(malformed=label):
                self.refused_ancestry(ordinary | {1: ordinary[1] | {"stat": record}}, reads)

    def test_real_launch_counts_only_a_passing_unittest_terminal(self):
        env = os.environ | {"PYTHONPATH": "components/video-rea"}
        passing = roundtrip.launch(
            b"python3 -B -m unittest -q slot_host.adapters.rea.tests.test_q1opt", cwd=ROOT, env=env)
        self.assertEqual(passing.rc, 0, passing.output)
        counted = roundtrip.credit(passing)
        self.assertEqual((counted["terminal"], counted["credited"]), ("OK", False))
        self.assertGreater(counted["tests_run"], 0)
        self.assertEqual(passing.argv, (b"python3", b"-B", b"-m", b"unittest", b"-q",
                                        b"slot_host.adapters.rea.tests.test_q1opt"))
        missing = roundtrip.launch(
            b"python3 -B -m unittest -q slot_host.adapters.rea.tests.test_absent", cwd=ROOT, env=env)
        counted = roundtrip.credit(missing)
        self.assertEqual((counted["rc"], counted["credited"], counted["terminal"].startswith("FAILED")),
                         (1, False, True))

    def test_launch_reads_no_inherited_stdin(self):
        read, write = os.pipe()
        saved = os.dup(0)
        try:
            os.write(write, b"stream")
            os.dup2(read, 0)
            self.assertEqual(roundtrip.launch(CONSUMER, cwd=ROOT).rc, 0)
        finally:
            os.dup2(saved, 0)
            os.close(saved)
        os.close(write)
        try:
            self.assertEqual(os.read(read, 64), b"stream")
        finally:
            os.close(read)

    def test_launch_form_is_bash_e_pipefail_c_with_isolated_stdin(self):
        self.assertEqual(roundtrip.LAUNCH, ("bash", "-e", "-o", "pipefail", "-c"))
        calls = []

        def run(args, **options):
            calls.append((args, options))
            # The expansion answers with its NUL-delimited words. The dispatch answers with its output.
            return subprocess.CompletedProcess(args, 0, b"word\0" if args[-1].startswith(b"set -- ") else b"", None)

        with patch.object(roundtrip.subprocess, "run", side_effect=run):
            receipt = roundtrip.launch(b"word", cwd=ROOT)
        expand, dispatch = calls
        self.assertEqual(expand, (expansion(b"word"), {"cwd": ROOT, "env": None, "stdin": subprocess.DEVNULL,
                                                       "capture_output": True, "check": False}))
        self.assertEqual(dispatch, ([*roundtrip.LAUNCH, b"word"], {
            "cwd": ROOT, "env": {key: value for key, value in os.environ.items() if key != roundtrip.DISPATCH},
            "stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
            "check": False, "timeout": None}))
        self.assertEqual(receipt, roundtrip.Launch(b"word", 0, b"", (b"word",)))
        # A command that is not one plain command has no single argv to capture.
        # pipefail keeps a failed stage; errexit stops at it.
        self.assertEqual(roundtrip.launch(b"false | true", cwd=ROOT), roundtrip.Launch(b"false | true", 1, b"", None))
        self.assertEqual(roundtrip.launch(b"false; echo after", cwd=ROOT),
                         roundtrip.Launch(b"false; echo after", 1, b"", None))

    def test_first_byte_removed_in_a_scratch_copy_fails_to_launch_with_no_tests_credited(self):
        with TemporaryDirectory() as scratch:
            copy = Path(scratch) / "UNIT_RESULT.json"
            copy.write_bytes(self.owner_document(self.owner[1:]))
            truncated = roundtrip.decode_owner(copy.read_bytes())
        self.assertEqual(truncated, self.receipt["launched"])
        self.assertEqual(roundtrip.compare(self.owner, truncated), PAIR_TRUNCATED)
        failed = roundtrip.launch(truncated, cwd=ROOT)
        self.assertEqual(failed.rc, 127)
        self.assertIn(b"ystemd-run", failed.output)
        self.assertEqual(roundtrip.credit(failed), {
            "rc": 127, "tests_run": 0, "terminal": failed.output.decode("utf-8").strip(), "stages": 0,
            "credited": False,
        })
        with Observer() as seen:
            report = roundtrip.replay(self.raw, root=ROOT, candidate=truncated, launcher=refuse)
        self.assertEqual(seen.calls, [])
        self.assertEqual(self.counted(report), outcome("COMMAND_BYTES_DIFFER"))
        self.assertEqual(report["identity"], TRUNCATED)

    def test_inherited_stdin_truncates_the_next_suite_entry(self):
        inherited = self.read_entries(self.owner, isolate=False)
        self.assertEqual(inherited, [CONSUMER, self.receipt["launched"]])
        self.assertEqual(roundtrip.compare(self.owner, inherited[1]), PAIR_TRUNCATED)
        isolated = self.read_entries(self.owner, isolate=True)
        self.assertEqual(isolated, [CONSUMER, self.owner])
        self.assertEqual(roundtrip.compare(self.owner, isolated[1]), PAIR_SAME)

    def test_live_profile_is_refused_before_any_process_starts(self):
        with (Observer() as seen, patch.object(roundtrip, "launch") as launched):
            report = roundtrip.replay(self.raw, root=ROOT, execution_profile=roundtrip.LIVE_PROFILE,
                                      launcher=roundtrip.launch)
        launched.assert_not_called()
        self.assertEqual(seen.calls, [])
        self.assertEqual(self.counted(report), outcome("REFUSED", reason="profile_not_admitted"))
        self.assertEqual(report["detail"], "requested 'external_process' but admitted 'offline_fixture'")
        self.assertEqual(report["identity"], IDENTICAL)

    def test_relaxed_sandbox_is_parked_before_launch(self):
        argv = roundtrip.offline_command(ROOT)
        root_bind = argv.index(b"--ro-bind")
        for label, relax, reason, detail in (
            ("shared network namespace", lambda words: tuple(word for word in words if word != b"--unshare-net"),
             "availability_parked", "LIVE_EXECUTION_PARKED: network namespace is shared"),
            ("writable root", lambda words: words[:root_bind] + (b"--bind", b"/", b"/") + words[root_bind + 3:],
             "availability_parked", "LIVE_EXECUTION_PARKED: root filesystem is writable"),
            ("unscoped memory", lambda words: words[:5] + words[7:],
             "profile_not_admitted", "command word 6: b'MemorySwapMax=0'"),
            ("unscoped launch", lambda words: words[1:],
             "profile_not_admitted", "command word 0: b'--user'"),
            ("system manager requested", lambda words: words[:1] + (b"--system",) + words[2:],
             "profile_not_admitted", "command word 1: b'--system'"),
        ):
            with self.subTest(relaxation=label):
                changed = relax(argv)
                # The profile gate refuses the relaxed argv without starting a process.
                with patch("subprocess.Popen", **NO_PROCESS), self.assertRaises(BindingRejected) as raised:
                    roundtrip.admit_argv(changed, root=ROOT)
                self.assertEqual((raised.exception.reason, raised.exception.detail), (reason, detail))
                # On the real root the relaxed command is not the pinned entry: refused before Bash.
                with Observer() as seen:
                    report = roundtrip.replay(self.owner_document(b" ".join(changed)), root=ROOT, launcher=refuse)
                self.assertEqual((seen.calls, report["status"]), ([], "COMMAND_BYTES_DIFFER"))
                self.assertEqual(self.counted(report), outcome("COMMAND_BYTES_DIFFER"))
                root = self.scratch()
                command = b" ".join(relax(roundtrip.offline_command(root)))
                if roundtrip.first_differing_offset(command, command[1:]) != 0:
                    continue  # an entry that starts with two equal bytes has no retained-record shape
                # A root that pins the relaxed command still refuses it. Only the parser starts.
                self.pin(root, command)
                with Observer() as seen:
                    report = roundtrip.replay(self.owner_document(command), root=root, launcher=refuse)
                self.assertEqual(seen.calls, [expansion(command)])
                self.assertEqual(self.counted(report), outcome("REFUSED", reason=reason, starts=(1, 0)))
                self.assertEqual(report["detail"], detail)
                self.assertEqual(report["identity"]["equal"], True)

    def test_changed_selection_list_is_refused(self):
        argv = roundtrip.offline_command(ROOT)
        foreign = b"slot_host.adapters.rea.tests.test_adapter_gate"
        for label, change, detail in (
            ("shorter list", lambda words: words[:-1], "command ended"),
            ("substituted selection", lambda words: words[:-1] + (foreign,), f"command word 39: {foreign!r}"),
            ("extra selection", lambda words: words + (foreign,), f"command word 40: {foreign!r}"),
            ("runner flag", lambda words: words[:-3] + (b"-v",) + words[-2:], "command word 37: b'-v'"),
        ):
            with self.subTest(selection=label):
                changed = change(argv)
                with patch("subprocess.Popen", **NO_PROCESS), self.assertRaises(BindingRejected) as raised:
                    roundtrip.admit_argv(changed, root=ROOT)
                self.assertEqual((raised.exception.reason, raised.exception.detail),
                                 ("profile_not_admitted", detail))
                with Observer() as seen:
                    report = roundtrip.replay(self.owner_document(b" ".join(changed)), root=ROOT, launcher=refuse)
                self.assertEqual(seen.calls, [])
                self.assertEqual(report["status"], "COMMAND_BYTES_DIFFER")
                root = self.scratch()
                command = b" ".join(change(roundtrip.offline_command(root)))
                self.pin(root, command)
                with Observer() as seen:
                    report = roundtrip.replay(self.owner_document(command), root=root, launcher=refuse)
                self.assertEqual(seen.calls, [expansion(command)])
                self.assertEqual((report["status"], report["reason"], report["detail"], report["process_starts"],
                                  report["parser_starts"], report["workload_starts"]),
                                 ("REFUSED", "profile_not_admitted", detail, 1, 1, 0))

    def test_undecodable_owner_bytes_are_refused_before_any_process_starts(self):
        for label, raw, reason in (
            ("file without its first byte", self.raw[1:], "owner_undecodable"),
            ("duplicate key", b'{"tests_cmd": "a", "tests_cmd": "b"}', "owner_undecodable"),
            ("not an object", b"[]", "owner_command_absent"),
            ("command absent", b"{}", "owner_command_absent"),
            ("command empty", b'{"tests_cmd": ""}', "owner_command_absent"),
            ("command not a string", b'{"tests_cmd": ["systemd-run"]}', "owner_command_absent"),
            ("command with NUL", b'{"tests_cmd": "systemd-run\\u0000--user"}', "owner_command_absent"),
        ):
            with self.subTest(defect=label):
                with (Observer() as seen, patch.object(roundtrip, "launch") as launched):
                    report = roundtrip.replay(raw, root=ROOT, launcher=roundtrip.launch)
                launched.assert_not_called()
                self.assertEqual(seen.calls, [])
                self.assertEqual(self.counted(report), outcome("REFUSED", reason=reason))
                self.assertIsNone(report["identity"])

    def test_changed_owner_command_is_refused_against_the_pinned_entry(self):
        command = self.owner.decode("utf-8")
        truncated = self.owner[:-1].decode("utf-8")
        quoted = self.owner.replace(b"--user", b'"--user"')

        def stored(text):
            return json.dumps({"tests_cmd": text}).encode("utf-8")

        plain = "expected single-spaced plain or double-quoted words"
        # label, stored document, offset of the first byte that differs from the pinned entry,
        # refusal once a root pins that same command, and whether bash has to see it first.
        for label, raw, offset, reason, detail, parsed in (
            ("shell operator", stored(command + "; id"), 543, "command_grammar", plain, False),
            ("command substitution", stored(command.replace("--user", "$(id) --user")), 12,
             "command_grammar", plain, False),
            ("leading space", stored(" " + command), 0, "command_grammar", plain, False),
            # Bash reports the unbalanced quote in the language of its environment.
            ("unbalanced quote", self.owner_document(self.owner + b'"'), 543, "command_grammar", None, True),
            ("truncated selection", self.owner_document(self.owner[:-1]), 542, "profile_not_admitted",
             f"command word 39: {truncated.rsplit(' ', 1)[-1].encode('utf-8')!r}", True),
            ("argv-equivalent quotes around --user", self.owner_document(quoted), 12, None, None, False),
        ):
            with self.subTest(defect=label):
                # On the real root the changed command is not the pinned entry: refused before Bash.
                with Observer() as seen:
                    report = roundtrip.replay(raw, root=ROOT, launcher=refuse)
                self.assertEqual(seen.calls, [])
                self.assertEqual(self.counted(report), outcome("COMMAND_BYTES_DIFFER"))
                self.assertEqual(report["identity"], against(roundtrip.decode_owner(raw), offset))
                self.assertIsNone(report["dispatch"])
                if reason is None:
                    continue
                # A root that pins the changed command reaches the profile gate.
                pinned = roundtrip.decode_owner(raw)
                root = self.pin(self.scratch(), pinned)
                with Observer() as seen:
                    report = roundtrip.replay(raw, root=root, launcher=refuse)
                self.assertEqual(seen.calls, [expansion(pinned)] if parsed else [])
                self.assertEqual(self.counted(report), outcome("REFUSED", reason=reason, starts=(1 if parsed else 0, 0)))
                if parsed and reason == "command_grammar":
                    # The refusal is bash's own diagnostic, not the grammar pre-check.
                    self.assertTrue(report["detail"].startswith("bash: "), report["detail"])
                if detail is not None:
                    self.assertEqual(report["detail"], detail)

    def test_argv_equivalent_change_to_the_stored_owner_is_not_the_pinned_entry(self):
        quoted = self.owner.replace(b"--user", b'"--user"')
        # The profile gate cannot tell the two apart: bash builds the same 40 words.
        self.assertEqual(roundtrip.admit(quoted, root=ROOT), roundtrip.offline_command(ROOT))
        member = {"bytes": 545, "sha256": roundtrip.digest(quoted)}
        for label, raw, candidate, expected in (
            ("changed owner", self.owner_document(quoted), None,
             {"equal": False, "first_differing_offset": 12, "owner": member, "frozen": FROZEN_MEMBER,
              "launched": member, "pairs": {"owner_frozen": 12, "owner_launched": None, "frozen_launched": 12}}),
            ("changed dispatched command", self.raw, quoted,
             {"equal": False, "first_differing_offset": 12, "owner": FROZEN_MEMBER, "frozen": FROZEN_MEMBER,
              "launched": member, "pairs": {"owner_frozen": None, "owner_launched": 12, "frozen_launched": 12}}),
        ):
            with self.subTest(change=label):
                with Observer() as seen:
                    report = roundtrip.replay(raw, root=ROOT, candidate=candidate, launcher=refuse)
                self.assertEqual(seen.calls, [])
                self.assertEqual(self.counted(report), outcome("COMMAND_BYTES_DIFFER"))
                self.assertEqual(report["identity"], expected)
        # A dispatch receipt that claims the same words for the quoted bytes is not credited either.
        receipt = roundtrip.Launch(quoted, 0, PASSING, roundtrip.offline_command(ROOT))
        report = roundtrip.replay(self.raw, root=ROOT, launcher=lambda command, *, cwd: receipt)
        self.assertEqual((report["status"], report["detail"], report["credited"]),
                         ("DISPATCH_RECEIPT_DIFFERS", "shell command byte 12", False))

    def test_missing_or_damaged_pinned_entry_refuses_the_replay(self):
        absent = self.scratch()
        with Observer() as seen:
            report = roundtrip.replay(self.raw, root=absent, launcher=refuse)
        self.assertEqual(seen.calls, [])
        self.assertEqual((report["status"], report["reason"]), ("REFUSED", "frozen_receipt_absent"))
        root = self.scratch()
        for label, damaged in (("not JSON", b"{"), ("empty object", b"{}"), ("array", b"[]")):
            with self.subTest(damage=label):
                (root / roundtrip.FROZEN).write_bytes(damaged)
                with Observer() as seen:
                    report = roundtrip.replay(self.raw, root=root, launcher=refuse)
                self.assertEqual(seen.calls, [])
                self.assertEqual((report["status"], report["reason"]), ("REFUSED", "frozen_receipt_damaged"))
                self.assertIsNone(report["identity"])

    def test_dispatch_receipt_must_agree_before_any_credit(self):
        argv = roundtrip.offline_command(ROOT)
        foreign = b"slot_host.adapters.rea.tests.test_adapter_gate"
        for label, receipt, detail in (
            ("other command bytes", roundtrip.Launch(self.owner[:-1], 0, PASSING, argv), "shell command byte 542"),
            ("command as text", roundtrip.Launch(self.owner.decode("ascii"), 0, PASSING, argv),
             "shell command bytes not captured"),
            ("one other word", roundtrip.Launch(self.owner, 0, PASSING, argv[:-1] + (foreign,)),
             f"dispatch word 39: {foreign!r}"),
            ("outer launcher by absolute path",
             roundtrip.Launch(self.owner, 0, PASSING, (b"/usr/bin/systemd-run", *argv[1:])),
             "dispatch word 0: b'/usr/bin/systemd-run'"),
            ("argv not captured", roundtrip.Launch(self.owner, 0, PASSING), "dispatch argv not captured"),
            ("argv as text", roundtrip.Launch(self.owner, 0, PASSING, tuple(word.decode("ascii") for word in argv)),
             "dispatch word 0: 'systemd-run'"),
        ):
            with self.subTest(receipt=label):
                report = roundtrip.replay(self.raw, root=ROOT, launcher=lambda command, *, cwd: receipt)
                self.assertEqual(self.counted(report), outcome("DISPATCH_RECEIPT_DIFFERS", starts=(1, 0)))
                self.assertEqual((report["detail"], report["dispatch"]), (detail, detail))
                self.assertEqual(report["identity"], IDENTICAL)

    def test_public_replay_process_counts_match_a_process_observer(self):
        # The observer wraps the whole public call, so a parser Bash cannot escape the count.
        with Observer() as seen:
            live = roundtrip.replay(self.raw, root=ROOT, execution_profile=roundtrip.LIVE_PROFILE, launcher=refuse)
        with Observer() as seen_parser:
            pinned = self.owner[:-1]
            root = self.pin(self.scratch(), pinned)
            truncated = roundtrip.replay(self.owner_document(pinned), root=root, launcher=refuse)
        for label, watched, report in (("live profile", seen, live), ("truncated selection", seen_parser, truncated)):
            with self.subTest(path=label):
                self.assertEqual((report["status"], report["reason"]), ("REFUSED", "profile_not_admitted"))
                self.assertEqual(len(watched.calls), report["process_starts"])
                self.assertEqual(report["process_starts"], report["parser_starts"] + report["workload_starts"])
        self.assertEqual(seen.calls, [])
        self.assertEqual((live["process_starts"], live["parser_starts"], live["workload_starts"]), (0, 0, 0))
        self.assertEqual(seen_parser.calls, [expansion(pinned)])
        self.assertEqual((truncated["process_starts"], truncated["parser_starts"], truncated["workload_starts"]),
                         (1, 1, 0))

    def test_byte_different_command_earns_no_credit_even_when_equivalent(self):
        launcher = os.fsencode(shutil.which("systemd-run"))
        absolute = launcher + self.owner[len(b"systemd-run"):]
        self.assertEqual(roundtrip.words(absolute, cwd=ROOT)[1:], roundtrip.words(self.owner, cwd=ROOT)[1:])
        for label, candidate, offset in (("same launcher by absolute path", absolute, 0),
                                         ("trailing space", self.owner + b" ", 543)):
            with self.subTest(candidate=label):
                with Observer() as seen:
                    report = roundtrip.replay(self.raw, root=ROOT, candidate=candidate, launcher=refuse)
                self.assertEqual(seen.calls, [])
                self.assertEqual(self.counted(report), outcome("COMMAND_BYTES_DIFFER"))
                self.assertEqual(report["identity"], {
                    **against(candidate, offset), "owner": FROZEN_MEMBER,
                    "pairs": {"owner_frozen": None, "owner_launched": offset, "frozen_launched": offset}})

    def test_terminal_without_a_passing_test_run_is_not_credited(self):
        argv = roundtrip.offline_command(ROOT)
        record = self.inner_report(roundtrip.Dispatch(self.owner, argv, NONCE))
        line = attestation_line(record)
        for rc, output in (
            (0, b""), (0, b"OK\n"), (0, b"Ran 0 tests in 0.001s\n\nOK\n"),
            (0, b"Ran 1 test in ..s\nOK\n"),
            (0, SKIPPED), (1, PASSING),
            (1, b"Ran 3 tests in 0.001s\n\nFAILED (failures=1)\n"), (127, b"bash: ystemd-run: not found\n"),
            (0, b"echo Ran 5 tests in 0.001s\nOK\n"), (0, PASSING + b"teardown output\n"),
            (0, b"FAILED (errors=1)\n" + PASSING), (0, b"FAILED (errors=1)\nOK\n"),
            (0, b"Ran 3 tests in 0.001s\n\nOK (expected failures=1)\n"),
            (0, SKIPPED + PASSING), (0, PASSING + PASSING), (0, PASSING + PASSING.replace(b"3", b"70")),
            # A qualified verdict that another runner prints, before a clean unittest summary.
            (0, b"FAILED tests/test_x.py::test_a - AssertionError\n" + PASSING),
            # A bare OK printed after the summary does not repair a skipped one.
            (0, SKIPPED + b"OK\n"),
        ):
            with self.subTest(rc=rc, output=output):
                counted = roundtrip.credit(roundtrip.Launch(self.owner, rc, line + output, argv, NONCE))
                self.assertIs(counted["credited"], False)
                self.assertEqual(counted["rc"], rc)
        output = b"noise\n" + line + PASSING + b"\n"
        self.assertEqual(roundtrip.credit(roundtrip.Launch(self.owner, 0, output, argv, NONCE)), {
            "rc": 0, "tests_run": 3, "terminal": "OK", "stages": 1, "credited": True,
        })

    def test_earlier_skipped_stage_leaves_the_command_uncredited(self):
        # A stage that skipped, then a clean stage: the last count and the last OK both look right.
        argv = roundtrip.offline_command(ROOT)
        line = attestation_line(self.inner_report(roundtrip.Dispatch(self.owner, argv, NONCE)))
        receipt = roundtrip.Launch(self.owner, 0, line + SKIPPED + PASSING, argv, NONCE)
        counted = roundtrip.credit(receipt)
        self.assertEqual(counted, {"rc": 0, "tests_run": 3, "terminal": "OK", "stages": 2, "credited": False})
        self.assertIs(roundtrip.credit(roundtrip.Launch(self.owner, 0, line + PASSING + SKIPPED, argv, NONCE))["credited"],
                      False)
        report = roundtrip.replay(self.raw, root=ROOT, launcher=lambda command, *, cwd: receipt)
        self.assertEqual(self.counted(report), outcome("TESTS_FAILED", starts=(1, 0), rc=0, tests=3, terminal="OK",
                                                       stages=2))

    def test_launched_mismatch_is_reported_not_attested(self):
        argv = self.owner_words()
        sandbox = argv[len(SCOPE):]
        runner = argv[argv.index(b"python3"):]
        settled = (os.fsencode(FIXTURE_BWRAP), *sandbox[1:])
        dispatch = roundtrip.Dispatch(self.owner, argv, NONCE)
        for host_pid in (SHELL, INIT_PID):
            with self.subTest(host_pid=host_pid), patch.object(os, "getpid", return_value=host_pid):
                report = self.settled(ancestor=settled, own=runner, observed=OFFLINE, record=dispatch)
                self.assertEqual((report["status"], report["detail"], report["command_sha256"]),
                                 ("ATTESTED", None, FROZEN_SHA256))
        for label, ancestor, own, detail in (
            ("dropped network namespace", tuple(word for word in settled if word != b"--unshare-net"),
             runner, "sandbox word 5: b'--tmpfs'"),
            ("foreign mount", settled[:13] + (b"/",) + settled[14:], runner, "sandbox word 12: b'/'"),
            ("other sandbox executable", (b"/opt/bwrap", *settled[1:]), runner, "sandbox executable: b'/opt/bwrap'"),
            ("extra runner argument", settled, runner + (b"slot_host.adapters.rea.tests.test_adapter_gate",),
             "runner word 8: b'slot_host.adapters.rea.tests.test_adapter_gate'"),
        ):
            with self.subTest(launch=label):
                report = self.settled(ancestor=ancestor, own=own, observed=OFFLINE, record=dispatch)
                self.assertEqual((report["status"], report["detail"]), ("LAUNCHED_COMMAND_DIFFERS", detail))
                self.assertIsNone(report["dispatch"])
        report = self.settled(ancestor=None, own=runner, observed=OFFLINE, record=dispatch)
        self.assertEqual(report["status"], "NOT_LAUNCHED_BY_OWNER_COMMAND")
        for label, relaxed in (
            ("shared network", {"network_namespace": False}),
            ("not the systemd-run scope", {"scope": "/user.slice/user-1000.slice/user@1000.service/app.slice/x.scope"}),
            ("swap", {"memory": SCOPE_MEMORY | {"memory.swap.max": 1}}),
        ):
            with self.subTest(readback=label):
                report = self.settled(ancestor=settled, own=runner, observed=OFFLINE | relaxed, record=dispatch)
                self.assertEqual(report["status"], "SANDBOX_NOT_OFFLINE", report)
                self.assertEqual(report["sandbox"], OFFLINE | relaxed)
                self.assertIsNone(report["dispatch"])

    def test_changed_outer_launcher_is_not_attested(self):
        argv = self.owner_words()
        sandbox = argv[len(SCOPE):]
        runner = argv[argv.index(b"python3"):]
        # The bwrap words, the Python selection and the effective limits are the owner's in every case.
        settled = (os.fsencode(FIXTURE_BWRAP), *sandbox[1:])
        same = self.settled(ancestor=settled, own=runner, observed=OFFLINE,
                            record=roundtrip.Dispatch(self.owner, argv, NONCE))
        self.assertEqual(same["status"], "ATTESTED", same)
        for label, record, detail in (
            ("launcher by absolute path", roundtrip.Dispatch(self.owner, (b"/usr/bin/systemd-run", *argv[1:]), NONCE),
             "dispatch word 0: b'/usr/bin/systemd-run'"),
            ("quiet flag added", roundtrip.Dispatch(self.owner, (argv[0], b"--quiet", *argv[1:]), NONCE), "dispatch word 1: b'--quiet'"),
            ("flags reordered", roundtrip.Dispatch(self.owner, (argv[0], argv[2], argv[1], *argv[3:]), NONCE), "dispatch word 1: b'--scope'"),
            ("unit named", roundtrip.Dispatch(self.owner, (*argv[:2], b"--unit=rea-roundtrip", *argv[2:]), NONCE),
             "dispatch word 2: b'--unit=rea-roundtrip'"),
            ("quotes around --user", roundtrip.Dispatch(self.owner.replace(b"--user", b'"--user"'), argv, NONCE), "shell command byte 12"),
        ):
            with self.subTest(outer_launcher=label):
                report = self.settled(ancestor=settled, own=runner, observed=OFFLINE, record=record)
                self.assertEqual((report["status"], report["detail"]), ("LAUNCHED_COMMAND_DIFFERS", detail), report)
                self.assertEqual((report["arrival"], report["sandbox"], report["nonce"]),
                                 (same["arrival"], same["sandbox"], same["nonce"]))
                self.assertIsNone(report["command_sha256"])

    def test_changed_observed_outer_argv_is_reported_inside_then_refused_by_replay(self):
        argv = roundtrip.offline_command(ROOT)
        same = self.inner_report(roundtrip.Dispatch(self.owner, argv, NONCE))
        changed = (argv[0], b"--quiet", *argv[1:])
        inner = self.inner_report(roundtrip.Dispatch(self.owner, changed, NONCE))
        self.assertEqual((inner["status"], inner["detail"]), ("LAUNCHED_COMMAND_DIFFERS", "dispatch word 1: b'--quiet'"))
        self.assertEqual((inner["arrival"], inner["sandbox"], inner["owner_sha256"], inner["nonce"]),
                         (same["arrival"], same["sandbox"], same["owner_sha256"], same["nonce"]))
        receipt = roundtrip.Launch(self.owner, 0, attestation_line(inner) + PASSING, changed, NONCE)
        with patch.object(roundtrip, "words", return_value=argv) as predict:
            report = roundtrip.replay(self.raw, root=ROOT, launcher=lambda command, *, cwd: receipt)
        predict.assert_called_once_with(self.owner, cwd=ROOT, env=None)
        self.assertEqual(report["identity"], IDENTICAL)
        self.assertEqual((report["status"], report["in_situ"], report["detail"], report["credited"]),
                         ("DISPATCH_RECEIPT_DIFFERS", [inner], inner["detail"], False))

    def test_matching_limits_without_a_dispatch_record_are_not_attested(self):
        argv = self.owner_words()
        sandbox = argv[len(SCOPE):]
        runner = argv[argv.index(b"python3"):]
        settled = (os.fsencode(FIXTURE_BWRAP), *sandbox[1:])

        def attest(record):
            return self.settled(ancestor=settled, own=runner, observed=OFFLINE, record=record)

        record = json.dumps({"command": self.owner.decode("latin-1"), "nonce": NONCE,
                             "argv": [word.decode("latin-1") for word in argv]})
        expected = roundtrip.Dispatch(self.owner, argv, NONCE)
        with patch.dict(os.environ):
            os.environ.pop(roundtrip.DISPATCH, None)
            unrecorded = attest(roundtrip.HANDED_OFF)
        recorded = attest(expected)
        with patch.dict(os.environ, {roundtrip.DISPATCH: record}):
            self.assertEqual(roundtrip.handed_off(), expected)
            from_environment = attest(roundtrip.HANDED_OFF)
        with patch.dict(os.environ, {roundtrip.DISPATCH: "{not json"}):
            damaged = attest(roundtrip.HANDED_OFF)
        self.assertEqual(unrecorded["status"], "DISPATCH_UNRECORDED", unrecorded)
        self.assertEqual(recorded["status"], "ATTESTED", recorded)
        self.assertEqual((unrecorded["sandbox"], unrecorded["command_sha256"], unrecorded["dispatch"]),
                         (OFFLINE, None, None))
        self.assertEqual(recorded["nonce"], NONCE)
        self.assertEqual(from_environment, recorded)
        self.assertEqual((unrecorded["arrival"], unrecorded["sandbox"]), (recorded["arrival"], recorded["sandbox"]))
        for inner, status, credited in ((recorded, "PASS", True), (unrecorded, "ATTESTATION_UNVERIFIED", False)):
            with self.subTest(dispatch=inner["status"]):
                launch = roundtrip.Launch(self.owner, 0, attestation_line(inner) + PASSING, argv, NONCE)
                with (patch.object(roundtrip.shutil, "which", side_effect={"bwrap": FIXTURE_BWRAP}.get),
                      patch.object(roundtrip, "words", return_value=argv),
                      patch("subprocess.Popen", **NO_PROCESS) as spawn):
                    credit = roundtrip.credit(launch)
                    replay = roundtrip.replay(self.raw, root=ROOT, launcher=lambda command, *, cwd: launch)
                spawn.assert_not_called()
                self.assertEqual(credit, {"rc": 0, "tests_run": 3, "terminal": "OK", "stages": 1, "credited": credited})
                self.assertEqual(self.counted(replay), outcome(status, rc=0, tests=3, terminal="OK", stages=1,
                                                              credited=credited))
        self.assertEqual((damaged["status"], damaged["reason"]), ("REFUSED", "dispatch_record_damaged"))
        for nonce in (None, "", "invalid"):
            with self.subTest(nonce=nonce):
                with patch.dict(os.environ, {roundtrip.DISPATCH: json.dumps(json.loads(record) | {"nonce": nonce})}):
                    damaged = attest(roundtrip.HANDED_OFF)
                self.assertEqual((damaged["status"], damaged["reason"]), ("REFUSED", "dispatch_record_damaged"))

    def test_attest_refuses_an_owner_that_is_not_the_pinned_entry(self):
        argv = roundtrip.offline_command(ROOT)
        sandbox = argv[len(SCOPE):]
        settled = (b"/usr/bin/bwrap", *sandbox[1:])
        runner = argv[argv.index(b"python3"):]
        quoted = self.owner.replace(b"--user", b'"--user"')
        # The launch chain and the record agree with the pinned entry. The stored owner does not.
        with Observer() as seen:
            report = self.settled(ancestor=settled, own=runner, observed=OFFLINE, record=roundtrip.Dispatch(self.owner, argv, NONCE),
                                  raw=self.owner_document(quoted))
            damaged = self.settled(ancestor=settled, own=runner, observed=OFFLINE, record=roundtrip.Dispatch(self.owner, argv, NONCE),
                                   raw=self.raw[1:])
        self.assertEqual(seen.calls, [])
        self.assertEqual((report["status"], report["detail"], report["owner_sha256"], report["command_sha256"]),
                         ("COMMAND_BYTES_DIFFER", "owner byte 12", roundtrip.digest(quoted), None))
        self.assertNotIn("arrival", report)
        self.assertEqual((damaged["status"], damaged["reason"], damaged["owner_sha256"]),
                         ("REFUSED", "owner_undecodable", None))
        with patch.object(roundtrip, "sandbox_ancestor", return_value=settled):
            absent = roundtrip.attest(self.raw, root=self.scratch(), record=roundtrip.Dispatch(self.owner, argv, NONCE))
        self.assertEqual((absent["status"], absent["reason"]), ("REFUSED", "frozen_receipt_absent"))

    def test_boundary_capture_is_the_argv_the_scope_runs(self):
        # Keep PATH closed over the fixture executables so even a failed exec cannot reach the real user bus.
        with TemporaryDirectory() as directory:
            runtime = Path(directory)
            bus = runtime / "bus"
            bash = shutil.which("bash")
            self.assertIsNotNone(bash)
            (runtime / "bash").symlink_to(bash)
            launcher = runtime / "systemd-run"
            launcher.write_text(f"#!{sys.executable} -IB\n" + SCOPE_LAUNCHER, encoding="ascii")
            launcher.chmod(0o700)
            manager = runtime / "scope-manager.py"
            manager.write_text(SCOPE_MANAGER, encoding="ascii")
            env = os.environ | {"PATH": str(runtime), "XDG_RUNTIME_DIR": str(runtime),
                                "DBUS_SESSION_BUS_ADDRESS": f"unix:path={bus}"}
            launcher_path = os.fsencode(launcher)
            paths, matching = self.capture_boundary(launcher_path, env=env, python=sys.executable)
            self.assertEqual(paths, [launcher_path] * 2)

            altered = tuple("MemorySwapMax=1" if word == "MemorySwapMax=0" else word for word in CAPTURE_WORDS)
            altered_capture = CAPTURE.replace(b"MemorySwapMax=0", b"MemorySwapMax=1", 1)
            paths, changed, _ = self.capture_dispatch(altered_capture, tuple(map(os.fsencode, altered)),
                                                      env=env, python=sys.executable)
            self.assertEqual(paths, [launcher_path])
            self.assertEqual(changed, matching | {
                "scope": changed["scope"], "memory": SCOPE_MEMORY | {"memory.swap.max": 1},
            })
            self.assertNotEqual(changed["scope"], matching["scope"])
            with self.assertRaisesRegex(AssertionError, "scope memory limits differ"):
                self.assert_scope_memory(changed)

            consumed = runtime / "consumed"
            log = consumed.read_text(encoding="ascii")
            self.assertEqual([json.loads(line) for line in log.splitlines()],
                             [list(CAPTURE_WORDS[1:])] * 2 + [list(altered[1:])])
            state = runtime / Path(changed["scope"]).name
            self.assertEqual((state / "memory.swap.max").read_text(encoding="ascii"), "1")

            self.assertFalse(bus.exists())
            scopes = set(runtime.glob("*.scope"))
            missing = subprocess.run([sys.executable, "-IB", str(manager)], env=env, capture_output=True,
                                     timeout=20, check=False)
            self.assertEqual((missing.returncode, missing.stdout, missing.stderr),
                             (1, b"", b"fixture user bus has no pending request\n"))
            self.assertEqual(consumed.read_text(encoding="ascii"), log)
            self.assertEqual(set(runtime.glob("*.scope")), scopes)

    def owner_boundary_capture(self):
        """Explicit owner check from outside bwrap, using the real user manager and scope readback."""
        self.assertIsNone(roundtrip.sandbox_ancestor(), "run the owner boundary check outside bwrap")
        launcher = shutil.which("systemd-run")
        self.assertIsNotNone(launcher, "systemd-run is required for the owner boundary check")
        self.capture_boundary(os.fsencode(launcher), env=os.environ, python=shutil.which("python3"))

    def capture_dispatch(self, command, words, *, env, python):
        exec_probe = EXEC_ARGV_PROBE + roundtrip._EXEC_SCOPE
        with (Observer() as seen,
              patch.object(roundtrip, "_EXEC_SCOPE", exec_probe),
              patch.object(roundtrip, "words", side_effect=AssertionError("prediction used as capture"))):
            receipt = roundtrip.launch(command, cwd=ROOT, env=env | {roundtrip.DISPATCH: "stale"}, timeout=20)
        self.assertEqual(len(seen.calls), 1)
        self.assertEqual(tuple(seen.calls[0][:len(roundtrip.LAUNCH)]), roundtrip.LAUNCH)
        self.assertEqual(receipt.rc, 0, receipt.output)
        self.assertEqual((receipt.command, receipt.argv), (command, words))
        # The audit hook observes each exec independently of the receipt and handoff environment.
        attempts = [json.loads(line[len(EXEC_ARGV_LINE):])
                    for line in receipt.output.splitlines() if line.startswith(EXEC_ARGV_LINE)]
        self.assertTrue(attempts, receipt.output)
        for _, exec_argv in attempts:
            self.assertEqual(tuple(bytes.fromhex(word) for word in exec_argv), words)
        self.assertRegex(receipt.nonce, r"^[0-9a-f]{32}$")
        lines = [line for line in receipt.output.splitlines() if line.startswith(roundtrip.ARRIVAL_LINE)]
        self.assertEqual(len(lines), 1, receipt.output)
        arrival = json.loads(lines[0][len(roundtrip.ARRIVAL_LINE):])
        handoff = arrival.pop("dispatch", None)
        self.assertIsInstance(handoff, str, arrival)
        self.assertEqual(json.loads(handoff), {
            "nonce": receipt.nonce, "command": command.decode("latin-1"),
            "argv": [word.decode("latin-1") for word in words]})
        runner_start = words.index(b"python3")
        self.assertIn(arrival["argv"][0], ("python3", python))
        self.assertEqual(arrival["argv"][1:], [word.decode("latin-1") for word in words[runner_start + 1:]])
        self.assertTrue(roundtrip.user_scope(arrival["scope"]), arrival["scope"])
        return [bytes.fromhex(path) for path, _ in attempts], arrival, receipt.nonce

    def assert_scope_memory(self, arrival):
        self.assertEqual(arrival["memory"], SCOPE_MEMORY, "scope memory limits differ")

    def capture_boundary(self, launcher, *, env, python):
        words = tuple(word.encode("utf-8") for word in CAPTURE_WORDS)
        self.assertIn(b"--description=roundtrip boundary capture", words)
        by_path = launcher + CAPTURE[len(b"systemd-run"):]
        arrivals = []
        paths = []
        nonces = set()
        for command, captured in ((CAPTURE, words), (by_path, (launcher, *words[1:]))):
            dispatch_paths, arrival, nonce = self.capture_dispatch(command, captured, env=env, python=python)
            self.assert_scope_memory(arrival)
            paths.extend(dispatch_paths)
            arrivals.append(arrival)
            nonces.add(nonce)
        # Same inner argv, same effective limits. Each launch gets its own scope unit.
        # Only the capture at the dispatch boundary tells the two apart.
        typed, absolute = arrivals
        self.assertEqual(typed | {"scope": None}, absolute | {"scope": None})
        self.assertNotEqual(typed["scope"], absolute["scope"])
        self.assertEqual(len(nonces), 2)
        self.assertIsNone(roundtrip.dispatch_difference(CAPTURE, words, CAPTURE, words))
        # The bytes differ at offset 0 and the expanded argv at word 0.
        self.assertEqual(roundtrip.dispatch_difference(by_path, (launcher, *words[1:]), CAPTURE, words),
                         "shell command byte 0")
        self.assertEqual(roundtrip.dispatch_difference(CAPTURE, (launcher, *words[1:]), CAPTURE, words),
                         f"dispatch word 0: {launcher!r}")
        self.assertEqual(roundtrip.dispatch_difference(CAPTURE, words[:-1], CAPTURE, words), "dispatch ended")
        return paths, typed

    def test_offline_sandbox_requires_every_isolation_witness(self):
        self.assertIs(roundtrip.offline_sandbox(OFFLINE), True)
        for label, relaxed in (
            ("shared network", {"network_namespace": False}), ("unreadable network", {"network_namespace": None}),
            ("writable root", {"root_read_only": False}),
            ("memory high", {"memory": roundtrip.LIMITS | {"memory.high": 8 << 30}}),
            ("memory max", {"memory": roundtrip.LIMITS | {"memory.max": "max"}}),
            ("swap", {"memory": roundtrip.LIMITS | {"memory.swap.max": None}}),
            ("named scope", {"scope": SCOPE_PATH.replace("r" + "a" * 32, "roundtrip")}),
            ("session scope", {"scope": "/user.slice/user-1000.slice/user@1000.service/app.slice/app-org.example.scope"}),
            ("system scope", {"scope": "/user.slice/user-1000.slice/session-1.scope/run-r" + "a" * 32 + ".scope"}),
            ("unreadable scope", {"scope": None}),
        ):
            with self.subTest(witness=label):
                self.assertIs(roundtrip.offline_sandbox(OFFLINE | relaxed), False)
        for scope in (SCOPE_PATH, "/user.slice/user-1001.slice/user@1001.service/app.slice/run-r" + "0" * 32 + ".scope"):
            self.assertIs(roundtrip.user_scope(scope), True)

    def test_isolation_readback_matches_an_independent_reading(self):
        observed = roundtrip.isolation()
        # Read the four witnesses directly, apart from the code under test.
        with open("/proc/net/dev", "rb") as handle:
            interfaces = {line.split(b":")[0].strip() for line in handle.read().splitlines()[2:]}
        self.assertEqual(observed["network_namespace"], interfaces == {b"lo"})
        self.assertEqual(observed["root_read_only"], bool(os.statvfs("/").f_flag & os.ST_RDONLY))
        with open("/proc/self/cgroup") as handle:
            path = next(line[3:].strip() for line in handle if line.startswith("0::"))
        self.assertEqual(observed["scope"], path)
        self.assertEqual(list(observed["memory"]), list(roundtrip.LIMITS))
        for name in roundtrip.LIMITS:
            try:
                with open(f"/sys/fs/cgroup{path}/{name}") as handle:
                    expected = int(handle.read().strip())
            except (OSError, ValueError):
                expected = None
            self.assertEqual(observed["memory"][name], expected, name)
        self.assertEqual(observed, {"network_namespace": interfaces == {b"lo"},
                                   "root_read_only": bool(os.statvfs("/").f_flag & os.ST_RDONLY),
                                   "scope": path, "memory": observed["memory"]})

    def test_damaged_frozen_receipt_is_refused(self):
        for label, field, value in (
            ("entry without its first byte", "frozen_entry", self.receipt["frozen_entry"][1:]),
            ("two bytes removed", "launched_entry", self.receipt["launched_entry"][:-1]),
            ("foreign digest", "frozen_sha256", self.receipt["launched_sha256"]),
            ("digest of another head", "owner_sha256_at_head", self.receipt["launched_sha256"]),
            ("wrong byte count", "frozen_bytes", 542),
            ("offset moved", "first_differing_offset", 1),
        ):
            with self.subTest(damage=label):
                damaged = {name: member for name, member in self.receipt.items()
                           if name not in ("frozen", "launched")} | {field: value}
                with self.assertRaises(roundtrip.CommandRejected) as raised:
                    roundtrip.frozen_receipt(json.dumps(damaged).encode("utf-8"))
                self.assertEqual((raised.exception.reason, raised.exception.detail),
                                 ("frozen_receipt_damaged", "retained entry, launched entry or digests disagree"))
        for label, raw in (("not JSON", b"{"), ("empty object", b"{}"), ("array", b"[]"),
                           ("entry not a string", json.dumps({"frozen_entry": 543}).encode("utf-8"))):
            with self.subTest(damage=label):
                with self.assertRaises(roundtrip.CommandRejected) as raised:
                    roundtrip.frozen_receipt(raw)
                self.assertEqual(raised.exception.reason, "frozen_receipt_damaged")

    def test_first_differing_offset_is_the_byte_not_the_word(self):
        self.assertIsNone(roundtrip.first_differing_offset(b"systemd-run", b"systemd-run"))
        self.assertEqual(roundtrip.first_differing_offset(b"systemd-run", b"ystemd-run"), 0)
        self.assertEqual(roundtrip.first_differing_offset(b"--ro-bind", b"--ro-bind "), 9)
        self.assertEqual(roundtrip.first_differing_offset(b"--bind", b"--ro-bind"), 2)


if __name__ == "__main__":
    unittest.main(defaultTest="RoundtripCases.owner_boundary_capture")
