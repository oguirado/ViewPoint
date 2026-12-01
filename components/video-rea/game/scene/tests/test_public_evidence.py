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

# Frozen from b901443ce. Only the position of the systemd scope is normalized.
SCOPE_ARGV = (
    "systemd-run", "--user", "--scope",
    "-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "-p", "MemorySwapMax=0",
)
PUBLIC_EVIDENCE_ENV = (
    "RF_V_PUBLIC_EVIDENCE=/home/OPERATOR/Documentos/construct-rescate/build/rea/out/"
    "refactory-1124/strategy-evidence"
)
FIT_TMPDIR = 'TMPDIR="$PWD/components/video-rea/game/fit"'
FIT_DISCOVERY_ARGV = (
    "python3", "-B", "-m", "unittest", "discover", "-s", "components/video-rea/game/fit/tests", "-q",
)
REPLAY_COVERAGE_ARGV = ("python3", "-B", "-m", "unittest", "game.qualify.test_replay_coverage", "-q")
SCENE_UNSHARE_ARGV = ("unshare", "--user", "--map-current-user", "--net")
SCENE_WRAPPER = "components/video-rea/game/scene/tests/run_public_discovery.sh"


class PublicEvidenceRootTests(unittest.TestCase):
    def test_absent_root_skips_each_suite_with_an_explicit_reason(self):
        with patch.dict(os.environ):
            os.environ.pop("RF_V_PUBLIC_EVIDENCE", None)
            for fixture, test_name in EVIDENCE_CASES:
                with self.subTest(fixture=fixture.__name__):
                    result = unittest.TestResult()
                    unittest.TestSuite([fixture(test_name)]).run(result)
                    self.assertTrue(result.wasSuccessful(), (result.errors, result.failures))
                    self.assertEqual(1, len(result.skipped))
                    self.assertIn("RF_V_PUBLIC_EVIDENCE", result.skipped[0][1])

    def test_explicit_empty_root_fails_each_suite_with_an_explicit_reason(self):
        with patch.dict(os.environ, RF_V_PUBLIC_EVIDENCE=""):
            for fixture, test_name in EVIDENCE_CASES:
                with self.subTest(fixture=fixture.__name__):
                    result = unittest.TestResult()
                    unittest.TestSuite([fixture(test_name)]).run(result)
                    self.assertEqual([], result.skipped)
                    self.assertEqual(1, len(result.errors))
                    self.assertIn("RF_V_PUBLIC_EVIDENCE is empty", result.errors[0][1])

    def test_configured_empty_directory_fails_each_suite(self):
        with TemporaryDirectory() as root, patch.dict(os.environ, RF_V_PUBLIC_EVIDENCE=root):
            for fixture, test_name in EVIDENCE_CASES:
                with self.subTest(fixture=fixture.__name__), redirect_stderr(StringIO()):
                    result = unittest.TestResult()
                    unittest.TestSuite([fixture(test_name)]).run(result)
                    self.assertEqual([], result.skipped)
                    self.assertFalse(result.wasSuccessful())


class PublicEvidenceCommandTests(unittest.TestCase):
    def assert_fit_command(self, receipt):
        command = receipt["tests_cmd"]
        self.assertEqual(command.splitlines(), [command])
        # Keep the shell quoting so TMPDIR is checked for actual $PWD expansion.
        *argv, script = shlex.split(command, posix=False)
        self.assertEqual(
            tuple(argv),
            (*SCOPE_ARGV, "env", PUBLIC_EVIDENCE_ENV, FIT_TMPDIR,
             "PYTHONPATH=components/video-rea", "bash", "-c"),
        )
        self.assertEqual((script[0], script[-1]), ("'", "'"))
        self.assertEqual(
            tuple(shlex.split(script[1:-1], posix=False)),
            (*FIT_DISCOVERY_ARGV, "&&", *REPLAY_COVERAGE_ARGV),
        )

    def assert_scene_command(self, receipt):
        command = receipt["tests_cmd"]
        self.assertEqual(command.splitlines(), [command])
        self.assertEqual(
            tuple(shlex.split(command, posix=False)),
            (*SCOPE_ARGV, "env", PUBLIC_EVIDENCE_ENV, *SCENE_UNSHARE_ARGV, "bash", SCENE_WRAPPER),
        )

    def assert_command_omissions_refused(self, receipt, check, omissions):
        command = receipt["tests_cmd"]
        for omitted in omissions:
            with self.subTest(omitted=omitted.strip()):
                self.assertEqual(command.count(omitted), 1)
                mutant = {**receipt, "tests_cmd": command.replace(omitted, "", 1)}
                with self.assertRaises(AssertionError):
                    check(mutant)

    def test_fit_receipt_keeps_both_stages_and_bindings_in_the_scope(self):
        game = Path(__file__).resolve().parents[2]
        receipt = json.loads((game / "fit/tests/UNIT_RESULT.json").read_bytes())
        self.assert_fit_command(receipt)
        self.assert_command_omissions_refused(
            receipt,
            self.assert_fit_command,
            (" ".join(FIT_DISCOVERY_ARGV) + " && ", " && " + " ".join(REPLAY_COVERAGE_ARGV),
             PUBLIC_EVIDENCE_ENV + " ", FIT_TMPDIR + " "),
        )

    def test_scene_receipt_keeps_the_isolated_wrapper_in_the_scope(self):
        game = Path(__file__).resolve().parents[2]
        receipt = json.loads((game / "scene/UNIT_RESULT.json").read_bytes())
        self.assert_scene_command(receipt)
        self.assert_command_omissions_refused(
            receipt,
            self.assert_scene_command,
            (PUBLIC_EVIDENCE_ENV + " ", " ".join(SCENE_UNSHARE_ARGV) + " "),
        )

    def test_owner_receipts_retain_scene_and_qualification_discovery(self):
        game = Path(__file__).resolve().parents[2]
        scene = json.loads((game / "scene/prior_receipts/FIXR_GAME.json").read_bytes())
        track = json.loads((game / "track/UNIT_RESULT.json").read_bytes())
        self.assertEqual(("FIXR_GAME", "V1_ATLAS_WITNESS_COVERAGE"), (scene["unit"], track["unit"]))
        discover = "python3 -B -m unittest discover -s components/video-rea/game/"
        self.assertIn(discover + "scene/tests && " + discover + "qualify", scene["tests_cmd"])
        self.assertTrue(track["tests_cmd"].endswith(discover + "scene/tests"))

    def test_runner_holds_without_evidence_before_starting_tests(self):
        import run_public_evidence_tests

        with patch.dict(os.environ), patch.object(unittest, "main") as run, redirect_stderr(StringIO()) as stderr:
            os.environ.pop("RF_V_PUBLIC_EVIDENCE", None)
            self.assertEqual(3, run_public_evidence_tests.main())
        run.assert_not_called()
        self.assertIn("HOLD", stderr.getvalue())

    def test_runner_refuses_skips_with_configured_evidence(self):
        import run_public_evidence_tests

        for skipped, expected_rc in ((True, 1), (False, 0)):
            with self.subTest(skipped=skipped), patch.dict(os.environ, RF_V_PUBLIC_EVIDENCE="fixtures"):
                result = unittest.TestResult()
                if skipped:
                    result.addSkip(self, "fixture unavailable")
                stderr = StringIO()
                with patch.object(unittest, "main", return_value=SimpleNamespace(result=result)):
                    with redirect_stderr(stderr):
                        self.assertEqual(expected_rc, run_public_evidence_tests.main())
                self.assertEqual(bool(expected_rc), "requires zero skips" in stderr.getvalue())
