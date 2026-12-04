"""Replay approved data-movement receipts for one assigned payload per trial.

The front owns acquisition, the completion fence and the independent consumer
receipt. This reducer reads no payloads and performs no acquisition or dispatch.
"""

from collections import Counter
from dataclasses import asdict, dataclass
from typing import Literal

from engine.contract.events import Event, make_event
from engine.custody.archive import Archive, ArchiveError, ExportPolicy


Stage = Literal[
    "offer", "retain", "copy", "staged_release", "fence_request",
    "fence_complete", "consume", "release", "refused",
]
Mode = Literal["staging", "retained_view"]
Phase = Literal["first_use", "resident_reuse"]
Transport = Literal["ordinary", "toro_physical"]
Medium = Literal["dram", "nvme"]
PairAxis = Literal["buffer", "transport"]
ByteRanges = tuple[tuple[int, int], ...]
TORO_HOLD = "D-TORO-STANDBY-NO-CONNECTION"
_ORDER = ("offer", "retain", "fence_request", "fence_complete", "consume", "release")
_RANGE_FIELDS = ("unfinished_ranges", "live_ranges")
_COUNTER_FIELDS = ("cpu_ns", "wait_ns", "cycles", "time_enabled_ns", "time_running_ns")
MOVEMENT_EXPORT_POLICY = {
    "native_schema": "movement.boundary.v1",
    "key_fields": ("attempt", "sequence"),
    "required": ("stage", "tick_ns", "clock"),
    "fields": {
        "attempt": str, "sequence": int, "stage": str, "tick_ns": int, "clock": str,
        "bytes": int, "seam": str, "fence_id": str, "buffer_id": str, "buffer_bytes": int,
        "payload_digest": str, "result_digest": str, "consumer": str,
        "failure_predicate": str, "retry_of": str, "missing_reason": str,
        "occurrence_id": str, "pts_ns": int,
        **dict.fromkeys(_COUNTER_FIELDS, int),
        **{name: [[int]] for name in _RANGE_FIELDS},
    },
}


def _is_digest(value: str) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


@dataclass(frozen=True)
class SourceRow:
    digest: str
    line: int

    def __post_init__(self) -> None:
        if not _is_digest(self.digest) or type(self.line) is not int or self.line < 1:
            raise ValueError("invalid source coordinate")


@dataclass(frozen=True)
class CopyCount:
    boundary: str
    operations: int
    bytes: int


@dataclass(frozen=True)
class Trial:
    attempt: str
    owner: str
    consumer: str
    profile: str
    workload_digest: str
    payload_digest: str
    payload_bytes: int
    mode: Mode
    phase: Phase
    expected_copies: tuple[CopyCount, ...] = ()
    transport: Transport = "ordinary"
    require_occurrence: bool = False

    def __post_init__(self) -> None:
        if (
            not all((self.attempt, self.owner, self.consumer, self.profile))
            or self.owner == self.consumer
            or not all(map(_is_digest, (self.workload_digest, self.payload_digest)))
            or type(self.payload_bytes) is not int
            or self.payload_bytes <= 0
            or self.mode not in ("staging", "retained_view")
            or self.phase not in ("first_use", "resident_reuse")
            or self.transport not in ("ordinary", "toro_physical")
            or type(self.require_occurrence) is not bool
        ):
            raise ValueError("invalid trial")
        if bool(self.expected_copies) != (self.mode == "staging"):
            raise ValueError("copy budget must match movement mode")
        names = set()
        for budget in self.expected_copies:
            if (
                not budget.boundary
                or budget.boundary in names
                or type(budget.operations) is not int
                or type(budget.bytes) is not int
                or budget.operations < 1
                or budget.bytes < budget.operations
            ):
                raise ValueError("invalid copy budget")
            names.add(budget.boundary)


@dataclass(frozen=True)
class Boundary:
    """Native boundary. Consumption counters cover offer through consume."""

    attempt: str
    sequence: int
    stage: Stage
    tick_ns: int
    clock: str
    source: SourceRow
    bytes: int | None = None
    seam: str | None = None
    fence_id: str | None = None
    buffer_id: str | None = None
    payload_digest: str | None = None
    result_digest: str | None = None
    consumer: str | None = None
    buffer_bytes: int | None = None
    failure_predicate: str | None = None
    unfinished_ranges: ByteRanges | None = None
    live_ranges: ByteRanges | None = None
    retry_of: str | None = None
    cpu_ns: int | None = None
    wait_ns: int | None = None
    cycles: int | None = None
    time_enabled_ns: int | None = None
    time_running_ns: int | None = None
    missing_reason: str | None = None
    occurrence_id: str | None = None
    pts_ns: int | None = None


