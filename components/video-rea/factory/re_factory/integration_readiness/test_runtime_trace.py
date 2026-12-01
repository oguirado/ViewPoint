# SPDX-License-Identifier: AGPL-3.0-only
"""Byte-framing and ordered-dispatch controls for the runtime trace reader.

Every stream here is made in memory by ``FakeTracer``, which spells the wire
grammar with literals of its own, and every expected list is authored by hand
in bytes. The reason strings a test expects are written by hand as well, never
read back from the reader. No tracer, runner or discovery command runs: the
fixture stands for the bytes a tracer would retain, including 0xc3 in pathnames.

The receipt of the surface, ``UNIT_RESULT.json``, is parsed once by
``ReceiptTests``, which compares its eight reason fields with the reader's
verdicts on these bytes. One control starts a child interpreter that runs this
suite's own unittest discovery with the reader's import refused; it is the only
process the module starts, and no tracer, runner or host discovery is reached.
"""

from collections import UserDict
from contextlib import ExitStack
from hashlib import sha256
import json
import os
import random
import re
import subprocess
import sys
import types
import unittest
from unittest.mock import patch
import zlib

if __package__:
    from . import runtime_trace
else:  # unittest discovery imports this directory as the top level
    import runtime_trace


# The public reason strings, spelled by hand and never read back from the reader: they are the
# oracle. Names borrowed from the reader pass a reader that answers a torn frame with the
# dispatches' code and a moved whole frame with the framing code.
SHAPE = "RUNTIME_TRACE_SHAPE"
LIVE = "LIVE_PATH_REFUSED"
EXIT = "RUNTIME_TRACE_EXIT"
DIGEST = "RUNTIME_TRACE_DIGEST"
BINDING = "RUNTIME_TRACE_BINDING"
FRAME = "RUNTIME_TRACE_FRAME"
DISPATCHES = "RUNTIME_TRACE_DISPATCHES"
# Every (code, defect) the reader may name, by the same hand.
TABLE = frozenset({
    (SHAPE, "KEYS"), (SHAPE, "FIELD"),
    (LIVE, "SCOPE"), (LIVE, "LIVE_CAPTURE"),
    (EXIT, "TRACER_EXIT"),
    (DIGEST, "RAW_DIGEST"),
    (BINDING, "RUN_BINDING"),
    (FRAME, "HEADER"), (FRAME, "ANCHOR"), (FRAME, "KIND"), (FRAME, "LIMIT"), (FRAME, "TORN"),
    (FRAME, "CHECKSUM"), (FRAME, "SEQUENCE"), (FRAME, "BODY"), (FRAME, "TERMINAL"),
    (DISPATCHES, "COUNT"), (DISPATCHES, "REMOVED"), (DISPATCHES, "DUPLICATED"),
    (DISPATCHES, "UNKNOWN"), (DISPATCHES, "REORDERED"),
})

# The bound run: synthetic, in the reader's admitted forms.
TREE = "0123456789abcdef0123456789abcdef01234567"
OTHER_TREE = "fedcba9876543210fedcba9876543210fedcba98"
RUN_ID = "fixture-discovery-0001"
OTHER_RUN = "fixture-discovery-0002"
REPORT = sha256(b'{"status": "PASS"}\n').hexdigest()
OTHER_REPORT = sha256(b'{"status": "HOLD"}\n').hexdigest()
RUN = {"tree": TREE, "run_id": RUN_ID, "report_sha256": REPORT}
FOREIGN = {"tree": OTHER_TREE, "run_id": OTHER_RUN, "report_sha256": OTHER_REPORT}

PYTHON = "/usr/bin/python3"
# The launches of the scripted run as the harness writes them, in order. Two
# pathnames reach the tracer as UTF-8 with 0xc3 as their lead byte, and so does one
# argument; one pathname carries a lone 0xc3, which is not UTF-8 at all. Two
# launches are the same launch.
SCRIPT = (
    (PYTHON, ("python3", "-IB", "components/video-rea/slot_host/retention_fixture/run.py", "--workspace",
              "/tmp/rea-fixture/workspace", "--discover", "slot_host/runtime")),
    (PYTHON, ("python3", "-B", "-m", "unittest", "slot_host.runtime.tests.test_fixture_rows")),
    ("/tmp/rea-fixture/a\u00f1o/bin/child", ("child", "--workspace", "/tmp/rea-fixture/a\u00f1o")),
    ("/tmp/rea-fixture/caf\u00e9/bin/python3", ("python3", "-B", "-c", "pass")),
    (b"/tmp/rea-fixture/caf\xc3/bin/child", ("child", "--lone-0xc3")),
    (PYTHON, ("python3", "-B", "-c", "pass")),
    (PYTHON, ("python3", "-B", "-c", "pass")),
    ("/bin/sh", ("sh", "-c", "exit 0")),
)
# The same launches as the independent observer authors them: the bytes each
# dispatch must equal. Written here by hand, not read back from the stream.
EXPECTED = (
    (b"/usr/bin/python3", (b"python3", b"-IB", b"components/video-rea/slot_host/retention_fixture/run.py",
                           b"--workspace", b"/tmp/rea-fixture/workspace", b"--discover", b"slot_host/runtime")),
    (b"/usr/bin/python3", (b"python3", b"-B", b"-m", b"unittest", b"slot_host.runtime.tests.test_fixture_rows")),
    (b"/tmp/rea-fixture/a\xc3\xb1o/bin/child", (b"child", b"--workspace", b"/tmp/rea-fixture/a\xc3\xb1o")),
    (b"/tmp/rea-fixture/caf\xc3\xa9/bin/python3", (b"python3", b"-B", b"-c", b"pass")),
    (b"/tmp/rea-fixture/caf\xc3/bin/child", (b"child", b"--lone-0xc3")),
    (b"/usr/bin/python3", (b"python3", b"-B", b"-c", b"pass")),
    (b"/usr/bin/python3", (b"python3", b"-B", b"-c", b"pass")),
    (b"/bin/sh", (b"sh", b"-c", b"exit 0")),
)
COUNT = len(EXPECTED)
# Positions in the dispatch list; in the stream each is one frame later.
UNITTEST = 1
ANO, CAFE, LONE = 2, 3, 4
UTF8 = (ANO, CAFE)
NON_ASCII = (ANO, CAFE, LONE)
FIRST_REPEAT, LAST_REPEAT = 5, 6
# A launch the expected list does not name.
UNKNOWN_LAUNCH = ("/bin/fixture-unknown", ("fixture-unknown", "--not-expected"))
UNKNOWN_IDENTITY = (b"/bin/fixture-unknown", (b"fixture-unknown", b"--not-expected"))
# What a process start goes through on this host.
LAUNCHERS = ("fork", "forkpty", "execv", "execve", "execvp", "execvpe", "execl", "execlp", "execlpe",
             "posix_spawn", "posix_spawnp", "system")
LIVE_REFUSAL = {"status": "HOLD", "reasons": [LIVE],
                "findings": [{"code": LIVE, "path": "capture", "defect": "LIVE_CAPTURE"}], "dispatches": None}


