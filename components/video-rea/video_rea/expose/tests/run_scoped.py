# SPDX-License-Identifier: AGPL-3.0-only
"""Run the exposure suite and require successful CLI and MCP subprocess cases."""

import sys
import unittest

from source.proc import require_namespace


REQUIRED = frozenset(
    f"video_rea.expose.tests.test_expose.ExposureTests.{name}"
    for name in (
        "test_cli_and_lane_agree",
        "test_cli_rejects_non_regular_oversized_and_duplicate_arguments",
        "test_mcp_pipe_and_bad_frames",
        "test_r34_refusal_roundtrip",
        "test_r34_forged_continuation_is_not_launched",
        "test_r34_observer_rejects_masked_exit_and_live_effect",
    )
)


class ScopedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test.id())


def main():
    require_namespace()
    suite = unittest.defaultTestLoader.discover("video_rea/expose/tests", top_level_dir=".")
    expected = suite.countTestCases()
    stream = sys.stderr
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=ScopedResult).run(suite)
    missing = REQUIRED - result.passed
    if missing:
        print("Required exposure cases did not pass: " + ", ".join(sorted(missing)), file=stream)
    complete = result.testsRun == expected and not result.skipped
    if not complete:
        print("Scoped exposure suite requires every collected test to run without skips", file=stream)
    return 0 if result.wasSuccessful() and complete and not missing else 1


if __name__ == "__main__":
    sys.exit(main())
