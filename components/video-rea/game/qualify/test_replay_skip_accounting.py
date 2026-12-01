# SPDX-License-Identifier: AGPL-3.0-only
"""Reconcile the public replay and rule cases through the protected result reporter."""
from contextlib import redirect_stderr
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from game.qualify import test_replay_coverage, test_rule_readback
from slot_host.retention_fixture import run as retention_runner

HERE = Path(__file__).resolve().parent
EVIDENCE = "RF_V_PUBLIC_EVIDENCE"
ABSENT_REASON = "RF_V_PUBLIC_EVIDENCE is unset or empty. Set it to the sealed RF-V public evidence root."


class ReplaySkipAccountingTests(unittest.TestCase):
    def selection(self):
        loader = unittest.TestLoader()
        replay = loader.loadTestsFromTestCase(test_replay_coverage.ReplayCoverageTests)
        rules = loader.loadTestsFromTestCase(test_rule_readback.RuleReadbackTests)
        self.assertEqual((34, 9), (replay.countTestCases(), rules.countTestCases()))
        assigned = [case.id() for suite in (replay, rules) for case in suite]
        return unittest.TestSuite((replay, rules)), assigned

    def run_without_evidence(self, suite, assigned):
        def evidence_unset():
            self.assertNotIn(EVIDENCE, os.environ)

        suite.addTest(unittest.FunctionTestCase(evidence_unset))
        with patch.dict(os.environ), redirect_stderr(StringIO()):
            os.environ.pop(EVIDENCE, None)
            return retention_runner._execute_suite(suite, [*assigned, "evidence_unset"], (), ".")

    def test_unset_evidence_reports_each_assigned_start_and_skip_reason(self):
        suite, assigned = self.selection()
        report = self.run_without_evidence(suite, assigned)
        self.assertEqual(("PASS", "OK"), (report["status"], report["reason"]))
        self.assertEqual([*assigned, "evidence_unset"], report["assigned_ids"])
        self.assertEqual(report["assigned_ids"], report["started_ids"])
        self.assertEqual(([], []), (report["missing_ids"], report["unexpected_ids"]))
        self.assertEqual((43, 0, 0), (report["skipped"], report["errors"], report["failures"]))
        self.assertEqual([{"id": case_id, "reason": ABSENT_REASON, "required": False}
                          for case_id in assigned], report["skip_reasons"])

    def test_missing_start_fails_with_balanced_outcome_totals(self):
        suite, assigned = self.selection()
        omitted = assigned[-1]

        class MissingStart(retention_runner._FixtureResult):
            def startTest(self, case):
                super().startTest(case)
                if case.id() == omitted:
                    self.started.pop()

        with patch.object(retention_runner, "_FixtureResult", MissingStart):
            report = self.run_without_evidence(suite, assigned)
        self.assertEqual(report["assigned"], report["tests_run"])
        outcome_count = sum(report[key] for key in ("passed", "skipped", "errors", "failures"))
        self.assertEqual(report["assigned"], outcome_count)
        self.assertEqual(43, report["skipped"])
        self.assertEqual([*assigned[:-1], "evidence_unset"], report["started_ids"])
        self.assertEqual(([omitted], []), (report["missing_ids"], report["unexpected_ids"]))
        self.assertEqual(("FAIL", ["TEST_ID_MISMATCH"]), (report["status"], report["reasons"]))

    def test_malformed_supplied_evidence_errors_in_both_classes(self):
        with TemporaryDirectory(dir=HERE) as scratch:
            prep = Path(scratch) / "replan/rf-v-fixture-prep"
            prep.mkdir(parents=True)
            (prep / "RECEIPT.json").write_text("{}", encoding="utf-8")
            for value, reason in (("", "RF_V_PUBLIC_EVIDENCE is empty"),
                                  (scratch, "fixture pin mismatch: RECEIPT.json")):
                with self.subTest(reason=reason):
                    suite, _ = self.selection()
                    result = unittest.TestResult()
                    with patch.dict(os.environ, {EVIDENCE: value}):
                        suite.run(result)
                    self.assertEqual([], result.skipped)
                    self.assertFalse(result.wasSuccessful())
                    self.assertEqual(2, len(result.errors))
                    for case, error in result.errors:
                        self.assertIn("setUpClass", case.id())
                        self.assertIn(reason, error)