@dataclass(frozen=True)
class CollectorCounts:
    offered: int
    unsampled: int
    dropped: int
    drained: int
    sampled: int | None = None
    emitted: int | None = None


@dataclass(frozen=True)
class Cut:
    rows: tuple[Boundary, ...]
    first_sequence: int
    last_sequence: int
    closed: bool
    lossless: bool
    counts: CollectorCounts | None = None


def cut_from_archive(
    archive: Archive, cut_id: str, *, first_sequence: int, last_sequence: int,
    lossless: bool, counts: CollectorCounts | None = None,
) -> Cut:
    """Decode the sealed producer cut. Sequence bounds come from its owner."""
    cut = archive.read_cut(cut_id)
    manifest = cut["manifest"]
    if (
        manifest["native_schema"] != MOVEMENT_EXPORT_POLICY["native_schema"]
        or tuple(manifest["key_fields"]) != MOVEMENT_EXPORT_POLICY["key_fields"]
    ):
        raise ArchiveError("unexpected_movement_export")

    rows = []
    for entry in cut["rows"]:
        coordinate = entry["coordinate"]
        fields = dict(entry["row"])
        try:
            for name in _RANGE_FIELDS:
                if name in fields:
                    fields[name] = tuple(tuple(pair) for pair in fields[name])
            rows.append(Boundary(source=SourceRow(coordinate["digest"], coordinate["line"]), **fields))
        except (TypeError, ValueError) as exc:
            raise ArchiveError("invalid_movement_row") from exc
    return Cut(
        tuple(rows), first_sequence, last_sequence, manifest["status"] == "CLOSED",
        lossless, counts,
    )


def to_work_event(
    row: Boundary, *, policy: ExportPolicy, producer_version: str, ingested_at_utc: int,
    closed: bool, attribution_reason: str | None = None,
) -> Event:
    """Project a closed native boundary while retaining its sidecar coordinate."""
    if policy.native_schema != MOVEMENT_EXPORT_POLICY["native_schema"]:
        raise ArchiveError("unexpected_movement_export")
    native = {name: value for name, value in asdict(row).items() if name != "source" and value is not None}
    for name in _RANGE_FIELDS:
        if name in native:
            native[name] = [list(pair) for pair in native[name]]
    # Validate against the movement grammar even if the caller's policy is broader.
    ExportPolicy(policy.path, policy.producer, **MOVEMENT_EXPORT_POLICY).validate(native)
    policy.validate(native)
    fields = {"clock_source": row.clock}
    if row.consumer is not None:
        fields["consumer_id"] = row.consumer
    if row.result_digest is not None:
        fields["result_sha256"] = row.result_digest
    return make_event(
        kind="tool_observed", producer=policy.producer, producer_version=producer_version,
        native_schema=policy.native_schema, native_key=(row.attempt, row.sequence),
        native_row=native, closed=closed, ingested_at_utc=ingested_at_utc,
        attribution_grade="exact" if attribution_reason is None else "partial",
        attribution_reason=attribution_reason, source_digest=row.source.digest,
        source_line=row.source.line, fields=fields,
        field_origins=dict.fromkeys(fields, {"grade": "observed"}),
    )


@dataclass(frozen=True)
class ToroAuthorization:
    """Trusted caller binding for a separately authorized trial."""

    attempt: str
    owner: str
    profile: str
    workload_digest: str
    source: SourceRow

    def covers(self, trial: Trial) -> bool:
        return (
            isinstance(self.source, SourceRow)
            and (self.attempt, self.owner, self.profile, self.workload_digest)
            == (trial.attempt, trial.owner, trial.profile, trial.workload_digest)
        )


@dataclass(frozen=True)
class PhysicalCounter:
    """Owner-attributed delta over the exact offer-to-release interval."""

    medium: Medium
    bytes: int | None
    owner: str
    attempt: str
    start: SourceRow
    end: SourceRow
    source: SourceRow
    missing_reason: str | None = None


@dataclass(frozen=True)
class Measurement:
    value: int | None
    missing_reason: str | None = None
    sources: tuple[SourceRow, ...] = ()


