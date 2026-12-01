# SPDX-License-Identifier: AGPL-3.0-only
"""Record fixture process terminals and effects outside the exposure entry points."""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile

from source.proc import require_namespace


EXPOSURE = Path(__file__).resolve().parents[1]
COMPONENT = EXPOSURE.parents[1]
PROBE = Path(__file__).with_name("fixture_probe").resolve()
MAX_OUTPUT = 2 << 20
MAX_PROBE_LOG = 64 << 10
ORIGINAL = "original"


@dataclass(frozen=True)
class ObservationIdentity:
    run_id: str
    request_id: str
    occurrence: int
    role: str


@dataclass(frozen=True)
class Assignment:
    episode: tuple
    role: str
    expected_exit: int

    @property
    def identity(self):
        run_id, _, _, request_id, occurrence = self.episode
        return ObservationIdentity(run_id, request_id, occurrence, self.role)

    @property
    def start_kind(self):
        return "start" if self.role == ORIGINAL else "retry"

    def receipt(self):
        return {"identity": asdict(self.identity), "episode": self.episode,
                "expected_exit": self.expected_exit}


@dataclass(frozen=True)
class Observation:
    identity: ObservationIdentity
    episode: tuple
    events: tuple
    stdout: bytes
    stderr: bytes
    exit_code: int

    def receipt(self):
        return {"identity": asdict(self.identity), "episode": self.episode,
                "events": self.events, "exit_code": self.exit_code,
                "stdout_sha256": sha256(self.stdout).hexdigest(),
                "stderr_sha256": sha256(self.stderr).hexdigest()}


def observe(assignment, argv, *, stdin=None, timeout=5):
    require_namespace()
    identity = assignment.identity
    events = [{"kind": assignment.start_kind, "argv": list(argv), "cwd": str(COMPONENT)}]
    with tempfile.TemporaryFile(dir=EXPOSURE) as probe:
        env = dict(os.environ, PYTHONPATH=str(PROBE), REA_R34_OBSERVER_FD=str(probe.fileno()))
        child = subprocess.Popen(argv, cwd=COMPONENT, env=env, pass_fds=(probe.fileno(),),
                                 stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        with child:
            try:
                stdout, stderr = child.communicate(stdin, timeout=timeout)
            except subprocess.TimeoutExpired:
                events.append({"kind": "wait", "source": "deadline"})
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout, stderr = child.communicate(timeout=timeout)
        probe.seek(0)
        log = probe.read(MAX_PROBE_LOG + 1)
        if len(log) > MAX_PROBE_LOG or max(len(stdout), len(stderr)) > MAX_OUTPUT:
            raise ValueError("fixture observation exceeds its byte cap")
        events.extend(json.loads(line) for line in log.splitlines())
    blocked = child.returncode != 0 and any(event["kind"] == "wait" for event in events)
    events.append({"kind": "exit", "code": child.returncode, "blocked": blocked})
    events.append({"kind": "cleanup", "reaped": not Path(f"/proc/{child.pid}").exists()})
    return Observation(identity, assignment.episode, tuple(events), stdout, stderr, child.returncode)


def _complete(observed, assignment):
    if (observed.identity != assignment.identity or observed.episode != assignment.episode or
            type(observed.episode[-1]) is not int or type(observed.exit_code) is not int):
        return False
    events = observed.events
    if (not isinstance(events, (list, tuple)) or len(events) < 4 or
            any(not isinstance(event, dict) or type(event.get("kind")) is not str for event in events)):
        return False
    kinds = [event["kind"] for event in events]
    terminal, cleanup = events[-2:]
    blocked = observed.exit_code != 0 and "wait" in kinds[1:-2]
    return (kinds[0] == assignment.start_kind and kinds[-2:] == ["exit", "cleanup"] and
            kinds.count("probe_ready") == 1 and
            not {"start", "retry", "exit", "cleanup"}.intersection(kinds[1:-2]) and
            type(terminal.get("code")) is int and terminal["code"] == observed.exit_code and
            terminal.get("blocked") is blocked and cleanup.get("reaped") is True)


def _operator_touch(observed):
    return (any(event["kind"] in {"prompt", "wait", "approval_requested"} for event in observed.events)
            or observed.events[-2]["blocked"])


def operator_counts(observations, *, assignments):
    missing = {"operator_touches": None, "operator_owned_steps": None}
    assignments = tuple(assignments)
    pending = {assignment.identity: assignment for assignment in assignments}
    if not pending or len(pending) != len(assignments):
        return missing
    observations = tuple(observations)
    for observed in observations:
        if not isinstance(observed, Observation):
            return missing
        identity = observed.identity
        if (not isinstance(identity, ObservationIdentity) or type(identity.occurrence) is not int or
                any(type(value) is not str for value in (identity.run_id, identity.request_id, identity.role))):
            return missing
        assignment = pending.pop(identity, None)
        if assignment is None or not _complete(observed, assignment):
            return missing
    if pending:
        return missing
    touches = {observed.episode for observed in observations if _operator_touch(observed)}
    owned = {observed.episode for observed in observations
             if any(event["kind"] == "operator_owned_step" for event in observed.events)}
    return {"operator_touches": len(touches), "operator_owned_steps": len(owned)}


def verify_terminal(observed, assignment):
    counts = operator_counts([observed], assignments=(assignment,))
    if counts["operator_touches"] is None:
        raise ValueError("incomplete observation")
    if observed.exit_code != assignment.expected_exit:
        raise ValueError(f"unexpected process exit {observed.exit_code}, expected {assignment.expected_exit}")
    if any(event["kind"] == "unexpected_effect" for event in observed.events):
        raise ValueError("unexpected live effect")
    if counts["operator_touches"] != 0 or counts["operator_owned_steps"] != 0 or observed.stderr:
        raise ValueError("unexpected interactive or diagnostic process output")
