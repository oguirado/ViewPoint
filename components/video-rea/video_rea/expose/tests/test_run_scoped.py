# SPDX-License-Identifier: AGPL-3.0-only

from contextlib import redirect_stderr
from io import StringIO
import os
import unittest
from unittest.mock import patch

from video_rea.expose.tests import run_scoped


SUBPROCESS_CASES = frozenset({
    "video_rea.expose.tests.test_expose.ExposureTests.test_cli_and_lane_agree",
    "video_rea.expose.tests.test_expose.ExposureTests.test_cli_rejects_non_regular_oversized_and_duplicate_arguments",
    "video_rea.expose.tests.test_expose.ExposureTests.test_mcp_pipe_and_bad_frames",
    "video_rea.expose.tests.test_expose.ExposureTests.test_r34_refusal_roundtrip",
    "video_rea.expose.tests.test_expose.ExposureTests.test_r34_observer_rejects_masked_exit_and_live_effect",
})


class ScopedRunnerTests(unittest.TestCase):
    def test_plain_discovery_skips_unconfigured_subprocess_cases(self):
        command = (
            "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 "
            "-- bash components/video-rea/video_rea/expose/tests/run_scoped.sh"
        )
        suite = unittest.defaultTestLoader.loadTestsFromNames(sorted(SUBPROCESS_CASES))
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("video_rea.expose.tests.supervised.subprocess.run", side_effect=AssertionError) as launch,
        ):
            result = suite.run(unittest.TestResult())
        self.assertTrue(result.wasSuccessful(), result.errors)
        self.assertEqual({case.id() for case, _ in result.skipped}, SUBPROCESS_CASES)
        for _, reason in result.skipped:
            self.assertIn(command, reason)
        launch.assert_not_called()

    def test_bad_namespace_configuration_errors_without_launching(self):
        suite = unittest.defaultTestLoader.loadTestsFromNames(sorted(SUBPROCESS_CASES))
        with (
            patch.dict(os.environ, {"AF_PROC_BACKEND": "pidns"}, clear=True),
            patch("video_rea.expose.tests.test_expose.run_module", side_effect=AssertionError) as launch,
        ):
            result = suite.run(unittest.TestResult())
        self.assertFalse(result.skipped)
        self.assertEqual({case.id() for case, _ in result.errors}, SUBPROCESS_CASES)
        for _, error in result.errors:
            self.assertIn("scoped PID namespace required", error)
        launch.assert_not_called()

    def test_scoped_runner_rejects_a_skipped_or_omitted_required_case(self):
        class Fixture(unittest.TestCase):
            def __init__(self, case_id, skip=False):
                super().__init__()
                self.case_id = case_id
                self.skip = skip

            def id(self):
                return self.case_id

            def runTest(self):
                if self.skip:
                    self.skipTest("deliberately skipped case")

        required = SUBPROCESS_CASES | {
            "video_rea.expose.tests.test_expose.ExposureTests.test_r34_forged_continuation_is_not_launched",
        }
        for case_id in sorted(required):
            for outcome in ("passed", "skipped", "omitted"):
                with self.subTest(case=case_id, outcome=outcome):
                    suite = unittest.TestSuite(Fixture(name) for name in sorted(required - {case_id}))
                    if outcome != "omitted":
                        suite.addTest(Fixture(case_id, skip=outcome == "skipped"))
                    report = StringIO()
                    with (
                        patch.object(run_scoped, "require_namespace"),
                        patch.object(unittest.defaultTestLoader, "discover", return_value=suite),
                        redirect_stderr(report),
                    ):
                        self.assertEqual(run_scoped.main(), 0 if outcome == "passed" else 1)
                    if outcome != "passed":
                        self.assertIn(f"Required exposure cases did not pass: {case_id}", report.getvalue())