@dataclass(frozen=True)
class Replay:
    trial: Trial
    disposition: str
    reasons: tuple[str, ...] = ()
    copies: tuple[CopyCount, ...] | None = None
    retained_peak_bytes: int | None = None
    completed_fences: int | None = None
    useful_bytes: int | None = None
    result_digest: str | None = None
    consume_ns: Measurement = Measurement(None, "missing_boundary")
    fence_ns: Measurement = Measurement(None, "missing_boundary")
    retain_ns: Measurement = Measurement(None, "missing_boundary")
    total_ns: Measurement = Measurement(None, "missing_boundary")
    dram_bytes: Measurement = Measurement(None, "physical_counter_unavailable")
    nvme_bytes: Measurement = Measurement(None, "physical_counter_unavailable")
    toro_authorization_source: SourceRow | None = None
    sources: tuple[SourceRow, ...] = ()
    staged_peak_bytes: int | None = None
    failure_predicate: str | None = None
    unfinished_ranges: ByteRanges | None = None
    live_ranges: ByteRanges | None = None
    retry_of: str | None = None
    time_to_failure_ns: Measurement = Measurement(None, "missing_boundary")
    cpu_ns: Measurement = Measurement(None, "counter_unmeasured")
    wait_ns: Measurement = Measurement(None, "counter_unmeasured")
    cycles: Measurement = Measurement(None, "counter_unmeasured")
    time_enabled_ns: Measurement = Measurement(None, "counter_unmeasured")
    time_running_ns: Measurement = Measurement(None, "counter_unmeasured")
    occurrence_id: str | None = None
    pts_ns: int | None = None
    toro_authorization: ToroAuthorization | None = None

    @property
    def goodput_bytes_per_s(self) -> float | None:
        if self.useful_bytes is None or not self.consume_ns.value:
            return None
        return self.useful_bytes * 1_000_000_000 / self.consume_ns.value

    @property
    def goodput_gib_per_s(self) -> float | None:
        goodput = self.goodput_bytes_per_s
        return None if goodput is None else goodput / (1 << 30)

    @property
    def pmu_coverage(self) -> float | None:
        enabled, running = self.time_enabled_ns.value, self.time_running_ns.value
        return running / enabled if enabled and running is not None else None

    @property
    def cpu_ns_per_useful_byte(self) -> float | None:
        cpu = self.cpu_ns.value
        return cpu / self.useful_bytes if cpu is not None and self.useful_bytes else None

    @property
    def cycles_per_useful_byte(self) -> float | None:
        cycles = self.cycles.value
        enabled, running = self.time_enabled_ns.value, self.time_running_ns.value
        if not enabled or enabled != running or cycles is None or not self.useful_bytes:
            return None
        return cycles / self.useful_bytes


def _cut_issues(cut: Cut) -> tuple[str, ...]:
    reasons = []
    if cut.closed is not True:
        reasons.append("open_cut")
    if cut.lossless is not True:
        reasons.append("collector_loss")
    sequences = {row.sequence for row in cut.rows if type(row.sequence) is int}
    bounds = (
        type(cut.first_sequence) is int and type(cut.last_sequence) is int
        and 0 <= cut.first_sequence <= cut.last_sequence
    )
    width = cut.last_sequence - cut.first_sequence + 1 if bounds else None
    if (
        not bounds or len(sequences) != len(cut.rows) or len(sequences) != width
        or min(sequences) != cut.first_sequence or max(sequences) != cut.last_sequence
    ):
        reasons.append("sequence_gap_or_duplicate")
    sources = {row.source for row in cut.rows if isinstance(row.source, SourceRow)}
    if len(sources) != len(cut.rows) or any(
        not isinstance(row.attempt, str) or not row.attempt
        or type(row.tick_ns) is not int or row.tick_ns < 0
        or not isinstance(row.clock, str) or not row.clock
        for row in cut.rows
    ):
        reasons.append("invalid_cut_row")
    counts = cut.counts
    if counts is not None:
        for value, reason in ((counts.unsampled, "unsampled_cut"), (counts.dropped, "collector_drop")):
            if type(value) is int and value > 0:
                reasons.append(reason)
        if not _counts_agree(counts, len(cut.rows), width):
            reasons.append("collector_count_mismatch")
    return tuple(reasons)


