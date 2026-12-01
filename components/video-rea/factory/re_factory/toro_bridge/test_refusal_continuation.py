# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise Toro refusals and their returned commands as separate fixture processes."""

from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
import unittest
from unittest.mock import patch
from uuid import uuid4

from factory.re_factory import toro_bridge
from video_rea.expose.tests.observer import (
    MAX_OUTPUT, MAX_PROBE_LOG, ORIGINAL, PROBE, Assignment, Observation, ObservationIdentity,
    operator_counts, verify_terminal,
)


SURFACE = Path(__file__).resolve().parent
COMPONENT = SURFACE.parents[2]
PYTHON_MODULE = [sys.executable, "-B", "-m"]
CONTINUATION_MODULE = "factory.re_factory.toro_bridge.refusal_continuation"
TEST_MODULE = "factory.re_factory.toro_bridge.test_refusal_continuation"
DISPOSITION = SURFACE / "DISPOSITION.json"
FIXTURE_RECORD = SURFACE / "FALLBACK_LEASE_RECORD.json"
UNATTENDED = {"operator_touches": 0, "operator_owned_steps": 0}
INCOMPLETE = {"operator_touches": None, "operator_owned_steps": None}


def emit_refusal(mode, origin, control):
    if sys.stdin.buffer.read(1):
        raise AssertionError("stdin was open for fixture input")
    try:
        toro_bridge.open_frame_source(mode, origin=origin)
    except toro_bridge.BridgeRefused as refusal:
        reply = {
            "reason": refusal.reason.value,
            "message": str(refusal),
            "continuation": asdict(refusal.continuation),
        }
    else:
        raise AssertionError("expected BridgeRefused")

    if control == "prompt":
        try:
            input("Supply fixture arguments: ")
        except EOFError:
            return 7
        raise AssertionError("prompt received input")
    if control == "provider":
        try:
            subprocess.run([sys.executable, "-B", "-c", "raise SystemExit(99)"], check=True)
        except PermissionError:
            pass  # The child can still print a valid refusal after the blocked start attempt.

    print(json.dumps(reply))
    return 0


class ContinuationHarness:
    def __init__(self, directory, *, observed=True):
        self.directory = Path(directory)
        self.observed = observed
        self.run_id = str(uuid4())

    def assign(self, request_id, role, expected_exit=0):
        episode = (self.run_id, request_id, "toro_route_available", request_id, 1)
        return Assignment(episode, role, expected_exit)

    def assign_pair(self, request_id, action):
        original = self.assign(request_id, ORIGINAL)
        return original, Assignment(original.episode, action, 0)

    def run(self, assignment, argv, cwd):
        identity = assignment.identity
        output = self.directory / f"{identity.request_id}-{identity.role}.json"
        env = dict(os.environ, PYTHONPATH=str(PROBE) if self.observed else "")
        env.pop("REA_R34_OBSERVER_FD", None)

        with TemporaryFile(dir=self.directory) as probe, output.open("xb") as retained:
            pass_fds = ()
            if self.observed:
                pass_fds = (probe.fileno(),)
                env["REA_R34_OBSERVER_FD"] = str(probe.fileno())
            child = subprocess.Popen(
                argv, cwd=cwd, env=env, pass_fds=pass_fds, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
            )
            events = [{"kind": assignment.start_kind, "argv": list(argv), "cwd": str(cwd)}]
            with child:
                try:
                    stdout, stderr = child.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    events.append({"kind": "wait", "source": "deadline"})
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    stdout, stderr = child.communicate(timeout=5)

            probe.seek(0)
            log = probe.read(MAX_PROBE_LOG + 1)
            if len(log) > MAX_PROBE_LOG or max(len(stdout), len(stderr)) > MAX_OUTPUT:
                raise ValueError("fixture observation exceeds its byte cap")
            events.extend(json.loads(line) for line in log.splitlines())
            retained.write(stdout)

        blocked = child.returncode != 0 and any(event["kind"] == "wait" for event in events)
        events.append({"kind": "exit", "code": child.returncode, "blocked": blocked})
        events.append({"kind": "cleanup", "reaped": not Path(f"/proc/{child.pid}").exists()})
        observation = Observation(
            identity, assignment.episode, tuple(events), stdout, stderr, child.returncode,
        )
        return output, observation

    def trigger(self, assignment, mode, origin, *, control="none"):
        if assignment.role != ORIGINAL:
            raise ValueError("refusal requires the original assignment")
        argv = [*PYTHON_MODULE, TEST_MODULE, "--refuse", mode, origin, control]
        return self.run(assignment, argv, COMPONENT)

    def verify_success(self, observed, assignment):
        if self.observed:
            verify_terminal(observed, assignment)
        elif observed.exit_code != assignment.expected_exit or observed.stderr:
            raise ValueError("unsuccessful process terminal")

    def follow(self, assignment, continuation):
        action = assignment.role
        expected = {
            "action": action,
            "argv": [*PYTHON_MODULE, CONTINUATION_MODULE, action],
            "cwd": str(COMPONENT),
        }
        if action not in ("read_disposition", "replay_fixture") or continuation != expected:
            raise ValueError("unusable or substituted continuation")
        output, observed = self.run(assignment, continuation["argv"], continuation["cwd"])
        self.verify_success(observed, assignment)
        return output, observed