class FakeTracer:
    """The fixture tracer in memory: it frames the scripted launches and starts nothing.

    It is the wire grammar's own encoder and spells the grammar with literals
    of its own, not the reader's. A frame is the magic, the kind, the length,
    the payload and the checksum. ``spans`` holds each frame's ``(start, end)``
    in ``raw``: the header is frame 0, dispatch ``i`` is frame ``i + 1`` and
    the terminal is last, so a test can cut or splice one frame.
    """

    MAGIC = b"RTF1"
    HEADER, DISPATCH, TERMINAL = 1, 2, 3

    def __init__(self, script=SCRIPT):
        self.count = len(script)
        stream, self.spans = bytearray(), []
        for kind, payload in self.records(script):
            frame = self.frame(kind, payload)
            self.spans.append((len(stream), len(stream) + len(frame)))
            stream += frame
        self.raw = bytes(stream)
        self.last = len(self.spans) - 1

    def records(self, script):
        yield self.HEADER, b"re.runtime_trace/v1"
        for launch in script:
            yield self.DISPATCH, self.body(*launch)
        yield self.TERMINAL, len(script).to_bytes(4, "big")

    @classmethod
    def frame(cls, kind, payload):
        head = bytes([kind]) + len(payload).to_bytes(4, "big")
        return cls.MAGIC + head + payload + zlib.crc32(head + payload).to_bytes(4, "big")

    @staticmethod
    def body(executable, argv):
        """Text is encoded as the harness writes it, UTF-8; bytes are kept as they are."""
        def kept(value):
            return value.encode("utf-8") if type(value) is str else value
        pathname = kept(executable)
        arguments = [kept(argument) for argument in argv]
        return (len(pathname).to_bytes(2, "big") + pathname + len(arguments).to_bytes(2, "big")
                + b"".join(len(argument).to_bytes(2, "big") + argument for argument in arguments))

    def payload(self, frame):
        start, end = self.spans[frame]
        return self.raw[start + 9:end - 4]

    def spliced(self, start, end, replacement=b""):
        """The stream with its bytes from ``start`` to ``end`` replaced."""
        return self.raw[:start] + replacement + self.raw[end:]

    def reframed(self, frame, replacement=b""):
        """The stream with one whole frame replaced; with nothing unless given."""
        start, end = self.spans[frame]
        return self.spliced(start, end, replacement)

    def without(self, dispatch):
        return self.reframed(dispatch + 1)

    def repeated(self, dispatch):
        """The dispatch's frame, twice in a row."""
        start, end = self.spans[dispatch + 1]
        return self.spliced(end, end, self.raw[start:end])

    def replaced(self, dispatch, launch):
        """Another launch's frame in the place of the dispatch's."""
        return self.reframed(dispatch + 1, self.frame(self.DISPATCH, self.body(*launch)))

    def swapped(self, dispatch, other):
        """Two dispatch frames with their places exchanged."""
        (first, second), (third, fourth) = self.spans[dispatch + 1], self.spans[other + 1]
        return (self.raw[:first] + self.raw[third:fourth] + self.raw[second:third] + self.raw[first:second]
                + self.raw[fourth:])

    def moved(self, dispatch, before):
        """The dispatch's frame taken out and put back just before another dispatch's."""
        start, end = self.spans[dispatch + 1]
        rest = self.reframed(dispatch + 1)
        at = self.spans[before + 1][0] - (end - start if before > dispatch else 0)
        return rest[:at] + self.raw[start:end] + rest[at:]

    def counted(self, count):
        """The stream under a terminal that claims another number of dispatches."""
        return self.reframed(self.last, self.frame(self.TERMINAL, count.to_bytes(4, "big")))


def retained(digested, **changes):
    """The capture the harness retains for the bound run.

    ``raw`` is ``digested`` and ``raw_sha256`` is taken over it, so a changed
    stream carries its own digest unless a test names another ``raw``.
    """
    record = {"scope": "offline_fixture", "tree": TREE, "run_id": RUN_ID, "report_sha256": REPORT,
              "tracer_exit": 0, "raw_sha256": sha256(digested).hexdigest(), "raw": digested}
    record.update(changes)
    return record


def finding(code, path, defect):
    return {"code": code, "path": path, "defect": defect}


# The receipt of this surface and the two records of its trace units. A later unit that appends its
# own receipt holds this one in prior_receipts, so a record is found by its unit, not by its place.
MODULE = "test_runtime_trace"
RECEIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "UNIT_RESULT.json")
UNIT = "SLOT_TRACE_RECEIPT_TYPES_B9"
REPAIRED = "SLOT_TRACE_FRAME_AND_ORDER_B8"
# The eight reason fields of the receipt, in the unit's order, and the one code each names alone.
FIELDS = ("negatives.frame_truncated.reasons", "negatives.frame_damaged_inside.reasons",
          "negatives.dispatch_removed.reasons", "negatives.dispatch_duplicated.reasons",
          "negatives.dispatch_reordered.reasons", "negatives.dispatch_unknown_identity.reasons",
          "oracles.exact_reason_oracle.truncation", "oracles.exact_reason_oracle.substitutions")
FRAME_FIELDS = FIELDS[0], FIELDS[1], FIELDS[6]
DISPATCH_FIELDS = FIELDS[2], FIELDS[3], FIELDS[4], FIELDS[5], FIELDS[7]
WANTED = {**dict.fromkeys(FRAME_FIELDS, FRAME), **dict.fromkeys(DISPATCH_FIELDS, DISPATCHES)}

# The import control: a child interpreter runs this suite's own discovery with the reader's import
# refused and reports what it ran. The variable marks that child, so the method that starts the
# control never starts another from inside it should the refusal stop taking.
CONTROL = "RF_TRACE_RECEIPT_IMPORT_CONTROL"
LOADER_CONTROL = r'''
import io, json, sys, unittest


class Refused:
    def find_spec(self, name, path=None, target=None):
        if name == "runtime_trace" or name.endswith(".runtime_trace"):
            raise ImportError("the import of runtime_trace is refused for this control")


class Result(unittest.TextTestResult):
    def __init__(self, *arguments, **options):
        self.ran, self.raised = [], []
        super().__init__(*arguments, **options)

    def startTest(self, test):
        self.ran.append(test.id())
        super().startTest(test)

    def addError(self, test, err):
        self.raised.append([test.id(), type(test).__module__ + "." + type(test).__qualname__, err[0].__name__,
                            str(err[1]).splitlines()[0], str(err[1]).splitlines()[-1]])
        super().addError(test, err)


class Runner(unittest.TextTestRunner):
    resultclass = Result

    def __init__(self, **options):
        super().__init__(stream=io.StringIO(), **options)


sys.meta_path.insert(0, Refused())
program = unittest.main(module=None, argv=["unittest", "discover", "-s", sys.argv[1], "-p", sys.argv[2], "-v"],
                        testRunner=Runner, exit=False)
result = program.result
print(json.dumps({"ran": result.ran, "tests_run": result.testsRun, "errors": len(result.errors),
                  "failures": len(result.failures), "skipped": len(result.skipped),
                  "error": result.raised[0] if len(result.raised) == 1 else None}))
'''
# What the control must answer: the loader's one placeholder, and no method of this module.
LOADER_ERROR = ["unittest.loader._FailedTest." + MODULE, "unittest.loader._FailedTest", "ImportError",
                "Failed to import test module: " + MODULE,
                "ImportError: the import of runtime_trace is refused for this control"]
LOADER_OUTCOME = {"ran": LOADER_ERROR[:1], "tests_run": 1, "errors": 1, "failures": 0, "skipped": 0,
                  "error": LOADER_ERROR}


def at(record, path):
    """The value at a dotted path of a receipt record."""
    for name in path.split("."):
        record = record[name]
    return record


def replaced(record, path, value):
    """The record with the field at ``path`` changed: a copy along the path, everything else shared."""
    head, _, name = path.partition(".")
    if not name:
        return dict(record, **{head: value})
    return dict(record, **{head: replaced(record[head], name, value)})


def held(document):
    """The receipt document and every prior receipt it holds, the nearest first."""
    yield document
    for prior in (document.get("prior_receipts") if type(document) is dict else None) or ():
        yield from held(prior)


def own_record(document):
    """The record of this unit's receipt, found by its unit wherever a later receipt holds it.

    While that record is absent, the record of the unit this one repaired stands
    in: the tests then run against it and fail on what it gets wrong.
    """
    for record in held(document):
        if type(record) is dict and record.get("unit") in (UNIT, REPAIRED):
            return record
    raise LookupError("the receipt holds no record of " + UNIT + " or " + REPAIRED)


def receipt_streams():
    """The FakeTracer bytes each reason field of the receipt describes, by field.

    They are the streams of the tests that produced the field: every proper
    prefix of the stream for a truncation, the frames damaged inside, and the
    whole frames removed, repeated, moved or replaced.
    """
    tracer = FakeTracer()
    prefixes = [tracer.raw[:cut] for cut in range(len(tracer.raw))]
    cafe = tracer.spans[CAFE + 1]
    damaged = [tracer.spliced(cafe[1] - 5, cafe[1] - 4)]
    for dispatch in range(COUNT):
        start, _ = tracer.spans[dispatch + 1]
        damaged += [tracer.spliced(start + 9, start + 9 + lost) for lost in (1, 2, 7)]
    payload = tracer.payload(UNITTEST + 1)
    damaged.append(tracer.reframed(UNITTEST + 1, tracer.frame(tracer.DISPATCH, payload[:-3])))
    removed = [tracer.without(dispatch) for dispatch in range(COUNT)]
    repeated = [tracer.repeated(dispatch) for dispatch in range(COUNT)]
    moved = [tracer.moved(dispatch, COUNT - 1 if dispatch == 0 else 0) for dispatch in range(COUNT)]
    unknown = [tracer.replaced(dispatch, UNKNOWN_LAUNCH) for dispatch in range(COUNT)]
    exchanges = [tracer.swapped(dispatch, dispatch + 1) for dispatch in range(COUNT - 1)
                 if EXPECTED[dispatch] != EXPECTED[dispatch + 1]]
    return {
        "negatives.frame_truncated.reasons": prefixes,
        "negatives.frame_damaged_inside.reasons": damaged,
        "negatives.dispatch_removed.reasons": removed,
        "negatives.dispatch_duplicated.reasons": repeated,
        "negatives.dispatch_reordered.reasons": moved + exchanges,
        "negatives.dispatch_unknown_identity.reasons": unknown,
        "oracles.exact_reason_oracle.truncation": prefixes,
        "oracles.exact_reason_oracle.substitutions": removed + repeated + moved + unknown,
    }