def _counts_agree(counts: CollectorCounts, row_count: int, width: int | None) -> bool:
    mandatory = (counts.offered, counts.unsampled, counts.dropped, counts.drained)
    if any(type(value) is not int or value < 0 for value in mandatory):
        return False
    sampled = counts.offered - counts.unsampled
    emitted = sampled - counts.dropped
    return (
        counts.offered == width and counts.drained == row_count == emitted
        and all(value is None or (type(value) is int and value == expected)
                for value, expected in ((counts.sampled, sampled), (counts.emitted, emitted)))
    )


def _span(
    start: Boundary | None, end: Boundary | None, nonmonotonic: set[str]
) -> Measurement:
    if start is None or end is None:
        return Measurement(None, "missing_boundary")
    sources = (start.source, end.source)
    if start.clock != end.clock:
        return Measurement(None, "incompatible_clock_domains", sources)
    if start.clock in nonmonotonic:
        return Measurement(None, "nonmonotonic_clock", sources)
    if start.sequence >= end.sequence:
        return Measurement(None, "invalid_boundary_order", sources)
    return Measurement(end.tick_ns - start.tick_ns, sources=sources)


def _physical(
    trial: Trial,
    observations: tuple[PhysicalCounter, ...],
    medium: Medium,
    offer: Boundary | None,
    release: Boundary | None,
    lifetime: Measurement,
    verified: bool,
) -> Measurement:
    matches = tuple(counter for counter in observations if counter.medium == medium)
    if not matches:
        return Measurement(None, "physical_counter_unavailable")
    if len(matches) != 1:
        return Measurement(None, "ambiguous_physical_counter")
    counter = matches[0]
    sources = tuple(
        source for source in (counter.source, offer and offer.source, release and release.source)
        if isinstance(source, SourceRow)
    )
    if not verified:
        return Measurement(None, "unverified_interval", sources)
    if (
        offer is None
        or release is None
        or lifetime.value is None
        or (counter.owner, counter.attempt) != (trial.owner, trial.attempt)
        or (counter.start, counter.end) != (offer.source, release.source)
        or not isinstance(counter.source, SourceRow)
    ):
        return Measurement(None, "unattributed_physical_counter")
    if counter.bytes is None and isinstance(counter.missing_reason, str) and counter.missing_reason:
        return Measurement(None, counter.missing_reason, sources)
    if type(counter.bytes) is not int or counter.bytes < 0 or counter.missing_reason is not None:
        return Measurement(None, "unattributed_physical_counter")
    return Measurement(counter.bytes, sources=sources)


def _buffer_peaks(
    retain: Boundary, rows: list[Boundary], consume: Boundary | None,
    release: Boundary | None, reasons: set[str],
) -> tuple[int | None, int | None]:
    """Count named staging buffers once while live.

    A copy can report destination capacity or the touched bytes. Without a
    destination identity the combined high water is unavailable.
    """
    if release is None or release.sequence <= retain.sequence:
        return None, None
    live = {}
    live_bytes = peak = 0
    observed = True
    consumed_destination = (
        consume is not None and consume.buffer_id != retain.buffer_id
        and any(row.stage == "copy" and row.buffer_id == consume.buffer_id for row in rows)
    )
    consumer_checked = not consumed_destination
    for row in rows:
        if not consumer_checked and row.sequence > consume.sequence:
            if consume.buffer_id not in live:
                reasons.add("unbound_staged_consumption")
            consumer_checked = True
        if not retain.sequence < row.sequence < release.sequence:
            reasons.add("staging_outside_buffer_lifetime")
            continue
        if row.stage == "staged_release":
            if row.buffer_id not in live:
                reasons.add("unbound_staged_release")
            else:
                live_bytes -= live.pop(row.buffer_id)
            continue
        if not row.buffer_id:
            observed = False
            continue
        size = row.buffer_bytes if row.buffer_bytes is not None else row.bytes
        if type(size) is not int or type(row.bytes) is not int or size < row.bytes or size <= 0:
            reasons.add("invalid_staged_buffer_size")
            continue
        if row.buffer_id == retain.buffer_id:
            if size > retain.bytes:
                reasons.add("invalid_staged_buffer_size")
            continue
        previous = live.get(row.buffer_id, 0)
        live[row.buffer_id] = max(size, previous)
        live_bytes += live[row.buffer_id] - previous
        peak = max(peak, live_bytes)
    if not consumer_checked and consume.buffer_id not in live:
        reasons.add("unbound_staged_consumption")
    if not observed or "invalid_staged_buffer_size" in reasons:
        return None, None
    return retain.bytes + peak, peak