def reopen_terminal(output, action):
    """Check retained stdout against the accepted artifacts without calling either writer."""
    raw = output.read_bytes()
    record = json.loads(raw)
    if action == "read_disposition":
        if raw != DISPOSITION.read_bytes():
            raise ValueError("retained disposition differs from the stage record")
    elif record != json.loads(FIXTURE_RECORD.read_bytes()):
        raise ValueError("retained fixture terminal differs from the accepted lease accounting")
    return record


class RefusalContinuationTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(dir=SURFACE)
        self.addCleanup(scratch.cleanup)
        self.harness = ContinuationHarness(scratch.name)

    def exercise(self, harness, assignments, mode, origin, reason):
        original, retry = assignments
        output, refusal = harness.trigger(original, mode, origin)
        harness.verify_success(refusal, original)
        reply = json.loads(output.read_bytes())
        self.assertEqual((reply["reason"], reply["message"]), (reason, reason))
        terminal, continuation = harness.follow(retry, reply["continuation"])
        return terminal, (refusal, continuation)

    def test_real_refusal_and_assigned_continuation_settle(self):
        request_id = "parked"
        action = "read_disposition"
        assignments = self.harness.assign_pair(request_id, action)
        terminal, observations = self.exercise(self.harness, assignments, "off", "live", "LIVE_EXECUTION_PARKED")
        refusal, continuation = observations
        self.assertEqual(refusal.identity, ObservationIdentity(self.harness.run_id, request_id, 1, ORIGINAL))
        self.assertEqual(continuation.identity, ObservationIdentity(self.harness.run_id, request_id, 1, action))
        self.assertEqual(
            refusal.events[0],
            {"kind": "start", "argv": [*PYTHON_MODULE, TEST_MODULE, "--refuse", "off", "live", "none"],
             "cwd": str(COMPONENT)},
        )
        self.assertEqual(
            continuation.events[0],
            {"kind": "retry", "argv": [*PYTHON_MODULE, CONTINUATION_MODULE, action], "cwd": str(COMPONENT)},
        )
        for assignment, observed in zip(assignments, observations, strict=True):
            self.assertEqual(observed.episode, assignment.episode)
            self.assertEqual(
                observed.events[1:],
                ({"kind": "probe_ready"}, {"kind": "exit", "code": 0, "blocked": False},
                 {"kind": "cleanup", "reaped": True}),
            )
        self.assertEqual(operator_counts(observations, assignments=assignments), UNATTENDED)
        self.assertEqual(terminal.read_bytes(), continuation.stdout)
        self.assertEqual(reopen_terminal(terminal, action)["status"], "OPEN")

    def test_disabled_fixture_reopens_ordered_and_drained_lease_terminal(self):
        assignments = self.harness.assign_pair("fixture", "replay_fixture")
        terminal, observations = self.exercise(self.harness, assignments, "on", "fixture", "DISABLED")
        record = reopen_terminal(terminal, "replay_fixture")
        self.assertEqual(operator_counts(observations, assignments=assignments), UNATTENDED)
        self.assertEqual(
            (record["question_id"], record["origin"], record["status"]), ("Q-TORO-3", "fixture", "OPEN"),
        )
        self.assertIs(record["promotion"], False)
        for arm in ("direct", "bridge"):
            history = record[arm]["history"]
            frames = [event["delivered"] for event in history if event["action"] == "borrow"]
            self.assertEqual([frame["index"] for frame in frames], [11, 13])
            self.assertEqual(frames[0]["pixel_sha256"], frames[1]["pixel_sha256"])
            callbacks = [index for event in history for index in event["release_callbacks"]]
            self.assertEqual(callbacks, [12, 11, 14, 13])
            self.assertIs(history[-1]["drained"], True)

    def test_live_refusals_reopen_only_the_retained_disposition(self):
        for mode, reason in (("off", "LIVE_EXECUTION_PARKED"), ("on", "DISABLED")):
            with self.subTest(mode=mode):
                assignments = self.harness.assign_pair(mode, "read_disposition")
                terminal, observations = self.exercise(self.harness, assignments, mode, "live", reason)
                record = reopen_terminal(terminal, "read_disposition")
                self.assertEqual(operator_counts(observations, assignments=assignments), UNATTENDED)
                self.assertEqual(record["status"], "OPEN")
                self.assertEqual(record["reason"], "telemetry_binding_absent")
                self.assertEqual(record["owner_gate"], "D-TORO-STANDBY-NO-CONNECTION")
                self.assertIs(record["promotion"], False)
                for gate in ("aa_floor", "signed_live_baseline", "physical_readiness"):
                    self.assertEqual(record[gate], "AUSENTE — no inventar")

    def test_missing_observer_yields_null_counts(self):
        harness = ContinuationHarness(self.harness.directory, observed=False)
        assignments = harness.assign_pair("unobserved", "read_disposition")
        terminal, observations = self.exercise(harness, assignments, "off", "live", "LIVE_EXECUTION_PARKED")
        self.assertEqual(reopen_terminal(terminal, "read_disposition")["status"], "OPEN")
        self.assertEqual(operator_counts(observations, assignments=assignments), INCOMPLETE)

    def test_closed_stdin_counts_a_blocking_prompt(self):
        assignment = self.harness.assign("interactive", ORIGINAL, expected_exit=7)
        _, observation = self.harness.trigger(assignment, "off", "live", control="prompt")
        self.assertEqual(observation.exit_code, 7)
        self.assertIn(b"Supply fixture arguments: ", observation.stdout)
        self.assertEqual(
            operator_counts((observation,), assignments=(assignment,)),
            {"operator_touches": 1, "operator_owned_steps": 0},
        )
        with self.assertRaisesRegex(ValueError, "unexpected interactive"):
            self.harness.verify_success(observation, assignment)

    def test_unusable_continuation_is_rejected(self):
        original, retry = self.harness.assign_pair("unusable", "read_disposition")
        output, observation = self.harness.trigger(original, "off", "live")
        self.harness.verify_success(observation, original)
        continuation = json.loads(output.read_bytes())["continuation"]
        for fields in ({"argv": []}, {"cwd": str(SURFACE)}):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "unusable"):
                self.harness.follow(retry, {**continuation, **fields})
        self.assertFalse((self.harness.directory / "unusable-read_disposition.json").exists())

    def test_live_to_fixture_substitution_is_rejected(self):
        fixture_assignment = self.harness.assign("fixture", ORIGINAL)
        live_assignment, retry = self.harness.assign_pair("live", "read_disposition")
        fixture, observed_fixture = self.harness.trigger(fixture_assignment, "on", "fixture")
        live, observed_live = self.harness.trigger(live_assignment, "on", "live")
        self.harness.verify_success(observed_fixture, fixture_assignment)
        self.harness.verify_success(observed_live, live_assignment)
        fixture_action = json.loads(fixture.read_bytes())["continuation"]
        live_action = json.loads(live.read_bytes())["continuation"]
        self.assertEqual(
            (fixture_action["action"], live_action["action"]), ("replay_fixture", "read_disposition"),
        )
        with self.assertRaisesRegex(ValueError, "substituted continuation"):
            self.harness.follow(retry, fixture_action)
        self.assertFalse((self.harness.directory / "live-read_disposition.json").exists())

    def test_lost_repeated_frame_is_rejected(self):
        assignments = self.harness.assign_pair("lost", "replay_fixture")
        terminal, _ = self.exercise(self.harness, assignments, "on", "fixture", "DISABLED")
        record = reopen_terminal(terminal, "replay_fixture")
        for arm in ("direct", "bridge"):
            history = record[arm]["history"]
            history[:] = [step for step in history if step.get("delivered", {}).get("index") != 13]
        mutant = terminal.with_name("lost-occurrence.json")
        mutant.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs from the accepted lease accounting"):
            reopen_terminal(mutant, "replay_fixture")

    def test_unexpected_provider_start_is_rejected(self):
        assignment = self.harness.assign("provider", ORIGINAL)
        terminal, observation = self.harness.trigger(assignment, "off", "live", control="provider")
        self.assertEqual(observation.exit_code, 0)
        self.assertEqual(json.loads(terminal.read_bytes())["reason"], "LIVE_EXECUTION_PARKED")
        self.assertIn({"kind": "unexpected_effect", "operation": "subprocess.Popen"}, observation.events)
        with self.assertRaisesRegex(ValueError, "unexpected live effect"):
            self.harness.verify_success(observation, assignment)

    def test_swapped_observations_are_rejected(self):
        action = "read_disposition"
        assignments = self.harness.assign_pair("first", action)
        other_assignments = self.harness.assign_pair("second", action)
        _, (refusal, continuation) = self.exercise(self.harness, assignments, "off", "live", "LIVE_EXECUTION_PARKED")
        _, (_, foreign_continuation) = self.exercise(
            self.harness, other_assignments, "off", "live", "LIVE_EXECUTION_PARKED",
        )

        for assigned, swapped in (
            (assignments[0], continuation), (assignments[1], refusal), (assignments[1], foreign_continuation),
        ):
            with self.subTest(expected=assigned.identity, received=swapped.identity):
                with self.assertRaisesRegex(ValueError, "incomplete observation"):
                    self.harness.verify_success(swapped, assigned)
        self.assertEqual(operator_counts((refusal, foreign_continuation), assignments=assignments), INCOMPLETE)

    def test_missing_reap_is_rejected(self):
        assignments = self.harness.assign_pair("reap", "read_disposition")
        original, retry = assignments
        output, refusal = self.harness.trigger(original, "off", "live")
        self.harness.verify_success(refusal, original)
        continuation = json.loads(output.read_bytes())["continuation"]

        exists = Path.exists

        def still_present(path):
            return (path.parent == Path("/proc") and path.name.isdecimal()) or exists(path)

        with patch.object(Path, "exists", autospec=True, side_effect=still_present):
            terminal, observed = self.harness.run(retry, continuation["argv"], continuation["cwd"])
        self.assertEqual(reopen_terminal(terminal, retry.role)["status"], "OPEN")
        self.assertEqual(observed.events[-1], {"kind": "cleanup", "reaped": False})
        for incomplete in (observed, replace(observed, events=observed.events[:-1])):
            with self.subTest(events=incomplete.events):
                with self.assertRaisesRegex(ValueError, "incomplete observation"):
                    self.harness.verify_success(incomplete, retry)
                self.assertEqual(operator_counts((refusal, incomplete), assignments=assignments), INCOMPLETE)

    def test_fabricated_success_cannot_mask_recorded_exit(self):
        assignment = self.harness.assign("fabricated", "read_disposition")
        argv = [
            sys.executable, "-B", "-c",
            "from pathlib import Path\nimport sys\nsys.stdout.buffer.write(Path(sys.argv[1]).read_bytes())\n"
            "raise SystemExit(7)",
            str(DISPOSITION),
        ]
        terminal, observed = self.harness.run(assignment, argv, COMPONENT)
        self.assertEqual(reopen_terminal(terminal, assignment.role)["status"], "OPEN")
        self.assertEqual(observed.events[-2], {"kind": "exit", "code": 7, "blocked": False})
        with self.assertRaisesRegex(ValueError, "unexpected process exit 7, expected 0"):
            self.harness.verify_success(observed, assignment)
        masked = replace(observed, exit_code=assignment.expected_exit)
        with self.assertRaisesRegex(ValueError, "incomplete observation"):
            self.harness.verify_success(masked, assignment)
        self.assertEqual(operator_counts((masked,), assignments=(assignment,)), INCOMPLETE)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--refuse"]:
        sys.exit(emit_refusal(*sys.argv[2:]))
    unittest.main()
