# SPDX-License-Identifier: AGPL-3.0-only
"""Tests for the release evidence ledger and its one appended correction.

The positive oracles are the six declared calls: each is replayed from its own
revision root, in a fresh interpreter, and matched field by field against the
ledger. The negatives are mutants of that table and of the correction, each of
which has to be refused by name rather than by a hand-written assertion.

Two inherited blocking items are answered and neither answer is a live pass: the
pre-fix record is a historical fixture replay, the integral-float passed run is
AUSENTE and is not invented, and the release stays BLOCKED with
`released_sha256` and `external_receipt` null.
"""

import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import ledger_replay as ledger


SURFACE = Path(__file__).resolve().parent
REPO = ledger.repository_root(SURFACE)
# The two historical revisions, by the short names the ledger resolves.
PRE_FIX = "2942c8c381"
FIXED = "a1b75eecad"


class ReleaseLedgerTests(unittest.TestCase):
    """The ledger reopens every historical decision and the correction on disk."""

    @classmethod
    def setUpClass(cls):
        cls.outcomes = json.loads(ledger.LEDGER.read_text(encoding="utf-8"))
        cls.seat = cls.outcomes["seat"]
        cls.revisions = cls.outcomes["revisions"]
        cls.reader = ledger.GitReader(REPO)
        # Each revision is read from git into its own temporary root and its own
        # fresh interpreter. Nothing is attributed yet: which revision produced an
        # outcome is read from the module bytes that ran.
        cls.module_digests = {name: ledger.digest(cls.reader.blob(oid, ledger.MODULE))
                              for name, oid in cls.revisions.items()}
        cls.observed = {}
        for name, oid in cls.revisions.items():
            temporary = tempfile.TemporaryDirectory(dir=SURFACE)
            cls.addClassCleanup(temporary.cleanup)
            tree = ledger.materialize(cls.reader, oid, temporary.name)
            for case in cls.outcomes["calls"]:
                if case["revision"] != name:
                    continue
                request = {"case": case["case"], "scenario": case["scenario"],
                           "seat": cls.seat,
                           "receipt_coordinate": cls.outcomes["receipt_coordinate"]}
                recorded = ledger.replay(tree, request)
                cls.observed[(name, case["scenario"])] = ledger.observe(
                    recorded, cls.module_digests, cls.revisions)
        cls.committed = ledger.receipt_baseline(cls.reader)
        cls.current = (REPO / ledger.RECEIPT_PATH).read_bytes()
        cls.source = (REPO / ledger.TEST_PATH).read_text(encoding="utf-8")
        cls.literals = ledger.counter_literals(cls.source)
        cls.policy_counts = ledger.policy_count_literals(cls.source)

    # -- helpers -----------------------------------------------------------

    def rows(self):
        return json.loads(json.dumps(self.outcomes["calls"]))

    def row(self, rows, case):
        found = [row for row in rows if row["case"] == case]
        self.assertEqual(len(found), 1, case)
        return found[0]

    def compare(self, rows):
        return ledger.compare(rows, self.observed, self.module_digests, self.revisions)

    def at(self, revision, scenario):
        return self.observed[(revision, scenario)]

    def absent(self):
        absent = self.outcomes["absent"]
        self.assertEqual(len(absent), 1)
        return absent[0]

    def correction(self):
        return ledger.verify_correction(self.committed, self.current,
                                        self.outcomes["correction"]["name"])

    # -- the declared table ------------------------------------------------

    def test_the_ledger_declares_both_revisions_and_three_scenarios_each(self):
        """Six rows, two revisions, three scenarios, one call per shape."""
        calls = self.outcomes["calls"]
        self.assertEqual(len(calls), 6)
        self.assertEqual({case["revision"] for case in calls}, set(self.revisions))
        shapes = {(case["revision"], case["scenario"]) for case in calls}
        self.assertEqual(len(shapes), 6)
        for name in self.revisions:
            self.assertEqual({case["scenario"] for case in calls
                              if case["revision"] == name}, set(ledger.SCENARIOS))
        for case in calls:
            self.assertEqual(case["kind"], "replay")
            self.assertEqual(case["command"][2:], case["argv"])
            self.assertEqual(case["request"]["case"], case["case"])

    def test_the_two_revisions_resolve_to_the_declared_commits(self):
        """Each declared revision is the commit that carries the module it names."""
        for name, oid in self.revisions.items():
            self.assertEqual(self.reader.commit(name), oid)
            self.assertRegex(oid, "^[0-9a-f]{40}$")
        self.assertEqual(len(set(self.module_digests.values())), len(self.revisions))
        self.assertEqual(self.revisions[PRE_FIX], "2942c8c38195329bb04e7fba62670650c7a0651a")
        self.assertEqual(self.revisions[FIXED], "a1b75eecadd405d49c055542e81d4d8b246c03d4")
        for name, value in self.module_digests.items():
            self.assertEqual(ledger.identify_revision(self.module_digests, value), name)

    # -- the positive oracle ----------------------------------------------

    def test_every_declared_call_matches_the_declared_outcome(self):
        """The replay reproduces all six rows from their own revision roots."""
        matched = self.compare(self.rows())
        self.assertEqual(len(matched), 6)
        for observed in matched:
            case = observed["case"]
            self.assertTrue(observed["review_valid"], case)
            self.assertEqual(observed["review"]["family"], self.seat)
            # The replay imported the historical package, not the worker tree.
            self.assertTrue(observed["module"].startswith(observed["root"] + os.sep))
            self.assertEqual(observed["package"],
                             os.path.join(observed["root"], "contracts"))
            self.assertEqual(observed["commit"], self.revisions[observed["revision"]])
            self.assertEqual(observed["command"],
                             [os.path.abspath(observed["command"][0]), "-B",
                              ledger.DRIVER_FILE, ".", f"../cases/{case}.json"])
            self.assertEqual(observed["argv"], observed["command"][2:])

    def test_the_pre_fix_verifier_records_the_absent_receipt_and_omits_the_seat(self):
        """At 2942c8c381 the substituted policy is admitted and the seat is silent."""
        observed = self.at(PRE_FIX, "explicit_seat_no_receipt")
        self.assertEqual(observed["result"], {"state": "BLOCKED", "released_sha256": None,
                                              "external_receipt": None})
        self.assertTrue(observed["reason_matches_blocked_reason"])
        # The record speaks about the receipt and never about the seat it admitted.
        self.assertFalse(observed["record_mentions_seat"])
        self.assertEqual(observed["policy"], {"present": True,
                                              "reviewer_family": self.seat})
        self.assertEqual(observed["receipt"], "AUSENTE")

    def test_the_fixed_verifier_refuses_the_explicit_seat_policy_by_name(self):
        """At a1b75eecad the same offer is refused before the bundle is read."""
        expected = {"refusal": "release_authority_override", "detail": "policy"}
        self.assertEqual(self.at(FIXED, "explicit_seat_no_receipt")["result"], expected)
        self.assertEqual(self.at(FIXED, "explicit_seat_with_receipt")["result"], expected)

    def test_the_default_policy_is_refused_separately_on_both_revisions(self):
        """With the policy omitted, both revisions refuse the seat itself."""
        expected = {"refusal": "release_reviewer_seat", "detail": self.seat}
        for name in self.revisions:
            observed = self.at(name, "default_policy_no_receipt")
            self.assertEqual(observed["result"], expected, name)
            self.assertEqual(observed["policy"], {"present": False, "reviewer_family": None})
            self.assertEqual(observed["arguments"],
                             ["custody_sha256", "manifest_root"], name)
            self.assertEqual(observed["receipt"], "AUSENTE")

    def test_the_receipt_releases_on_the_pre_fix_and_is_refused_on_the_fixed(self):
        """RELEASED then refusal, on one evidence set and one policy."""
        released = self.at(PRE_FIX, "explicit_seat_with_receipt")["result"]
        self.assertEqual(released["state"], "RELEASED")
        self.assertRegex(released["released_sha256"], "^[0-9a-f]{64}$")
        self.assertEqual(released["external_receipt"],
                         self.at(PRE_FIX, "explicit_seat_with_receipt")["receipt"])
        self.assertEqual(self.at(FIXED, "explicit_seat_with_receipt")["result"],
                         {"refusal": "release_authority_override", "detail": "policy"})

    def test_the_receipt_call_differs_from_the_blocked_call_by_the_receipt_alone(self):
        """Same bundle, same policy, and the receipt keywords are the only difference."""
        blocked = self.at(PRE_FIX, "explicit_seat_no_receipt")
        released = self.at(PRE_FIX, "explicit_seat_with_receipt")
        self.assertEqual(blocked["bundle_sha256"], released["bundle_sha256"])
        self.assertEqual(blocked["supplied_policy"], released["supplied_policy"])
        self.assertEqual(blocked["module_sha256"], released["module_sha256"])
        self.assertEqual(set(released["arguments"]) - set(blocked["arguments"]),
                         {"external_receipt_bytes", "external_receipt_sha256",
                          "external_receipt_coordinate"})
        self.assertEqual(set(blocked["arguments"]) - set(released["arguments"]), set())

    def test_all_six_calls_submit_one_evidence_set(self):
        """One review, one bundle and one receipt behind every row."""
        bundles = {observed["bundle_sha256"] for observed in self.observed.values()}
        self.assertEqual(len(bundles), 1)
        reviews = {json.dumps(observed["review"], sort_keys=True)
                   for observed in self.observed.values()}
        self.assertEqual(len(reviews), 1)
        self.assertEqual(json.loads(next(iter(reviews))),
                         {"id": "gemini-seat", "family": self.seat,
                          "revision": "google-gemini-3-pro-pinned"})
        for observed in self.observed.values():
            self.assertTrue(observed["review_valid"], observed["case"])
            self.assertEqual(observed["receipt_sha256"],
                             self.at(PRE_FIX, "explicit_seat_with_receipt")["receipt_sha256"])

    # -- the appended correction -------------------------------------------

    def test_the_receipt_carries_one_named_correction_that_removes_cleanly(self):
        """One appended key, and removing it recovers the committed bytes exactly."""
        verified = self.correction()
        self.assertEqual(verified["name"], self.outcomes["correction"]["name"])
        self.assertEqual(verified["text"], self.outcomes["correction"]["text"])
        self.assertEqual(verified["insertion"],
                         ledger.insertion_for(verified["name"], verified["text"]))
        self.assertEqual(self.current.replace(verified["insertion"].encode("utf-8"), b"", 1),
                         self.committed)
        self.assertEqual(verified["bytes"], len(self.committed))
        self.assertEqual(verified["appended"], len(self.current) - len(self.committed))

    def test_every_committed_key_keeps_its_json_encoding(self):
        """The old keys, their order and their encoding survive the insertion."""
        verified = self.correction()
        old = json.loads(self.committed.decode("utf-8"))
        new = json.loads(self.current.decode("utf-8"))
        self.assertEqual(list(new)[:len(old)], list(old))
        self.assertEqual(list(new)[len(old):], [verified["name"]])
        for key in old:
            self.assertEqual(json.dumps({key: new[key]}, ensure_ascii=False, indent=2),
                             json.dumps({key: old[key]}, ensure_ascii=False, indent=2), key)
        for key in ledger.PRESERVED_KEYS:
            self.assertIn(key, new)
            self.assertEqual(json.dumps(new[key], sort_keys=True),
                             json.dumps(old[key], sort_keys=True), key)
        self.assertEqual(new["release"]["state"], "BLOCKED")
        self.assertIsNone(new["release"]["released_sha256"])
        self.assertIsNone(new["release"]["external_receipt"])
        self.assertEqual(new["tests_cmd"], old["tests_cmd"])
        self.assertEqual(new["files"], old["files"])

    def test_the_correction_states_the_withdrawal_and_the_absent_run(self):
        """The text withdraws the attribution, names the substitutes and claims nothing live."""
        text = self.correction()["text"]
        for phrase in ("FLOAT_RUN_CONTROL_MISATTRIBUTED",
                       "test_restated_policy_must_restate_the_types",
                       "withdrawn", "AUSENTE", "18.0",
                       "PRE_FIX_GEMINI_OUTCOME_OMITTED",
                       "release_authority_override: policy",
                       "release_reviewer_seat: google-gemini",
                       "released_sha256=null", "external_receipt=null"):
            self.assertIn(phrase, text)
        self.assertIn("failed", json.dumps(self.absent()["search"]["run_counters"]))
        self.assertIn("0.0", json.dumps(self.absent()["search"]["run_counters"]))
        self.assertIn(":459", text)
        self.assertIn(":1165", text)
        self.assertIn(":1278", text)
        # No absolute host path or timestamp entered the receipt.
        self.assertNotIn("/home/", text)
        self.assertNotRegex(text, r"\d{4}-\d\d-\d\dT")

    def test_baseline_digest_refuses_substituted_bytes(self):
        reader = mock.Mock()
        reader.blob.return_value = ledger.with_correction(
            self.committed, ledger.CORRECTION_NAME, self.outcomes["correction"]["text"])
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            ledger.receipt_baseline(reader)
        self.assertEqual(caught.exception.field, "baseline")
        reader.blob.assert_called_once_with(ledger.BASELINE_REVISION, ledger.RECEIPT_PATH)

    def test_apply_accepts_exact_reruns_and_refuses_unrelated_edits(self):
        text = self.outcomes["correction"]["text"]
        corrected = ledger.with_correction(self.committed, ledger.CORRECTION_NAME, text)
        with tempfile.TemporaryDirectory(dir=SURFACE) as area:
            receipt = Path(area) / "UNIT_RESULT.json"
            receipt.write_bytes(self.committed)
            self.assertEqual(ledger.apply_correction(receipt, self.committed, text)[0], "APPLIED")
            self.assertEqual(receipt.read_bytes(), corrected)
            with mock.patch.object(ledger.tempfile, "NamedTemporaryFile") as staged:
                self.assertEqual(ledger.apply_correction(receipt, self.committed, text)[0], "NOOP")
                staged.assert_not_called()
            for edited, field in (
                (corrected.replace(b"L9_CUSTODY_READER_B34", b"L9_CUSTODY_READER_BXX", 1),
                 "prefix"),
                (ledger.with_correction(self.committed, ledger.CORRECTION_NAME, text + " edit"),
                 "text"),
            ):
                with self.subTest(field=field):
                    receipt.write_bytes(edited)
                    with self.assertRaises(ledger.ReplayMismatch) as caught:
                        ledger.apply_correction(receipt, self.committed, text)
                    self.assertEqual(caught.exception.field, field)
                    self.assertEqual(receipt.read_bytes(), edited)

    # -- the float row that is absent rather than replayed ------------------

    def test_no_recorded_run_counter_has_a_float_passed(self):
        """The float passed run is AUSENTE; the one float recorded is a failed counter."""
        floats = [row for row in self.literals if row["kind"] == "float"]
        self.assertEqual(len(floats), 1)
        self.assertEqual(floats[0]["field"], "failed")
        self.assertEqual(floats[0]["literal"], "0.0")
        self.assertEqual([row for row in self.literals if row["field"] == "passed"
                          and row["kind"] == "float"], [])
        self.assertEqual(float(floats[0]["literal"]), 0.0)

    def test_the_ledger_records_the_measured_lines_of_the_refusal(self):
        """The recorded inventory is the one the accepted test file still has."""
        search = self.absent()["search"]
        self.assertEqual(search["path"], ledger.TEST_PATH)
        self.assertEqual(search["run_counters"], self.literals)
        self.assertEqual(search["policy_counts"], self.policy_counts)
        self.assertEqual(search["passed_float"], "AUSENTE")
        self.assertEqual([row["line"] for row in self.policy_counts], [1165, 1278])
        self.assertEqual([row["line"] for row in self.literals
                          if row["kind"] == "float"], [459])
        self.assertEqual(self.absent()["kind"], "AUSENTE")
        self.assertEqual(self.absent()["attribution"], "withdrawn")

    def test_attributing_the_float_run_to_the_restatement_test_is_refused(self):
        """The claimed fixture does not exist, and the checker can still find one."""
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            ledger.attribute_counter(self.literals, "passed", "float",
                                     "test_restated_policy_must_restate_the_types")
        self.assertEqual(caught.exception.field, "fixture")
        self.assertIn("AUSENTE", str(caught.exception))
        # Control: the same checker finds the float counter that does exist.
        found = ledger.attribute_counter(self.literals, "failed", "float",
                                         "test_scoped_run_counters_must_be_integers")
        self.assertEqual(found["line"], 459)
        self.assertEqual(found["literal"], "0.0")

    def test_substituting_a_policy_count_or_a_failed_counter_is_refused(self):
        """Exercise each source control independently."""
        controls = [row for row in self.literals if row["kind"] == "float"] + self.policy_counts
        self.assertEqual(self.absent()["refused_substitutes"], controls)
        self.assertEqual([(row["field"], row["line"]) for row in controls],
                         [("failed", 459), ("test_count", 1165), ("test_count", 1278)])
        meanings = ("run counter", "policy count", "policy count")
        for row, meaning in zip(controls, meanings, strict=True):
            with self.subTest(field=row["field"], line=row["line"]):
                with self.assertRaises(ledger.ReplayMismatch) as caught:
                    ledger.refuse_substitute(row)
                self.assertEqual(caught.exception.field, row["field"])
                self.assertIn(f"{ledger.TEST_PATH}:{row['line']} is a {meaning}",
                              str(caught.exception))

    def test_a_declared_float_run_row_has_no_observation_to_match(self):
        """A replay row claiming that run is refused: no call of that shape ran."""
        rows = self.rows()
        first = rows[0]
        rows.append(dict(first, case="claimed_integral_float_run",
                         result={"refusal": "release_scoped_run_type",
                                 "detail": "passed=float"}))
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "scenario")
        for row in self.outcomes["calls"]:
            self.assertNotIn("passed=float", json.dumps(row["result"]))

    # -- negatives on the declared table -----------------------------------

    def test_swapped_revision_is_refused(self):
        rows = self.rows()
        self.row(rows, f"{PRE_FIX}_explicit_seat_no_receipt")["revision"] = "fixed"
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "revision")
        # A module digest that belongs to no revision is refused by name.
        rows = self.rows()
        self.row(rows, f"{PRE_FIX}_default_policy_no_receipt")["module_sha256"] = "0" * 64
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "revision")

    def test_swapped_outcome_is_refused(self):
        rows = self.rows()
        left = self.row(rows, f"{PRE_FIX}_explicit_seat_no_receipt")
        right = self.row(rows, f"{PRE_FIX}_explicit_seat_with_receipt")
        left["result"], right["result"] = right["result"], left["result"]
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "result")

    def test_claimed_release_digest_for_the_blocked_call_is_refused(self):
        rows = self.rows()
        released = self.row(rows, f"{PRE_FIX}_explicit_seat_with_receipt")["result"]
        self.row(rows, f"{PRE_FIX}_explicit_seat_no_receipt")["result"] = released
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "result")

    def test_claimed_receipt_that_was_not_offered_is_refused(self):
        rows = self.rows()
        row = self.row(rows, f"{FIXED}_explicit_seat_no_receipt")
        row["receipt"] = self.row(rows, f"{FIXED}_explicit_seat_with_receipt")["receipt"]
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "receipt")
        rows = self.rows()
        self.row(rows, f"{FIXED}_default_policy_no_receipt")["arguments"] = sorted(
            set(self.row(rows, f"{FIXED}_default_policy_no_receipt")["arguments"])
            | {"external_receipt_bytes"})
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "arguments")

    def test_changed_command_provenance_is_refused(self):
        for field in ("command", "argv", "request", "decision_arguments", "output"):
            with self.subTest(field=field):
                rows = self.rows()
                rows[0][field] = ["fabricated-command"]
                with self.assertRaises(ledger.ReplayMismatch) as caught:
                    self.compare(rows)
                self.assertEqual(caught.exception.field, field)

    def test_check_refuses_each_required_evidence_deletion_before_replay(self):
        with tempfile.TemporaryDirectory(dir=SURFACE) as area:
            path = Path(area) / "ledger.json"
            with mock.patch.object(ledger, "LEDGER", path), mock.patch.object(
                    ledger, "materialize", side_effect=AssertionError("replay started")):
                for field in ("revisions", "calls", "absent", "correction"):
                    with self.subTest(field=field):
                        data = copy.deepcopy(self.outcomes)
                        del data[field]
                        path.write_text(json.dumps(data), encoding="utf-8")
                        with self.assertRaises(ledger.ReplayMismatch) as caught:
                            ledger.main(["ledger_replay.py", "--check"])
                        self.assertEqual(caught.exception.field, field)
                for index, row in enumerate(self.outcomes["calls"]):
                    with self.subTest(case=row["case"]):
                        data = copy.deepcopy(self.outcomes)
                        del data["calls"][index]
                        path.write_text(json.dumps(data), encoding="utf-8")
                        with self.assertRaises(ledger.ReplayMismatch) as caught:
                            ledger.main(["ledger_replay.py", "--check"])
                        self.assertEqual(caught.exception.field, "calls")

    def test_replay_refuses_child_argv_that_differs_from_the_launch(self):
        run = ledger.subprocess.run

        def altered_report(*args, **kwargs):
            completed = run(*args, **kwargs)
            report = json.loads(completed.stdout)
            report["argv"] = ["fabricated-child-argv"]
            completed.stdout = json.dumps(report)
            return completed

        with tempfile.TemporaryDirectory(dir=SURFACE) as area:
            tree = ledger.materialize(self.reader, self.revisions[PRE_FIX], area)
            with mock.patch.object(ledger.subprocess, "run", side_effect=altered_report):
                with self.assertRaises(ledger.ReplayMismatch) as caught:
                    ledger.replay(tree, self.outcomes["calls"][0]["request"])
            self.assertEqual(caught.exception.field, "argv")

    def test_substituted_seat_is_refused(self):
        rows = self.rows()
        self.row(rows, f"{PRE_FIX}_explicit_seat_no_receipt")["policy"] = {
            "present": True, "reviewer_family": "carbon-api"}
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "policy")
        self.assertIn("google-gemini", str(caught.exception))

    def test_duplicate_call_shape_is_refused(self):
        rows = self.rows()
        self.row(rows, f"{FIXED}_default_policy_no_receipt")["scenario"] = "explicit_seat_no_receipt"
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            self.compare(rows)
        self.assertEqual(caught.exception.field, "scenario")

    def test_a_second_insertion_or_a_reordered_key_is_refused(self):
        name = self.outcomes["correction"]["name"]
        text = self.outcomes["correction"]["text"]
        twice = ledger.with_correction(self.current, "second_correction", text)
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            ledger.verify_correction(self.committed, twice, name)
        self.assertEqual(caught.exception.field, "key")
        # Editing an old value is not an insertion, and is refused on the bytes.
        body = self.current.decode("utf-8")
        edited = body.replace('"unit": "L9_CUSTODY_READER_B34"',
                              '"unit": "L9_CUSTODY_READER_B34 "', 1).encode("utf-8")
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            ledger.verify_correction(self.committed, edited, name)
        self.assertEqual(caught.exception.field, "prefix")
        # A correction that is not a string is refused rather than stored.
        wrong = ledger.with_correction(self.committed, name, {"text": text})
        with self.assertRaises(ledger.ReplayMismatch) as caught:
            ledger.verify_correction(self.committed, wrong, name)
        self.assertEqual(caught.exception.field, "text")

    # -- the replay harness itself -----------------------------------------

    def test_missing_objects_fail_by_name_and_write_nothing(self):
        path = "components/video-rea/contracts/loop9/rea_absent_fixture.py"
        with self.assertRaises(ledger.FixtureError) as caught:
            self.reader.blob(self.revisions[PRE_FIX], path)
        self.assertEqual(caught.exception.code, "object")
        self.assertIn(path, caught.exception.name)
        with self.assertRaises(ledger.FixtureError) as caught:
            self.reader.commit("0000000000000000000000000000000000000000")
        self.assertEqual(caught.exception.code, "revision")
        with self.assertRaises(ledger.FixtureError) as caught:
            ledger.identify_revision(self.module_digests, "0" * 64)
        self.assertEqual(caught.exception.code, "revision_of_run")
        temporary = tempfile.TemporaryDirectory(dir=SURFACE)
        self.addCleanup(temporary.cleanup)
        with self.assertRaises(ledger.FixtureError):
            ledger.materialize(self.reader, self.revisions[PRE_FIX], temporary.name,
                               fixtures=(ledger.MODULE, path))
        self.assertEqual(sorted(os.listdir(temporary.name)), [])

    def test_the_replay_reads_no_worker_head(self):
        """Only object lookups are issued, so the worker checkout never names a run."""
        for command in self.reader.commands:
            joined = " ".join(command)
            self.assertNotIn("HEAD", joined)
            self.assertNotIn("--abbrev-ref", joined)
            self.assertNotIn("symbolic-ref", joined)
            self.assertNotIn("branch", joined)
        self.assertTrue(self.reader.commands)


if __name__ == "__main__":
    unittest.main(verbosity=2)
