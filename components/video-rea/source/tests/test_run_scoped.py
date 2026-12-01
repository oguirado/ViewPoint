# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import redirect_stderr
from io import StringIO
import os
import unittest
from unittest.mock import patch

from source.tests.run_scoped import run_required_suite


class ScopedRunnerTests(unittest.TestCase):
    def test_retention_discovery_accounts_for_unconfigured_media_cases(self):
        from slot_host.retention_fixture import run as retention
        from source.tests import test_source

        class IndependentCase(unittest.TestCase):
            def runTest(self):
                pass

        for namespace in ({}, {"AF_PROC_PIDNS_PROC": "/proc"},
                          {"AF_PROC_BACKEND": "pidns", "AF_PROC_PIDNS_PROC": "/proc"}):
            with self.subTest(namespace=namespace):
                media_cases = unittest.TestLoader().loadTestsFromTestCase(test_source.SourceTests)
                media_ids = [case.id() for case in media_cases]
                independent = IndependentCase()
                suite = unittest.TestSuite([media_cases, independent])
                assigned = [*media_ids, independent.id()]

                with (patch.dict(os.environ, namespace, clear=True),
                      patch.object(test_source, "run_child") as spawn,
                      patch.object(test_source, "ingest") as ingest_recording,
                      redirect_stderr(StringIO())):
                    report = retention._execute_suite(suite, assigned, (), discover=".")

                spawn.assert_not_called()
                ingest_recording.assert_not_called()
                self.assertEqual(report["passed"], 1)
                self.assertEqual(report["assigned_ids"], assigned)
                self.assertEqual(report["unexpected_ids"], [])
                if namespace:
                    self.assertEqual(report["status"], "FAIL")
                    self.assertIn("UNITTEST_FAILED", report["reasons"])
                    self.assertEqual(report["started_ids"], [independent.id()])
                    self.assertEqual(report["skip_reasons"], [])
                else:
                    self.assertEqual(report["status"], "PASS", report)
                    self.assertEqual(report["started_ids"], assigned)
                    self.assertEqual(report["tests_run"], report["assigned"])
                    self.assertEqual(report["missing_ids"], [])
                    self.assertEqual(report["skip_reasons"], [
                        {"id": case_id, "reason": "recorded-media fixture requires source/tests/run_scoped.sh",
                         "required": False}
                        for case_id in media_ids
                    ])

    def test_skipped_seam_cannot_pass(self):
        class Fixture(unittest.TestCase):
            def test_seam(self):
                if skip:
                    self.skipTest("deliberately skipped seam")

        required = {Fixture("test_seam").id()}
        for skip in (False, True):
            with self.subTest(skip=skip):
                suite = unittest.TestSuite([Fixture("test_seam")])
                report = StringIO()
                self.assertIs(run_required_suite(suite, report, required), not skip)
                if skip:
                    self.assertIn("without skips", report.getvalue())

    def test_omitted_seam_cannot_pass(self):
        class Fixture(unittest.TestCase):
            def test_seam(self):
                pass

            def test_other(self):
                pass

        seam = Fixture("test_seam")
        report = StringIO()
        suite = unittest.TestSuite([Fixture("test_other")])
        self.assertFalse(run_required_suite(suite, report, {seam.id()}))
        self.assertIn(seam.id(), report.getvalue())
