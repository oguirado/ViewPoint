# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from game.qualify import test_replay_coverage, test_rule_readback
import test_atlas_fixture
import test_fixture_v1


EVIDENCE_CASES = (
    (test_replay_coverage.ReplayCoverageTests, "test_cli_reopens_each_public_arm_and_repeated_occurrence"),
    (test_rule_readback.RuleReadbackTests, "test_identical_pixels_count_by_distinct_presentation_occurrence"),
    (test_atlas_fixture.PublicAtlasTests, "test_public_atlas_binds_reopened_pixels_pivots_and_occurrence_intervals"),
    (test_fixture_v1.PublicFixtureTests, "test_accepted_public_inputs_and_repeatable_seal"),
)


class PublicEvidenceRootTests(unittest.TestCase):
    def test_absent_root_skips_each_suite_with_an_explicit_reason(self):
        for value in (None, ""):
            for fixture, test_name in EVIDENCE_CASES:
                with self.subTest(value=value, fixture=fixture.__name__), patch.dict(os.environ):
                    if value is None:
                        os.environ.pop("RF_V_PUBLIC_EVIDENCE", None)
                    else:
                        os.environ["RF_V_PUBLIC_EVIDENCE"] = value
                    result = unittest.TestResult()
                    unittest.TestSuite([fixture(test_name)]).run(result)
                    self.assertTrue(result.wasSuccessful(), (result.errors, result.failures))
                    self.assertEqual(1, len(result.skipped))
                    self.assertIn("RF_V_PUBLIC_EVIDENCE", result.skipped[0][1])

    def test_configured_empty_directory_fails_each_suite(self):
        with TemporaryDirectory() as root, patch.dict(os.environ, RF_V_PUBLIC_EVIDENCE=root):
            for fixture, test_name in EVIDENCE_CASES:
                with self.subTest(fixture=fixture.__name__), redirect_stderr(StringIO()):
                    result = unittest.TestResult()
                    unittest.TestSuite([fixture(test_name)]).run(result)
                    self.assertEqual([], result.skipped)
                    self.assertFalse(result.wasSuccessful())


class PublicEvidenceCommandTests(unittest.TestCase):
    def test_receipt_command_includes_the_complete_focused_suite(self):
        qualify = Path(test_replay_coverage.__file__).parent
        receipt = json.loads((qualify / "UNIT_RESULT.json").read_text(encoding="utf-8"))
        command = shlex.split(receipt["tests_cmd"])
        expected = {
            "game.qualify.test_replay_coverage",
            "game.qualify.test_rule_readback",
            "game.qualify.test_stochastic_binding",
            "game.fit.tests.test_v2.MeasurementTests",
            "game.fit.tests.test_v2.DistributionTests",
            "test_atlas_fixture",
            "test_fixture_v1",
            "test_public_evidence",
        }
        self.assertTrue(expected <= set(command), sorted(expected - set(command)))

    def test_runner_refuses_skips_only_when_evidence_is_configured(self):
        import run_public_evidence_tests

        for evidence, skipped, expected_rc in (
            (None, True, 0),
            ("", True, 0),
            ("fixtures", True, 1),
            ("fixtures", False, 0),
        ):
            with self.subTest(evidence=evidence, skipped=skipped), patch.dict(os.environ):
                if evidence is None:
                    os.environ.pop("RF_V_PUBLIC_EVIDENCE", None)
                else:
                    os.environ["RF_V_PUBLIC_EVIDENCE"] = evidence
                result = unittest.TestResult()
                if skipped:
                    result.addSkip(self, "fixture unavailable")
                stderr = StringIO()
                with patch.object(unittest, "main", return_value=SimpleNamespace(result=result)):
                    with redirect_stderr(stderr):
                        self.assertEqual(expected_rc, run_public_evidence_tests.main())
                self.assertEqual(bool(expected_rc), "requires zero skips" in stderr.getvalue())