def reason_defects(record, verdicts):
    """The reason fields of ``record`` that are not the JSON arrays the reader answered.

    A field stands only as a list equal to every verdict's own ``reasons``: text
    that spells the list, a list of another form, or another field's array is a defect.
    """
    return [field for field, asked in verdicts.items()
            if type(at(record, field)) is not list or any(at(record, field) != verdict["reasons"] for verdict in asked)]


class TraceCase(unittest.TestCase):
    def setUp(self):
        self.tracer = FakeTracer()

    def read(self, raw):
        return runtime_trace.read_trace(raw)

    def verify(self, capture, expected=EXPECTED, binding=RUN):
        verdict = runtime_trace.verify_trace(capture, binding=binding, expected=expected)
        # Whatever a test asks for, the reader names no defect outside its table.
        self.assertLessEqual({(item["code"], item["defect"]) for item in verdict["findings"]}, TABLE, verdict)
        return verdict

    def assertVerified(self, capture, expected=EXPECTED, binding=RUN):
        verdict = self.verify(capture, expected, binding)
        self.assertEqual(verdict, {"status": "OK", "reasons": [], "findings": [],
                                   "dispatches": [(path, tuple(argv)) for path, argv in expected]}, verdict)
        return verdict

    def assertHeld(self, verdict, *findings):
        """Held, with exactly these findings and their own distinct codes in order.

        Each finding is ``(code, path, defect)``. A refused stream is not read
        unless the refusal is about its dispatches.
        """
        self.assertEqual(verdict["status"], "HOLD", verdict)
        self.assertEqual(verdict["findings"], [finding(*item) for item in findings], verdict)
        self.assertEqual(verdict["reasons"], list(dict.fromkeys(item[0] for item in findings)), verdict)
        if findings[0][0] == DISPATCHES:
            self.assertIsInstance(verdict["dispatches"], list, verdict)
        else:
            self.assertIsNone(verdict["dispatches"], verdict)

    def assertRefused(self, capture, code, *findings, expected=EXPECTED, binding=RUN):
        """Held for exactly ``code``: these are its ``(path, defect)`` findings when any are given."""
        verdict = self.verify(capture, expected, binding)
        if findings:
            self.assertHeld(verdict, *[(code, path, defect) for path, defect in findings])
        else:
            self.assertEqual(verdict["status"], "HOLD", verdict)
            self.assertEqual(verdict["reasons"], [code], verdict)
            if code != DISPATCHES:
                self.assertIsNone(verdict["dispatches"], verdict)
        return verdict

    def assertFrames(self, raw, defect, offset):
        """The stream does not frame: the reader alone refuses it, at one offset, for one defect."""
        self.assertHeld(self.read(raw), (FRAME, f"raw[{offset}]", defect))
        self.assertRefused(retained(raw), FRAME, (f"raw[{offset}]", defect))

    def assertWellFramed(self, raw, dispatches):
        """The reader alone accepts the stream and reads these dispatches from it."""
        self.assertEqual(self.read(raw), {"status": "OK", "reasons": [], "findings": [], "dispatches": dispatches},
                         raw[:32])


class IntactStreamTests(TraceCase):
    """The intact stream of the fixture tracer reproduces the independent dispatch list."""

    def test_intact_stream_reproduces_the_expected_dispatches_in_order(self):
        self.assertWellFramed(self.tracer.raw, list(EXPECTED))
        self.assertVerified(retained(self.tracer.raw))
        # The bound run is any record carrying the three names, the envelope's run among them.
        self.assertVerified(retained(self.tracer.raw), binding=dict(RUN, rc=0, command="python3 -IB fixture"))
        # The list is compared in order: the same dispatches otherwise ordered do not stand.
        self.assertRefused(retained(self.tracer.raw), DISPATCHES, expected=EXPECTED[::-1])

    def test_fixture_carries_0xc3_in_complete_records(self):
        """The fixture holds the byte the earlier reader could not decode, inside whole records."""
        raw = self.tracer.raw
        for dispatch in NON_ASCII:
            self.assertIn(0xC3, self.tracer.payload(dispatch + 1), dispatch)
        self.assertEqual([EXPECTED[index][0].count(b"\xc3") for index in UTF8], [1, 1])
        self.assertEqual([argument.count(b"\xc3") for argument in EXPECTED[ANO][1]], [0, 0, 1])
        # ASCII cannot read those records: that decode is the failure this reader isolates from discovery.
        for dispatch in NON_ASCII:
            with self.subTest(dispatch=dispatch), self.assertRaises(UnicodeDecodeError) as failure:
                self.tracer.payload(dispatch + 1).decode("ascii")
            self.assertIn("0xc3", str(failure.exception))
        with self.assertRaises(UnicodeDecodeError):
            raw.decode("ascii")
        # Nor UTF-8: one pathname is a lone 0xc3 before an ASCII byte.
        with self.assertRaises(UnicodeDecodeError):
            EXPECTED[LONE][0].decode("utf-8")
        with self.assertRaises(UnicodeDecodeError):
            raw.decode("utf-8")
        self.assertEqual(self.read(raw)["dispatches"][LONE], EXPECTED[LONE])

    def test_text_and_other_buffers_are_not_a_trace(self):
        """Byte identity is the trace: text that round-trips is still not the bytes."""
        for raw in ("", self.tracer.raw.decode("latin-1"), bytearray(self.tracer.raw), memoryview(self.tracer.raw),
                    None, 7, list(self.tracer.raw)):
            with self.subTest(kind=type(raw).__name__), self.assertRaises(TypeError):
                self.read(raw)
        text = retained(self.tracer.raw, raw=self.tracer.raw.decode("latin-1"))
        self.assertRefused(text, SHAPE, ("raw", "FIELD"))

    def test_empty_stream_refuses_its_terminal(self):
        self.assertFrames(b"", "TERMINAL", 0)

    def test_wire_grammar_is_the_frozen_one(self):
        """The grammar is the contract between the fixture tracer and the reader."""
        self.assertEqual(runtime_trace.FORMAT, "re.runtime_trace/v1")
        self.assertEqual(runtime_trace.MAGIC, b"RTF1")
        self.assertEqual((runtime_trace.HEADER, runtime_trace.DISPATCH, runtime_trace.TERMINAL), (1, 2, 3))
        self.assertEqual((runtime_trace.LIMIT, runtime_trace.PATH_LIMIT), (1048576, 4096))
        self.assertEqual(runtime_trace.CAPTURE_KEYS, frozenset(retained(b"")))
        self.assertEqual(runtime_trace.BOUND, ("tree", "run_id", "report_sha256"))
        self.assertEqual(runtime_trace.SCOPE, "offline_fixture")
        # the header the tracer wrote is the one the reader demands
        self.assertEqual(self.tracer.payload(0), runtime_trace.FORMAT.encode("ascii"))
        self.assertEqual(len(runtime_trace.FORMAT), 19)

    def test_list_forms_of_an_identity_are_one_identity(self):
        """A list and a tuple spell the same expected dispatch."""
        stream = FakeTracer(script=((b"/bin/x", [b"x"]),)).raw
        for expected in ([(b"/bin/x", (b"x",))], [(b"/bin/x", [b"x"])], ((b"/bin/x", [b"x"]),)):
            with self.subTest(expected=expected):
                self.assertVerified(retained(stream), expected=expected)


