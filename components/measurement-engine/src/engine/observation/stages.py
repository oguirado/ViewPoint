"""Offline observation replay from owner-approved boundary and oracle receipts.

Timestamps are monotonic nanoseconds. Stages are elapsed intervals between
milestones. Only independently verified, timed attempts enter verified latency
quantiles. The schedule supplies the denominator, including when a cut is lost.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
import re
from typing import Callable

from engine.custody.archive import Archive, ArchiveError


class Path(str, Enum):
    PROTECTED = "protected"
    RENDER = "render"
    POOL = "pool"


class Outcome(str, Enum):
    COMPLETED = "completed"
    MISSED = "missed"
    TIMEOUT = "timeout"
    ABSTAINED = "abstained"
    FAILED = "failed"


class Capture(str, Enum):
    EXACT = "exact"
    SAMPLED = "sampled"
    UNAVAILABLE = "unavailable"


_STAGES = {
    Path.PROTECTED: ("sentinel", "identity_checked", "captured", "decoded",
                     "published", "released"),
    Path.RENDER: ("start", "scene_loaded", "rendered", "denoised", "toned", "verified"),
    Path.POOL: ("requested", "granted", "verified", "engine_stopped", "released"),
}
_QUESTION_STAGES = {
    (Path.RENDER, "Q-3D-4"): ("start", "generated", "exported", "validated",
                             "repaired", "verified"),
    (Path.RENDER, "Q-3D-5"): ("start", "scene_loaded", "topology_uv", "bake_orm",
                             "glb_export", "reimport", "verified"),
    (Path.RENDER, "Q-3D-8"): ("start", "reference_rendered", "reference_compared", "verified"),
    (Path.POOL, "Q-TOOLS-2"): ("requested", "state_capture", "pixels", "crop", "granted",
                                "model", "render_diff", "verified", "engine_stopped", "released"),
}
_DIRECT_POOL_STAGES = ("requested", "state_capture", "verified")
_OWNED_STAGES = {
    Path.PROTECTED: ("sentinel", "published", "released"),
    Path.RENDER: ("start", "verified"),
    Path.POOL: _STAGES[Path.POOL],
}
_ENDPOINTS = {
    Path.PROTECTED: (("sentinel", "published"), ("sentinel", "released")),
    Path.POOL: (("requested", "verified"), ("granted", "released")),
}
_COUNTERS = {
    Path.PROTECTED: ("cdp_calls", "decoded_bytes", "dropped_records"),
    Path.RENDER: ("peak_ram_bytes", "transient_bytes", "reference_bytes", "cpu_ns", "gpu_ns"),
    Path.POOL: ("gpu_mib", "mem_available_bytes", "copied_bytes", "cpu_ns", "gpu_ns",
                "dropped_records"),
}
_QUALITY = ("noise_ppm", "flicker_ppm", "detail_error_ppm")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,255}")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")


def _digest(value):
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def _opaque(*values):
    return all(isinstance(value, str) and _TOKEN.fullmatch(value) for value in values)


def _name(value):
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def _nonnegative(value):
    return type(value) is int and value >= 0


def _pairs(rows, check_value):
    return isinstance(rows, tuple) and all(
        isinstance(row, tuple) and len(row) == 2 and _name(row[0]) and check_value(row[1])
        for row in rows
    )


@dataclass(frozen=True)
class Coordinate:
    digest: str
    line: int
    cut_id: str | None = None

    def __post_init__(self):
        if not _digest(self.digest) or type(self.line) is not int or self.line < 1:
            raise ValueError("invalid evidence coordinate")
        if self.cut_id is not None and not _digest(self.cut_id):
            raise ValueError("invalid cut identity")

    @property
    def row_key(self):
        return self.digest, self.line


@dataclass(frozen=True)
class Tick:
    clock: str
    ns: int

    def __post_init__(self):
        if not _opaque(self.clock) or not _nonnegative(self.ns):
            raise ValueError("invalid monotonic tick")


@dataclass(frozen=True)
class Duration:
    ns: int | None
    uncertainty_ns: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Calibration:
    """Translate a source tick to target by adding offset_ns within the window."""

    source: str
    target: str
    first_ns: int
    last_ns: int
    offset_ns: int
    uncertainty_ns: int
    coordinate: Coordinate

    def __post_init__(self):
        if (not _opaque(self.source, self.target) or self.source == self.target
                or not isinstance(self.coordinate, Coordinate)
                or any(type(v) is not int for v in (
                    self.first_ns, self.last_ns, self.offset_ns, self.uncertainty_ns))
                or not 0 <= self.first_ns <= self.last_ns or self.uncertainty_ns < 0):
            raise ValueError("invalid clock calibration")


def duration(start: Tick | None, end: Tick | None,
             calibrations: tuple[Calibration, ...] = ()) -> Duration:
    if start is None or end is None:
        return Duration(None, reason="boundary_missing")
    elapsed = end.ns - start.ns
    uncertainty = 0
    if start.clock != end.clock:
        candidates = []
        for link in calibrations:
            if ((link.source, link.target) == (start.clock, end.clock)
                    and link.first_ns <= start.ns <= link.last_ns):
                candidates.append((elapsed - link.offset_ns, link.uncertainty_ns))
            if ((link.source, link.target) == (end.clock, start.clock)
                    and link.first_ns <= end.ns <= link.last_ns):
                candidates.append((elapsed + link.offset_ns, link.uncertainty_ns))
        if len(candidates) != 1:
            return Duration(None, reason="clock_calibration_missing_or_ambiguous")
        elapsed, uncertainty = candidates[0]
        if uncertainty and abs(elapsed) <= uncertainty:
            return Duration(None, uncertainty, "clock_uncertainty")
    if elapsed < 0:
        return Duration(None, uncertainty, "reversed_boundaries")
    return Duration(elapsed, uncertainty)


@dataclass(frozen=True)
class Profile:
    id: str
    path: Path
    owner: str
    producer: str
    oracle_issuer: str
    timer_issuer: str
    stages: tuple[str, ...] | None = None
    counter_names: tuple[str, ...] | None = None
    requires_pool_lease: bool = True
    observer: str | None = None
    offer_issuer: str | None = None

    def __post_init__(self):
        if (not isinstance(self.path, Path)
                or not _opaque(self.id, self.owner, self.producer,
                               self.oracle_issuer, self.timer_issuer)
                or self.producer in (self.oracle_issuer, self.timer_issuer)):
            raise ValueError("profile requires independent oracle and timer bindings")
        if (type(self.requires_pool_lease) is not bool
                or (self.path is not Path.POOL and not self.requires_pool_lease)):
            raise ValueError("lease policy belongs to pool profiles")
        if self.stages is not None:
            required = (_OWNED_STAGES[self.path] if self.requires_pool_lease
                        else ("requested", "verified"))
            if (not isinstance(self.stages, tuple)
                    or any(not _name(name) for name in self.stages)
                    or len(set(self.stages)) != len(self.stages)
                    or "timeout" in self.stages
                    or tuple(name for name in self.stages if name in required) != required):
                raise ValueError("profile stages must preserve ordered owner milestones")
        if self.counter_names is not None and (
            not isinstance(self.counter_names, tuple)
            or any(not _name(name) for name in self.counter_names)
            or len(set(self.counter_names)) != len(self.counter_names)
        ):
            raise ValueError("invalid profile counter allowlist")
        if (self.observer is not None and not _opaque(self.observer)
                or self.offer_issuer is not None
                and (not _opaque(self.offer_issuer) or self.offer_issuer == self.producer)):
            raise ValueError("invalid observer or independent offer binding")


@dataclass(frozen=True)
class Freshness:
    generation: str
    after_occurrence: int


@dataclass(frozen=True)
class Frame:
    generation: str
    occurrence: int
    digest: str

    def __post_init__(self):
        if not _opaque(self.generation) or not _nonnegative(self.occurrence) or not _digest(self.digest):
            raise ValueError("invalid frame")


@dataclass(frozen=True)
class Render:
    scene_digest: str
    view: str
    seed: int
    device: str
    width: int
    height: int
    preset: str

    def __post_init__(self):
        if (not _digest(self.scene_digest) or not _opaque(self.view, self.device, self.preset)
                or type(self.seed) is not int
                or any(not _nonnegative(size) or not size for size in (self.width, self.height))):
            raise ValueError("invalid render identity")


@dataclass(frozen=True)
class ScheduledOffer:
    issuer: str
    attempt: str
    slot: str
    at: Tick
    coordinate: Coordinate

    def __post_init__(self):
        if (not _opaque(self.issuer, self.attempt, self.slot) or not isinstance(self.at, Tick)
                or not isinstance(self.coordinate, Coordinate)):
            raise ValueError("invalid scheduled offer")


@dataclass(frozen=True)
class Assignment:
    attempt: str
    profile: Profile
    freshness: Freshness | None = None
    render: Render | None = None
    offer: ScheduledOffer | None = None

    def __post_init__(self):
        if not _opaque(self.attempt) or not isinstance(self.profile, Profile):
            raise ValueError("attempt identity required")
        if self.profile.path is Path.PROTECTED and self.freshness is None:
            raise ValueError("protected observation requires a freshness anchor")
        if (self.freshness is not None
                and (not isinstance(self.freshness, Freshness)
                     or not _opaque(self.freshness.generation)
                     or not _nonnegative(self.freshness.after_occurrence))):
            raise ValueError("invalid freshness anchor")
        if (self.profile.path is Path.RENDER) != (self.render is not None):
            raise ValueError("render identity must match the assigned path")
        if self.render is not None and not isinstance(self.render, Render):
            raise ValueError("invalid pinned render identity")
        if self.offer is not None and (not isinstance(self.offer, ScheduledOffer)
                                       or self.profile.offer_issuer is None):
            raise ValueError("invalid offer witness")


@dataclass(frozen=True)
class Oracle:
    issuer: str
    attempt: str
    artifact_digest: str
    accepted: bool
    coordinate: Coordinate
    frame: Frame | None = None
    noise_ppm: int | None = None
    flicker_ppm: int | None = None
    detail_error_ppm: int | None = None
    verified_at: Tick | None = None

    def __post_init__(self):
        if (not _opaque(self.issuer, self.attempt) or not _digest(self.artifact_digest)
                or type(self.accepted) is not bool or not isinstance(self.coordinate, Coordinate)
                or (self.frame is not None and not isinstance(self.frame, Frame))
                or (self.verified_at is not None and not isinstance(self.verified_at, Tick))
                or any(value is not None and not _nonnegative(value)
                       for value in (getattr(self, name) for name in _QUALITY))):
            raise ValueError("invalid oracle evidence")


@dataclass(frozen=True)
class OuterWitness:
    issuer: str
    attempt: str
    start: Tick
    end: Tick
    artifact_digest: str
    coordinate: Coordinate

    def __post_init__(self):
        if (not _opaque(self.issuer, self.attempt) or not _digest(self.artifact_digest)
                or not isinstance(self.start, Tick) or not isinstance(self.end, Tick)
                or not isinstance(self.coordinate, Coordinate)):
            raise ValueError("invalid outer witness")


@dataclass(frozen=True)
class Delivery:
    issuer: str
    attempt: str
    artifact_digest: str
    dispatched_at: Tick
    arrived_at: Tick
    coordinate: Coordinate

    def __post_init__(self):
        if (not _opaque(self.issuer, self.attempt) or not _digest(self.artifact_digest)
                or not isinstance(self.dispatched_at, Tick) or not isinstance(self.arrived_at, Tick)
                or not isinstance(self.coordinate, Coordinate)):
            raise ValueError("invalid delivery witness")


@dataclass(frozen=True)
class Grant:
    # Projected grant reference and process-generation key from approved
    # evidence. The private lease ID is never part of this interface.
    reference: str
    owner: str
    process_generation: str

    def __post_init__(self):
        if not _opaque(self.reference, self.owner, self.process_generation):
            raise ValueError("invalid grant binding")


@dataclass(frozen=True)
class Lease:
    grant: Grant
    release: Grant | None
    expires: Tick

    def __post_init__(self):
        if (not isinstance(self.grant, Grant) or not isinstance(self.expires, Tick)
                or (self.release is not None and not isinstance(self.release, Grant))):
            raise ValueError("invalid lease evidence")


@dataclass(frozen=True)
class Span:
    name: str
    start: Tick
    end: Tick
    parent: str | None = None
    queue: bool = False

    def __post_init__(self):
        if (not _name(self.name) or (self.parent is not None and not _name(self.parent))
                or not isinstance(self.start, Tick) or not isinstance(self.end, Tick)
                or type(self.queue) is not bool):
            raise ValueError("invalid observation span")


@dataclass(frozen=True)
class Receipt:
    attempt: str
    profile_id: str
    producer: str
    owner: str
    outcome: Outcome
    coordinate: Coordinate
    capture: Capture
    boundaries: tuple[tuple[str, Tick], ...] = ()
    artifact_digest: str | None = None
    oracle: Oracle | None = None
    outer: OuterWitness | None = None
    frame: Frame | None = None
    render: Render | None = None
    lease: Lease | None = None
    # Mandatory owner milestones for owned close, even with optional capture
    # off. For the pool, grant and engine stop are also mandatory.
    owned_boundaries: tuple[tuple[str, Tick], ...] = ()
    counters: tuple[tuple[str, int], ...] = ()
    spans: tuple[Span, ...] = ()
    refusal_reason: str | None = None
    delivery: Delivery | None = None

    def __post_init__(self):
        if (not _opaque(self.attempt, self.profile_id, self.producer, self.owner)
                or not isinstance(self.outcome, Outcome) or not isinstance(self.capture, Capture)
                or not isinstance(self.coordinate, Coordinate)
                or (self.artifact_digest is not None and not _digest(self.artifact_digest))
                or (self.refusal_reason is not None and (
                    self.outcome is Outcome.COMPLETED or not _opaque(self.refusal_reason)
                ))
                or not _pairs(self.boundaries, lambda value: isinstance(value, Tick))
                or not _pairs(self.owned_boundaries, lambda value: isinstance(value, Tick))
                or not _pairs(self.counters, lambda value: type(value) is int)
                or not isinstance(self.spans, tuple)
                or any(not isinstance(span, Span) for span in self.spans)
                or any(value is not None and not isinstance(value, kind) for value, kind in (
                    (self.oracle, Oracle), (self.outer, OuterWitness), (self.frame, Frame),
                    (self.render, Render), (self.lease, Lease), (self.delivery, Delivery),
                ))):
            raise ValueError("invalid observation receipt")


@dataclass(frozen=True)
class SpanTiming:
    name: str
    inclusive: Duration
    exclusive_ns: int | None
    overlap_ns: int | None
    queue_ns: int | None


@dataclass(frozen=True)
class AttemptResult:
    assignment: Assignment
    outcome: Outcome | None
    verified: bool
    reasons: tuple[str, ...]
    outer: Duration
    stages: tuple[tuple[str, Duration], ...]
    capture: Capture
    counters: tuple[tuple[str, int | None], ...]
    quality: tuple[tuple[str, int | None], ...]
    parents: tuple[Coordinate, ...]
    nested: tuple[SpanTiming, ...] = ()
    offered_response: Duration | None = None
    delivery: Delivery | None = None
    verified_at: Tick | None = None
    attempt_witnesses: tuple[Coordinate, ...] = ()


@dataclass(frozen=True)
class Replay:
    attempts: tuple[AttemptResult, ...]
    unassigned: tuple[tuple[str, Coordinate], ...]
    cut_issues: tuple[tuple[str, str], ...] = ()


def _points(rows, allowed):
    points = dict(rows)
    if (len(points) != len(rows) or points.keys() - set(allowed)
            or any(not isinstance(tick, Tick) for tick in points.values())):
        return None
    return points


def _stages(profile):
    if profile.stages is not None:
        return profile.stages
    if not profile.requires_pool_lease:
        return _DIRECT_POOL_STAGES
    return _QUESTION_STAGES.get((profile.path, profile.id), _STAGES[profile.path])


def _intervals(profile):
    stages = _stages(profile)
    endpoints = ((start, end) for start, end in _ENDPOINTS.get(profile.path, ())
                 if start in stages and end in stages)
    return tuple(dict.fromkeys((*zip(stages, stages[1:]), *endpoints)))


def _counter_names(profile):
    return _COUNTERS[profile.path] if profile.counter_names is None else profile.counter_names


def _union_times(intervals):
    """Time covered by any child, overlapping children, and queue children."""
    events = []
    for start, end, queue in intervals:
        if start != end:
            events.extend(((start, 1, int(queue)), (end, -1, -int(queue))))
    covered = overlap = queued = active = waiting = previous = 0
    for ns, change, queue_change in sorted(events):
        elapsed = ns - previous
        if active:
            covered += elapsed
        if active > 1:
            overlap += elapsed
        if waiting:
            queued += elapsed
        active += change
        waiting += queue_change
        previous = ns
    return covered, overlap, queued


def _nested_timings(spans, links, reasons, outer_start, outer):
    if len({span.name for span in spans}) != len(spans):
        reasons.append("duplicate_nested_spans")
        return ()
    children = defaultdict(list)
    for span in spans:
        children[span.parent].append(span)

    # Traverse from roots so cycles and orphaned spans cannot enter coverage.
    pending = [(root, outer_start, outer) for root in children[None]]
    inclusive = {}
    intervals = defaultdict(list)
    incomplete = set()
    while pending:
        span, parent_start, parent_elapsed = pending.pop()
        elapsed = duration(span.start, span.end, links)
        start = duration(parent_start, span.start, links)
        end = duration(parent_start, span.end, links)
        if (None in (start.ns, end.ns, elapsed.ns, parent_elapsed.ns)
                or start.uncertainty_ns or end.uncertainty_ns
                or elapsed.uncertainty_ns or parent_elapsed.uncertainty_ns
                or end.ns > parent_elapsed.ns or end.ns - start.ns != elapsed.ns):
            incomplete.add(span.parent)
            elapsed = Duration(None, reason="nested_span_containment_unproven")
        elif span.parent is not None:
            intervals[span.parent].append((start.ns, end.ns, span.queue))
        if elapsed.reason:
            reasons.append(elapsed.reason)
        inclusive[span.name] = elapsed
        pending.extend((child, span.start, elapsed) for child in children[span.name])

    if len(inclusive) != len(spans):
        reasons.append("nested_span_parent_unbound_or_cyclic")
    timings = []
    for span in spans:
        elapsed = inclusive.get(span.name, Duration(None, reason="nested_span_parent_unbound_or_cyclic"))
        if elapsed.ns is None or elapsed.uncertainty_ns or span.name in incomplete:
            timings.append(SpanTiming(span.name, elapsed, None, None, None))
        else:
            covered, overlap, queued = _union_times(intervals[span.name])
            timings.append(SpanTiming(span.name, elapsed, elapsed.ns - covered, overlap,
                                      elapsed.ns if span.queue else queued))
    return tuple(timings)


def _missing(assignment, reason, parents=()):
    offered = None
    reasons = (reason,)
    if assignment.profile.offer_issuer is not None:
        issue = "external_offer_missing" if assignment.offer is None else reason
        offered = Duration(None, reason=issue)
        if issue != reason:
            reasons += (issue,)
        if assignment.offer is not None:
            parents = tuple(dict.fromkeys((*parents, assignment.offer.coordinate)))
    return AttemptResult(assignment, None, False, reasons, Duration(None, reason=reason),
                         (), Capture.UNAVAILABLE,
                         tuple((name, None) for name in _counter_names(assignment.profile)),
                         (), parents, offered_response=offered)


def _offered_response(assignment, receipt, verified, points, outer_bound):
    profile, offer = assignment.profile, assignment.offer
    if offer is None:
        return Duration(None, reason="external_offer_missing")
    if (offer.issuer, offer.attempt) != (profile.offer_issuer, assignment.attempt):
        return Duration(None, reason="external_offer_mismatch")
    delivery, oracle = receipt.delivery, receipt.oracle
    if delivery is None:
        return Duration(None, reason="delivery_witness_missing")
    if (delivery.issuer, delivery.attempt, delivery.artifact_digest) != (
            profile.timer_issuer, assignment.attempt, receipt.artifact_digest):
        return Duration(None, reason="delivery_witness_mismatch")
    if not verified or not _oracle_bound(assignment, receipt) or oracle.verified_at is None:
        return Duration(None, reason="verification_tick_missing_or_unbound")
    ticks = (offer.at, delivery.dispatched_at, delivery.arrived_at, oracle.verified_at)
    execution = tuple(points.values())
    outer = receipt.outer
    outer_ticks = (outer.start, outer.end) if outer is not None else ()
    if any(tick.clock != offer.at.clock for tick in (*ticks, *execution, *outer_ticks)):
        return Duration(None, reason="offered_response_clock_mismatch")
    completion = points.get("published" if profile.path is Path.PROTECTED else "verified")
    if completion is None:
        return Duration(None, reason="offered_completion_missing")
    starts = (*execution, outer.start) if outer is not None else execution
    if (any(tick.ns < delivery.dispatched_at.ns for tick in starts)
            or completion.ns > delivery.arrived_at.ns
            or (outer is not None and outer.end.ns < outer.start.ns)):
        return Duration(None, reason="offered_response_order_invalid")
    if any(start.ns > end.ns for start, end in zip(ticks, ticks[1:])):
        return Duration(None, reason="offered_response_order_invalid")
    if _stages(profile)[0] not in points and not outer_bound:
        return Duration(None, reason="offered_start_missing")
    return duration(offer.at, oracle.verified_at)


def _replay_attempt(assignment, receipt, links, collector_overflow):
    profile = assignment.profile
    if (receipt.profile_id, receipt.producer, receipt.owner) != (
            profile.id, profile.producer, profile.owner):
        return _missing(assignment, "owner_or_profile_mismatch", (receipt.coordinate,))
    reasons = []
    parents = [receipt.coordinate]
    stages = _stages(profile)
    allowed = (*stages, *_OWNED_STAGES[Path.POOL], "timeout") if profile.path is Path.POOL else stages
    captured = _points(receipt.boundaries, allowed)
    owned = _points(receipt.owned_boundaries, allowed)
    if owned is None:
        reasons.append("invalid_owned_boundaries")
        owned = {}
    if captured is None or any(name in owned and tick != owned[name]
                               for name, tick in (captured or {}).items()):
        reasons.append("invalid_captured_boundaries")
        captured = {}
    capture = Capture.UNAVAILABLE if reasons or collector_overflow else receipt.capture
    points = owned | (captured if capture is not Capture.UNAVAILABLE else {})
    if (capture is Capture.EXACT and receipt.outcome is Outcome.COMPLETED
            and set(stages) - points.keys()):
        capture = Capture.SAMPLED
        reasons.append("incomplete_exact_boundaries")
    timings = [(f"{start}_to_{end}", duration(points.get(start), points.get(end), links))
               for start, end in _intervals(profile)]
    order = []
    for milestones in (points, owned):
        present = [milestones[name] for name in stages if name in milestones]
        order.extend(duration(start, end, links) for start, end in zip(present, present[1:]))
    if receipt.outcome is Outcome.TIMEOUT and profile.path is Path.POOL:
        timings.append(("request_to_timeout",
                        duration(owned.get("requested"), owned.get("timeout"), links)))
    order.extend(span for _, span in timings)
    for timing in order:
        if timing.reason not in (None, "boundary_missing"):
            reasons.append(timing.reason)

    outer = Duration(None, reason="independent_timer_missing")
    if receipt.outer is not None:
        witness = receipt.outer
        parents.append(witness.coordinate)
        if ((witness.issuer, witness.attempt, witness.artifact_digest)
                == (profile.timer_issuer, assignment.attempt, receipt.artifact_digest)
                and _digest(witness.artifact_digest)):
            outer = duration(witness.start, witness.end, links)
            if outer.ns is not None:
                for name, tick in points.items():
                    bounds = (duration(witness.start, tick, links), duration(tick, witness.end, links))
                    if any(bound.reason == "reversed_boundaries"
                           or (name in owned and bound.ns is None) for bound in bounds):
                        outer = Duration(None, reason="independent_timer_does_not_cover_boundaries")
                        break
        else:
            outer = Duration(None, reason="independent_timer_mismatch")
    if outer.reason is not None:
        reasons.append(outer.reason)

    oracle = receipt.oracle
    failures = []
    if oracle is not None:
        parents.append(oracle.coordinate)
    if receipt.outcome is Outcome.COMPLETED:
        _verify_outcome(assignment, receipt, owned, outer, links, failures)
        if "invalid_owned_boundaries" in reasons:
            failures.append("owned_evidence_invalid")
        if any(span.reason == "reversed_boundaries" for span in order):
            failures.append("boundary_order_invalid")
    else:
        failures.append(receipt.outcome.value)
        if receipt.refusal_reason is not None:
            reasons.append(receipt.refusal_reason)
    _verify_settlement(assignment, receipt, owned, links, failures)
    reasons.extend(failures)
    if capture is Capture.UNAVAILABLE:
        reasons.append("optional_stages_unavailable")

    # Optional stage loss and timer uncertainty do not erase a separately
    # verified outcome. They remain explicit gaps in latency coverage.
    verified = not failures
    counter_names = _counter_names(profile)
    counters = dict(receipt.counters)
    if (capture is Capture.UNAVAILABLE or len(counters) != len(receipt.counters)
            or counters.keys() - set(counter_names)):
        counters = {}
    normalized_counters = tuple(
        (name, value if _nonnegative(value) else None)
        for name in counter_names for value in (counters.get(name),)
    )
    quality = ()
    if (profile.path is Path.RENDER and receipt.render == assignment.render
            and _oracle_bound(assignment, receipt)):
        quality = tuple((name, getattr(oracle, name)) for name in _QUALITY)
    spans = receipt.spans if capture is not Capture.UNAVAILABLE else ()
    nested = _nested_timings(spans, links, reasons, receipt.outer.start if receipt.outer else None, outer)
    clocks = {tick.clock for tick in points.values()}
    clocks.update(tick.clock for span in spans for tick in (span.start, span.end))
    if receipt.outer is not None:
        clocks.update((receipt.outer.start.clock, receipt.outer.end.clock))
    if receipt.lease is not None:
        clocks.add(receipt.lease.expires.clock)
    parents.extend(link.coordinate for link in links
                   if link.source in clocks and link.target in clocks)
    offered = delivery = verified_at = None
    witnesses = ()
    if profile.offer_issuer is not None:
        offered = _offered_response(assignment, receipt, verified, points, outer.ns is not None)
        # A calibration link may support several attempts. These witnesses are per attempt.
        witnesses = tuple(witness.coordinate for witness in
                          (receipt, oracle, receipt.outer, receipt.delivery)
                          if witness is not None)
        if assignment.offer is not None:
            parents.append(assignment.offer.coordinate)
        if receipt.delivery is not None:
            parents.append(receipt.delivery.coordinate)
        if offered.reason:
            reasons.append(offered.reason)
        else:
            delivery, verified_at = receipt.delivery, oracle.verified_at
    return AttemptResult(assignment, receipt.outcome, verified, tuple(dict.fromkeys(reasons)),
                         outer, tuple(timings), capture, normalized_counters, quality,
                         tuple(dict.fromkeys(parents)), nested, offered, delivery, verified_at,
                         witnesses)


def _oracle_bound(assignment, receipt):
    oracle = receipt.oracle
    return (oracle is not None and _digest(receipt.artifact_digest)
            and (oracle.issuer, oracle.attempt, oracle.artifact_digest, oracle.frame)
            == (assignment.profile.oracle_issuer, assignment.attempt,
                receipt.artifact_digest, receipt.frame))


def _verify_outcome(assignment, receipt, owned, outer, links, reasons):
    path = assignment.profile.path
    if not _oracle_bound(assignment, receipt):
        reasons.append("independent_oracle_missing_or_mismatched")
    elif receipt.oracle.accepted is not True:
        reasons.append("quality_rejected" if path is Path.RENDER else "oracle_rejected")

    if path is Path.RENDER:
        if receipt.render != assignment.render:
            reasons.append("render_identity_or_device_mismatch")
        finished = owned.get("verified")
        if finished is None or (
            duration(owned.get("start"), finished, links).ns is None and outer.ns is None
        ):
            reasons.append("owned_render_completion_unproven")
        return

    if path is Path.POOL and not assignment.profile.requires_pool_lease:
        if duration(owned.get("requested"), owned.get("verified"), links).ns is None:
            reasons.append("owned_pool_completion_unproven")
    anchor = assignment.freshness
    if anchor is not None:
        frame = receipt.frame
        if (frame is None or frame.digest != receipt.artifact_digest
                or frame.generation != anchor.generation
                or frame.occurrence <= anchor.after_occurrence):
            reasons.append("stale_or_unbound_frame")


def _verify_settlement(assignment, receipt, owned, links, reasons):
    path = assignment.profile.path
    if path is Path.RENDER:
        return
    completed = receipt.outcome is Outcome.COMPLETED
    reported = {name for name, _ in (*receipt.owned_boundaries, *receipt.boundaries)}
    released = owned.get("released")
    if path is Path.PROTECTED:
        if ((completed or "published" in reported)
                and duration(owned.get("published"), released, links).ns is None):
            reasons.append("owned_release_unproven")
        return
    lease_reported = receipt.lease is not None or bool(
        reported.intersection(("granted", "engine_stopped", "released"))
    )
    if not assignment.profile.requires_pool_lease and lease_reported:
        reasons.append("unexpected_pool_lease")
    if not (lease_reported or (completed and assignment.profile.requires_pool_lease)):
        return
    granted = owned.get("granted")
    verified = owned.get("verified")
    stopped = owned.get("engine_stopped")
    if (duration(stopped, released, links).ns is None
            or (completed and duration(verified, released, links).ns is None)):
        reasons.append("owned_release_unproven")
    lease = receipt.lease
    if (lease is None or lease.grant != lease.release
            or lease.grant.owner != assignment.profile.owner):
        reasons.append("ambiguous_lease")
    ordered = [owned.get("requested"), granted]
    if completed or verified is not None:
        ordered.append(verified)
    ordered.extend((stopped, released))
    if (any(duration(first, second, links).ns is None for first, second in zip(ordered, ordered[1:]))
            or (lease is not None and duration(stopped, lease.expires, links).ns is None)):
        reasons.append("lease_order_or_expiry_unproven")


def replay(assignments, receipts, *, calibrations=(), collector_overflow: bool = False) -> Replay:
    """Replay one scheduled cut, retaining duplicate, conflicting and absent evidence."""
    schedule = {}
    for assignment in assignments:
        if assignment.attempt in schedule:
            raise ValueError("duplicate scheduled attempt")
        schedule[assignment.attempt] = assignment
    by_attempt = defaultdict(list)
    unassigned = []
    for receipt in receipts:
        if receipt.attempt not in schedule:
            unassigned.append((receipt.attempt, receipt.coordinate))
        else:
            by_attempt[receipt.attempt].append(receipt)
    links = tuple(dict.fromkeys(calibrations))

    results = []
    for attempt, assignment in schedule.items():
        copies = by_attempt[attempt]
        if not copies:
            results.append(_missing(assignment, "receipt_missing"))
        elif any(replace(row, coordinate=copies[0].coordinate) != copies[0] for row in copies[1:]):
            results.append(_missing(assignment, "conflicting_attempt_receipts",
                                    tuple(dict.fromkeys(row.coordinate for row in copies))))
        else:
            result = _replay_attempt(assignment, copies[0], links, collector_overflow)
            parents = dict.fromkeys((*result.parents, *(row.coordinate for row in copies)))
            results.append(replace(result, parents=tuple(parents)))
    return Replay(tuple(results), tuple(unassigned))


def _sealed_observations(archive, cut_id, producer, native_schema, decode,
                         row_type, collector_overflow):
    try:
        cut = archive.read_cut(cut_id)
    except ArchiveError:
        return [], [(cut_id, "sealed_cut_unavailable")]
    manifest = cut["manifest"]
    if (manifest["producer"], manifest["native_schema"]) != (producer, native_schema):
        return [], [(cut_id, "cut_binding_mismatch")]
    if manifest["status"] != "CLOSED":
        return [], [(cut_id, "cut_not_closed")]

    receipts = []
    issues = [(cut_id, "collector_overflow")] if collector_overflow else []
    for entry in cut["rows"]:
        ref = entry["coordinate"]
        coordinate = Coordinate(ref["digest"], ref["line"], ref["cut_id"])
        try:
            receipt = decode(entry["row"], coordinate)
            if (not isinstance(receipt, row_type) or receipt.coordinate != coordinate
                    or receipt.producer != producer):
                raise ValueError("mismatched native projection")
        except (TypeError, ValueError, LookupError, AttributeError):
            issues.append((cut_id, f"invalid_projection_at_line_{coordinate.line}"))
        else:
            receipts.append(receipt)
    return receipts, issues


def replay_sealed(archive: Archive, cut_id: str, *, assignments,
                  producer: str, native_schema: str, decode: Callable,
                  calibrations=(), collector_overflow: bool = False) -> Replay:
    """Decode a closed registered export with its owner-provided typed adapter.

    The decoder maps only approved evidence fields. The receipt coordinate
    always comes from custody. A partial cut is retained as a diagnostic.
    Collector overflow invalidates optional evidence across the whole cut.
    """
    receipts, issues = _sealed_observations(archive, cut_id, producer, native_schema,
                                            decode, Receipt, collector_overflow)
    result = replay(assignments, receipts, calibrations=calibrations,
                    collector_overflow=collector_overflow)
    return Replay(result.attempts, result.unassigned, tuple(issues))


@dataclass(frozen=True)
class StageComparison:
    status: str
    deltas_ns: tuple[tuple[str, str, int], ...] = ()
    issues: tuple[tuple[str, str], ...] = ()
    floors_ns: tuple[tuple[str, int], ...] = ()


_OFFERED_RESPONSE = "offered_response"


def _schedule_signature(roster):
    origin = min(row.assignment.offer.at.ns for row in roster.values())
    return {slot: (replace(row.assignment.profile, observer=None), row.assignment.render,
                   row.assignment.offer.at.clock, row.assignment.offer.at.ns - origin)
            for slot, row in roster.items()}


def _attempt_evidence_reused(attempts):
    ids, seen = set(), set()
    for row in attempts:
        attempt = row.assignment.attempt
        keys = {coordinate.row_key for coordinate in row.attempt_witnesses}
        if row.assignment.offer is not None:
            keys.add(row.assignment.offer.coordinate.row_key)
        if attempt in ids or keys & seen:
            return True
        ids.add(attempt)
        seen.update(keys)
    return False


def _matched_stage_deltas(baseline, candidate, metrics, observers):
    if any(arm.cut_issues or arm.unassigned or not arm.attempts for arm in (baseline, candidate)):
        return StageComparison("INCOMPLETE", issues=(("", "observation_cut_incomplete"),))
    matched = []
    for arm, observer in zip((baseline, candidate), observers):
        roster = {}
        for attempt in arm.attempts:
            offer = attempt.assignment.offer
            response = attempt.offered_response
            if (offer is None or not attempt.verified or response is None or response.ns is None
                    or attempt.assignment.profile.observer != observer):
                reason = (response.reason if response is not None and response.reason
                          else "unqualified_observation")
                return StageComparison("INCOMPLETE", issues=((attempt.assignment.attempt, reason),))
            if offer.slot in roster:
                return StageComparison("INCOMPLETE", issues=((offer.slot, "duplicate_offered_slot"),))
            roster[offer.slot] = attempt
        if len({row.assignment.offer.at.clock for row in roster.values()}) != 1:
            return StageComparison("INCOMPLETE", issues=(("", "offered_schedule_clock_mismatch"),))
        matched.append(roster)
    left, right = matched
    if left.keys() != right.keys():
        return StageComparison("INCOMPLETE", issues=(("", "offered_roster_mismatch"),))
    if _schedule_signature(left) != _schedule_signature(right):
        return StageComparison("INCOMPLETE", issues=(("", "offered_schedule_or_profile_mismatch"),))
    if _attempt_evidence_reused((*left.values(), *right.values())):
        return StageComparison("INCOMPLETE", issues=(("", "paired_evidence_reused"),))
    deltas, issues = [], []
    for slot, a in left.items():
        b = right[slot]
        a_stages, b_stages = dict(a.stages), dict(b.stages)
        a_stages[_OFFERED_RESPONSE], b_stages[_OFFERED_RESPONSE] = a.offered_response, b.offered_response
        for name in metrics:
            timings = a_stages.get(name), b_stages.get(name)
            if (name != _OFFERED_RESPONSE and (a.capture, b.capture) != (Capture.EXACT, Capture.EXACT)
                    or any(t is None or t.ns is None or t.uncertainty_ns for t in timings)):
                issues.append((slot, f"unqualified_stage:{name}"))
            else:
                deltas.append((slot, name, timings[1].ns - timings[0].ns))
    return StageComparison("INCOMPLETE" if issues else "PASS", tuple(deltas), tuple(issues))


def compare_protected_stages(baseline: Replay, candidate: Replay, *, observer, limits_ns):
    """Check each registered stage against its own upper bound in a fixture pair."""
    limits = dict(limits_ns)
    if (not _opaque(observer) or not limits or len(limits) != len(limits_ns)
            or any(not _opaque(name) or not _nonnegative(limit) for name, limit in limits.items())):
        raise ValueError("observer and unique protected stage limits are required")
    result = _matched_stage_deltas(baseline, candidate, limits, (observer, observer))
    violations = tuple((slot, f"protected_stage_harm:{name}")
                       for slot, name, delta in result.deltas_ns if delta > limits[name])
    return (replace(result, status="VETO", issues=(*violations, *result.issues))
            if violations else result)


def qualify_observer(light_aa, detailed_aa, mixed, *, light, detailed, protected):
    """Check fixture observer interference against matched light and detailed shams."""
    protected = tuple(protected)
    if (not _opaque(light, detailed) or light == detailed or not protected
            or any(not _opaque(name) for name in protected)
            or _OFFERED_RESPONSE in protected or len(set(protected)) != len(protected)):
        raise ValueError("distinct observers and unique protected stage names are required")
    pairs = (light_aa, detailed_aa, mixed)
    metrics = (_OFFERED_RESPONSE, *protected)
    if any(len(pair) != 2 for pair in pairs):
        raise ValueError("observer qualification requires three paired replays")
    if _attempt_evidence_reused(row for pair in pairs for arm in pair for row in arm.attempts):
        return StageComparison("INCOMPLETE", issues=(("", "observer_evidence_reused"),))
    results = tuple(_matched_stage_deltas(*pair, metrics, observers) for pair, observers in zip(
        pairs, ((light, light), (detailed, detailed), (light, detailed))))
    if any(result.issues for result in results):
        return replace(results[-1], status="INCOMPLETE",
                       issues=tuple(issue for result in results for issue in result.issues))
    # Match the workload, schedule offsets and stage roster across shams and plant as well.
    signatures = [_schedule_signature({row.assignment.offer.slot: row for row in pair[0].attempts})
                  for pair in pairs]
    if signatures[0] != signatures[1] or signatures[0] != signatures[2]:
        return StageComparison("INCOMPLETE", issues=(("", "observer_calibration_scope_mismatch"),))
    floors = dict.fromkeys(metrics, 0)
    for result in results[:2]:
        for _, name, delta in result.deltas_ns:
            floors[name] = max(floors[name], abs(delta))
    violations = tuple((slot, f"observer_interference:{name}")
                       for slot, name, delta in results[-1].deltas_ns if abs(delta) > floors[name])
    return StageComparison("VOID" if violations else "PASS", results[-1].deltas_ns,
                           violations, tuple(floors.items()))


def _quantiles(values, unit):
    """Nearest-rank quantiles of observed integer values."""
    ordered = sorted(values)
    return {
        "n": len(ordered),
        **{f"p{p}_{unit}": ordered[(p * len(ordered) + 99) // 100 - 1] if ordered else None
           for p in (50, 95, 99)},
    }


def _latency(values):
    return _quantiles(values, "ns")


def summarize(result: Replay):
    """Keep per-profile denominators and cohort-specific, verified timing coverage."""
    profiles = defaultdict(list)
    for attempt in result.attempts:
        profiles[attempt.assignment.profile].append(attempt)
    summaries = {}
    for profile, attempts in profiles.items():
        if profile.id in summaries:
            raise ValueError("profile identity has conflicting bindings")
        verified = [attempt for attempt in attempts if attempt.verified]
        stage_samples = {f"{start}_to_{end}": [] for start, end in _intervals(profile)}
        timeouts = []
        for attempt in attempts:
            for name, span in attempt.stages:
                if span.ns is None:
                    continue
                if name == "request_to_timeout":
                    timeouts.append(span.ns)
                elif attempt.verified:
                    stage_samples[name].append(span.ns)
        counters = {}
        for name in _counter_names(profile):
            values = [value for attempt in attempts for key, value in attempt.counters
                      if key == name and value is not None]
            counters[name] = {
                "known": len(values),
                "total_observed": sum(values) if values else None,
                "per_scheduled": (Fraction(sum(values), len(attempts))
                                  if len(values) == len(attempts) else None),
            }
        scheduled = len(attempts)
        outer = _latency(item.outer.ns for item in verified if item.outer.ns is not None)
        stages = {name: _latency(values) for name, values in stage_samples.items()}
        summaries[profile.id] = {
            "path": profile.path.value,
            "scheduled": scheduled,
            "verified": len(verified),
            "outcomes": dict(Counter(item.outcome.value if item.outcome else "unknown"
                                     for item in attempts)),
            "reasons": dict(Counter(reason for item in attempts for reason in item.reasons)),
            "capture": dict(Counter(item.capture.value for item in attempts)),
            "outer": outer,
            "stages": stages,
            "timing_coverage": {
                "outer": Fraction(outer["n"], scheduled),
                "stages": {name: Fraction(metric["n"], scheduled) for name, metric in stages.items()},
            },
            "counters": counters,
        }
        if profile.offer_issuer is not None:
            samples = [item.offered_response.ns for item in verified
                       if item.offered_response is not None and item.offered_response.ns is not None]
            complete = len(samples) == scheduled and not result.cut_issues and not result.unassigned
            summaries[profile.id]["offered_response"] = {
                **_latency(samples if complete else ()),
                "status": "COMPLETE" if complete else "INCOMPLETE",
                "observed": len(samples),
                "coverage": Fraction(len(samples), scheduled),
            }
        if profile.path is Path.RENDER:
            quality_samples = defaultdict(list)
            for attempt in attempts:
                for name, value in attempt.quality:
                    if value is not None:
                        quality_samples[name].append(value)
            summaries[profile.id]["quality"] = {
                name: {
                    **_quantiles(quality_samples[name], "ppm"),
                    "coverage": Fraction(len(quality_samples[name]), scheduled),
                }
                for name in _QUALITY
            }
        nested_samples = defaultdict(lambda: defaultdict(list))
        for attempt in attempts:
            for span in attempt.nested:
                for name, value in (
                    ("inclusive", span.inclusive.ns), ("exclusive", span.exclusive_ns),
                    ("overlap", span.overlap_ns), ("queue", span.queue_ns),
                ):
                    samples = nested_samples[span.name][name]
                    if attempt.verified and value is not None:
                        samples.append(value)
        summaries[profile.id]["nested"] = {
            span_name: {
                name: {**_latency(values), "coverage": Fraction(len(values), scheduled)}
                for name, values in metrics.items()
            }
            for span_name, metrics in nested_samples.items()
        }
        if profile.path is Path.POOL:
            summaries[profile.id]["request_to_timeout"] = _latency(timeouts)
    return summaries


@dataclass(frozen=True)
class LiveBinding:
    """Trusted wiring from the owner after signed-baseline verification.

    dispatch has the supervisor's dispatch(actor, attempt_id, start) contract.
    The bounded start callback only releases prearranged sampling under the
    owner's admission lock.
    """

    profile: Profile
    verified_baseline_digest: str
    dispatch: Callable[[str, str, Callable[[], None]], None]


def dispatch_live(assignment: Assignment, binding: LiveBinding | None,
                  release_sample: Callable[[], None]) -> None:
    if (binding is None or binding.profile != assignment.profile
            or not _digest(binding.verified_baseline_digest)
            or not callable(binding.dispatch) or not callable(release_sample)):
        raise PermissionError("owner profile and verified baseline required")
    binding.dispatch(assignment.profile.owner, assignment.attempt, release_sample)
