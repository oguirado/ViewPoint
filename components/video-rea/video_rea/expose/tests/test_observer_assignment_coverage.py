# SPDX-License-Identifier: AGPL-3.0-only
"""Check preassigned process coverage through the offline R34 fixture."""

from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import subprocess
import unittest
from unittest.mock import patch

from . import observer, roundtrip


INCOMPLETE = {"operator_touches": None, "operator_owned_steps": None}
UNATTENDED = {"operator_touches": 0, "operator_owned_steps": 0}
EXPECTED_STEPS = {
    "cli_unknown_selector": [("original", 1), ("list", 0)],
    "cli_invalid_arguments": [("original", 1), ("describe", 0)],
    "cli_live_refusal": [("original", 1)],
    "mcp_unknown_selector": [("original", 0), ("list", 0)],
    "mcp_invalid_arguments": [("original", 0), ("describe", 0)],
    "mcp_live_refusal": [("original", 0)],
    "mcp_oversize_frame": [("original", 0), ("reopen", 0)],
    "mcp_unterminated_frame": [("original", 0), ("reopen", 0)],
    "mcp_malformed_json": [("original", 0), ("reopen", 0)],
}


def fixture_receipt():
    if "AF_PROC_BACKEND" in os.environ or "AF_PROC_PIDNS_PROC" in os.environ:
        return roundtrip.run()
    runner = Path(__file__).with_name("run_scoped.sh")
    child = subprocess.run(["bash", str(runner), "--r34-receipt"], stdin=subprocess.DEVNULL,
                           capture_output=True, check=False, timeout=60)
    if child.returncode:
        raise AssertionError(child.stderr.decode("utf-8", errors="replace"))
    return json.loads(child.stdout)


def record(assignment, *events, exit_code=None, blocked=False):
    if exit_code is None:
        exit_code = assignment.expected_exit
    return observer.Observation(
        assignment.identity, assignment.episode,
        ({"kind": assignment.start_kind}, {"kind": "probe_ready"}, *events,
         {"kind": "exit", "code": exit_code, "blocked": blocked}, {"kind": "cleanup", "reaped": True}),
        b'{"ok":true}\n', b"", exit_code,
    )