class FrameTests(TraceCase):
    """A frame that does not frame refuses under RUNTIME_TRACE_FRAME, and its dispatches are not read."""

    def test_truncating_a_frame_refuses_frame(self):
        """The tracer's output stops inside one dispatch frame: the one with the lone 0xc3."""
        start, end = self.tracer.spans[LONE + 1]
        middle = start + 9 + (end - 4 - start - 9) // 2
        self.assertFrames(self.tracer.raw[:middle], "TORN", start)

    def test_every_tail_truncation_refuses_frame(self):
        """Every proper prefix of the stream lacks a whole frame or the terminal; none is a dispatch verdict."""
        raw = self.tracer.raw
        self.assertEqual(self.read(raw)["status"], "OK")
        for cut in range(len(raw)):
            with self.subTest(cut=cut):
                self.assertRefused(retained(raw[:cut]), FRAME)

    def test_an_unrehashed_truncation_refuses_the_digest_first(self):
        """The truncations are read because their digest is recomputed. Kept stale, the digest refuses first."""
        start, _ = self.tracer.spans[LONE + 1]
        stale = retained(self.tracer.raw, raw=self.tracer.raw[:start + 9])
        self.assertRefused(stale, DIGEST, ("raw_sha256", "RAW_DIGEST"))
        # with the tracer failed as well, both refuse, in the table's order, and still no frame is read
        self.assertHeld(self.verify(dict(stale, tracer_exit=1)),
                        (EXIT, "tracer_exit", "TRACER_EXIT"), (DIGEST, "raw_sha256", "RAW_DIGEST"))

    def test_a_stream_cut_at_a_frame_boundary_is_truncated_not_short_a_dispatch(self):
        """A tracer that stops between whole frames wrote no terminal: the frames refuse, not the list."""
        start, _ = self.tracer.spans[self.tracer.last]
        cut = self.tracer.raw[:start]
        # every frame before the cut is whole: the terminal alone is missing
        self.assertEqual(max(end for _, end in self.tracer.spans[:-1]), start)
        self.assertFrames(cut, "TERMINAL", start)

    def test_a_frame_torn_inside_the_stream_refuses_frame(self):
        """Bytes lost from one frame while the stream goes on."""
        start, end = self.tracer.spans[CAFE + 1]
        # its last payload byte gone: the checksum is read from other bytes
        self.assertFrames(self.tracer.spliced(end - 5, end - 4), "CHECKSUM", start)
        for dispatch in range(COUNT):
            start, _ = self.tracer.spans[dispatch + 1]
            for gone in (1, 2, 7):
                with self.subTest(dispatch=dispatch, gone=gone):
                    self.assertRefused(retained(self.tracer.spliced(start + 9, start + 9 + gone)), FRAME)

    def test_a_byte_changed_inside_a_dispatch_refuses_its_checksum(self):
        """A changed byte is a torn frame, not another dispatch: the checksum, and only it, says so."""
        start, _ = self.tracer.spans[UNITTEST + 1]
        at = self.tracer.payload(UNITTEST + 1).index(b"unittest")
        changed = self.tracer.spliced(start + 9 + at, start + 9 + at + 1, b"U")
        self.assertFrames(changed, "CHECKSUM", start)
        # Framed again by the tracer, the launch with that byte changed is another whole dispatch:
        # the framing stands and the list alone refuses it.
        launch = (PYTHON, ("python3", "-B", "-m", "Unittest", "slot_host.runtime.tests.test_fixture_rows"))
        read = list(EXPECTED)
        read[UNITTEST] = (b"/usr/bin/python3", (b"python3", b"-B", b"-m", b"Unittest",
                                                b"slot_host.runtime.tests.test_fixture_rows"))
        reframed = self.tracer.replaced(UNITTEST, launch)
        # the same bytes up to and including the changed one; only the checksum tells them apart
        self.assertEqual((reframed[:start + 9 + at + 1], len(reframed)), (changed[:start + 9 + at + 1], len(changed)))
        self.assertNotEqual(reframed, changed)
        self.assertWellFramed(reframed, read)
        self.assertRefused(retained(reframed), DISPATCHES, (f"dispatches[{UNITTEST}]", "UNKNOWN"),
                           (f"expected[{UNITTEST}]", "REMOVED"))

    def test_a_shortened_body_refuses_frame(self):
        """A frame made consistent around a body that lost bytes: the body is not whole."""
        start, _ = self.tracer.spans[UNITTEST + 1]
        payload = self.tracer.payload(UNITTEST + 1)
        # the last argument three bytes short; length and checksum agree with the shorter payload
        short = self.tracer.reframed(UNITTEST + 1, self.tracer.frame(self.tracer.DISPATCH, payload[:-3]))
        self.assertFrames(short, "BODY", start)
        # The last argument gone and the count corrected is another whole dispatch; the list refuses it.
        shorter = self.tracer.replaced(UNITTEST, (PYTHON, ("python3", "-B", "-m", "unittest")))
        read = list(EXPECTED)
        read[UNITTEST] = (b"/usr/bin/python3", (b"python3", b"-B", b"-m", b"unittest"))
        self.assertWellFramed(shorter, read)
        self.assertRefused(retained(shorter), DISPATCHES, (f"dispatches[{UNITTEST}]", "UNKNOWN"),
                           (f"expected[{UNITTEST}]", "REMOVED"))

    def test_the_stream_must_open_with_its_header(self):
        self.assertFrames(self.tracer.reframed(0), "HEADER", 0)
        for payload in (b"", b"re.runtime_trace/v2", b"re.runtime_trace/v1\n", b"re.runtime_trace/v1\0",
                        b"RE.RUNTIME_TRACE/V1"):
            with self.subTest(payload=payload):
                self.assertFrames(self.tracer.reframed(0, self.tracer.frame(self.tracer.HEADER, payload)),
                                  "HEADER", 0)
        # a kind the grammar does not name, at the head of the stream, is no header either
        self.assertFrames(self.tracer.spliced(4, 5, b"\x04"), "HEADER", 0)
        # a well-framed terminal where the header belongs is no header either
        self.assertFrames(self.tracer.reframed(0, self.tracer.frame(self.tracer.TERMINAL, bytes(4))), "HEADER", 0)
        for junk in (b"\n", b"RTF", b"RTF1", b"RTF1\x01", b"RTF1\x01\x00\x00", b"garbage longer than a frame head"):
            with self.subTest(junk=junk):
                self.assertFrames(junk, "HEADER", 0)

    def test_a_frame_must_start_at_the_magic(self):
        """A surplus byte before a frame leaves no magic where the frame should start."""
        start, _ = self.tracer.spans[1]
        for surplus in (b"\n", b"\0", b" ", b"RTF"):
            with self.subTest(surplus=surplus):
                self.assertFrames(self.tracer.spliced(start, start, surplus), "ANCHOR", start)
        end = len(self.tracer.raw)
        # surplus after the terminal: less than a frame head is torn, more has no magic
        self.assertFrames(self.tracer.raw + b"\n", "TORN", end)
        self.assertFrames(self.tracer.raw + b"\n" * 12, "ANCHOR", end)

    def test_the_terminal_must_close_the_stream(self):
        last, start = self.tracer.last, self.tracer.spans[self.tracer.last][0]
        without = self.tracer.reframed(last)
        self.assertFrames(without, "TERMINAL", len(without))
        for size in (0, 3, 5, 8):
            with self.subTest(size=size):
                self.assertFrames(self.tracer.reframed(last, self.tracer.frame(self.tracer.TERMINAL, bytes(size))),
                                  "TERMINAL", start)

    def test_frames_after_the_terminal_or_a_second_header_are_out_of_sequence(self):
        end, last = len(self.tracer.raw), self.tracer.last
        # the terminal again
        self.assertFrames(self.tracer.spliced(end, end, self.tracer.raw[self.tracer.spans[last][0]:]), "SEQUENCE", end)
        # a dispatch after the terminal
        first, second = self.tracer.spans[1]
        self.assertFrames(self.tracer.spliced(end, end, self.tracer.raw[first:second]), "SEQUENCE", end)
        # the header again before the second dispatch
        start, _ = self.tracer.spans[2]
        header = self.tracer.raw[:self.tracer.spans[0][1]]
        self.assertFrames(self.tracer.spliced(start, start, header), "SEQUENCE", start)

    def test_frame_kind_and_limit_are_encoded(self):
        start, _ = self.tracer.spans[1]
        for kind in (b"\x00", b"\x04", b"\xff"):
            with self.subTest(kind=kind):
                self.assertFrames(self.tracer.spliced(start + 4, start + 5, kind), "KIND", start)
        # A payload of exactly the limit is a frame; one byte more is not. An argument length is two
        # bytes, so 14 arguments of 65535 bytes and 2 of 65524 fill one, over 6 bytes of lengths and path.
        filler = [b"a" * 65535] * 14 + [b"a" * 65524] * 2
        at_limit = FakeTracer(script=((b"/x", filler),))
        self.assertEqual(len(at_limit.payload(1)), 1048576)
        self.assertWellFramed(at_limit.raw, [(b"/x", tuple(filler))])
        over = FakeTracer(script=((b"/x", filler[:-1] + [b"a" * 65525]),))
        self.assertEqual(len(over.payload(1)), 1048577)
        self.assertFrames(over.raw, "LIMIT", over.spans[1][0])
        for length in (1048577, 0xFFFFFFFF):
            with self.subTest(length=length):
                self.assertFrames(self.tracer.spliced(start + 5, start + 9, length.to_bytes(4, "big")),
                                  "LIMIT", start)

    def test_a_dispatch_body_must_be_whole(self):
        frame, start = self.tracer.frame, self.tracer.spans[1][0]
        whole = self.tracer.body(PYTHON, ("python3", "-c", "pass"))
        # whole bodies: the longest pathname, an empty argument, two arguments
        for payload, identity in (
            (b"\x10\x00" + b"/" * 4096 + b"\x00\x01\x00\x01a", (b"/" * 4096, (b"a",))),
            (b"\x00\x06/bin/x\x00\x01\x00\x00", (b"/bin/x", (b"",))),
            (b"\x00\x06/bin/x\x00\x02\x00\x00\x00\x01a", (b"/bin/x", (b"", b"a"))),
        ):
            with self.subTest(payload=payload[:8]):
                stream = self.tracer.reframed(1, frame(self.tracer.DISPATCH, payload))
                self.assertEqual(self.read(stream)["dispatches"][0], identity)
        broken = (
            b"",                                                 # nothing
            b"\x00",                                             # one byte of a length
            b"\x00\x00",                                         # an empty pathname
            b"\x00\x05ab",                                       # a pathname shorter than declared
            b"\x00\x06/bin/\x00\x00\x01\x00\x01a",               # a NUL in the pathname
            b"\x00\x06/bin/x",                                   # no argument count
            b"\x00\x06/bin/x\x00\x00",                           # no argument
            b"\x00\x06/bin/x\x00\x01",                           # an argument count without its argument
            b"\x00\x06/bin/x\x00\x01\x00\x04ab",                 # an argument shorter than declared
            b"\x00\x06/bin/x\x00\x01\x00\x02a\x00",            # a NUL in an argument
            whole + b"\x00",                                     # a surplus byte
            b"\x10\x01" + b"/" * 4097 + b"\x00\x01\x00\x01a",  # a pathname over 4096 bytes
        )
        for payload in broken:
            with self.subTest(payload=payload[:24]):
                self.assertFrames(self.tracer.reframed(1, frame(self.tracer.DISPATCH, payload)), "BODY", start)

    def test_arbitrary_bytes_never_raise(self):
        """Whatever bytes arrive, the reader answers with one verdict and raises nothing."""
        rng = random.Random(1129)
        streams = [bytes([byte]) for byte in range(256)]
        streams += [rng.randbytes(size) for size in (0, 1, 2, 8, 9, 10, 12, 13, 14, 64, 4096, 65536)]
        for raw in streams:
            with self.subTest(length=len(raw), head=raw[:4]):
                self.assertFrames(raw, "TERMINAL" if not raw else "HEADER", 0)