def _counter_measurements(
    consume: Boundary | None, elapsed: Measurement, verified: bool,
) -> dict[str, Measurement]:
    if consume is None:
        return {}
    values = {}
    for name in _COUNTER_FIELDS:
        value = getattr(consume, name)
        if value is None:
            values[name] = Measurement(
                None, consume.missing_reason
                if isinstance(consume.missing_reason, str) and consume.missing_reason
                else "counter_unmeasured",
                (consume.source,),
            )
        elif not verified or elapsed.value is None:
            values[name] = Measurement(None, "unverified_interval", elapsed.sources)
        elif type(value) is not int or value < 0:
            values[name] = Measurement(None, "invalid_counter", (consume.source,))
        else:
            values[name] = Measurement(value, sources=elapsed.sources)
    cycles, enabled, running = (values[name].value for name in _COUNTER_FIELDS[2:])
    if enabled is not None and running is not None and running > enabled:
        for name in _COUNTER_FIELDS[2:]:
            values[name] = Measurement(None, "invalid_pmu_coverage", (consume.source,))
    elif cycles is not None and (running is None or enabled is None or running == 0):
        values["cycles"] = Measurement(None, "pmu_coverage_unavailable", (consume.source,))
    return values


def _valid_ranges(ranges: ByteRanges | None, payload_bytes: int) -> bool:
    if ranges is None:
        return True
    if type(ranges) is not tuple:
        return False
    previous_end = 0
    for pair in ranges:
        if (
            type(pair) is not tuple or len(pair) != 2
            or any(type(value) is not int for value in pair)
        ):
            return False
        start, end = pair
        if not previous_end <= start < end <= payload_bytes:
            return False
        previous_end = end
    return True


