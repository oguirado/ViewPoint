# SPDX-License-Identifier: AGPL-3.0-only
"""Interrupted test summary: credit needs one valid Ran record closed by a bare OK, read as records on byte LF.

An attestation record is one ASCII JSON object and nothing else after the attest prefix.
The object is JSON alone: no key appears twice and no non-finite constant stands at any depth.
A count this interpreter refuses to convert to an int states no count and earns no credit.
"""

import json
import sys
import unittest
from unittest.mock import patch

from slot_host.adapters.rea import command_roundtrip as roundtrip
from slot_host.adapters.rea.tests import command_roundtrip_cases as cases

ROOT = roundtrip.ROOT
SCOPE = roundtrip.SCOPE
COUNT = b"Ran 3 tests in 0.001s"
VERDICT = b"OK"
RAN = COUNT + b"\n"
OK = VERDICT + b"\n"
# What unittest prints for a passing run: the count, one empty line and the verdict.
PASSING = RAN + b"\n" + OK
SKIPPED = RAN + b"\nOK (skipped=1)\n"
TRACEBACK = b"Traceback (most recent call last):\nRuntimeError: cleanup failed\n"
# Bytes that a text reader may take for the end of a line. None of them ends a record here.
SEPARATORS = (
    ("a vertical tab", b"\x0b"),
    ("a form feed", b"\x0c"),
    ("a file separator", b"\x1c"),
    ("a group separator", b"\x1d"),
    ("a record separator", b"\x1e"),
    ("a next line", b"\x85"),
    ("a carriage return", b"\r"),
)
# CR before LF ends a record, so the LF after the verdict is not replaced by a CR.
WITHOUT_CR = SEPARATORS[:-1]
# The three tokens json reads as floats where a number, a string or null would stand. None is JSON.
CONSTANTS = (
    ("NaN", b"NaN"),
    ("Infinity", b"Infinity"),
    ("-Infinity", b"-Infinity"),
)


def shown(record: bytes) -> str:
    """A record as the report names it as the terminal."""
    return record.decode("utf-8", "replace")


class InterruptedSummaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (ROOT / roundtrip.OWNER).read_bytes()
        cls.owner = roundtrip.decode_owner(cls.raw)
        # The outer argv is the admitted owner command. The inner report attests the same words.
        cls.argv = roundtrip.offline_command(ROOT)
        with (patch.object(roundtrip, "sandbox_ancestor", return_value=cls.argv[len(SCOPE):]),
              patch.object(roundtrip, "_argv", return_value=cls.argv[cls.argv.index(b"python3"):]),
              patch.object(roundtrip, "isolation", return_value=cases.OFFLINE)):
            cls.in_situ = roundtrip.attest(cls.raw, root=ROOT,
                                           record=roundtrip.Dispatch(cls.owner, cls.argv, cases.NONCE))
        cls.line = cases.attestation_line(cls.in_situ)

    def counted(self, report: dict) -> dict:
        return {name: report[name] for name in cases.COUNTED}

    def launched(self, output: bytes) -> roundtrip.Launch:
        """The receipt of a dispatch: the owner bytes, exit 0, the output, the argv and the nonce."""
        return roundtrip.Launch(self.owner, 0, output, self.argv, cases.NONCE)

    def replayed(self, output: bytes) -> tuple:
        """replay of the owner bytes through a double that answers with output: the report and its receipt."""
        calls, receipt = [], self.launched(output)

        def launcher(command, *, cwd):
            calls.append((command, cwd))
            return receipt

        report = roundtrip.replay(self.raw, root=ROOT, launcher=launcher)
        self.assertEqual(calls, [(self.owner, ROOT)])
        return report, receipt

    def credited(self, label: str, output: bytes, *, tests=3) -> dict:
        """The output earns credit at replay and at credit: one matching ATTESTED record and the terminal."""
        report, receipt = self.replayed(output)
        self.assertEqual(self.counted(report), cases.outcome("PASS", starts=(1, 0), rc=0, tests=tests,
                                                             terminal="OK", stages=1, credited=True), label)
        self.assertEqual((report["nonce"], report["in_situ"], report["dispatch"]),
                         (cases.NONCE, [self.in_situ], None), label)
        self.assertEqual(roundtrip.credit(receipt),
                         {"rc": 0, "tests_run": tests, "terminal": "OK", "stages": 1, "credited": True}, label)
        return report

    def refused(self, label: str, output: bytes, *, status="TESTS_FAILED", tests=3, stages=1,
                terminal="OK") -> dict:
        """The output earns no credit at replay or at credit. Its counts and terminal are still reported."""
        report, receipt = self.replayed(output)
        self.assertEqual(self.counted(report), cases.outcome(status, starts=(1, 0), rc=0, tests=tests,
                                                             terminal=terminal, stages=stages), label)
        self.assertEqual(roundtrip.credit(receipt),
                         {"rc": 0, "tests_run": tests, "terminal": terminal, "stages": stages, "credited": False},
                         label)
        return report

    def test_records_split_on_lf_lose_at_most_one_cr_and_credit_the_run_they_close(self):
        sandbox = self.argv[len(SCOPE):]
        runner = self.argv[self.argv.index(b"python3"):]
        # Outside and inside carry the same words. The dispatch summary is the digest of the outer argv,
        # the arrival is the digest of its sandbox and runner parts, and the nonce is the one handed over.
        self.assertEqual((self.in_situ["status"], self.in_situ["nonce"], self.in_situ["owner_sha256"],
                          self.in_situ["command_sha256"]),
                         ("ATTESTED", cases.NONCE, roundtrip.digest(self.owner), roundtrip.digest(self.owner)))
        self.assertEqual(self.in_situ["dispatch"], {
            "command": {"bytes": len(self.owner), "sha256": roundtrip.digest(self.owner)},
            "argv": {"words": len(self.argv), "sha256": roundtrip.digest(b"\0".join(self.argv))}})
        self.assertEqual(self.in_situ["arrival"], {
            "sandbox": {"words": len(sandbox), "sha256": roundtrip.digest(b"\0".join(sandbox))},
            "runner": {"words": len(runner), "sha256": roundtrip.digest(b"\0".join(runner))}})
        for label, line, summary in (
            ("LF", self.line, PASSING),
            ("CR LF", self.line[:-1] + b"\r\n", b"Ran 3 tests in 0.001s\r\n\r\nOK\r\n"),
            ("CR LF on the verdict only", self.line, RAN + b"\nOK\r\n"),
            ("no LF after the verdict", self.line, RAN + b"\nOK"),
            ("the runner in verbose form", self.line,
             b"test_x (m.T.test_x)\nA docstring ... ok\n" + b"-" * 70 + b"\n" + PASSING),
        ):
            with self.subTest(credited=label):
                self.credited(label, line + summary)
        for label, summary, tests, stages, terminal in (
            ("two CR after the count", b"Ran 3 tests in 0.001s\r\r\n\nOK\n", 0, 0, b"OK"),
            ("two CR after the verdict", RAN + b"\nOK\r\r\n", 3, 1, b"OK\r"),
            ("a CR inside the count record", b"Ran 3 tests in 0.001s\rOK\n", 0, 0, b"Ran 3 tests in 0.001s\rOK"),
        ):
            with self.subTest(refused=label):
                self.refused(label, self.line + summary, tests=tests, stages=stages, terminal=shown(terminal))

    def test_output_between_the_count_and_the_verdict_costs_credit_until_only_it_is_removed(self):
        for label, interrupting in (
            ("a cleanup traceback", TRACEBACK),
            ("a line of text", b"closing the journal\n"),
            ("a line of spaces", b"   \n"),
        ):
            for where, before, after in (("before the empty line", b"", b"\nOK\n"),
                                         ("after the empty line", b"\n", OK)):
                with self.subTest(interrupted=label, where=where):
                    interrupted = RAN + before + interrupting + after
                    # Only the interrupting output was inserted. Removed again, it leaves the passing run.
                    self.assertEqual(interrupted.replace(interrupting, b"", 1), PASSING)
                    report = self.refused(label, self.line + interrupted)
                    # The inner verdict is retained: the attested dispatch agreed, and the count and the
                    # verdict look right.
                    self.assertEqual(report["in_situ"], [self.in_situ])
                    self.credited(label, self.line + interrupted.replace(interrupting, b"", 1))

    def test_count_record_that_unittest_cannot_print_earns_no_credit(self):
        for label, count in (
            ("a duration without digits", b"Ran 1 test in ..s\n"),
            ("a duration of two decimals", b"Ran 1 test in 0.00s\n"),
            ("a duration without decimals", b"Ran 1 test in 1s\n"),
            ("a duration of four decimals", b"Ran 1 test in 0.0010s\n"),
            ("a space before the s", b"Ran 1 test in 0.001 s\n"),
            ("a leading zero in the duration", b"Ran 1 test in 00.001s\n"),
            ("leading zeros in the duration", b"Ran 1 test in 012.000s\n"),
            ("a leading zero in the count", b"Ran 01 test in 0.001s\n"),
            ("tests after one", b"Ran 1 tests in 0.001s\n"),
            ("test after two", b"Ran 2 test in 0.001s\n"),
        ):
            with self.subTest(record=label):
                self.refused(label, self.line + count + b"\nOK\n", tests=0, stages=0)
        # A well-formed count of zero ran no test.
        self.refused("no test ran", self.line + b"Ran 0 tests in 0.000s\n\nOK\n", tests=0)
        for label, count, tests in (("one test", b"Ran 1 test in 0.000s\n", 1),
                                    ("seventy tests", b"Ran 70 tests in 12.345s\n", 70)):
            with self.subTest(credited=label):
                self.credited(label, self.line + count + b"\nOK\n", tests=tests)

    def test_count_this_interpreter_refuses_to_convert_states_no_count_and_earns_no_credit(self):
        # Python converts a decimal string of at most the configured limit of digits, and raises
        # ValueError one digit past it [MEASURED: sys.set_int_max_str_digits, 3.12].
        limit = sys.int_info.str_digits_check_threshold
        previous = sys.get_int_max_str_digits()

        def counted(digits: bytes) -> bytes:
            return b"Ran " + digits + b" tests in 0.001s\n"

        try:
            sys.set_int_max_str_digits(limit)
            exact = int("1" * limit)
            oversized = b"1" * (limit + 1)
            # The record is one unittest prints either way. Only the conversion limit refuses the longer.
            self.assertEqual(len(str(exact)), limit)
            with self.assertRaises(ValueError):
                int(oversized)
            # The count at the limit is read whole, so the run is credited with that exact count.
            self.credited("a count at the limit", self.line + counted(str(exact).encode("ascii")) + b"\nOK\n",
                          tests=exact)
            # One digit more and the record states no count: null, stages 1 and no credit. The record is
            # still one count, so it is not the no-count of a line unittest cannot print.
            report = self.refused("a count past the limit", self.line + counted(oversized) + b"\nOK\n", tests=None)
            # The report says null for the count, not a number and not zero.
            self.assertIn('"tests_run": null', json.dumps(report))
            # The same count before a clean run: the last count is the one that converts, so the report
            # keeps its 3, both stages show, and the run earns no credit.
            self.refused("a count past the limit before a clean run", self.line + counted(oversized) + PASSING,
                         tests=3, stages=2)
        finally:
            sys.set_int_max_str_digits(previous)

    def test_skipped_or_qualified_verdict_earns_no_credit(self):
        for label, verdict in (
            ("skipped", b"OK (skipped=1)"),
            ("an expected failure", b"OK (expected failures=1)"),
            ("an unexpected success", b"OK (unexpected successes=1)"),
        ):
            with self.subTest(verdict=label):
                self.refused(label, self.line + RAN + b"\n" + verdict + b"\n", terminal=shown(verdict))
                # A bare OK printed after the qualified verdict does not repair it.
                self.refused(label, self.line + RAN + b"\n" + verdict + b"\nOK\n")
        for label, summary, terminal in (
            # A skip reported between the count and a bare OK interrupts the run.
            ("a skip between the count and a bare OK", RAN + b"(skipped=1)\nOK\n", VERDICT),
            # A vertical tab inside the verdict leaves no bare OK record.
            ("a vertical tab inside the verdict", RAN + b"OK\x0b(skipped=1)\n", b"OK\x0b(skipped=1)"),
            # One clean run closed by a bare OK, with a verdict printed before its count.
            ("a skipped verdict before the count", b"OK (skipped=1)\n" + PASSING, VERDICT),
            ("a bare OK before the count", OK + PASSING, VERDICT),
        ):
            with self.subTest(verdict=label):
                self.refused(label, self.line + summary, terminal=shown(terminal))

    def test_second_stage_earns_no_credit(self):
        for label, output, tests, terminal in (
            ("the same stage twice", PASSING + PASSING, 3, VERDICT),
            ("a skipped stage, then a clean one", SKIPPED + PASSING, 3, VERDICT),
            ("a clean stage, then a skipped one", PASSING + SKIPPED, 3, b"OK (skipped=1)"),
            ("a count without its verdict, then a clean stage", RAN + PASSING, 3, VERDICT),
            # The first count ends in CR LF. Both stages count.
            ("a stage whose count ends in CR LF", b"Ran 3 tests in 0.001s\r\n" + PASSING, 3, VERDICT),
            ("a longer count before the verdict", RAN + b"Ran 70 tests in 0.002s\n\nOK\n", 70, VERDICT),
        ):
            with self.subTest(stages=label):
                self.refused(label, self.line + output, tests=tests, stages=2, terminal=shown(terminal))

    def test_output_after_the_verdict_earns_no_credit(self):
        for label, trailing, terminal in (
            ("a line of text", b"teardown output\n", b"teardown output"),
            ("a line of spaces", b" \n", b" "),
            ("a line of tabs", b"\t\n", b"\t"),
            ("a line with a vertical tab", b" \x0b \n", b" \x0b "),
            ("a form feed and LF", b"\x0c\n", b"\x0c"),
            ("a form feed without LF", b"\x0c", b"\x0c"),
            ("another bare OK", OK, VERDICT),
            ("a bare OK after empty lines", b"\n\nOK\n", VERDICT),
        ):
            with self.subTest(after=label):
                self.refused(label, self.line + PASSING + trailing, terminal=shown(terminal))
        # Empty lines are no output. The run keeps its credit.
        self.credited("empty lines after the verdict", self.line + PASSING + b"\n\n")

    def test_vertical_tab_beside_ok_is_not_a_line_boundary(self):
        for label, summary in (
            ("before", RAN + b"\x0bOK\n"),
            ("after", RAN + b"OK\x0b\n"),
            ("before and after", RAN + b"\x0bOK\x0b\n"),
            ("inside the word", RAN + b"O\x0bK\n"),
            ("between two OK", RAN + b"OK\x0bOK\n"),
            # A vertical tab on a line of its own is not an empty line between the count and the verdict.
            ("on a line of its own between", RAN + b"\x0b\nOK\n"),
        ):
            with self.subTest(vertical_tab=label):
                # The terminal is the last record, the verdict with the vertical tab where it stands.
                self.refused(label, self.line + summary, terminal=shown(summary.split(b"\n")[-2]))

    def test_record_separators_never_stand_for_the_newline_of_a_summary_record(self):
        for label, separator in SEPARATORS:
            with self.subTest(separator=label, record="the verdict"):
                # The count keeps its LF. The verdict does not open a record.
                self.refused(label, self.line + COUNT + b"\n" + separator + OK,
                             terminal=shown(separator + VERDICT))
            with self.subTest(separator=label, record="the count"):
                # The LF after the count is replaced. Count and verdict share one record.
                self.refused(label, self.line + COUNT + separator + OK, tests=0, stages=0,
                             terminal=shown(COUNT + separator + VERDICT))
        for label, separator in WITHOUT_CR:
            with self.subTest(separator=label, record="after the verdict"):
                # The LF after the verdict is replaced. The verdict record does not end there.
                self.refused(label, self.line + COUNT + b"\n" + VERDICT + separator + b"\n",
                             terminal=shown(VERDICT + separator))

    def test_record_separators_never_open_or_close_an_attestation_record(self):
        record = self.line[len(roundtrip.ATTEST_LINE):]
        for label, separator in SEPARATORS:
            with self.subTest(separator=label, where="before the record"):
                # The attestation does not open a record: the line before it lost its LF.
                report = self.refused(label, b"noise" + separator + self.line + PASSING,
                                      status="ATTESTATION_UNVERIFIED")
                self.assertEqual(report["in_situ"], [])
            with self.subTest(separator=label, where="inside the record"):
                # Text follows the JSON on the same record. No separator ends the JSON.
                report = self.refused(label, self.line[:-1] + separator + b"noise\n" + PASSING,
                                      status="ATTESTATION_UNVERIFIED")
                self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}])
        for label, separator in (
            ("a vertical tab", b"\x0b"), ("a form feed", b"\x0c"), ("a record separator", b"\x1e"),
            ("a tab", b"\t"), ("a carriage return", b"\r"),
        ):
            with self.subTest(separator=label, where="for the space of the prefix"):
                # The record opens a line, but not with the attest prefix.
                report = self.refused(label, roundtrip.ATTEST_LINE[:-1] + separator + record + PASSING,
                                      status="ATTESTATION_UNVERIFIED")
                self.assertEqual(report["in_situ"], [])

    def test_one_corrupted_attestation_delimiter_costs_the_credit_of_a_genuine_terminal(self):
        self.credited("intact", self.line + PASSING)
        record = self.line[:-1]
        for label, separator in SEPARATORS:
            # The attestation record with the line before it, or the line that closes it, and the passing
            # run after it. In each arm the LF of that line is replaced by the separator.
            for where, intact, corrupted, in_situ in (
                ("the line before the record", b"noise\n" + record + b"\n" + PASSING,
                 b"noise" + separator + record + b"\n" + PASSING, []),
                ("the line that closes the record", record + b"\nnoise\n" + PASSING,
                 record + separator + b"noise\n" + PASSING, [{"status": "UNREADABLE"}]),
            ):
                with self.subTest(delimiter=label, where=where):
                    # One byte differs from the credited output. The passing run after it is the same bytes.
                    self.assertEqual((len(corrupted), sum(a != b for a, b in zip(corrupted, intact)),
                                      corrupted.endswith(PASSING)), (len(intact), 1, True))
                    report, receipt = self.replayed(corrupted)
                    # The terminal is genuine: same exit, count and verdict as the credited output.
                    self.assertEqual(self.counted(report), cases.outcome(
                        "ATTESTATION_UNVERIFIED", starts=(1, 0), rc=0, tests=3, terminal="OK", stages=1))
                    self.assertEqual(report["in_situ"], in_situ)
                    self.assertEqual(roundtrip.credit(receipt),
                                     {"rc": 0, "tests_run": 3, "terminal": "OK", "stages": 1, "credited": False})
                    # The LF back in place, the same bytes earn credit again.
                    self.credited(label, corrupted.replace(separator, b"\n", 1))

    def test_one_more_cr_on_a_crlf_attestation_costs_the_credit_of_a_genuine_terminal(self):
        # The attestation record ends in CR LF, and the passing run after it earns credit.
        crlf = self.line[:-1] + b"\r\n"
        self.credited("CR LF", crlf + PASSING)
        # One CR more before that LF, and nothing else: the passing run is the same bytes.
        corrupted = self.line[:-1] + b"\r\r\n"
        self.assertEqual(corrupted.replace(b"\r\r\n", b"\r\n", 1), crlf)
        report = self.refused("CR CR LF", corrupted + PASSING, status="ATTESTATION_UNVERIFIED")
        # _lines removed one CR. The other stands after the object, so the record is no report.
        self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}])

    def test_attestation_record_is_one_ascii_json_object_with_nothing_beside_it(self):
        # The record is the in-situ report as ASCII JSON text, and alone it earns credit.
        document = json.dumps(self.in_situ).encode("ascii")
        self.assertEqual(self.line, roundtrip.ATTEST_LINE + document + b"\n")
        self.credited("intact", self.line + PASSING)
        for label, rest in (
            # A lenient JSON reader skips these around the value. The record admits none of them.
            ("a space before the object", b" " + document),
            ("a tab before the object", b"\t" + document),
            ("a CR before the object", b"\r" + document),
            ("a space after the object", document + b" "),
            ("a tab after the object", document + b"\t"),
            # _lines removes the CR that ends the record. The space before it stays after the object.
            ("a space and the closing CR after the object", document + b" \r"),
            # The same object in an encoding that json reads from bytes.
            ("UTF-16 with a BOM", json.dumps(self.in_situ).encode("utf-16")),
            ("UTF-16 LE without a BOM", json.dumps(self.in_situ).encode("utf-16-le")),
            ("UTF-16 BE without a BOM", json.dumps(self.in_situ).encode("utf-16-be")),
            ("UTF-32 with a BOM", json.dumps(self.in_situ).encode("utf-32")),
            ("a character outside ASCII", '{"note":"\u00e9",'.encode("utf-8") + document[1:]),
            # A JSON value that is not an object.
            ("an array", b"[" + document + b"]"),
            ("a string", json.dumps(document.decode("ascii")).encode("ascii")),
            ("a number", b"1"),
            ("null", b"null"),
            ("true", b"true"),
            # A key twice. Its second value is the one a reader that keeps the last key would attest with.
            ("a key twice", document[:-1] + b',"status":"ATTESTED"}'),
        ):
            with self.subTest(record=label):
                report = self.refused(label, roundtrip.ATTEST_LINE + rest + b"\n" + PASSING,
                                      status="ATTESTATION_UNVERIFIED")
                self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}])

    def test_non_finite_constant_in_an_object_leaves_one_unreadable_record(self):
        def reported(rest: bytes) -> list:
            """_reported on one output: the attest prefix, rest and LF, and nothing else."""
            return roundtrip._reported(roundtrip.ATTEST_LINE + rest + b"\n", roundtrip.ATTEST_LINE)

        for label, constant in CONSTANTS:
            # A well-formed object but for the constant, at every depth where a value can stand.
            for where, rest in (
                ("the value of a member", b'{"value":' + constant + b'}'),
                ("the value of a nested member", b'{"outer":{"value":' + constant + b'}}'),
                ("an element of an array", b'{"values":[1,' + constant + b']}'),
                ("deep in an object and an array", b'{"a":{"b":[{"c":' + constant + b'}]}}'),
            ):
                with self.subTest(constant=label, where=where):
                    self.assertEqual(reported(rest), [{"status": "UNREADABLE"}])
        # The hook that refuses a key twice stays. An object with no constant is refused for its key alone.
        self.assertEqual(reported(b'{"value":1,"value":2}'), [{"status": "UNREADABLE"}])
        # The same text quoted, and finite numbers, are JSON. Each object is the one report.
        for label, rest, value in (
            ("NaN as a string", b'{"value":"NaN"}', {"value": "NaN"}),
            ("the constants named in a string", b'{"note":"NaN, Infinity and -Infinity"}',
             {"note": "NaN, Infinity and -Infinity"}),
            ("NaN as a key", b'{"NaN":true}', {"NaN": True}),
            ("a float", b'{"value":1.5}', {"value": 1.5}),
            ("a negative float", b'{"value":-2.5}', {"value": -2.5}),
            ("a large finite float", b'{"value":1e308}', {"value": 1e308}),
            ("an integer", b'{"value":10}', {"value": 10}),
            ("null, false and true", b'{"a":null,"b":false,"c":true}', {"a": None, "b": False, "c": True}),
        ):
            with self.subTest(parsed=label):
                self.assertEqual(reported(rest), [value])
        # One report for each record of an output. None is left out and none is counted twice.
        records = b"".join(roundtrip.ATTEST_LINE + b'{"value":' + constant + b"}\n" for _, constant in CONSTANTS)
        self.assertEqual(roundtrip._reported(records, roundtrip.ATTEST_LINE), [{"status": "UNREADABLE"}] * 3)

    def test_one_non_finite_member_of_a_matching_attestation_costs_its_credit(self):
        # The owner bytes are the pinned entry of the retained receipt, and its entry 18 stays open.
        receipt = roundtrip.frozen_receipt((ROOT / roundtrip.FROZEN).read_bytes())
        self.assertEqual((self.owner, receipt["frozen_sha256"], receipt["record"], receipt["status"]),
                         (receipt["frozen"], cases.FROZEN_SHA256, 18, "OPEN"))
        self.credited("intact", self.line + PASSING)
        # The record without its closing brace. A member added here stands inside the object.
        opening = self.line[:-2]
        for label, constant in CONSTANTS:
            member = b',"note":' + constant
            with self.subTest(member=label):
                # One member more, and the record is no longer JSON. Removed again, it is the credited record.
                record = opening + member + b"}\n"
                self.assertEqual(record.replace(member, b"", 1), self.line)
                report = self.refused(label, record + PASSING, status="ATTESTATION_UNVERIFIED")
                self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}])
        for label, member, value in (
            ("the constant as a string", b',"note":"NaN"', "NaN"),
            ("a float", b',"note":1.5', 1.5),
            ("an integer", b',"note":10', 10),
        ):
            with self.subTest(member=label):
                # JSON in the same place leaves the attestation matching, so the run still earns credit.
                report, receipt = self.replayed(opening + member + b"}\n" + PASSING)
                self.assertEqual((report["status"], report["credited"], report["in_situ"]),
                                 ("PASS", True, [{**self.in_situ, "note": value}]))
                self.assertEqual(roundtrip.credit(receipt),
                                 {"rc": 0, "tests_run": 3, "terminal": "OK", "stages": 1, "credited": True})

    def test_non_finite_record_keeps_the_interrupted_terminal_and_trailing_byte_refusals(self):
        for label, constant in CONSTANTS:
            record = roundtrip.ATTEST_LINE + b'{"value":' + constant + b"}\n"
            with self.subTest(constant=label, terminal="interrupted"):
                # The count is genuine, and a cleanup traceback interrupts the run before the verdict.
                report = self.refused(label, record + RAN + TRACEBACK + b"\nOK\n")
                self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}])
            for after, trailing in (("a space", b" "), ("a tab", b"\t"), ("text", b"noise")):
                with self.subTest(constant=label, after=after):
                    # A byte after the object refused the record before. With the constant it still does.
                    report = self.refused(label, record[:-1] + trailing + b"\n" + PASSING,
                                          status="ATTESTATION_UNVERIFIED")
                    self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}])
            with self.subTest(constant=label, ending="CR LF"):
                # _lines removes the CR that ends the record. The constant alone refuses it.
                crlf = record[:-1] + b"\r\n"
                self.assertEqual(crlf.replace(b"\r\n", b"\n", 1), record)
                report = self.refused(label, crlf + PASSING, status="ATTESTATION_UNVERIFIED")
                self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}])
        # One report for each of three records, and no credit for any of them.
        records = b"".join(roundtrip.ATTEST_LINE + b'{"value":' + constant + b"}\n" for _, constant in CONSTANTS)
        report = self.refused("three records", records + PASSING, status="ATTESTATION_UNVERIFIED")
        self.assertEqual(report["in_situ"], [{"status": "UNREADABLE"}] * 3)