class ObserverAssignmentCoverageTests(unittest.TestCase):
    def setUp(self):
        episode = ("assigned-run", "mcp_unknown_selector", "known_selector", "request", 1)
        self.original = observer.Assignment(episode, "original", 0)
        self.continuation = observer.Assignment(episode, "list", 0)
        self.assignments = (self.original, self.continuation)

    def test_every_role_is_assigned_before_first_child(self):
        with patch.object(roundtrip, "Assignment", wraps=observer.Assignment) as assign:
            class FirstChild(Exception):
                pass

            def check_plan(assignment, argv):
                expected = [(step, role, code) for step, roles in EXPECTED_STEPS.items()
                            for role, code in roles]
                expected.append(("prompt_control", "original", 0))
                planned = [(episode[1], role, code) for episode, role, code in
                           (item.args for item in assign.call_args_list)]
                self.assertCountEqual(planned, expected)
                self.assertEqual((assignment.identity.request_id, assignment.role), expected[0][:2])
                raise FirstChild

            with patch.object(roundtrip, "observe", side_effect=check_plan):
                with self.assertRaises(FirstChild):
                    roundtrip.run()

    def test_real_cli_and_mcp_receipt_covers_preassigned_roles(self):
        self.assert_fixture_receipt(fixture_receipt())

    def test_real_cli_and_mcp_receipt_without_home(self):
        with patch.dict(os.environ):
            os.environ.pop("HOME", None)
            self.assert_fixture_receipt(fixture_receipt())

    def assert_fixture_receipt(self, receipt):
        self.assertEqual(receipt["origin"], "fixture")
        self.assertEqual(receipt["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual({key: receipt[key] for key in UNATTENDED}, UNATTENDED)
        self.assertEqual([step["step"] for step in receipt["steps"]], list(EXPECTED_STEPS))
        witnessed = []
        for step in receipt["steps"]:
            step_id = step["step"]
            self.assertEqual([(item["identity"]["role"], item["exit_code"])
                              for item in step["observations"]], EXPECTED_STEPS[step_id])
            for item in step["observations"]:
                identity = item["identity"]
                self.assertEqual(identity, {"run_id": receipt["run_id"], "request_id": step_id,
                                            "occurrence": 1, "role": identity["role"]})
                witnessed.append({"identity": identity, "episode": item["episode"],
                                  "expected_exit": item["exit_code"]})
            if step_id.endswith("_live_refusal"):
                self.assertEqual(step["original_refusal"]["code"], "HOLD")
                self.assertIs(step["original_refusal"]["result"]["plan"]["executed"], False)
        self.assertEqual(witnessed, receipt["assignments"])

        prompt = receipt["prompt_control"]
        self.assertEqual(prompt["operator_touches"], 1)
        self.assertEqual(prompt["operator_owned_steps"], 0)
        self.assertEqual(prompt["observation"]["identity"], prompt["assignment"]["identity"])
        self.assertEqual(prompt["assignment"]["expected_exit"], 0)
        self.assertEqual(prompt["observation"]["exit_code"], 7)
        self.assertTrue({"prompt", "wait", "exit"} <= {event["kind"] for event in prompt["observation"]["events"]})

    def test_duplicate_cannot_replace_missing_continuation(self):
        original, continuation = map(record, self.assignments)
        self.assertEqual(observer.operator_counts([continuation, original], assignments=self.assignments),
                         UNATTENDED)
        self.assertEqual(observer.operator_counts([original, original], assignments=self.assignments),
                         INCOMPLETE)
        self.assertEqual(observer.operator_counts([original, continuation, original],
                                                  assignments=self.assignments), INCOMPLETE)
        self.assertEqual(observer.operator_counts([original, original],
                                                  assignments=(self.original, self.original)), INCOMPLETE)

    def test_foreign_run_request_occurrence_or_role_is_incomplete(self):
        original, continuation = map(record, self.assignments)
        for field, value in (("run_id", "foreign-run"), ("request_id", "foreign-request"),
                             ("occurrence", 2), ("occurrence", True), ("role", "describe")):
            with self.subTest(field=field, value=value):
                substituted = replace(continuation, identity=replace(continuation.identity, **{field: value}))
                self.assertEqual(observer.operator_counts([original, substituted], assignments=self.assignments),
                                 INCOMPLETE)
        foreign_episode = replace(continuation, episode=("foreign-run", *continuation.episode[1:]))
        self.assertEqual(observer.operator_counts([original, foreign_episode], assignments=self.assignments),
                         INCOMPLETE)

    def test_missing_cleanup_or_probe_is_incomplete(self):
        original, continuation = map(record, self.assignments)
        for kind in ("probe_ready", "cleanup"):
            with self.subTest(kind=kind):
                events = tuple(event for event in continuation.events if event["kind"] != kind)
                self.assertEqual(observer.operator_counts([original, replace(continuation, events=events)],
                                                          assignments=self.assignments), INCOMPLETE)
        self.assertEqual(observer.operator_counts([original], assignments=self.assignments), INCOMPLETE)
        self.assertEqual(observer.operator_counts([original, None], assignments=self.assignments), INCOMPLETE)

    def test_success_json_cannot_mask_recorded_exit(self):
        original = record(self.original)
        failed = record(self.continuation, exit_code=7)
        self.assertTrue(json.loads(failed.stdout)["ok"])
        self.assertEqual(observer.operator_counts([original, failed], assignments=self.assignments),
                         UNATTENDED)
        with self.assertRaisesRegex(ValueError, "unexpected process exit 7, expected 0"):
            observer.verify_terminal(failed, self.continuation)
        for reported_exit in (0, 1):
            with self.subTest(reported_exit=reported_exit):
                masked = replace(failed, exit_code=reported_exit)
                self.assertEqual(observer.operator_counts([original, masked], assignments=self.assignments),
                                 INCOMPLETE)
                with self.assertRaisesRegex(ValueError, "incomplete observation"):
                    observer.verify_terminal(masked, self.continuation)

    def test_episode_deduplication_is_separate_from_assignment_coverage(self):
        occurrence = replace(self.continuation, episode=(*self.continuation.episode[:-1], 2))
        observations = (
            record(self.original, {"kind": "prompt"}, {"kind": "wait"}, exit_code=7, blocked=True),
            record(self.continuation, {"kind": "approval_requested"}),
            record(occurrence, {"kind": "operator_owned_step"}),
        )
        assignments = (*self.assignments, occurrence)
        self.assertEqual(observer.operator_counts(observations, assignments=assignments),
                         {"operator_touches": 1, "operator_owned_steps": 1})
        self.assertEqual(observer.operator_counts(observations[:1] * 2 + observations[2:], assignments=assignments),
                         INCOMPLETE)

    def test_expected_refusal_timeout_still_counts_once(self):
        refusal = replace(self.original, expected_exit=1)
        timed_out = record(refusal, {"kind": "wait", "source": "deadline"},
                           exit_code=-signal.SIGKILL, blocked=True)
        self.assertEqual(observer.operator_counts([timed_out], assignments=(refusal,)),
                         {"operator_touches": 1, "operator_owned_steps": 0})
        with self.assertRaisesRegex(ValueError, "unexpected process exit -9, expected 1"):
            observer.verify_terminal(timed_out, refusal)

    def test_blocked_flag_must_match_recorded_exit_and_wait(self):
        refusal = replace(self.original, expected_exit=1)
        cases = (
            (refusal, record(refusal, blocked=True)),
            (refusal, record(refusal, {"kind": "wait"}, blocked=False)),
            (self.original, record(self.original, {"kind": "wait"}, blocked=True)),
        )
        for assignment, observed in cases:
            with self.subTest(events=observed.events):
                self.assertEqual(observer.operator_counts([observed], assignments=(assignment,)), INCOMPLETE)
                with self.assertRaisesRegex(ValueError, "incomplete observation"):
                    observer.verify_terminal(observed, assignment)

    def test_live_selector_is_refused_before_any_child_launch(self):
        with patch.object(roundtrip, "observe") as launch:
            with self.assertRaisesRegex(ValueError, "^LIVE_EXECUTION_PARKED$"):
                roundtrip.run(selector="live")
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