def replay(
    trial: Trial,
    cut: Cut | None,
    *,
    physical: tuple[PhysicalCounter, ...] = (),
    toro_authorization: ToroAuthorization | None = None,
) -> Replay:
    """Reduce a sealed, lossless owner cut in native sequence order."""

    if trial.transport == "toro_physical" and (
        toro_authorization is None or not toro_authorization.covers(trial)
    ):
        return Replay(trial, "PARKED", (TORO_HOLD,))
    if cut is None:
        return Replay(trial, "MISSING", ("missing_cut",))
    cut_issues = _cut_issues(cut)
    if cut_issues:
        sources = tuple(dict.fromkeys(row.source for row in cut.rows if isinstance(row.source, SourceRow)))
        return Replay(trial, "INEXACT", cut_issues, sources=sources)
    rows = sorted((row for row in cut.rows if row.attempt == trial.attempt), key=lambda row: row.sequence)
    if not rows:
        return Replay(trial, "MISSING", ("missing_attempt",), sources=tuple(row.source for row in cut.rows))
    sources = tuple(row.source for row in rows)

    stages = {}
    ticks = {}
    nonmonotonic = set()
    copy_ops = Counter()
    copy_bytes = Counter()
    reasons = set()
    copy_rows = []
    staging_rows = []
    complete_count = 0
    for row in rows:
        if row.tick_ns < ticks.get(row.clock, row.tick_ns):
            nonmonotonic.add(row.clock)
            reasons.add("nonmonotonic_clock")
        ticks[row.clock] = row.tick_ns
        if row.buffer_id is not None and (not isinstance(row.buffer_id, str) or not row.buffer_id):
            reasons.add("invalid_buffer_identity")
            continue
        if row.stage == "copy":
            copy_rows.append(row)
            staging_rows.append(row)
            if not isinstance(row.seam, str) or not row.seam or type(row.bytes) is not int or row.bytes <= 0:
                reasons.add("invalid_copy_record")
                continue
            copy_ops[row.seam] += 1
            copy_bytes[row.seam] += row.bytes
        elif row.stage == "staged_release":
            staging_rows.append(row)
        elif row.stage in _ORDER or row.stage == "refused":
            if row.stage == "fence_complete":
                complete_count += 1
            if row.stage in stages:
                reasons.add("duplicate_stage")
            else:
                stages[row.stage] = row
        else:
            reasons.add("unknown_stage")

    copies = tuple(CopyCount(name, copy_ops[name], copy_bytes[name]) for name in sorted(copy_ops))
    offer = stages.get("offer")
    refusal = stages.pop("refused", None)
    retry = refusal.retry_of if refusal is not None and refusal.retry_of is not None else (
        offer.retry_of if offer is not None else None
    )
    if retry is not None and (
        not isinstance(retry, str) or not retry or retry == trial.attempt
        or (offer is not None and offer.retry_of not in (None, retry))
    ):
        reasons.add("invalid_retry_ancestry")
        retry = None

    if refusal is not None:
        if (
            not isinstance(refusal.failure_predicate, str) or not refusal.failure_predicate
            or not _valid_ranges(refusal.unfinished_ranges, trial.payload_bytes)
            or not _valid_ranges(refusal.live_ranges, trial.payload_bytes)
            or "consume" in stages or refusal is not rows[-1]
        ):
            reasons.add("invalid_refusal")
        if offer is not None and (
            offer.payload_digest != trial.payload_digest
            or type(offer.bytes) is not int or offer.bytes != trial.payload_bytes
        ):
            reasons.add("offered_payload_mismatch")
        return Replay(
            trial, "INVALID" if reasons else "REFUSED", tuple(sorted(reasons)),
            copies=None if "invalid_copy_record" in reasons else copies, sources=sources,
            failure_predicate=refusal.failure_predicate if not reasons else None,
            unfinished_ranges=refusal.unfinished_ranges if not reasons else None,
            live_ranges=refusal.live_ranges if not reasons else None,
            retry_of=retry, time_to_failure_ns=_span(offer, refusal, nonmonotonic),
        )

    if copies != tuple(sorted(trial.expected_copies, key=lambda item: item.boundary)):
        reasons.add("copy_budget_mismatch")
    if set(stages) != set(_ORDER):
        reasons.add("missing_stage")
    stage_order = [stages[name].sequence for name in _ORDER if name in stages]
    if stage_order != sorted(stage_order):
        reasons.add("invalid_stage_order")

    retain = stages.get("retain")
    request = stages.get("fence_request")
    complete = stages.get("fence_complete")
    consume = stages.get("consume")
    release = stages.get("release")

    if copy_rows and (
        retain is None
        or complete is None
        or any(not retain.sequence < row.sequence < complete.sequence for row in copy_rows)
    ):
        reasons.add("copy_outside_staging")
    if release is not None and (
        complete is None
        or consume is None
        or release.sequence <= max(complete.sequence, consume.sequence)
    ):
        reasons.add("premature_release")
    if retain is not None:
        consumer_buffers = [retain.buffer_id]
        if trial.mode == "staging" and copy_rows and copy_rows[-1].buffer_id:
            consumer_buffers.append(copy_rows[-1].buffer_id)
        if (
            not retain.buffer_id or (consume is not None and consume.buffer_id not in consumer_buffers)
            or (release is not None and release.buffer_id != retain.buffer_id)
        ):
            reasons.add("unbound_buffer")
    if trial.mode == "retained_view" and any(row.stage == "staged_release" for row in staging_rows):
        reasons.add("unexpected_staged_release")
    if request is not None and complete is not None and (
        not request.fence_id or request.fence_id != complete.fence_id
    ):
        reasons.add("unbound_completion_fence")
    if offer is not None and (
        offer.payload_digest != trial.payload_digest
        or type(offer.bytes) is not int
        or offer.bytes != trial.payload_bytes
    ):
        reasons.add("offered_payload_mismatch")
    retained_peak = staged_peak = None
    if retain is not None:
        if type(retain.bytes) is not int or retain.bytes < trial.payload_bytes:
            reasons.add("retained_payload_size_mismatch")
        else:
            retained_peak, staged_peak = _buffer_peaks(retain, staging_rows, consume, release, reasons)
    if consume is not None and (
        consume.payload_digest != trial.payload_digest
        or type(consume.bytes) is not int
        or consume.bytes != trial.payload_bytes
        or consume.consumer != trial.consumer
        or not consume.result_digest
        or not _is_digest(consume.result_digest)
    ):
        reasons.add("unverified_consumption")
    if consume is not None and (
        trial.require_occurrence or consume.occurrence_id is not None or consume.pts_ns is not None
    ) and (
        not isinstance(consume.occurrence_id, str) or not consume.occurrence_id or type(consume.pts_ns) is not int
    ):
        reasons.add("incomplete_occurrence_binding")

    consume_ns = _span(offer, consume, nonmonotonic)
    fence_ns = _span(request, complete, nonmonotonic)
    retain_ns = _span(retain, release, nonmonotonic)
    total_ns = _span(offer, release, nonmonotonic)
    verified = not reasons
    return Replay(
        trial=trial,
        disposition="VERIFIED" if verified else "INVALID",
        reasons=tuple(sorted(reasons)),
        copies=None if "invalid_copy_record" in reasons else copies,
        retained_peak_bytes=retained_peak,
        completed_fences=complete_count,
        useful_bytes=trial.payload_bytes if verified else None,
        result_digest=consume.result_digest if verified else None,
        consume_ns=consume_ns,
        fence_ns=fence_ns,
        retain_ns=retain_ns,
        total_ns=total_ns,
        dram_bytes=_physical(trial, physical, "dram", offer, release, total_ns, verified),
        nvme_bytes=_physical(trial, physical, "nvme", offer, release, total_ns, verified),
        toro_authorization_source=(
            toro_authorization.source if trial.transport == "toro_physical" else None
        ),
        sources=sources,
        staged_peak_bytes=staged_peak,
        retry_of=retry,
        occurrence_id=consume.occurrence_id if verified else None,
        pts_ns=consume.pts_ns if verified else None,
        toro_authorization=toro_authorization if trial.transport == "toro_physical" else None,
        **_counter_measurements(consume, consume_ns, verified),
    )


