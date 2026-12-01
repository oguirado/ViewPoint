# SPDX-License-Identifier: AGPL-3.0-only
"""Require every source test to run and the source seams to pass."""
import sys
import unittest

from source.proc import require_namespace


REQUIRED = frozenset({
    "source.tests.test_source.SourceTests.test_independent_vfr_join_and_sampling",
    "source.tests.test_source.SourceTests.test_snapshot_refuses_nonregular_and_changed_source",
    "source.tests.test_source.SeamTests.test_namespace_requires_fd9_pid_chain_and_different_inode",
    "source.tests.test_source.SeamTests.test_namespace_timeout_and_output_limits",
    "source.tests.test_source.SeamTests.test_only_owned_child_reaped",
})


class ScopedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test.id())


def run_required_suite(suite, stream, required=REQUIRED):
    expected = suite.countTestCases()
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=ScopedResult).run(suite)
    missing = required - result.passed
    if missing:
        print("Required source cases did not pass: " + ", ".join(sorted(missing)), file=stream)
    complete = result.testsRun == expected and not result.skipped
    if not complete:
        print("Scoped source suite requires every collected test to run without skips", file=stream)
    return result.wasSuccessful() and complete and not missing


def main():
    require_namespace()
    suite = unittest.defaultTestLoader.discover("source/tests", top_level_dir=".")
    return 0 if run_required_suite(suite, sys.stderr) else 1


if __name__ == "__main__":
    sys.exit(main())