class DispatchTests(TraceCase):
    """Whole frames removed, repeated, reordered or replaced still frame; only the list refuses them."""

    def test_removing_a_whole_dispatch_refuses_dispatches(self):
        raw = self.tracer.without(LONE)
        self.assertWellFramed(raw, list(EXPECTED[:LONE] + EXPECTED[LONE + 1:]))
        self.assertRefused(retained(raw), DISPATCHES, ("terminal", "COUNT"), (f"expected[{LONE}]", "REMOVED"))

    def test_duplicating_a_dispatch_refuses_dispatches(self):
        raw = self.tracer.repeated(CAFE)
        read = list(EXPECTED[:CAFE + 1]) + [EXPECTED[CAFE]] + list(EXPECTED[CAFE + 1:])
        self.assertWellFramed(raw, read)
        self.assertRefused(retained(raw), DISPATCHES, ("terminal", "COUNT"),
                           (f"dispatches[{CAFE + 1}]", "DUPLICATED"))

    def test_reordering_dispatches_refuses_dispatches(self):
        raw = self.tracer.swapped(ANO, CAFE)
        read = list(EXPECTED)
        read[ANO], read[CAFE] = read[CAFE], read[ANO]
        self.assertWellFramed(raw, read)
        # the count still agrees: places alone refuse
        self.assertRefused(retained(raw), DISPATCHES, (f"dispatches[{ANO}]", "REORDERED"),
                           (f"dispatches[{CAFE}]", "REORDERED"))

    def test_substituting_an_unknown_identity_refuses_dispatches(self):
        """The launch whose pathname carries 0xc3, framed again with the pathname folded to ASCII."""
        launch = ("/tmp/rea-fixture/caf/bin/python3", ("python3", "-B", "-c", "pass"))
        raw = self.tracer.replaced(CAFE, launch)
        read = list(EXPECTED)
        read[CAFE] = (b"/tmp/rea-fixture/caf/bin/python3", (b"python3", b"-B", b"-c", b"pass"))
        self.assertWellFramed(raw, read)
        self.assertRefused(retained(raw), DISPATCHES, (f"dispatches[{CAFE}]", "UNKNOWN"),
                           (f"expected[{CAFE}]", "REMOVED"))

    def test_every_dispatch_refuses_under_the_four_substitutions(self):
        """Each substitution on every dispatch of the stream, the digest recomputed each time."""
        for dispatch in range(COUNT):
            gone = list(EXPECTED)
            del gone[dispatch]
            again = list(EXPECTED)
            again.insert(dispatch + 1, EXPECTED[dispatch])
            other = list(EXPECTED)
            other[dispatch] = UNKNOWN_IDENTITY
            before = COUNT - 1 if dispatch == 0 else 0
            elsewhere = list(EXPECTED)
            elsewhere.insert(before if before < dispatch else before - 1, elsewhere.pop(dispatch))
            for name, raw, read in (
                ("removed", self.tracer.without(dispatch), gone),
                ("repeated", self.tracer.repeated(dispatch), again),
                ("replaced", self.tracer.replaced(dispatch, UNKNOWN_LAUNCH), other),
                ("moved", self.tracer.moved(dispatch, before), elsewhere),
            ):
                with self.subTest(dispatch=dispatch, substitution=name):
                    self.assertNotEqual(raw, self.tracer.raw)
                    self.assertWellFramed(raw, read)
                    self.assertRefused(retained(raw), DISPATCHES)
        # exchanging two neighbouring dispatches that are the same launch moves nothing
        self.assertEqual(self.tracer.swapped(FIRST_REPEAT, LAST_REPEAT), self.tracer.raw)
        self.assertVerified(retained(self.tracer.swapped(FIRST_REPEAT, LAST_REPEAT)))
        # every other neighbouring exchange is a reorder
        for dispatch in range(COUNT - 1):
            if EXPECTED[dispatch] == EXPECTED[dispatch + 1]:
                continue
            read = list(EXPECTED)
            read[dispatch], read[dispatch + 1] = read[dispatch + 1], read[dispatch]
            with self.subTest(swap=(dispatch, dispatch + 1)):
                self.assertWellFramed(self.tracer.swapped(dispatch, dispatch + 1), read)
                self.assertRefused(retained(self.tracer.swapped(dispatch, dispatch + 1)), DISPATCHES)

    def test_the_terminal_count_is_a_dispatch_claim(self):
        """Frames whole and the list satisfied: only the tracer's own count refuses."""
        self.assertWellFramed(self.tracer.counted(COUNT + 1), list(EXPECTED))
        for count in (0, 1, COUNT - 1, 2 ** 32 - 1):
            with self.subTest(count=count):
                self.assertRefused(retained(self.tracer.counted(count)), DISPATCHES, ("terminal", "COUNT"))
        self.assertVerified(retained(self.tracer.counted(COUNT)))

    def test_an_identity_keeps_its_multiplicity(self):
        """The same launch twice is two dispatches, not one seen twice."""
        self.assertEqual(EXPECTED[FIRST_REPEAT], EXPECTED[LAST_REPEAT])
        # the stream is whole and its count agrees with it: the list alone refuses
        once = EXPECTED[:LAST_REPEAT] + EXPECTED[LAST_REPEAT + 1:]
        self.assertRefused(retained(self.tracer.raw), DISPATCHES,
                           (f"dispatches[{LAST_REPEAT}]", "DUPLICATED"), expected=once)
        # a frame gone under a list that wants three: the count and the list refuse
        thrice = list(EXPECTED)
        thrice.insert(LAST_REPEAT + 1, EXPECTED[LAST_REPEAT])
        self.assertRefused(retained(self.tracer.without(LAST_REPEAT)), DISPATCHES, ("terminal", "COUNT"),
                           (f"expected[{LAST_REPEAT}]", "REMOVED"), (f"expected[{LAST_REPEAT + 1}]", "REMOVED"),
                           expected=thrice)

    def test_a_dispatch_outside_the_expected_list_refuses(self):
        """An intact stream is not its own oracle: the list is."""
        shorter = EXPECTED[:ANO] + EXPECTED[ANO + 1:]
        self.assertRefused(retained(self.tracer.raw), DISPATCHES, (f"dispatches[{ANO}]", "UNKNOWN"), expected=shorter)
        self.assertRefused(retained(self.tracer.raw), DISPATCHES,
                           *[(f"dispatches[{index}]", "UNKNOWN") for index in range(COUNT)], expected=())
        # an empty run: no dispatch and a tracer saying so stands only for an empty list
        empty = FakeTracer(script=())
        self.assertEqual(len(empty.spans), 2)
        self.assertVerified(retained(empty.raw), expected=())
        self.assertRefused(retained(empty.raw), DISPATCHES,
                           *[(f"expected[{index}]", "REMOVED") for index in range(COUNT)])

    def test_a_list_that_lost_0xc3_does_not_verify(self):
        """The reader keeps every byte: a list spelled as a lossy decode of the stream is not what ran."""
        ignored = [(path.decode("ascii", "ignore").encode("ascii"), argv) for path, argv in EXPECTED]
        self.assertNotEqual(ignored, list(EXPECTED))
        self.assertRefused(retained(self.tracer.raw), DISPATCHES,
                           *[(f"dispatches[{index}]", "UNKNOWN") for index in NON_ASCII],
                           *[(f"expected[{index}]", "REMOVED") for index in NON_ASCII], expected=ignored)
        # an argument that lost its 0xc3 is not what ran either
        folded = list(EXPECTED)
        folded[ANO] = (EXPECTED[ANO][0], (b"child", b"--workspace", b"/tmp/rea-fixture/ao"))
        self.assertRefused(retained(self.tracer.raw), DISPATCHES, (f"dispatches[{ANO}]", "UNKNOWN"),
                           (f"expected[{ANO}]", "REMOVED"), expected=folded)
        # the same bytes read as Latin-1 and written back as UTF-8
        mojibake = [(path.decode("latin-1").encode("utf-8"), argv) for path, argv in EXPECTED]
        self.assertRefused(retained(self.tracer.raw), DISPATCHES, expected=mojibake)