@dataclass(frozen=True)
class Comparison:
    staging: Replay
    retained: Replay
    reason: str | None
    copy_bytes_saved: int | None = None
    copy_operations_saved: int | None = None
    retained_minus_staging_ns: Measurement = Measurement(None, "unpaired")
    retained_peak_bytes_saved: int | None = None
    axis: PairAxis = "buffer"


def compare(staging: Replay, retained: Replay, *, axis: PairAxis = "buffer") -> Comparison:
    """Pair staging/retained or ordinary/physical reference/candidate trials."""

    before, after = staging.trial, retained.trial
    matched_axis = (
        axis == "buffer" and before.transport == after.transport
        and (before.mode, after.mode) == ("staging", "retained_view")
    ) or (
        axis == "transport" and before.mode == after.mode
        and (before.transport, after.transport) == ("ordinary", "toro_physical")
    )
    if (
        not matched_axis or before.attempt == after.attempt
        or before.require_occurrence != after.require_occurrence
        or (before.owner, before.consumer, before.profile, before.workload_digest, before.phase)
        != (after.owner, after.consumer, after.profile, after.workload_digest, after.phase)
    ):
        return Comparison(staging, retained, "incomparable_trials", axis=axis)
    if (before.payload_digest, before.payload_bytes) != (after.payload_digest, after.payload_bytes):
        return Comparison(staging, retained, "payload_mismatch", axis=axis)
    if staging.disposition != "VERIFIED" or retained.disposition != "VERIFIED":
        return Comparison(staging, retained, "unverified_trial", axis=axis)
    for result in (staging, retained):
        authorization = result.toro_authorization
        if result.trial.transport == "toro_physical" and (
            authorization is None or not authorization.covers(result.trial)
            or authorization.source != result.toro_authorization_source
        ):
            return Comparison(staging, retained, "unbound_toro_authorization", axis=axis)
    if staging.result_digest != retained.result_digest:
        return Comparison(staging, retained, "result_mismatch", axis=axis)
    if (staging.occurrence_id, staging.pts_ns) != (retained.occurrence_id, retained.pts_ns):
        return Comparison(staging, retained, "occurrence_pts_mismatch", axis=axis)

    saved_bytes = (
        sum(item.bytes for item in staging.copies) - sum(item.bytes for item in retained.copies)
    )
    saved_ops = (
        sum(item.operations for item in staging.copies) - sum(item.operations for item in retained.copies)
    )
    left, right = staging.consume_ns, retained.consume_ns
    latency = Measurement(
        right.value - left.value if left.value is not None and right.value is not None else None,
        left.missing_reason or right.missing_reason,
        left.sources + right.sources,
    )
    reference_peak, candidate_peak = staging.retained_peak_bytes, retained.retained_peak_bytes
    saved_peak = None if reference_peak is None or candidate_peak is None else reference_peak - candidate_peak
    return Comparison(staging, retained, None, saved_bytes, saved_ops, latency, saved_peak, axis)
