"""Reduce sealed lifecycle boundaries against owner-pinned trial assignments.

Assignments and producer bindings come from the trial owner. This reducer
replays receipts and never admits work or releases live reservations.
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable
import re


NATIVE_SCHEMA = "viewpoint.lifecycle.boundary.v1"
_DIGEST = re.compile(r"[0-9a-f]{64}")
_OPAQUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,255}")

_GUI = ("launched", "service_ready", "fresh_frame", "verified_input")
_FACTORY = (
    "command_dispatched", "tool_started", "tool_finished", "import_started",
    "import_finished", "export_started", "export_finished",
)
_PATH = {
    "connected_daemon": ("dispatched", "launched", "ipc_verified"),
    "connected_surface": (
        "dispatched", "launched", "ipc_verified", "fresh_frame", "verified_input",
    ),
    "capsule": ("launched", "service_ready", *_FACTORY, "verified_operation"),
    "packaged_guest": _GUI,
    "graphical_microvm": _GUI,
    "command_microvm": ("launched", "service_ready", "mark", "back", "stop"),
    "checkpoint": ("checkpoint_started", "checkpoint_written", "restore_started", "fresh_state"),
    "ssh": (
        "connect_started", "connected", "request_queued", "dispatched", "returned",
        "verified_effect",
    ),
}
_MODES = {
    "connected_daemon": {"cold", "warm"},
    "connected_surface": {"cold", "warm"},
    "capsule": {"cold", "reuse", "host"},
    "packaged_guest": {"cold", "warm"},
    "graphical_microvm": {"cold", "warm"},
    "command_microvm": {"cold", "warm"},
    "checkpoint": {"snapshot", "requested", "milestone", "rebuild"},
    "ssh": {"fresh", "reuse", "local"},
}
_ORACLE_STAGES = {
    "ipc_verified",
    "fresh_frame", "verified_input", "verified_operation", "mark", "back", "stop",
    "fresh_state", "verified_effect",
}
_OUTCOMES = {
    "completed", "failed", "censored", "refused", "unsupported", "stopped",
    "interrupted", "environment_limited", "hold",
}
_PRE_ADMISSION_OUTCOMES = {"refused", "unsupported"}
_RELEASE_STAGES = {"retired", "prior_retired"}
_MANDATORY_STAGES = {"queued", "admitted", "finished", *_RELEASE_STAGES}
_RESTORED_STAGES = {"restore_started", "fresh_state", "fresh_frame"}
_COLLECTOR_DISPOSITIONS = {
    "OPEN_CUT", "PENDING_DRAIN", "INVALID_REPLAY", "OVERFLOW", "NO_SAMPLED_RECORDS",
}
_COUNTER_UNITS = {
    "cgroup_peak_incremental_bytes": "B",
    "host_peak_incremental_bytes": "B",
    "journal_rows": "rows",
    "journal_bytes": "B",
    "retained_operations": "operations",
    "snapshot_bytes": "B",
    "io_bytes": "B",
    "frame_bytes": "B",
    "dropped_frames": "frames",
    "stale_frames": "frames",
    "guest_cpu_ns": "ns",
    "capture_cpu_ns": "ns",
    "request_bytes": "B",
    "response_bytes": "B",
    "completed_commands": "commands",
    "boundary_bytes": "B",
    "disk_bytes": "B",
    "shm_bytes": "B",
}
_CONNECTED = {"connected_daemon", "connected_surface"}
C1_OPERATION_NS = 30_000_000_000
C1_DRAIN_NS = 5_000_000_000

# Custody registration uses this row grammar and the native row_id key.
BOUNDARY_FIELDS = {
    "schema": str, "row_id": str, "attempt_id": str, "stage": str, "profile": str,
    "producer": str, "resource_id": str, "generation": int, "tick_ns": int, "clock": str,
    **{name: (str, type(None)) for name in
       ("outcome", "marker", "image_id", "service_id", "operation_id")},
    **{name: (bool, type(None)) for name in
       ("oracle_ok", "process_gone", "lease_released", "resources_settled")},
    "counters": {
        name: {"value": (int, type(None)), "missing_reason": (str, type(None))}
        for name in _COUNTER_UNITS
    },
}
BOUNDARY_REQUIRED = (
    "schema", "row_id", "attempt_id", "stage", "profile", "producer", "resource_id",
    "generation", "tick_ns", "clock",
)


def _id(value):
    return isinstance(value, str) and _OPAQUE.fullmatch(value) is not None


def _count(value):
    return type(value) is int and value >= 0


@dataclass(frozen=True, slots=True)
class Cohort:
    profile: str
    mode: str
    checkpoint_target: str | None = None
    reader: str | None = None

    def __post_init__(self):
        if self.mode not in _MODES.get(self.profile, ()):
            raise ValueError("invalid_lifecycle_cohort")
        targets = ("capsule", "packaged_guest", "graphical_microvm", "command_microvm")
        if self.profile == "checkpoint":
            if self.checkpoint_target not in targets:
                raise ValueError("missing_checkpoint_target")
        elif self.checkpoint_target is not None:
            raise ValueError("unexpected_checkpoint_target")
        if self.profile == "ssh":
            if self.reader not in ("normal", "slow"):
                raise ValueError("missing_ssh_reader_class")
        elif self.reader is not None:
            raise ValueError("unexpected_ssh_reader_class")

    @property
    def stages(self):
        path = _PATH[self.profile]
        if ((self.profile == "ssh" and self.mode == "local")
                or (self.profile == "checkpoint" and self.mode == "rebuild")):
            path = path[2:]
        if self.checkpoint_target in ("packaged_guest", "graphical_microvm"):
            path += ("fresh_frame",)
        if self.profile in _CONNECTED:
            return ("queued", "dispatched", "admitted", *path[1:], "finished")
        return ("queued", "admitted", *path, "finished")

    @property
    def optional_stages(self):
        if self.profile == "capsule":
            return ("launched", *_FACTORY)
        if self.mode == "warm":
            return ("launched",)
        if self.profile == "ssh" and self.mode == "reuse":
            return ("connect_started", "connected")
        return ()


@dataclass(frozen=True, slots=True)
class Ownership:
    resource_id: str
    generation: int

    def __post_init__(self):
        if not _id(self.resource_id) or not _count(self.generation):
            raise ValueError("invalid_ownership")


@dataclass(frozen=True, slots=True)
class Assignment:
    attempt_id: str
    cohort: Cohort
    owner: str
    oracle: str
    timer: str
    allocation: Ownership
    reserved_bytes: int | None
    image_id: str
    service_id: str
    restored_allocation: Ownership | None = None
    checkpoint_marker: str | None = None
    operation_id: str | None = None
    retry_of: str | None = None
    readiness_marker: str | None = None

    def __post_init__(self):
        ids = (self.attempt_id, self.owner, self.oracle, self.timer, self.image_id, self.service_id)
        witnesses = (self.owner, self.oracle, self.timer)
        if not all(map(_id, ids)) or len(set(witnesses)) != len(witnesses):
            raise ValueError("invalid_assignment_binding")
        if not isinstance(self.allocation, Ownership):
            raise ValueError("invalid_assignment_ownership")
        if self.reserved_bytes is not None and not _count(self.reserved_bytes):
            raise ValueError("invalid_reservation")
        if self.retry_of is not None and (not _id(self.retry_of) or self.retry_of == self.attempt_id):
            raise ValueError("invalid_retry_ancestor")
        if self.cohort.profile == "checkpoint":
            if (
                not isinstance(self.restored_allocation, Ownership)
                or self.restored_allocation.generation < 1
                or (self.restored_allocation.resource_id == self.allocation.resource_id
                    and self.restored_allocation.generation <= self.allocation.generation)
                or not _id(self.checkpoint_marker)
            ):
                raise ValueError("invalid_checkpoint_binding")
        elif self.restored_allocation is not None or self.checkpoint_marker is not None:
            raise ValueError("unexpected_checkpoint_binding")
        if self.cohort.profile == "connected_surface":
            if not _id(self.readiness_marker):
                raise ValueError("missing_readiness_marker")
        elif self.readiness_marker is not None:
            raise ValueError("unexpected_readiness_marker")
        if self.cohort.profile == "ssh":
            if not _id(self.operation_id):
                raise ValueError("invalid_ssh_profile")
        elif self.cohort.profile in _CONNECTED:
            if not _id(self.operation_id):
                raise ValueError("invalid_connected_binding")
        elif self.operation_id is not None:
            raise ValueError("unexpected_ssh_profile")


@dataclass(frozen=True, order=True, slots=True)
class Coordinate:
    cut_id: str
    digest: str
    line: int

    def __post_init__(self):
        if (
            not all(isinstance(item, str) and _DIGEST.fullmatch(item)
                    for item in (self.cut_id, self.digest))
            or not _count(self.line)
            or not self.line
        ):
            raise ValueError("invalid_source_coordinate")


@dataclass(frozen=True, slots=True)
class Boundary:
    row_id: str
    attempt_id: str
    stage: str
    profile: str
    producer: str
    allocation: Ownership
    tick_ns: int
    clock: str
    coordinate: Coordinate = field(compare=False)
    outcome: str | None = None
    marker: str | None = None
    image_id: str | None = None
    service_id: str | None = None
    operation_id: str | None = None
    oracle_ok: bool | None = None
    process_gone: bool | None = None
    lease_released: bool | None = None
    resources_settled: bool | None = None
    counters: tuple[tuple[str, int | None, str | None], ...] = ()

    def __post_init__(self):
        required = (self.row_id, self.attempt_id, self.stage, self.profile, self.producer, self.clock)
        optional = (self.outcome, self.marker, self.image_id, self.service_id, self.operation_id)
        checks = (self.oracle_ok, self.process_gone, self.lease_released, self.resources_settled)
        if (
            not all(map(_id, required))
            or any(value is not None and not _id(value) for value in optional)
            or any(value is not None and type(value) is not bool for value in checks)
            or not isinstance(self.coordinate, Coordinate)
            or not isinstance(self.allocation, Ownership)
            or not _count(self.tick_ns)
        ):
            raise ValueError("invalid_boundary")
        names = set()
        for name, value, reason in self.counters:
            if (
                name not in _COUNTER_UNITS
                or name in names
                or (not _id(reason) if value is None else not _count(value) or reason is not None)
            ):
                raise ValueError("invalid_counter")
            names.add(name)

    @classmethod
    def from_archive(cls, item):
        row, location = item["row"], item["coordinate"]
        if (not isinstance(row, dict) or row.get("schema") != NATIVE_SCHEMA
                or row.keys() - BOUNDARY_FIELDS.keys()):
            raise ValueError("unapproved_lifecycle_row")
        values = {name: value for name, value in row.items() if name != "schema"}
        values["allocation"] = Ownership(values.pop("resource_id"), values.pop("generation"))
        values["coordinate"] = Coordinate(location["cut_id"], location["digest"], location["line"])
        counters = values.get("counters", {})
        if not isinstance(counters, dict) or any(
            not isinstance(entry, dict) or "value" not in entry
            or entry.keys() - {"value", "missing_reason"}
            for entry in counters.values()
        ):
            raise ValueError("invalid_counter")
        values["counters"] = tuple(
            (name, entry["value"], entry.get("missing_reason"))
            for name, entry in sorted(counters.items())
        )
        return cls(**values)


@dataclass(frozen=True, slots=True)
class Span:
    duration_ns: int | None
    missing_reason: str | None
    parents: tuple[Coordinate, ...]


@dataclass(frozen=True, slots=True)
class Counter:
    stage: str
    name: str
    value: int | None
    unit: str
    missing_reason: str | None
    parent: Coordinate


@dataclass(slots=True)
class AttemptResult:
    assignment: Assignment
    spans: dict[str, Span]
    issues: tuple[str, ...]
    outcome: str | None
    verified_success: bool
    settled: bool
    retained_charge_bytes: int | None
    parents: tuple[Coordinate, ...]
    counters: tuple[Counter, ...]
    admitted: bool = False


@dataclass(slots=True)
class CohortResult:
    assigned: int = 0
    admitted: int = 0
    verified: int = 0
    settled: int = 0
    known_retained_charge_bytes: int = 0
    unknown_charges: int = 0
    outcomes: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class Replay:
    attempts: dict[str, AttemptResult]
    cohorts: dict[Cohort, CohortResult]
    unassigned: tuple[Coordinate, ...]
    cut_issues: dict[str, tuple[str, ...]] = field(default_factory=dict)


def _boundary_issue(assignment, row, allowed_stages, restored):
    if row.profile != assignment.cohort.profile:
        return "cohort_mismatch"
    if row.stage not in allowed_stages:
        return "unexpected_stage"
    expected = assignment.allocation
    if assignment.restored_allocation is not None and (
        row.stage in _RESTORED_STAGES or (restored and row.stage in ("finished", "retired"))
    ):
        expected = assignment.restored_allocation
    if row.allocation.resource_id != expected.resource_id:
        return "foreign_resource"
    if row.allocation.generation < expected.generation:
        return "generation_regression"
    if row.allocation.generation > expected.generation:
        return "unexpected_generation"
    if row.stage in _ORACLE_STAGES or row.stage in _RELEASE_STAGES:
        producer = assignment.oracle
    elif row.stage in ("queued", "finished") or (
        row.stage == "dispatched" and assignment.cohort.profile in _CONNECTED
    ):
        producer = assignment.timer
    else:
        producer = assignment.owner
    if row.producer != producer:
        return "unbound_producer"
    requires_image = row.stage in ("service_ready", "fresh_frame", "fresh_state", "ipc_verified")
    requires_image |= row.stage == "launched" and assignment.cohort.profile in _CONNECTED
    if ((requires_image or row.image_id is not None) and row.image_id != assignment.image_id
            or (requires_image or row.service_id is not None) and row.service_id != assignment.service_id):
        return "image_or_service_mismatch"
    if row.stage in _ORACLE_STAGES and row.oracle_ok is not True:
        return "missing_or_rejected_oracle"
    requires_marker = assignment.checkpoint_marker is not None and row.stage in (
        "checkpoint_written", "fresh_state",
    )
    if row.stage == "fresh_frame" and assignment.cohort.profile == "connected_surface":
        if row.marker != assignment.readiness_marker:
            return "readiness_marker_mismatch"
    elif (requires_marker or row.marker is not None) and row.marker != assignment.checkpoint_marker:
        return "checkpoint_marker_mismatch"
    requires_operation = assignment.operation_id is not None and row.stage in (
        "dispatched", "returned", "verified_effect",
    )
    requires_operation |= (assignment.cohort.profile in _CONNECTED
                           and row.stage in ("ipc_verified", "verified_input"))
    if (requires_operation or row.operation_id is not None) and row.operation_id != assignment.operation_id:
        return "foreign_operation"
    if row.stage == "finished" and row.outcome not in _OUTCOMES:
        return "unknown_terminal_disposition"
    if row.stage in _RELEASE_STAGES and (
        row.process_gone is not True or row.lease_released is not True or row.resources_settled is not True
    ):
        return "unverified_retirement"
    return None


def _span(rows, first, last):
    start, finish = rows.get(first), rows.get(last)
    parents = tuple(row.coordinate for row in (start, finish) if row is not None)
    if start is None or finish is None:
        return Span(None, "missing_boundary", parents)
    if start.clock != finish.clock:
        return Span(None, "incomparable_clocks", parents)
    if finish.tick_ns < start.tick_ns:
        return Span(None, "reversed_ticks", parents)
    return Span(finish.tick_ns - start.tick_ns, None, parents)


def _prior_anchor(rows):
    return next((stage for stage in ("restore_started", "checkpoint_written", "admitted")
                 if stage in rows), "admitted")


def _retired(rows, owned, conflicts, restored, pre_admission, issues):
    terminal = rows.get("finished")
    if terminal is None:
        return False
    if conflicts:
        issues.append("settlement:conflicting_owned_boundary")
        return False
    if any(row.clock == terminal.clock and row.tick_ns > terminal.tick_ns
           for row in owned if row.stage not in _RELEASE_STAGES):
        issues.append("settlement:unverified_terminal_order")
        return False
    if "admitted" not in rows:
        if pre_admission:
            return True
        issues.append("settlement:missing_admission")
        return False
    if _span(rows, "admitted", "finished").duration_ns is None:
        issues.append("settlement:unverified_terminal_order")
        return False
    if restored and (
        _span(rows, "admitted", "restore_started").duration_ns is None
        or _span(rows, "restore_started", "finished").duration_ns is None
    ):
        issues.append("settlement:unverified_restore_order")
        return False

    retirement = {"retired": "finished"}
    if restored or "prior_retired" in rows:
        retirement["prior_retired"] = _prior_anchor(rows)
    if not restored and "prior_retired" in rows and not any(row.stage == "retired" for row in owned):
        # An early abort can retire the original allocation during the rewind.
        del retirement["retired"]
    settled = True
    for stage, anchor in retirement.items():
        release = rows.get(stage)
        if release is None:
            issues.append(f"{stage}:missing_verified_retirement")
            settled = False
            continue
        span = _span(rows, anchor, stage)
        if span.duration_ns is None:
            issues.append(f"{stage}:{span.missing_reason}")
            settled = False
        if stage == "prior_retired" and _span(rows, "admitted", anchor).duration_ns is None:
            issues.append("prior_retired:unverified_rewind_order")
            settled = False
        if any(row.allocation == release.allocation and row.clock == release.clock
               and row.tick_ns > release.tick_ns
               for row in owned if row.stage not in _RELEASE_STAGES and row.stage != "finished"):
            issues.append(f"{stage}:owned_activity_after_retirement")
            settled = False
    return settled


def _collector_issues(replays):
    if isinstance(replays, Mapping):
        replays = (replays,)
    elif not isinstance(replays, (tuple, list)):
        return ("collector:INVALID_REPLAY",)
    issues = set()
    for replay in replays:
        if not isinstance(replay, Mapping):
            issues.add("collector:INVALID_REPLAY")
            continue
        disposition = replay.get("disposition")
        if disposition == "COMPLETE":
            if replay.get("exact_attribution") is not True:
                issues.add("collector:incomplete_attribution")
        elif isinstance(disposition, str) and disposition in _COLLECTOR_DISPOSITIONS:
            issues.add(f"collector:{disposition}")
        else:
            issues.add("collector:INVALID_REPLAY")
    return tuple(sorted(issues))


def _reduce(assignment, by_stage, cut_issues, collector_issues):
    rows, issues, parents = {}, [], set()
    stages = assignment.cohort.stages
    optional = assignment.cohort.optional_stages
    allowed_stages = {*stages, "retired"}
    if assignment.restored_allocation is not None:
        allowed_stages.add("prior_retired")
    owned = [row for candidates in by_stage.values() for row in candidates
             if row.attempt_id == assignment.attempt_id
             and row.allocation in (assignment.allocation, assignment.restored_allocation)]
    restored = assignment.restored_allocation is not None and any(
        row.stage == "restore_started" or row.allocation == assignment.restored_allocation for row in owned
    )
    owned_stages = {row.stage for row in owned}
    conflicts = set()
    for stage, candidates in sorted(by_stage.items()):
        parents.update(row.coordinate for row in candidates)
        # Re-exporting the same native payload at a new coordinate is idempotent.
        canonical = min(candidates, key=lambda row: row.coordinate)
        if any(other != canonical for other in candidates):
            issues.append(f"{stage}:conflicting_boundary")
            if stage in owned_stages:
                conflicts.add(stage)
            continue
        reason = _boundary_issue(assignment, canonical, allowed_stages, restored)
        if reason is not None:
            issues.append(f"{stage}:{reason}")
        else:
            rows[stage] = canonical

    terminal = rows.get("finished")
    pre_admission = (
        terminal is not None and terminal.outcome in _PRE_ADMISSION_OUTCOMES
        and "admitted" not in by_stage
        and all(row.stage in ("queued", "finished") for row in owned)
    )
    previous_by_clock = {}
    for stage in stages:
        row = rows.get(stage)
        if row is None:
            if stage not in optional and (not pre_admission or stage == "queued"):
                issues.append(f"{stage}:missing_boundary")
            continue
        earlier = previous_by_clock.get(row.clock)
        if earlier is not None and row.tick_ns < earlier.tick_ns:
            issues.append(f"{stage}:reversed_ticks")
        else:
            previous_by_clock[row.clock] = row
    if assignment.cohort.profile == "ssh" and assignment.cohort.mode != "local":
        returned = rows.get("returned")
        if returned is not None and returned.outcome != "acknowledged":
            issues.append("returned:ambiguous_remote_return")

    outcome = terminal.outcome if terminal else None
    # Work attribution and independently witnessed retirement have different evidence requirements.
    admitted = "admitted" in rows and not cut_issues
    settled = _retired(rows, owned, conflicts, restored, pre_admission, issues) and not cut_issues
    verified = outcome == "completed" and not issues and not collector_issues and settled
    retained = 0 if settled else assignment.reserved_bytes
    if retained is None:
        issues.append("charge:missing_reservation")
    if cut_issues:
        issues.append("custody:unqualified_input")
    issues.extend(collector_issues)

    observed_path = tuple(stage for stage in stages if stage in rows or stage not in optional)
    edges = list(zip(observed_path, observed_path[1:]))
    # Provide stable required-stage spans even where optional boundaries are present.
    required_path = tuple(stage for stage in stages if stage not in optional)
    edges.extend(zip(required_path, required_path[1:]))
    edges.extend((("queued", "finished"), ("finished", "retired")))
    if "service_ready" in stages:
        edges.append(("admitted", "service_ready"))
    if "verified_operation" in stages:
        edges.append(("admitted", "verified_operation"))
    if "verified_effect" in stages:
        edges.append(("dispatched", "verified_effect"))
    if assignment.cohort.profile in _CONNECTED:
        endpoint = "verified_input" if assignment.cohort.profile == "connected_surface" else "ipc_verified"
        edges.extend((("queued", endpoint), ("dispatched", endpoint)))
    if assignment.cohort.profile == "checkpoint":
        edges.extend((("restore_started", "fresh_state"), (_prior_anchor(rows), "prior_retired")))
        if "fresh_frame" in stages:
            edges.append(("restore_started", "fresh_frame"))
    spans = {}
    for first, last in dict.fromkeys(edges):
        span = _span(rows, first, last)
        if collector_issues and (first not in _MANDATORY_STAGES or last not in _MANDATORY_STAGES):
            span = Span(None, "collector_unqualified", span.parents)
        spans[f"{first}_to_{last}"] = span
    counters = tuple(
        Counter(stage, name, value, _COUNTER_UNITS[name], reason, row.coordinate)
        for stage, row in sorted(rows.items())
        if not collector_issues or stage in _MANDATORY_STAGES
        for name, value, reason in row.counters
    )
    return AttemptResult(assignment, spans, tuple(issues), outcome, verified, settled,
                         retained, tuple(sorted(parents)), counters, admitted)


def reconcile(assignments: Iterable[Assignment], boundaries: Iterable[Boundary], *,
              cut_issues=None, collector_replays=None):
    """Keep every assigned attempt in its cohort, including misses and retries.

    The caller binds validated producer-cut Replay sidecars to every affected
    attempt in collector_replays, including attempts with no optional records.
    Missing or malformed attribution in a supplied sidecar withholds optional
    metrics. Mandatory custody issues independently prevent settlement.
    """
    cut_issues = {
        cut_id: (reasons,) if isinstance(reasons, str) else tuple(reasons)
        for cut_id, reasons in (cut_issues or {}).items()
    }
    collector_replays = collector_replays or {}
    planned = {}
    for assignment in assignments:
        if planned.setdefault(assignment.attempt_id, assignment) != assignment:
            raise ValueError("conflicting_assignment")
    grouped = defaultdict(lambda: defaultdict(list))
    identities = defaultdict(list)
    unassigned = set()
    for row in boundaries:
        identities[row.producer, row.row_id].append(row)
        if row.attempt_id not in planned:
            unassigned.add(row.coordinate)
        else:
            grouped[row.attempt_id][row.stage].append(row)
    for copies in identities.values():
        bindings = {(row.attempt_id, row.stage) for row in copies}
        if len(bindings) > 1:
            for attempt, stage in bindings:
                if attempt in planned:
                    grouped[attempt][stage].extend(copies)

    attempts = {
        key: _reduce(assignment, grouped[key], cut_issues,
                     _collector_issues(collector_replays.get(key, ())))
        for key, assignment in planned.items()
    }
    cohorts = defaultdict(CohortResult)
    for result in attempts.values():
        totals = cohorts[result.assignment.cohort]
        totals.assigned += 1
        totals.admitted += result.admitted
        totals.verified += result.verified_success
        totals.settled += result.settled
        if result.retained_charge_bytes is None:
            totals.unknown_charges += 1
        else:
            totals.known_retained_charge_bytes += result.retained_charge_bytes
        outcome = result.outcome or "missing"
        totals.outcomes[outcome] = totals.outcomes.get(outcome, 0) + 1
    return Replay(attempts, dict(cohorts), tuple(sorted(unassigned)), cut_issues)


def reconcile_cuts(archive, assignments, cut_ids, *, collector_replays=None):
    """Replay registered native boundary cuts through the custody interface."""
    from engine.custody.archive import ArchiveError

    rows, issues = [], defaultdict(set)
    for cut_id in dict.fromkeys(cut_ids):
        try:
            cut = archive.read_cut(cut_id)
        except ArchiveError:
            issues[cut_id].add("unreadable_cut")
            continue
        manifest = cut["manifest"]
        if manifest["native_schema"] != NATIVE_SCHEMA or manifest["key_fields"] != ["row_id"]:
            issues[cut_id].add("unexpected_native_schema")
            continue
        if manifest["status"] != "CLOSED":
            issues[cut_id].add("incomplete_cut")
        for item in cut["rows"]:
            try:
                row = Boundary.from_archive(item)
                if row.producer != manifest["producer"]:
                    issues[cut_id].add("unbound_cut_producer")
                else:
                    rows.append(row)
            except (KeyError, TypeError, ValueError):
                issues[cut_id].add("invalid_lifecycle_row")
    return reconcile(assignments, rows,
                     cut_issues={cut_id: sorted(reasons) for cut_id, reasons in issues.items()},
                     collector_replays=collector_replays)


@lru_cache(maxsize=1)
def _c1_sink_checker():
    from pathlib import Path
    from runpy import run_path

    return run_path(str(Path(__file__).resolve().parents[3] / "tools" / "sink_check.py"))


def read_c1_receipt(run_dir, *, registration, binding):
    """Project one registered product reply from a CLOSED, independently pinned run."""
    from hashlib import sha256
    import os
    from pathlib import Path
    import stat

    from engine.contract.events import EventLedger, make_event
    from engine.custody.archive import ArchiveError, _open_export, _parent_fd

    component, run = registration["component"], registration["run_id"]

    def path_part(part):
        return isinstance(part, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", part)

    if not all(map(path_part, (component, run))):
        raise ArchiveError("invalid_sink_coordinate")
    if registration["build"] != binding.producer_version:
        raise ArchiveError("sink_build_binding_mismatch")

    def read(path, digest):
        with _open_export(path) as (handle, _):
            raw = handle.read()
        if sha256(raw).hexdigest() != digest:
            raise ArchiveError("sink_seal_mismatch")
        return raw

    checker = _c1_sink_checker()

    def finding(code, _detail):
        raise ArchiveError(code)

    root = Path(run_dir).absolute()
    manifest_path = root / f"{run}.manifest.json"
    manifest = checker["parse_json"](read(manifest_path, registration["manifest_sha256"]), finding)
    leaf = f"{component}/{run}.jsonl"
    if (not isinstance(manifest, dict) or manifest.keys() != {"status", "files", "env"}
            or manifest["status"] != "CLOSED" or not isinstance(manifest["files"], dict)
            or leaf not in manifest["files"]):
        raise ArchiveError("sink_run_not_closed_or_stream_missing")
    checker["check_content"](manifest, finding, manifest=True)
    env = manifest["env"]
    if not isinstance(env, dict) or any(
        not key.startswith("VP_MEAS_") or not isinstance(value, str) for key, value in env.items()
    ):
        raise ArchiveError("MANIFEST_ENV")

    # Use the frozen checker on the pinned bytes that supply the projected event.
    files = manifest["files"]
    try:
        with _parent_fd(manifest_path) as directory:
            components = set()
            for name in os.listdir(directory):
                mode = os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
                if stat.S_ISDIR(mode):
                    components.add(name)
                elif name != manifest_path.name or not stat.S_ISREG(mode):
                    raise ArchiveError("MANIFEST_FILES")
        if not all(map(path_part, components)) or files.keys() != {
            f"{name}/{run}.jsonl" for name in components
        }:
            raise ArchiveError("MANIFEST_FILES")
        for name in components:
            with _parent_fd(root / name / f"{run}.jsonl") as directory:
                if set(os.listdir(directory)) != {f"{run}.jsonl"}:
                    raise ArchiveError("MANIFEST_FILES")
    except OSError as exc:
        raise ArchiveError("source_unavailable") from exc

    ledger = EventLedger()
    for name in sorted(components):
        entry = files[f"{name}/{run}.jsonl"]
        if not isinstance(entry, dict) or entry.keys() != {"sha256", "rows"}:
            raise ArchiveError("MANIFEST_FIELDS")
        stream_digest = entry["sha256"]
        if not isinstance(stream_digest, str) or _DIGEST.fullmatch(stream_digest) is None:
            raise ArchiveError("invalid_sink_stream_digest")
        raw = read(root / name / f"{run}.jsonl", stream_digest)
        lines = raw.split(b"\n")
        count = entry["rows"]
        if type(count) is not int or count < 2 or lines[-1] or len(lines) - 1 != count:
            raise ArchiveError("sink_row_count_mismatch")
        previous, counters = 0, {}
        for seq, line in enumerate(lines[:-1]):
            row = checker["parse_json"](line + b"\n", finding, jsonl=True)
            if not isinstance(row, dict):
                raise ArchiveError("ROW_TYPE")
            checker["check_content"](row, finding)
            kind = row.get("kind")
            if not isinstance(kind, str) or kind not in checker["KIND_FIELDS"]:
                raise ArchiveError("KIND_UNKNOWN")
            checker["check_fields"](row, kind, name, run, finding)
            if name == component and row["build"] != binding.producer_version:
                raise ArchiveError("sink_source_binding_mismatch")
            tick = row["t_mono_ns"]
            if row["seq"] != seq or tick < previous:
                raise ArchiveError("sink_sequence_or_clock_mismatch")
            previous = tick
            if ((kind == "run_open") != (seq == 0) or (kind == "run_close") != (seq == count - 1)
                    or kind == "run_close" and row["rows"] != count):
                raise ArchiveError("sink_lifecycle_mismatch")
            if kind == "counter":
                key = row["pid"], row["name"]
                if key in counters and row["value"] < counters[key]:
                    raise ArchiveError("COUNTER_DECREASE")
                counters[key] = row["value"]
            if name != component or kind != "span" or row["name"] != registration["span"]:
                continue
            corr = row.get("corr")
            if not corr or not _count(corr.get("incarnation")) or corr != registration["corr"]:
                continue
            ledger.add(make_event(
                kind="tool_observed", producer=component, producer_version=binding.producer_version,
                native_schema=row["schema"], native_key=(run, seq), native_row=row, closed=True,
                attribution_grade="exact", ingested_at_utc=registration["ingested_at_utc"],
                source_digest=stream_digest, source_line=seq + 1,
            ))
    receipts = ledger.exact_events()
    if ledger.conflicts() or len(receipts) != 1:
        raise ArchiveError("sink_receipt_missing_or_ambiguous")
    return receipts[0]


def replay_c1_readiness(archive, assignment, cut_ids, *, offer, run_dir, sink, binding,
                        retirement_spec, retirement_evidence, collector_replays=None):
    """Keep offer, dispatch, reply arrival, effect and final retirement distinct."""
    from engine.custody.archive import ArchiveError
    from engine.observation.stages import Tick, duration
    from engine.safety.venue import replay_c1_retirement

    occurrence = assignment.attempt_id
    if assignment.cohort.profile not in _CONNECTED:
        raise ValueError("connected_readiness_assignment_required")
    replay = reconcile_cuts(archive, [assignment], cut_ids, collector_replays=collector_replays)
    attempt = replay.attempts[occurrence]
    issues = [(occurrence, reason) for reason in attempt.issues]
    issues.extend((row.digest, "unassigned_boundary") for row in replay.unassigned)
    coordinates = {}
    for parent in {parent for span in attempt.spans.values() for parent in span.parents}:
        row = archive.row(parent.digest, parent.line)["row"]
        coordinates.setdefault(row["stage"], row)
    endpoint = "verified_input" if assignment.cohort.profile == "connected_surface" else "ipc_verified"

    def stamp(stage):
        row = coordinates.get(stage)
        return None if row is None else Tick(row["clock"], row["tick_ns"])

    clock = offer["clock"]
    scheduled = Tick(clock, offer["scheduled_ns"])
    dispatched = Tick(clock, offer["dispatch_ns"])
    arrival = Tick(clock, offer["receipt_ns"]) if offer["receipt_ns"] is not None else None
    stop = Tick(clock, offer["stop_ns"])
    effect = stamp(endpoint)
    if offer["occurrence"] != occurrence or scheduled != stamp("queued") or dispatched != stamp("dispatched"):
        issues.append((occurrence, "schedule_boundary_mismatch"))
    if any(row["clock"] != clock for row in coordinates.values()):
        issues.append((occurrence, "unproved_common_clock"))
    if attempt.outcome not in (None, "completed"):
        issues.append((occurrence, "readiness_terminal_not_completed"))
    expected_corr = {"capsule_id": assignment.allocation.resource_id,
                     "incarnation": assignment.allocation.generation,
                     "proposal_id": assignment.operation_id}
    receipt = None
    corr = sink["corr"]
    if (not isinstance(corr, dict) or not corr.keys() <= _c1_sink_checker()["CORR_KEYS"]
            or any(corr.get(key) != value for key, value in expected_corr.items())
            or not _count(corr.get("incarnation"))):
        issues.append((occurrence, "sink_assignment_mismatch"))
    else:
        try:
            receipt = read_c1_receipt(run_dir, registration=sink, binding=binding)
        except ArchiveError as exc:
            issues.append((occurrence, str(exc)))
    if any(duration(first, last).ns is None for first, last in (
        (scheduled, dispatched), (dispatched, arrival), (arrival, effect),
    )):
        issues.append((occurrence, "unverified_receipt_order"))
    ready = duration(scheduled, effect).ns
    if ready is None or ready > C1_OPERATION_NS:
        issues.append((occurrence, "readiness_outside_horizon"))
    retirement = replay_c1_retirement(retirement_spec, retirement_evidence)
    issues.extend(retirement["issues"])
    drain = duration(stop, stamp("retired")).ns
    drain_valid = (
        retirement_spec["occurrence"] == occurrence and retirement_spec["clock"] == clock
        and retirement_spec["stop_ns"] == stop.ns
        and retirement_spec["allocation"] == {"resource_id": assignment.allocation.resource_id,
                                               "generation": assignment.allocation.generation}
        and _count(retirement_spec["allocation"]["generation"])
        and retirement["registered_charge_bytes"] == assignment.reserved_bytes
        and retirement["settled"] and drain == retirement["stop_to_retirement_ns"]
        and duration(effect, stop).ns is not None
    )
    if not drain_valid:
        issues.append((assignment.allocation.resource_id, "retirement_outside_horizon"))
    return {
        "issues": tuple(issues), "occurrence": occurrence, "receipt": receipt,
        "receipt_arrival_ns": arrival.ns if arrival is not None else None,
        "offer_to_effect_ns": ready if not issues else None,
        "dispatch_to_effect_ns": duration(dispatched, effect).ns if not issues else None,
        "settled": attempt.settled and drain_valid,
        "retained_charge_bytes": attempt.retained_charge_bytes if drain_valid else assignment.reserved_bytes,
        "parents": attempt.parents,
    }


def _c1_index(rows, key, label):
    result = {}
    for row in rows:
        identity = row[key]
        if not _id(identity) or identity in result:
            raise ValueError(f"{label}:{identity}:duplicate_or_invalid_identity")
        result[identity] = row
    return result


def c1_journal_row(sequence, occurrence, payload_sha256, previous):
    """Canonical fixture journal row. The outside reader holds the anchor."""
    from engine.custody.archive import _checked_digest, _digest, _json

    if not _count(sequence) or not _id(occurrence):
        raise ValueError("invalid_journal_identity")
    record = {"sequence": sequence, "occurrence": occurrence,
              "payload_sha256": _checked_digest(payload_sha256), "previous": _checked_digest(previous)}
    return {**record, "digest": _digest(_json(record))}


def replay_c1_journal(spec, evidence):
    """Check strict bytes and acknowledged recovery independently of the writer."""
    from engine.custody.archive import ArchiveError, _parse

    assigned = _c1_index(spec["assigned"], "occurrence", "journal_assignment")
    acknowledged = _c1_index(spec["acknowledged"], "occurrence", "journal_acknowledgement")
    if not acknowledged or not acknowledged.keys() <= assigned.keys():
        raise ValueError("journal_acknowledgements_unbound")
    if any(not _count(row["sequence"]) for row in acknowledged.values()):
        raise ValueError("invalid_acknowledged_sequence")
    if len({row["sequence"] for row in acknowledged.values()}) != len(acknowledged):
        raise ValueError("duplicate_acknowledged_sequence")
    rows, strict, recovery, seen = [], [], [], set()
    ack_latencies = []
    for occurrence, ack in acknowledged.items():
        offered = assigned[occurrence]["offered_ns"]
        if (ack["flush_path"] not in ("frame", "non_frame", "flush_sync") or not _count(offered)
                or not _count(ack["ack_ns"]) or not 0 <= ack["ack_ns"] - offered <= C1_OPERATION_NS):
            recovery.append((occurrence, "invalid_acknowledgement_witness"))
        else:
            ack_latencies.append((occurrence, ack["ack_ns"] - offered))
    recovery_start, recovery_end = spec["reopen_request_ns"], evidence["verified_recovery_ns"]
    if (evidence["clock"] != spec["clock"] or not _count(recovery_start) or not _count(recovery_end)
            or not 0 <= recovery_end - recovery_start <= C1_OPERATION_NS
            or any(_count(ack["ack_ns"]) and ack["ack_ns"] > recovery_start for ack in acknowledged.values())):
        recovery.append((spec["journal_id"], "unverified_recovery_timing"))
    previous = spec["genesis"]
    raw = bytes.fromhex(evidence["archive_hex"])
    lines = raw.splitlines(keepends=True)
    torn = None
    for sequence, line in enumerate(lines):
        label = f"{spec['journal_id']}:{sequence}"
        row = None
        try:
            row = _parse(line)
            if not line.endswith(b"\n"):
                raise ArchiveError("torn_commit")
        except ArchiveError:
            strict.append((label, "torn_commit"))
            if sequence == len(lines) - 1 and not line.endswith(b"\n") and line.startswith(b"{"):
                torn = (label, row)
            else:
                recovery.extend(strict)
            break
        if not isinstance(row, dict) or not _id(row.get("occurrence")):
            strict.append((label, "journal_row_invalid"))
            recovery.extend(strict)
            break
        occurrence = row["occurrence"]
        if (not _count(row.get("sequence")) or row["sequence"] != sequence
                or not isinstance(row.get("payload_sha256"), str)
                or _DIGEST.fullmatch(row["payload_sha256"]) is None
                or row != c1_journal_row(sequence, occurrence, row["payload_sha256"], previous)
                or occurrence in seen):
            strict.append((occurrence, "journal_chain_mismatch"))
            recovery.extend(strict)
            break
        rows.append(row)
        seen.add(occurrence)
        previous = row["digest"]

    actual = {row["occurrence"]: row for row in rows}
    reopened = []
    for occurrence, ack in acknowledged.items():
        row = actual.get(occurrence)
        if row is None:
            recovery.append((occurrence, "omitted_acknowledged_row"))
        elif row["sequence"] != ack["sequence"] or row["digest"] != ack["digest"]:
            recovery.append((occurrence, "changed_acknowledged_row"))
        else:
            reopened.append(occurrence)
    anchor = spec["anchor"]
    seq = anchor["sequence"]
    valid_cut = _count(seq) and seq < len(rows)
    if not valid_cut or rows[seq]["digest"] != anchor["digest"]:
        recovery.append((spec["journal_id"], "writer_independent_anchor_mismatch"))
    expected_order = [row["occurrence"] for row in rows if row["occurrence"] in acknowledged]
    if expected_order != list(acknowledged):
        recovery.append((spec["journal_id"], "acknowledgement_order_mismatch"))
    prefix = rows[:seq + 1] if valid_cut else ()
    members = [row["digest"] for row in prefix]
    if not valid_cut or evidence["checkpoint"] != {"id": spec["checkpoint_id"], "members": members}:
        recovery.append((spec["checkpoint_id"], "checkpoint_membership_mismatch"))
    if seq != max(row["sequence"] for row in acknowledged.values()):
        recovery.append((spec["journal_id"], "anchor_acknowledgement_cut_mismatch"))
    internal = set(spec["internal_occurrences"])
    if internal & assigned.keys():
        raise ValueError("journal_internal_assignment_overlap")
    recovery.extend((occurrence, "unregistered_journal_row") for occurrence in actual.keys() - assigned.keys() - internal)
    tail = [row["occurrence"] for row in rows[seq + 1:]] if valid_cut else []
    rolled_back = evidence["rolled_back"]
    if torn is not None:
        label, row = torn
        eligible = ((assigned.keys() - acknowledged.keys()) | internal) - actual.keys()
        if (valid_cut and isinstance(rolled_back, list) and len(rolled_back) == len(tail) + 1
                and rolled_back[:-1] == tail and _id(rolled_back[-1]) and rolled_back[-1] in eligible
                and (row is None or isinstance(row, dict) and row.get("occurrence") == rolled_back[-1])):
            tail.append(rolled_back[-1])
        else:
            recovery.append((label, "torn_commit"))
    if rolled_back != tail:
        recovery.append((spec["journal_id"], "unacknowledged_tail_not_reconciled"))
    return {"issues": tuple(sorted(set(strict + recovery))), "strict": not strict and not recovery,
            "recovered": not recovery, "reopened": tuple(reopened), "acknowledged_count": len(acknowledged),
            "offer_to_ack_ns": tuple(ack_latencies) if not recovery else (),
            "reopen_to_verified_recovery_ns": recovery_end - recovery_start if not recovery else None,
            "unacknowledged": tuple(occurrence for occurrence in assigned if occurrence not in acknowledged),
            "rolled_back": tuple(tail)}


def replay_c1_reconnect(spec, evidence):
    """Verify whole-burst reconnect decisions and independent socket retirement."""
    roster = _c1_index(spec["peers"], "occurrence", "reconnect_assignment")
    observed = _c1_index(evidence["peers"], "occurrence", "reconnect_observation")
    if len(roster) not in (1, 4, 16) or any(
        not all(_id(item[key]) for key in ("peer", "nonce", "old_socket", "old_authority",
                                         "authority_epoch", "challenge"))
        or item["old_authority"] == item["authority_epoch"]
        or not _count(item["generation"]) or not _count(item["offered_ns"])
        or not _count(item["disconnect_ns"]) or item["disconnect_ns"] > item["offered_ns"]
        or not isinstance(item["effect_sha256"], str) or _DIGEST.fullmatch(item["effect_sha256"]) is None
        for item in roster.values()
    ):
        raise ValueError("invalid_reconnect_burst")
    prior_sockets = {item["old_socket"] for item in roster.values()}
    if len(prior_sockets) != len(roster):
        raise ValueError("duplicate_reconnect_prior_socket")
    active = set(spec["incumbent_peers"])
    old_nonces = set(spec["spent_nonces"])
    used_sockets = set(prior_sockets)
    used_authorities = {item["old_authority"] for item in roster.values()}
    issues, dispositions, latencies = [], {}, []
    issues.extend((occurrence, "unassigned_reconnect") for occurrence in observed.keys() - roster.keys())
    for occurrence in sorted(roster, key=lambda key: roster[key]["offered_ns"]):
        offer = roster[occurrence]
        nonce = offer["nonce"]
        reason = ("reused_nonce" if nonce in old_nonces else
                  "duplicate_live_peer" if offer["peer"] in active else None)
        old_nonces.add(nonce)
        row = observed.get(occurrence)
        if row is None:
            issues.append((occurrence, "missing_reconnect_terminal"))
            dispositions[occurrence] = "outcome_unknown"
            active.add(offer["peer"])
            continue
        effect_verified = False
        socket = row.get("new_socket")
        fresh_socket = _id(socket) and socket not in used_sockets
        if _id(socket):
            used_sockets.add(socket)
        authority = row.get("new_authority")
        fresh_authority = _id(authority) and authority not in used_authorities
        if _id(authority):
            used_authorities.add(authority)
        if reason is not None:
            observed_ns = row.get("receipt_ns")
            if (row["status"] != "refused" or row.get("effect") is not None
                    or row.get("new_socket") is not None or row.get("new_authority") is not None
                    or row["clock"] != spec["clock"] or not _count(observed_ns)
                    or not 0 <= observed_ns - offer["offered_ns"] <= C1_OPERATION_NS):
                issues.append((occurrence, reason))
                dispositions[occurrence] = "outcome_unknown"
            else:
                dispositions[occurrence] = reason
        else:
            dispositions[occurrence] = "outcome_unknown"
            expected_effect = {key: offer[key] for key in ("challenge", "effect_sha256", "generation",
                                                          "peer", "authority_epoch")}
            effect = row.get("effect")
            if (row["status"] != "verified" or effect != expected_effect or not _count(effect["generation"])
                    or row["nonce"] != nonce or type(row["sequence"]) is not int or row["sequence"] != 0
                    or not fresh_socket
                    or not fresh_authority or authority != offer["authority_epoch"]):
                issues.append((occurrence, "unbound_reconnect_effect"))
            elif row["clock"] != spec["clock"] or not _count(row["verified_ns"]) or (
                not 0 <= row["verified_ns"] - offer["offered_ns"] <= C1_OPERATION_NS
            ):
                issues.append((occurrence, "reconnect_effect_outside_horizon"))
            else:
                effect_verified = True
        if (row["clock"] != spec["clock"] or row["retired_socket"] != offer["old_socket"]
                or row["retired_authority"] != offer["old_authority"] or row["old_fd_gone"] is not True
                or not _count(row["retired_ns"]) or not 0 <= row["retired_ns"] - offer["disconnect_ns"] <= C1_DRAIN_NS):
            issues.append((offer["old_socket"], "old_connection_not_retired"))
            dispositions[occurrence] = "outcome_unknown"
        elif effect_verified:
            dispositions[occurrence] = "verified"
            latencies.append((occurrence, row["verified_ns"] - offer["offered_ns"]))
        if dispositions[occurrence] != "reused_nonce":
            active.add(offer["peer"])
    return {"issues": tuple(sorted(issues)), "dispositions": dispositions,
            "latencies": tuple(latencies) if not issues else ()}


def replay_c1_rewind(spec, evidence):
    """Verify checkpoint membership, current authority and a state-dependent command."""
    from engine.custody.archive import _digest, _json

    occurrence = spec["occurrence"]
    old, target = spec["old"], spec["target"]
    for binding in (old, target):
        Ownership(binding["resource"], binding["generation"])
        if not _id(binding["authority_epoch"]):
            raise ValueError("invalid_rewind_authority")
    if target["generation"] <= old["generation"] or target["authority_epoch"] == old["authority_epoch"]:
        raise ValueError("rewind_target_did_not_advance")
    issues = []
    journal = replay_c1_journal(spec["journal"], evidence["journal"])
    issues.extend(journal["issues"])
    checkpoint = evidence["journal"]["checkpoint"]
    members = checkpoint.get("members") if isinstance(checkpoint, dict) else None
    if (spec["checkpoint"]["id"] != spec["journal"]["checkpoint_id"]
            or not isinstance(members, list) or not members
            or spec["checkpoint"]["member_sha256"] != members[-1]
            or evidence["checkpoint"] != spec["checkpoint"]
            or _digest(_json(evidence["restored_state"])) != spec["checkpoint"]["state_sha256"]):
        issues.append((spec["checkpoint"]["id"], "checkpoint_state_or_membership_mismatch"))
    command = evidence["command"]
    if command is None:
        issues.append((occurrence, "missing_current_command_terminal"))
    else:
        binding = command["binding"]
        if (any(binding.get(key) != target[key] for key in ("resource", "generation", "authority_epoch"))
                or not _count(binding.get("generation"))):
            issues.append((command["occurrence"], "stale_generation_command"))
        if (command["occurrence"] != occurrence or command["challenge"] != spec["challenge"]
                or command["effect_sha256"] != spec["effect_sha256"]
                or command["state_sha256"] != spec["checkpoint"]["state_sha256"]):
            issues.append((command["occurrence"], "unbound_rewind_effect"))
    stamps = [spec["checkpoint_offer_ns"], evidence["checkpoint_verified_ns"],
              spec["restore_request_ns"], evidence["restored_ns"],
              command["verified_ns"] if command is not None else None]
    if (evidence["clock"] != spec["clock"] or not all(map(_count, stamps))
            or stamps != sorted(stamps) or stamps[-1] - stamps[0] > C1_OPERATION_NS):
        issues.append((occurrence, "unverified_rewind_order"))
    releases = _c1_index(evidence["retirement"], "authority_epoch", "rewind_retirement")
    for epoch in sorted(releases.keys() - {old["authority_epoch"], target["authority_epoch"]}):
        issues.append((epoch, "unassigned_rewind_retirement"))
    for binding, stopped in ((old, spec["restore_request_ns"]), (target, spec["stop_ns"])):
        release = releases.get(binding["authority_epoch"])
        if (release is None or release["resource"] != binding["resource"]
                or not _count(release["generation"]) or release["generation"] != binding["generation"]
                or not _count(release["retired_ns"]) or not 0 <= release["retired_ns"] - stopped <= C1_DRAIN_NS
                or release["closed_resources"] != binding["owned_resources"]):
            issues.append((binding["resource"], "rewind_retirement_unverified"))
    if _count(stamps[-1]) and stamps[-1] > spec["stop_ns"]:
        issues.append((occurrence, "effect_after_stop"))
    return {"issues": tuple(dict.fromkeys(issues)), "disposition": "outcome_unknown" if issues else "verified",
            "checkpoint_to_effect_ns": None if issues else stamps[-1] - stamps[0],
            "restore_to_effect_ns": None if issues else stamps[-1] - stamps[2]}