class ExactReasonTests(TraceCase):
    """The unit's two codes, each exact and alone, against strings written out in each test.

    A reader that answered a torn frame with the dispatches' code, or a moved
    whole frame with the framing code, fails here whatever names it publishes.
    """

    def test_a_rehashed_truncation_is_exactly_frame(self):
        """Every proper prefix of the stream, digested again as cut: exactly ["RUNTIME_TRACE_FRAME"]."""
        raw = self.tracer.raw
        for cut in range(len(raw)):
            with self.subTest(cut=cut):
                # the byte reader alone, on the cut bytes
                self.assertEqual(self.read(raw[:cut])["reasons"], ["RUNTIME_TRACE_FRAME"])
                verdict = self.verify(retained(raw[:cut]))
                self.assertEqual((verdict["status"], verdict["reasons"], verdict["dispatches"]),
                                 ("HOLD", ["RUNTIME_TRACE_FRAME"], None), verdict)

    def test_whole_frame_substitutions_are_exactly_dispatches(self):
        """A dispatch removed, duplicated, reordered or replaced by an unknown identity, the digest
        recomputed: the stream still frames, and exactly ["RUNTIME_TRACE_DISPATCHES"] refuses it."""
        tracer, raw = self.tracer, self.tracer.raw
        for dispatch in range(COUNT):
            elsewhere = COUNT - 1 if dispatch == 0 else 0
            for name, stream in (("removed", tracer.without(dispatch)),
                                 ("duplicated", tracer.repeated(dispatch)),
                                 ("reordered", tracer.moved(dispatch, elsewhere)),
                                 ("unknown", tracer.replaced(dispatch, UNKNOWN_LAUNCH))):
                with self.subTest(substitution=name, dispatch=dispatch):
                    self.assertNotEqual(stream, raw)
                    # the framing stands, and the byte reader alone refuses nothing
                    self.assertEqual(self.read(stream)["reasons"], [])
                    verdict = self.verify(retained(stream))
                    self.assertEqual((verdict["status"], verdict["reasons"]),
                                     ("HOLD", ["RUNTIME_TRACE_DISPATCHES"]), verdict)
                    self.assertIsInstance(verdict["dispatches"], list, verdict)
                    self.assertEqual({item["code"] for item in verdict["findings"]},
                                     {"RUNTIME_TRACE_DISPATCHES"}, verdict)


class RecordTests(TraceCase):
    """The capture binds the raw bytes, their digest, the tracer's exit and the run."""

    def test_the_capture_is_one_closed_record(self):
        capture = retained(self.tracer.raw)
        for name in capture:
            missing = dict(capture)
            del missing[name]
            with self.subTest(missing=name):
                self.assertRefused(missing, SHAPE, ("", "KEYS"))
        self.assertRefused(dict(capture, tracer="fixture"), SHAPE, ("", "KEYS"))
        for other in (None, [], "capture", 7, self.tracer.raw, [capture]):
            with self.subTest(other=type(other).__name__):
                self.assertRefused(other, SHAPE, ("", "KEYS"))

    def test_every_field_has_one_form(self):
        """A field of another form refuses the record before a byte of the stream is read."""
        capture = retained(self.tracer.raw)

        def hex64(value):
            return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None

        forms = {
            "scope": lambda value: type(value) is str,
            "tree": lambda value: type(value) is str and re.fullmatch(r"[0-9a-f]{40}", value) is not None,
            "run_id": lambda value: type(value) is str and value != "",
            "report_sha256": hex64,
            "tracer_exit": lambda value: type(value) is int,
            "raw_sha256": hex64,
            "raw": lambda value: type(value) is bytes,
        }
        ill = {
            "tree": ("0" * 39, "0" * 41, "A" * 40, "g" * 40, TREE + "\n", "0" * 39 + "g"),
            "run_id": ("", "\n", "run\x00"),
            "report_sha256": ("0" * 63, "0" * 65, "A" * 64, "g" * 64, REPORT + "\n"),
            "tracer_exit": (True, False, 1.0, "0", None, b"0"),
            "raw_sha256": ("0" * 63, "0" * 65, "A" * 64, "g" * 64, REPORT + "\n"),
            "raw": ("", "abc", bytearray(), memoryview(b""), None, 7, [b""]),
            "scope": (7, None, b"offline_fixture", True),
        }
        hostile = (None, True, False, 0, 1, -1, 2 ** 70, 1.5, "", " ", b"", [], {}, "\ud800", "PASS")
        for name, admitted in forms.items():
            for value in (*hostile, *ill[name]):
                if admitted(value):
                    continue
                with self.subTest(field=name, value=value):
                    self.assertRefused(dict(capture, **{name: value}), SHAPE, (name, "FIELD"))
        # several ill-formed fields are named together, in the record's order, and no byte is read
        self.assertRefused(dict(capture, tree="tree", tracer_exit=None, raw_sha256="0" * 63), SHAPE,
                           ("tree", "FIELD"), ("tracer_exit", "FIELD"), ("raw_sha256", "FIELD"))

    def test_a_declared_live_scope_refuses(self):
        """Whatever else the record carries, a declared live pass is refused unread."""
        for scope in ("measured", "live", "", "OFFLINE_FIXTURE", "offline_fixture "):
            with self.subTest(scope=scope):
                self.assertRefused(retained(self.tracer.raw[:40], scope=scope, tracer_exit=9), LIVE,
                                   ("scope", "SCOPE"))
        # the fixture scope alone is read
        self.assertVerified(retained(self.tracer.raw, scope="offline_fixture"))

    def test_a_nonzero_tracer_exit_refuses(self):
        """A failed tracer's stream is not read, whole or torn."""
        for code in (1, 2, 16, 403, -11, -32):
            for raw in (self.tracer.raw, self.tracer.raw[:30], b""):
                with self.subTest(code=code, length=len(raw)):
                    self.assertRefused(retained(raw, tracer_exit=code), EXIT, ("tracer_exit", "TRACER_EXIT"))
        self.assertVerified(retained(self.tracer.raw, tracer_exit=0))

    def test_a_raw_digest_mismatch_refuses(self):
        """Bytes that are not the ones digested are not read."""
        start, _ = self.tracer.spans[CAFE + 1]
        at = start + 9 + self.tracer.payload(CAFE + 1).index(b"caf")
        changed = self.tracer.spliced(at, at + 1, bytes([self.tracer.raw[at] ^ 1]))
        self.assertNotEqual(changed, self.tracer.raw)
        self.assertRefused(retained(self.tracer.raw, raw=changed), DIGEST, ("raw_sha256", "RAW_DIGEST"))
        for raw in (self.tracer.raw[:-1], self.tracer.raw + b"\n", self.tracer.raw + b"\0", b"", self.tracer.raw * 2):
            with self.subTest(length=len(raw)):
                self.assertRefused(retained(self.tracer.raw, raw=raw), DIGEST, ("raw_sha256", "RAW_DIGEST"))
        for digest in ("0" * 64, "f" * 64, sha256(b"another stream").hexdigest()):
            with self.subTest(digest=digest):
                self.assertRefused(retained(self.tracer.raw, raw_sha256=digest), DIGEST, ("raw_sha256", "RAW_DIGEST"))
        # one byte of the stream, the 0xc3 of a pathname, is enough to tell
        self.assertRefused(retained(self.tracer.raw, raw=self.tracer.raw.replace(b"caf\xc3\xa9", b"caf\xe9")),
                           DIGEST, ("raw_sha256", "RAW_DIGEST"))

    def test_a_foreign_binding_refuses(self):
        """A capture of another run, or under another pin, names another tree, run or report."""
        for name, value in FOREIGN.items():
            with self.subTest(field=name):
                self.assertRefused(dict(retained(self.tracer.raw), **{name: value}), BINDING, (name, "RUN_BINDING"))
        self.assertRefused(retained(self.tracer.raw, **FOREIGN), BINDING, ("tree", "RUN_BINDING"),
                           ("run_id", "RUN_BINDING"), ("report_sha256", "RUN_BINDING"))
        # the same capture is sound for the run it was retained for
        self.assertVerified(retained(self.tracer.raw, **FOREIGN), binding=FOREIGN)

    def test_record_refusals_precede_the_stream_and_are_named_together(self):
        """Exit, digest and binding are checked before any frame is, and none hides another."""
        torn = self.tracer.raw[:40]
        capture = retained(torn, tracer_exit=1, run_id=OTHER_RUN)
        # its digest is its own: the exit and the binding refuse, in the table's order, and no frame is read
        self.assertHeld(self.verify(capture), (EXIT, "tracer_exit", "TRACER_EXIT"), (BINDING, "run_id", "RUN_BINDING"))
        # a digest taken over other bytes refuses as well; the torn stream is still not read
        other = dict(capture, raw_sha256=sha256(self.tracer.raw).hexdigest())
        self.assertHeld(self.verify(other), (EXIT, "tracer_exit", "TRACER_EXIT"),
                        (DIGEST, "raw_sha256", "RAW_DIGEST"), (BINDING, "run_id", "RUN_BINDING"))

    def test_malformed_pins_and_lists_are_the_callers_error(self):
        """A pin or a list that is not of its form is not evidence: the reader will not read against it."""
        capture = retained(self.tracer.raw)
        for binding in (None, [], "run", {}, {"tree": TREE}, dict(RUN, tree="x"), dict(RUN, run_id=""),
                         dict(RUN, report_sha256="0" * 63)):
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                self.verify(capture, binding=binding)
        for expected in (None, "list", 7, b"", [b"/bin/x"], ["/bin/x"], [(b"/bin/x",)], [(b"/bin/x", (b"x",), b"extra")],
                         [(b"/bin/x", ())], [(b"/bin/x", (b"x", 7))], [("/bin/x", ("x",))],
                         [("/bin/x", (b"x",))], [(b"/bin/x", "x")]):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                self.verify(capture, expected=expected)

    def test_a_binding_is_a_built_in_dict_and_no_other_mapping(self):
        """Only ``dict`` itself is the bound run's pin: the same three names in another mapping are the caller's error."""
        capture = retained(self.tracer.raw)

        class Run(dict):
            pass

        # a dict may carry more than the three names
        self.assertVerified(capture, binding=dict(RUN, rc=0, command="python3 -IB fixture"))
        for binding in (types.MappingProxyType(RUN), UserDict(RUN), Run(RUN)):
            with self.subTest(binding=type(binding).__name__):
                # refused for its type alone: it names the bound run exactly as the dict does
                self.assertEqual(dict(binding), RUN)
                with self.assertRaisesRegex(ValueError, "binding must be a dict"):
                    self.verify(capture, binding=binding)


