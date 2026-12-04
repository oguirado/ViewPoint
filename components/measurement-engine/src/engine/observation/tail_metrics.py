"""Replay registered tail metrics within a block, arm, lease, stage and extent."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby

from engine.observation.stages import Coordinate, Tick, _opaque, _sealed_observations, _union_times


@dataclass(frozen=True)
class TailGroup:
    block: str
    arm: str
    lease: str
    stage: str
    extent: str

    def __post_init__(self):
        if not _opaque(self.block, self.arm, self.lease, self.stage, self.extent):
            raise ValueError("tail group requires block, arm, lease, stage and extent identities")


@dataclass(frozen=True)
class TailSlot:
    occurrence: str
    worker: str
    segment: str
    sequence: int

    def __post_init__(self):
        if (not _opaque(self.occurrence, self.worker, self.segment)
                or type(self.sequence) is not int or self.sequence < 0):
            raise ValueError("tail slot requires a worker generation, segment and native sequence")


@dataclass(frozen=True)
class TailWindow:
    name: str
    occurrences: tuple[str, ...]


@dataclass(frozen=True)
class WorkerTime:
    worker: str
    start: Tick
    end: Tick
    coordinate: Coordinate

    def __post_init__(self):
        if (not _opaque(self.worker) or not isinstance(self.coordinate, Coordinate)
                or not isinstance(self.start, Tick) or not isinstance(self.end, Tick)):
            raise ValueError("invalid worker-time witness")


@dataclass(frozen=True)
class TailDesign:
    group: TailGroup
    producer: str
    native_schema: str
    start: Tick
    end: Tick
    workers: tuple[str, ...]
    slots: tuple[TailSlot, ...]
    windows: tuple[TailWindow, ...]
    threshold_ns: int | None
    eligible: tuple[tuple[str, Tick, Tick], ...] = ()

    def __post_init__(self):
        if (not isinstance(self.group, TailGroup) or not _opaque(self.producer, self.native_schema)
                or not isinstance(self.start, Tick) or not isinstance(self.end, Tick)
                or self.start.clock != self.end.clock or self.start.ns >= self.end.ns
                or not isinstance(self.workers, tuple) or not self.workers or not _opaque(*self.workers)
                or len(set(self.workers)) != len(self.workers)
                or not isinstance(self.slots, tuple) or not self.slots
                or any(not isinstance(slot, TailSlot) for slot in self.slots)
                or not isinstance(self.windows, tuple) or not self.windows
                or any(not isinstance(window, TailWindow) for window in self.windows)
                or not isinstance(self.eligible, tuple)
                or self.threshold_ns is not None
                and (type(self.threshold_ns) is not int or self.threshold_ns <= 0)):
            raise ValueError("invalid tail design")
        roster = {slot.occurrence: slot for slot in self.slots}
        if (len(roster) != len(self.slots)
                or {slot.worker for slot in self.slots} - set(self.workers)
                or any(len({slot.sequence for slot in episode}) != len(episode)
                       for episode in _visibility_episodes(self.slots))):
            raise ValueError("invalid tail assignment roster")
        names = {window.name for window in self.windows}
        if len(names) != len(self.windows) or any(
                not _opaque(window.name) or not isinstance(window.occurrences, tuple)
                or not window.occurrences
                or len(set(window.occurrences)) != len(window.occurrences)
                or set(window.occurrences) - roster.keys() for window in self.windows):
            raise ValueError("invalid registered tail windows")
        for worker, start, end in self.eligible:
            if (worker not in self.workers or not isinstance(start, Tick)
                    or not isinstance(end, Tick) or start == end or _span(start, end, self)):
                raise ValueError("invalid registered worker-time interval")
        expected = set(self.eligible)
        if (len(expected) != len(self.eligible) or self.threshold_ns is not None
                and {worker for worker, _, _ in expected} != set(self.workers)):
            raise ValueError("duration tails require a complete eligible worker-time roster")


@dataclass(frozen=True)
class TailEvent:
    group: TailGroup
    producer: str
    occurrence: str
    worker: str | None
    segment: str | None
    sequence: int | None
    coordinate: Coordinate
    start: Tick | None = None
    end: Tick | None = None
    missed_visible: bool | None = None

    def __post_init__(self):
        if (not isinstance(self.group, TailGroup) or not _opaque(self.producer, self.occurrence)
                or not isinstance(self.coordinate, Coordinate)
                or any(name is not None and not _opaque(name) for name in (self.worker, self.segment))
                or self.sequence is not None and (type(self.sequence) is not int or self.sequence < 0)
                or any(tick is not None and not isinstance(tick, Tick) for tick in (self.start, self.end))
                or self.missed_visible is not None and type(self.missed_visible) is not bool):
            raise ValueError("invalid tail event")


@dataclass(frozen=True)
class RunWitness:
    occurrences: tuple[str, ...]
    coordinates: tuple[Coordinate, ...]
    elapsed_ns: int | None


@dataclass(frozen=True)
class WindowWitness:
    name: str
    coordinates: tuple[Coordinate, ...]


@dataclass(frozen=True)
class TailMetrics:
    group: TailGroup
    status: str
    issues: tuple[tuple[str, str], ...]
    assigned: int
    observed: int
    observed_exceedances: int
    frequency: Fraction | None
    normalized_excess: Fraction | None
    longest_run: int | None
    runs: tuple[RunWitness, ...]
    concentration: Fraction | None
    windows: tuple[WindowWitness, ...]
    occupied_ns: int | None
    eligible_ns: int | None
    occupancy: Fraction | None
    worker_time_coordinates: tuple[Coordinate, ...]


def _span(start, end, design):
    if start is None or end is None:
        return "timestamp_missing"
    if (start.clock, end.clock) != (design.start.clock, design.start.clock):
        return "clock_mismatch"
    if not design.start.ns <= start.ns <= end.ns <= design.end.ns:
        return "span_outside_registered_window_or_reversed"
    return None


def _visibility_episodes(slots):
    workers = defaultdict(list)
    for slot in slots:
        workers[slot.worker].append(slot)
    for stream in workers.values():
        for _, episode in groupby(stream, key=lambda slot: slot.segment):
            yield tuple(episode)


def _runs(design, events, exceeded):
    issues, witnesses, longest = [], [], 0
    prior_starts = {}
    for episode in _visibility_episodes(design.slots):
        if any(b.sequence != a.sequence + 1 for a, b in zip(episode, episode[1:])):
            issues.append((episode[0].occurrence, "registered_worker_sequence_gap"))
            continue
        streak = []
        worker = episode[0].worker
        prior_start = prior_starts.get(worker)
        for slot in episode:
            row = events.get(slot.occurrence)
            if row is None or (row.worker, row.segment, row.sequence) != (
                    slot.worker, slot.segment, slot.sequence):
                issues.append((slot.occurrence, "worker_sequence_missing_or_mismatch"))
            elif row.start is not None and row.start.clock == design.start.clock:
                if prior_start is not None and row.start.ns < prior_start:
                    issues.append((slot.occurrence, "worker_sequence_time_reversed"))
                prior_start = row.start.ns
            if exceeded.get(slot.occurrence):
                streak.append(row)
            else:
                longest = _keep_run(streak, witnesses, longest, design)
                streak = []
        longest = _keep_run(streak, witnesses, longest, design)
        prior_starts[worker] = prior_start
    return (None, (), issues) if issues else (longest, tuple(witnesses), ())


def _keep_run(rows, witnesses, longest, design):
    size = len(rows)
    if not size or size < longest:
        return longest
    if size > longest:
        witnesses.clear()
    elapsed = None
    if all(_span(row.start, row.end, design) is None for row in rows):
        spans = [(row.start.ns, row.end.ns, False) for row in rows]
        envelope = max(end for _, end, _ in spans) - min(start for start, _, _ in spans)
        if _union_times(spans)[0] == envelope:
            elapsed = envelope
    witnesses.append(RunWitness(tuple(row.occurrence for row in rows),
                                tuple(row.coordinate for row in rows), elapsed))
    return size


def _occupancy(design, events, worker_time, *, spans_complete):
    available = defaultdict(list)
    issues = []
    coordinates = []
    expected = set(design.eligible)
    seen = set()
    seen_rows = set()
    for witness in worker_time:
        issue = _span(witness.start, witness.end, design)
        member = (witness.worker, witness.start, witness.end)
        key = witness.coordinate.row_key
        if issue or member not in expected or member in seen or key in seen_rows:
            issues.append((witness.worker, issue or "unexpected_or_duplicate_worker_time"))
            continue
        seen.add(member)
        seen_rows.add(key)
        coordinates.append(witness.coordinate)
        available[witness.worker].append((witness.start.ns, witness.end.ns, False))
    for worker, start, end in design.eligible:
        if (worker, start, end) not in seen:
            issues.append((worker, "eligible_worker_time_missing"))

    eligible, occupied = 0, 0
    intervals = defaultdict(list)
    for slot in design.slots:
        row = events.get(slot.occurrence)
        if row is not None and row.worker == slot.worker and _span(row.start, row.end, design) is None:
            intervals[slot.worker].append((row.start.ns, row.end.ns, False))
        else:
            spans_complete = False
    for worker in design.workers:
        windows = available[worker]
        total, overlap, _ = _union_times(windows)
        if not total or overlap:
            issues.append((worker, "worker_time_missing_or_overlapping"))
            continue
        eligible += total
        observed = intervals[worker]
        if _union_times((*windows, *observed))[0] != total or any(
                start == end and not any(left <= start <= right for left, right, _ in windows)
                for start, end, _ in observed):
            issues.append((worker, "occupied_span_outside_worker_time"))
        occupied += _union_times(observed)[0]
    if issues:
        return None, None, None, tuple(coordinates), issues
    if not spans_complete:
        return None, eligible, None, tuple(coordinates), ()
    return occupied, eligible, Fraction(occupied, eligible), tuple(coordinates), ()


def _measurements(design, rows, issues):
    values, events = {}, {}
    for slot in design.slots:
        row = rows.get(slot.occurrence)
        if row is None:
            issues.append((slot.occurrence, "tail_occurrence_missing"))
            continue
        events[slot.occurrence] = row
        if row.worker != slot.worker:
            issues.append((slot.occurrence, "worker_generation_missing_or_mismatch"))
            continue
        if design.threshold_ns is not None or row.start is not None or row.end is not None:
            issue = _span(row.start, row.end, design)
            if issue is not None:
                issues.append((slot.occurrence, issue))
                continue
        if design.threshold_ns is None:
            if row.missed_visible is None:
                issues.append((slot.occurrence, "visibility_outcome_missing"))
            else:
                values[slot.occurrence] = int(row.missed_visible)
        else:
            values[slot.occurrence] = max(0, row.end.ns - row.start.ns - design.threshold_ns)
    return values, events


def _window_peaks(design, values, events):
    scale = design.threshold_ns if design.threshold_ns is not None else 1
    scores = tuple((Fraction(sum(values[key] for key in window.occurrences),
                             len(window.occurrences) * scale), window) for window in design.windows)
    maximum = max(score for score, _ in scores)
    witnesses = tuple(WindowWitness(window.name, tuple(events[key].coordinate
                                                       for key in window.occurrences))
                      for score, window in scores if score == maximum)
    return maximum, witnesses


def reduce_tail(design: TailDesign, events, worker_time=(), *, cut_issues=()) -> TailMetrics:
    """Reduce against an independently held roster, on the registered common clock.

    Each contiguous visibility episode restarts a worker run. Boolean windows
    measure the fraction missed. Duration windows measure threshold-normalized excess.
    """
    roster = {slot.occurrence for slot in design.slots}
    rows, invalid = {}, set()
    issues = list(cut_issues)
    for row in events:
        if (row.occurrence not in roster or row.group != design.group
                or row.producer != design.producer):
            issues.append((row.occurrence, "unassigned_or_unbound_tail_event"))
        elif row.occurrence in rows:
            issues.append((row.occurrence, "duplicate_tail_occurrence"))
            invalid.add(row.occurrence)
        else:
            rows[row.occurrence] = row
    by_coordinate = defaultdict(list)
    for occurrence, row in rows.items():
        by_coordinate[row.coordinate.row_key].append(occurrence)
    for aliases in by_coordinate.values():
        if len(aliases) > 1:
            invalid.update(aliases)
            issues.extend((occurrence, "duplicate_tail_coordinate") for occurrence in aliases)
    values, witnessed = _measurements(design, {key: row for key, row in rows.items()
                                               if key not in invalid}, issues)
    assigned, observed = len(roster), len(values)
    exceedances = sum(value > 0 for value in values.values())
    supported = observed == assigned and not cut_issues and not invalid and all(
        reason != "unassigned_or_unbound_tail_event" for _, reason in issues)
    frequency = Fraction(exceedances, assigned) if supported else None
    threshold = design.threshold_ns
    excess = Fraction(sum(values.values()), assigned * threshold) if supported and threshold else None
    longest, runs, sequence_issues = _runs(design, witnessed, values)
    issues.extend(sequence_issues)
    if not supported:
        longest, runs = None, ()
    concentration, windows = _window_peaks(design, values, witnessed) if supported else (None, ())
    occupied = eligible = occupancy = None
    worker_coordinates = ()
    if threshold is not None:
        occupied, eligible, occupancy, worker_coordinates, occupancy_issues = _occupancy(
            design, witnessed, worker_time, spans_complete=supported)
        issues.extend(occupancy_issues)
    return TailMetrics(design.group, "INCOMPLETE" if issues else "COMPLETE", tuple(issues),
                       assigned, observed, exceedances, frequency, excess, longest, runs,
                       concentration, windows, occupied, eligible, occupancy, worker_coordinates)


def replay_tail_sealed(archive, cut_id, *, design: TailDesign, decode, worker_time=(),
                       collector_overflow=False):
    """Bind the owner adapter and native evidence to closed custody coordinates."""
    events, issues = _sealed_observations(archive, cut_id, design.producer, design.native_schema,
                                          decode, TailEvent, collector_overflow)
    return reduce_tail(design, events, worker_time, cut_issues=issues)
