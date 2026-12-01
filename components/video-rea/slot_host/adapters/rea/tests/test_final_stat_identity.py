# SPDX-License-Identifier: AGPL-3.0-only
"""Final stat identity: the ancestry walk accepts bwrap or the end of a chain only from a validated stat."""

import os
import unittest
from unittest.mock import patch

from slot_host.adapters.rea import command_roundtrip as roundtrip
from slot_host.adapters.rea.tests import command_roundtrip_cases as cases

ROOT = roundtrip.ROOT
SCOPE = roundtrip.SCOPE
BWRAP = b"/usr/bin/bwrap"
# Above every pid a host can number, so that no hermetic process shares its number with the test runner.
SHELL = (1 << 31) + 31337
FINAL = (1 << 31) + 1
OTHER = (1 << 31) + 7
UNREADABLE = "sandbox_ancestry_unreadable"
NESTED = "nested_sandbox"
# Every process state of proc_pid_stat(5), one character each.
STATES = (b"R", b"S", b"D", b"Z", b"T", b"t", b"W", b"X", b"x", b"K", b"P", b"I")


def stat(pid: int, parent: int, comm: bytes = b"a comm with a ) and a space") -> bytes:
    """A stat record whose comm holds a space and a parenthesis, as a real comm may."""
    return b"%d (%s) S %d %d %d 0" % (pid, comm, parent, pid, pid)


def kernel_stat(pid: int, parent: int, comm: bytes = b"systemd") -> bytes:
    """One stat record as the kernel writes it: every field of proc_pid_stat(5) and one closing newline.

    49 numbers follow the state. pgrp and session name the process, and tpgid, priority and nice are below
    zero, as the host writes them for most of its processes.
    """
    numbers = [b"0"] * 49
    for field, value in ((4, parent), (5, pid), (6, pid), (8, -1), (18, -100), (19, -20)):
        numbers[field - 4] = b"%d" % value
    return b"%d (%s) S %s\n" % (pid, comm, b" ".join(numbers))


def process(*argv: bytes, record: bytes | None) -> dict:
    return {"cmdline": b"\0".join(argv) + b"\0", "stat": record}


def init(comm: bytes = b"systemd") -> dict:
    """An ordinary final process: one executable word and a stat record whose parent is 0."""
    return process(b"/sbin/init", record=stat(FINAL, 0, comm))


def chain(final: dict, comms: tuple = (b"python3", b"bash"), written=stat) -> dict:
    """Records of a hermetic launch chain: this process, one shell, then one final process.

    comms names the comm of this process and of the shell, in that order. written builds each stat record.
    """
    me = os.getpid()
    return {me: process(b"python3", b"-B", b"-m", b"unittest", record=written(me, SHELL, comms[0])),
            SHELL: process(b"/bin/bash", b"-c", b"unit", record=written(SHELL, FINAL, comms[1])),
            FINAL: final}


def reads(*pids: int) -> list:
    """The records of each pid the walk reads: its cmdline, then its stat."""
    return [(pid, name) for pid in pids for name in ("cmdline", "stat")]


def restated(records: dict, pid: int, record: bytes | None) -> dict:
    """The same chain with another stat record for pid. Its cmdline and every other record stay."""
    return records | {pid: process(*records[pid]["cmdline"].split(b"\0")[:-1], record=record)}


class FinalStatIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (ROOT / roundtrip.OWNER).read_bytes()
        cls.owner = roundtrip.decode_owner(cls.raw)

    def counted(self, report: dict) -> dict:
        return {name: report[name] for name in cases.COUNTED}

    def passing_launch(self) -> dict:
        """A scope dispatch double: one matching in-situ attestation and then a passing terminal."""
        argv = roundtrip.offline_command(ROOT)
        with (patch.object(roundtrip, "sandbox_ancestor", return_value=argv[len(SCOPE):]),
              patch.object(roundtrip, "_argv", return_value=argv[argv.index(b"python3"):]),
              patch.object(roundtrip, "isolation", return_value=cases.OFFLINE)):
            in_situ = roundtrip.attest(self.raw, root=ROOT,
                                       record=roundtrip.Dispatch(self.owner, argv, cases.NONCE))
        launched = roundtrip.Launch(self.owner, 0, cases.attestation_line(in_situ) + cases.PASSING,
                                    argv, cases.NONCE)
        return dict(return_value=launched)

    def replayed(self, records: dict, **launch):
        """replay of the owner bytes with the default launcher over hermetic records, spying on _launch_scope.

        launch configures the spy: either a double that returns a receipt, or cases.NO_PROCESS, which fails
        the test when a refusal reaches the launcher.
        """
        proc = cases.Proc(records)
        with (patch.object(roundtrip, "_proc_record", proc),
              patch.object(roundtrip, "_launch_scope", **launch) as launch_scope):
            report = roundtrip.replay(self.raw, root=ROOT)
        return proc, launch_scope, report

    def refused(self, records: dict, last: list):
        """The walk stops after its last read, refuses the ancestry and dispatches nothing."""
        proc, launch_scope, report = self.replayed(records, **cases.NO_PROCESS)
        self.assertEqual(proc.reads, last)
        self.assertEqual(launch_scope.call_count, 0)
        self.assertEqual(self.counted(report), cases.outcome("REFUSED", reason=UNREADABLE, starts=(1, 0)))
        return proc

    def nested(self, records: dict, last: list):
        """The walk stops after its last read, reports the nested sandbox and dispatches nothing."""
        proc, launch_scope, report = self.replayed(records, **cases.NO_PROCESS)
        self.assertEqual(proc.reads, last)
        self.assertEqual(launch_scope.call_count, 0)
        self.assertEqual(self.counted(report), cases.outcome("REFUSED", reason=NESTED, starts=(1, 0)))

    def launched_once(self, records: dict, launch: dict):
        """The walk reads every record of the chain and hands the owner bytes to the scope launcher once."""
        proc, launch_scope, report = self.replayed(records, **launch)
        self.assertEqual(proc.reads, reads(*records))
        self.assertEqual(launch_scope.call_count, 1)
        self.assertEqual((launch_scope.call_args.args, launch_scope.call_args.kwargs["cwd"]),
                         ((self.owner,), ROOT))
        self.assertEqual(self.counted(report), cases.outcome("PASS", starts=(1, 0), rc=0, tests=3, terminal="OK",
                                                             stages=1, credited=True))

    def test_readable_bwrap_is_reported_as_a_nested_sandbox_only_after_its_own_stat(self):
        me = os.getpid()
        # The chain of the frozen owner command: bwrap runs the suite below the final process.
        below = chain(init())
        below[SHELL] = process(BWRAP, b"--ro-bind", b"/", b"/", record=stat(SHELL, FINAL))
        for label, records, last in (
            ("bwrap is the final process", chain(process(BWRAP, record=stat(FINAL, 0))), reads(me, SHELL, FINAL)),
            ("bwrap runs the suite below the final process", below, reads(me, SHELL)),
        ):
            with self.subTest(bwrap=label):
                self.nested(records, last)

    def test_final_bwrap_with_an_unreadable_stat_refuses_the_ancestry_before_dispatch(self):
        # Only the stat of the final bwrap differs from the readable arm.
        for label, final in (("stat denied", process(BWRAP, record=None)),
                             ("stat absent", {"cmdline": BWRAP + b"\0"})):
            with self.subTest(unreadable=label):
                self.refused(chain(final), reads(os.getpid(), SHELL, FINAL))

    def test_final_bwrap_whose_stat_names_another_process_refuses_the_ancestry(self):
        me = os.getpid()
        for label, named in (("another process", OTHER), ("the shell", SHELL), ("this process", me)):
            with self.subTest(names=label):
                self.refused(chain(process(BWRAP, record=stat(named, 0))), reads(me, SHELL, FINAL))

    def test_final_bwrap_without_a_comm_delimiter_refuses_the_ancestry(self):
        me = os.getpid()
        # The numeric parent 0 stays where the walk reads it. Only one delimiter is gone.
        for label, record in (("opening", b"%d bwrap) S 0 %d %d 0" % (FINAL, FINAL, FINAL)),
                              ("closing", b"%d (bwrap S 0 %d %d 0" % (FINAL, FINAL, FINAL))):
            with self.subTest(delimiter=label):
                self.refused(chain(process(BWRAP, record=record)), reads(me, SHELL, FINAL))

    def test_ordinary_final_ancestor_reaches_the_launcher_once_only_through_valid_stats(self):
        me, launch = os.getpid(), self.passing_launch()
        # The fields follow the last parenthesis of a comm, whatever the comm holds before it.
        spaced, trap = b"a comm with a ) and a space", b"x) S 0 (y"
        for label, comms, final in (
            ("plain comms", (b"python3", b"bash"), b"systemd"),
            ("a space and a parenthesis in every comm", (spaced,) * 2, spaced),
            ("a comm that ends like a record prefix", (trap,) * 2, trap),
            ("a newline in every comm", (b"py\nthon3", b"ba\nsh"), b"sys\ntemd"),
        ):
            with self.subTest(accepted=label):
                self.launched_once(chain(init(final), comms), launch)
        for state in STATES:
            with self.subTest(accepted=f"state {state!r}"):
                final = b"%d (systemd) %s 0 %d %d 0" % (FINAL, state, FINAL, FINAL)
                self.launched_once(chain(process(b"/sbin/init", record=final)), launch)
        order = (me, SHELL, FINAL)
        for label, pid, record in (
            # The numeric parent of each record is kept. Only the identity of the record is wrong.
            ("this process names another process", me, b"%d (python3) S %d %d %d 0" % (OTHER, SHELL, me, me)),
            ("the shell names another process", SHELL, b"%d (bash) S %d %d %d 0" % (OTHER, FINAL, SHELL, SHELL)),
            ("the final process names another process", FINAL, b"%d (systemd) S 0 %d %d 0" % (OTHER, FINAL, FINAL)),
            ("this process lost its opening delimiter", me, b"%d python3) S %d %d %d 0" % (me, SHELL, me, me)),
            ("the shell lost its opening delimiter", SHELL, b"%d bash) S %d %d %d 0" % (SHELL, FINAL, SHELL, SHELL)),
            ("the final process lost its opening delimiter", FINAL, b"%d systemd) S 0 %d %d 0" % (FINAL, FINAL, FINAL)),
            ("the final process has no state", FINAL, b"%d (systemd) 0 %d %d 0" % (FINAL, FINAL, FINAL)),
            ("the state of the final process is a digit", FINAL, b"%d (systemd) 5 0 %d %d 0" % (FINAL, FINAL, FINAL)),
            ("the state of the final process is not a process state",
             FINAL, b"%d (systemd) Q 0 %d %d 0" % (FINAL, FINAL, FINAL)),
            ("the final process has no parent", FINAL, b"%d (systemd) S" % FINAL),
            ("the parent of the final process carries a plus sign",
             FINAL, b"%d (systemd) S +0 %d %d 0" % (FINAL, FINAL, FINAL)),
            ("the parent of the final process has leading zeros",
             FINAL, b"%d (systemd) S 00 %d %d 0" % (FINAL, FINAL, FINAL)),
            # A comm that ends like a record prefix hides a negative parent behind its first parenthesis.
            ("the shell comm hides a negative parent",
             SHELL, b"%d (x) S 0 (y) S -1 %d %d 0" % (SHELL, SHELL, SHELL)),
        ):
            with self.subTest(refused=label):
                self.refused(restated(chain(init()), pid, record), reads(*order[:order.index(pid) + 1]))

    def test_negative_parent_is_refused_on_the_record_before_any_read_of_that_process(self):
        order = (os.getpid(), SHELL, FINAL)
        for label, pid in (("the final process", FINAL), ("the shell", SHELL)):
            with self.subTest(names=label):
                proc = self.refused(restated(chain(init()), pid, stat(pid, -1)),
                                    reads(*order[:order.index(pid) + 1]))
                self.assertEqual([asked for asked in proc.reads if asked[0] <= 0], [])

    def test_text_after_the_stat_fields_refuses_the_ancestry_before_dispatch(self):
        me, launch = os.getpid(), self.passing_launch()
        # Every record as the kernel writes it: 49 numbers after the state, some below zero, one closing newline.
        complete = chain(process(b"/sbin/init", record=kernel_stat(FINAL, 0)), written=kernel_stat)
        record = complete[FINAL]["stat"]
        self.assertEqual((len(record.rpartition(b")")[2].split()), record.count(b"\n"), b" -100 " in record),
                         (50, 1, True))
        for label, records in (("plain comms", complete),
                               ("a space, a parenthesis and a newline in every comm",
                                chain(process(b"/sbin/init", record=kernel_stat(FINAL, 0, b"sys\ntemd) (x")),
                                      (b"py\nthon3 (x", b"ba sh\n) y"), written=kernel_stat))):
            with self.subTest(accepted=label):
                self.launched_once(records, launch)
        final = stat(FINAL, 0)
        # Not among these arms: text that ends with ), a process state and a parent. The fields follow the last )
        # of the record, so such text closes a comm that holds it, and the record is one stat line of that comm.
        for label, record in (
            # The numeric parent 0 and every field before it stay where the walk reads them.
            ("a line of text after the fields", final + b"\nextra line\n"),
            ("a line of text after the closing newline", kernel_stat(FINAL, 0) + b"extra line\n"),
            ("a number on the next line", final + b"\n0"),
            ("a parenthesis in the text after the fields", final + b"\n(x) text\n"),
            ("a word after the last field", final + b" extra"),
            ("a field that is not a number", final[:-1] + b"x"),
            ("a carriage return before the newline", final + b"\r\n"),
            ("a second newline", kernel_stat(FINAL, 0) + b"\n"),
        ):
            with self.subTest(refused=label):
                self.refused(chain(process(b"/sbin/init", record=record)), reads(me, SHELL, FINAL))

    def test_text_after_the_fields_of_any_visited_stat_refuses_the_ancestry(self):
        me = os.getpid()
        extra = b"\nextra line\n"
        below = chain(init())
        below[SHELL] = process(BWRAP, b"--ro-bind", b"/", b"/", record=kernel_stat(SHELL, FINAL) + extra)
        # A bwrap is reported only from a record that is one stat line. From any other it is refused.
        for label, records, last in (
            ("this process", restated(chain(init()), me, stat(me, SHELL) + extra), reads(me)),
            ("the shell", restated(chain(init()), SHELL, stat(SHELL, FINAL) + extra), reads(me, SHELL)),
            ("the final bwrap", chain(process(BWRAP, record=stat(FINAL, 0) + extra)), reads(me, SHELL, FINAL)),
            ("bwrap below the final process", below, reads(me, SHELL)),
        ):
            with self.subTest(refused=label):
                self.refused(records, last)

    def test_cycle_control_is_retained_through_validated_stats(self):
        me = os.getpid()
        for label, parent in (("a process is its own parent", SHELL), ("two processes name each other", me)):
            with self.subTest(cycle=label):
                self.refused(restated(chain(init()), SHELL, stat(SHELL, parent)), reads(me, SHELL))
        # A bwrap ends the walk once its own stat passed. The cycle behind it is never followed.
        self.nested(chain(process(BWRAP, record=stat(FINAL, SHELL))), reads(me, SHELL, FINAL))