class LivePathTests(unittest.TestCase):
    """The live path refuses and reaches no process."""

    def test_the_live_capture_refuses_and_starts_nothing(self):
        asked = ((("strace", "-f", "-e", "trace=execve", "--", PYTHON), {}),
                 ((), {"argv": [PYTHON, "-c", "pass"], "timeout": 30}),
                 ((PYTHON,), {"workspace": "/tmp/rea-fixture/workspace", "discover": "slot_host/runtime"}))
        for arguments, options in asked:
            with self.subTest(arguments=arguments, options=options), ExitStack() as stack:
                for name in LAUNCHERS:
                    stack.enter_context(patch.object(os, name, side_effect=AssertionError(f"os.{name} was called")))
                stack.enter_context(patch("subprocess.Popen", side_effect=AssertionError("Popen was called")))
                self.assertEqual(runtime_trace.capture(*arguments, **options), LIVE_REFUSAL)
        self.assertEqual(runtime_trace.capture(), LIVE_REFUSAL)
        # a fresh refusal each time: no caller's edit reaches the next
        self.assertIsNot(runtime_trace.capture(), runtime_trace.capture())

    def test_the_reader_imports_nothing_that_runs_a_process(self):
        """A digest, a checksum and a pattern: no tracer, runner, adapter or discovery is reachable."""
        imported = {value.__name__ for value in vars(runtime_trace).values() if type(value) is types.ModuleType}
        self.assertLessEqual(imported, {"hashlib", "re", "zlib"}, imported)


class ReasonTableTests(TraceCase):
    """The reasons are a closed table, and every defect of it is a refusal the reader makes."""

    def test_the_reason_table_is_closed(self):
        self.assertEqual(runtime_trace.REASONS, (SHAPE, LIVE, EXIT, DIGEST, BINDING, FRAME, DISPATCHES))
        self.assertEqual(len(set(runtime_trace.REASONS)), len(runtime_trace.REASONS))
        self.assertEqual(tuple(runtime_trace.DEFECTS), runtime_trace.REASONS)
        # the public names are these strings: the tests do not borrow them from the reader
        self.assertEqual((runtime_trace.SHAPE, runtime_trace.LIVE, runtime_trace.EXIT, runtime_trace.DIGEST,
                          runtime_trace.BINDING, runtime_trace.FRAME, runtime_trace.DISPATCHES),
                         ("RUNTIME_TRACE_SHAPE", "LIVE_PATH_REFUSED", "RUNTIME_TRACE_EXIT", "RUNTIME_TRACE_DIGEST",
                          "RUNTIME_TRACE_BINDING", "RUNTIME_TRACE_FRAME", "RUNTIME_TRACE_DISPATCHES"))
        named = [defect for defects in runtime_trace.DEFECTS.values() for defect in defects]
        self.assertEqual(len(named), len(set(named)))
        # the two codes the unit names, and the three the record binds besides
        for code in ("RUNTIME_TRACE_FRAME", "RUNTIME_TRACE_DISPATCHES", "RUNTIME_TRACE_EXIT",
                     "RUNTIME_TRACE_DIGEST", "RUNTIME_TRACE_BINDING"):
            self.assertIn(code, runtime_trace.REASONS)
        self.assertEqual(runtime_trace.REASONS.count("LIVE_PATH_REFUSED"), 1)

    def test_every_defect_is_reachable_and_exact(self):
        """One refusal per defect of the table: held for exactly its code, naming exactly its defect."""
        tracer, raw = self.tracer, self.tracer.raw
        start, _ = tracer.spans[1]
        lone, end, last = tracer.spans[LONE + 1][0], len(raw), tracer.last
        keyed = retained(raw)
        del keyed["raw"]
        # streams whose own count agrees with their frames: the list alone refuses
        fewer = FakeTracer(script=SCRIPT[1:])
        again = FakeTracer(script=SCRIPT + (SCRIPT[UNITTEST],))
        self.assertEqual((fewer.count, again.count), (COUNT - 1, COUNT + 1))
        # Each is a stream to retain for the bound run, a record retained already, or a pair of a stream
        # and the list it is read against.
        refusals = {
            (SHAPE, "KEYS"): keyed,
            (SHAPE, "FIELD"): retained(raw, tree=OTHER_TREE.upper()),
            (LIVE, "SCOPE"): retained(raw, scope="measured"),
            (EXIT, "TRACER_EXIT"): retained(raw, tracer_exit=1),
            (DIGEST, "RAW_DIGEST"): retained(raw, raw=raw[:-1]),
            (BINDING, "RUN_BINDING"): retained(raw, run_id=OTHER_RUN),
            (FRAME, "HEADER"): tracer.reframed(0),
            (FRAME, "ANCHOR"): tracer.spliced(tracer.spans[last][0], tracer.spans[last][0], b"\n"),
            (FRAME, "KIND"): tracer.spliced(start + 4, start + 5, b"\x04"),
            (FRAME, "LIMIT"): tracer.spliced(start + 5, start + 9, (1048577).to_bytes(4, "big")),
            (FRAME, "TORN"): raw[:lone + 9 + 3],
            (FRAME, "CHECKSUM"): tracer.spliced(start + 9 + 20, start + 9 + 21, bytes([raw[start + 9 + 20] ^ 0x55])),
            (FRAME, "SEQUENCE"): tracer.spliced(end, end, raw[tracer.spans[last][0]:]),
            (FRAME, "BODY"): tracer.reframed(1, tracer.frame(tracer.DISPATCH, b"\x00\x05ab")),
            (FRAME, "TERMINAL"): tracer.reframed(last),
            (DISPATCHES, "COUNT"): tracer.counted(COUNT + 1),
            (DISPATCHES, "REMOVED"): fewer.raw,
            (DISPATCHES, "DUPLICATED"): again.raw,
            (DISPATCHES, "UNKNOWN"): (raw, EXPECTED[:UNITTEST] + EXPECTED[UNITTEST + 1:]),
            (DISPATCHES, "REORDERED"): tracer.swapped(UNITTEST, ANO),
        }
        self.assertEqual(set(refusals) | {(LIVE, "LIVE_CAPTURE")}, TABLE)
        for (code, defect), entry in sorted(refusals.items()):
            with self.subTest(code=code, defect=defect):
                expected = EXPECTED
                if type(entry) is tuple:
                    entry, expected = entry
                capture = entry if type(entry) is dict else retained(entry)
                verdict = self.verify(capture, expected=expected)
                self.assertEqual(verdict["status"], "HOLD", verdict)
                self.assertEqual(verdict["reasons"], [code], verdict)
                self.assertEqual({(item["code"], item["defect"]) for item in verdict["findings"]},
                                 {(code, defect)}, verdict)
        self.assertHeld(runtime_trace.capture(), (LIVE, "capture", "LIVE_CAPTURE"))


class ReceiptTests(TraceCase):
    """The receipt stores the reader's reasons as the JSON arrays the reader answers.

    ``UNIT_RESULT.json`` is parsed once for the class. Its record is found by
    its unit, so a later receipt that holds it in ``prior_receipts`` still leads
    to it, and the eight reason fields are compared directly with
    ``verify_trace`` on the bytes each describes.
    """

    @classmethod
    def setUpClass(cls):
        # The one parse of the receipt: every test of the class reads this document and none writes it.
        with open(RECEIPT, encoding="utf-8") as stream:
            cls.document = json.loads(stream.read())
        cls.streams = receipt_streams()
        cls.verdicts = {field: [runtime_trace.verify_trace(retained(stream), binding=RUN, expected=EXPECTED)
                                for stream in streams]
                        for field, streams in cls.streams.items()}

    def sound(self):
        """This unit's record, its eight reason fields being the arrays the reader answered."""
        record = self.record()
        self.assertEqual(reason_defects(record, self.verdicts), [])
        return record

    def record(self):
        return own_record(self.document)

    def test_the_reason_fields_are_the_readers_own_lists(self):
        """After one parse, each field is the JSON array verify_trace answers on the bytes it describes."""
        record = self.record()
        self.assertEqual(tuple(self.streams), FIELDS)
        for field, streams in self.streams.items():
            with self.subTest(field=field):
                value = at(record, field)
                # a JSON array, not text that spells one
                self.assertIs(type(value), list, (field, value))
                self.assertEqual(value, [WANTED[field]])
                if field.startswith("negatives."):
                    self.assertEqual(at(record, field[:-len(".reasons")] + ".status"), "HOLD")
                for stream, verdict in zip(streams, self.verdicts[field]):
                    self.assertLessEqual({(item["code"], item["defect"]) for item in verdict["findings"]}, TABLE)
                    self.assertEqual((verdict["status"], verdict["reasons"]), ("HOLD", value), (field, len(stream)))
                    alone = self.read(stream)
                    if field in FRAME_FIELDS:
                        # the bytes do not frame: the reader alone refuses FRAME and reads no dispatch
                        self.assertEqual((alone["reasons"], verdict["dispatches"]), ([FRAME], None))
                    else:
                        # whole frames of another order or membership: the framing stands and the list is read
                        self.assertEqual((alone["reasons"], type(verdict["dispatches"])), ([], list))
        self.assertEqual(record["unit"], UNIT)

    def test_a_reason_list_written_as_text_is_refused(self):
        """A field that carries its list as text fails: the form the record at 68a6d66e8 has."""
        record = self.sound()
        for field in FIELDS:
            right = at(record, field)
            other = [DISPATCHES] if right == [FRAME] else [FRAME]
            for value in (json.dumps(right), json.dumps(other), str(right), right[0], "", None,
                          [json.dumps(right)], right + right):
                with self.subTest(field=field, value=value):
                    # the JSON text of the right array, of the other array, Python's spelling, the bare code,
                    # no text, nothing, an array of that text, and the array twice
                    changed = replaced(record, field, value)
                    self.assertEqual(reason_defects(changed, self.verdicts), [field])

    def test_two_reason_arrays_exchanged_are_refused(self):
        """A frame field carrying a dispatch field's array, or the reverse, fails both fields."""
        record = self.sound()
        for place, field in enumerate(FIELDS):
            for other in FIELDS[place + 1:]:
                if at(record, other) != at(record, field):  # exchanging two equal arrays changes nothing
                    with self.subTest(exchanged=(field, other)):
                        exchanged = replaced(replaced(record, field, at(record, other)), other, at(record, field))
                        self.assertEqual(reason_defects(exchanged, self.verdicts),
                                         [name for name in FIELDS if name in (field, other)])

    def test_the_record_this_unit_repairs_still_fails_the_comparison(self):
        """The record at 68a6d66e8 is kept as it was, and the comparison refuses it on all eight fields."""
        record = self.sound()
        kept = record["prior_receipts"][0]
        self.assertEqual(kept["unit"], REPAIRED)
        self.assertEqual(reason_defects(kept, self.verdicts), list(FIELDS))
        for field in FIELDS:
            with self.subTest(field=field):
                # the JSON text of the right array where the reader answers the array
                self.assertEqual(at(kept, field), json.dumps(at(record, field)))
        # The methods the control that restored that record entered are this class's, and each failed there.
        methods = sorted(f"{MODULE}.ReceiptTests.{name}" for name in vars(ReceiptTests) if name.startswith("test_"))
        control = at(record, "negatives.receipt_at_68a6d66e8")
        self.assertEqual((control["entered"], control["failed"], control["passed"]), (methods, methods, []))

    def test_a_later_receipt_still_leads_to_this_record(self):
        """A unit that appends its own receipt holds this one in prior_receipts: the record stays found."""
        record = self.sound()
        later = {"unit": "FIXTURE-LATER", "prior_receipts": [self.document]}
        for held_by in (later, {"unit": "FIXTURE-LAST", "prior_receipts": [later]}):
            with self.subTest(held_by=held_by["unit"]):
                self.assertIs(own_record(held_by), record)
        # a receipt that holds neither this unit's record nor the one it repairs is not its evidence
        with self.assertRaises(LookupError):
            own_record({"unit": "FIXTURE-OTHER", "prior_receipts": []})

    def test_refusing_the_readers_import_is_one_loader_error_and_no_method(self):
        """The import control fails the suite's load: one placeholder errors and no method runs."""
        if os.environ.get(CONTROL):
            self.fail("this method runs inside the control's child: the refusal did not take")
        done = subprocess.run([sys.executable, "-B", "-c", LOADER_CONTROL, os.path.dirname(RECEIPT), MODULE + ".py"],
                              capture_output=True, text=True, timeout=60, env=dict(os.environ, **{CONTROL: "1"}))
        self.assertEqual(done.returncode, 0, done.stderr)
        measured = json.loads(done.stdout)
        self.assertEqual(measured, LOADER_OUTCOME)
        # the one test the child started is the loader's placeholder: no method of this module ran
        executed = [name for name in measured["ran"] if name.startswith(MODULE + ".")]
        self.assertEqual(executed, [])
        # the receipt records that outcome as the suite's failure to load, and no method under it
        control = at(self.record(), "negatives.import_control")
        self.assertEqual((control["outcome"], control["methods_executed"]), (measured, len(executed)))
