"""Sealed, offline paired-trial reduction for ViewPoint.

The harness owns the offered schedule, arrival and terminal ticks, and batch
windows. The collector supplies separate close counters. Native rows must come
from approved exports. Coordinates use the cut, object digest and line returned
by custody's read_cut. This module consumes evidence and grants no admission.
"""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from errno import ELOOP
from fractions import Fraction
from hashlib import sha256
from itertools import chain
import json
import math
import os
from pathlib import Path
import random
import re
from stat import S_ISREG
from statistics import median
from tempfile import NamedTemporaryFile

from engine.capture.replay import replay_status
from engine.custody.capture import CaptureBinding, read_capture, read_terminals
from engine.trials.stat_certificate import assigned_rank, canonical_bytes, certify

PATHS = frozenset({
    "observation", "capsule", "vm", "microvm", "agent_loop", "data_movement",
    "swarm", "other", "mixed_load",
})
PROFILES = frozenset({"off", "disabled", "boundary", "sampled", "diagnostic"})
ACTIVE_PROFILES = PROFILES - {"off", "disabled"}
ARMS = ("A", "B")
MISSING = "AUSENTE — no inventar"
MIN_DECISION_BLOCKS = 10
MIN_PILOT_BLOCKS = 3
# Keep this in step with capture.OfferMAIN's preregistered scope selector.
MAIN_MILESTONE_STRIDE = 64
PREREGISTRATION = "viewpoint.trials.preregistration.v1"
ASSIGNMENTS = "viewpoint.trials.assignments.v1"
EVIDENCE = "viewpoint.trials.evidence.v1"
NATIVE_EVIDENCE = "viewpoint.trials.native.v1"
STAT_AUTHORITY = "viewpoint.trials.stat-authority.v1"
SUMMARY = "viewpoint.trials.summary.v1"

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_SHA = re.compile(r"[a-f0-9]{64}")


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _sha(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def _uint(value):
    return type(value) is int and value >= 0


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _wire_exact(value):
    if isinstance(value, Fraction):
        return value.numerator if value.denominator == 1 else {
            "numerator": value.numerator, "denominator": value.denominator,
        }
    if isinstance(value, dict):
        return {key: _wire_exact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_wire_exact(item) for item in value]
    return value


def exact_ns(value):
    if type(value) is int:
        return value
    if (type(value) is dict and value.keys() == {"numerator", "denominator"}
            and all(type(part) is int for part in value.values()) and value["denominator"] > 1):
        ratio = Fraction(value["numerator"], value["denominator"])
        if _wire_exact(ratio) == value:
            return ratio
    raise ValueError("invalid exact nanosecond operand")


@dataclass(frozen=True)
class Seal:
    """Canonical JSON whose digest identifies the complete immutable record."""

    data: bytes

    def __post_init__(self):
        _require(type(self.data) is bytes, "seal must contain immutable bytes")
        record = json.loads(self.data)
        _require(isinstance(record, dict) and _canonical(record) == self.data,
                 "seal must contain canonical JSON")

    @property
    def digest(self):
        return sha256(self.data).hexdigest()

    def record(self, schema=None):
        record = json.loads(self.data)
        _require(schema is None or record.get("schema") == schema, "unexpected trial schema")
        return record


def _seal(schema, **fields):
    return Seal(_canonical({"schema": schema, **fields}))


def publish(directory, seal):
    """Publish once, verify byte equality on retry, and sync the directory."""
    directory = Path(directory)
    digest = seal.digest
    path = directory / f"{digest}.json"
    try:
        existing, metadata = _read_seal(directory, digest)
    except FileNotFoundError:
        pass
    else:
        _require(existing == seal, "seal publication conflict")
        if metadata.st_nlink > 1:
            # A publisher may have linked the seal but failed to sync the directory.
            _sync_directory(directory)
            for staged in directory.glob(f".trial-{digest}-*"):
                try:
                    if os.path.samestat(staged.lstat(), metadata):
                        staged.unlink(missing_ok=True)
                except FileNotFoundError:
                    pass
        return path
    pending = NamedTemporaryFile(dir=directory, prefix=f".trial-{digest}-", delete=False)
    stage = Path(pending.name)
    linked = synced = False
    try:
        with pending:
            pending.write(seal.data)
            pending.flush()
            os.fsync(pending.fileno())
        try:
            os.link(stage, path)
            linked = True
        except FileExistsError:
            _require(read(directory, digest) == seal, "seal publication conflict")
        _sync_directory(directory)
        synced = True
    finally:
        if synced or not linked:
            stage.unlink(missing_ok=True)
    return path


def read(directory, digest):
    seal, _ = _read_seal(directory, digest)
    return seal


def _sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_seal(directory, digest):
    _require(_sha(digest), "invalid seal digest")
    path = Path(directory) / f"{digest}.json"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        if exc.errno == ELOOP:
            raise ValueError("symlink seal") from exc
        raise
    with os.fdopen(fd, "rb") as handle:
        metadata = os.fstat(handle.fileno())
        _require(S_ISREG(metadata.st_mode), "seal must be a regular file")
        data = handle.read()
    _require(sha256(data).hexdigest() == digest, "seal digest mismatch")
    return Seal(data), metadata


@dataclass(frozen=True)
class Design:
    question: str
    path: str
    cell: str
    candidate_profile: str
    workload_sha256: str
    environment_sha256: str
    oracle_sha256: str
    stop_policy_sha256: str
    witness_id: str
    collector_id: str
    horizon_ns: int
    arrival_tolerance_ns: int
    min_worthwhile_ns: int
    max_tail_harm_ns: int
    max_relative_ci_width_pct: float
    seed: int
    min_blocks: int = MIN_DECISION_BLOCKS
    min_coverage: float = 1.0
    resamples: int = 2000
    mode: str = "decision"
    max_overhead_pct: float = 3.0
    owner_binding_sha256: str | None = None
    reference_profile: str = "off"
    baseline_id: str = "baseline"
    candidate_id: str | None = None
    native_capture: bool = False
    main_milestones: bool = False
    aa_resolution_ns: int | None = None
    stat_authority_id: str | None = None
    stat_schedule_sha256: str | None = None

    def __post_init__(self):
        _require(all(_id(value) for value in (
            self.question, self.cell, self.witness_id, self.collector_id,
        )), "invalid design identity")
        _require(self.witness_id != self.collector_id, "independent work witness required")
        _require(type(self.native_capture) is bool and type(self.main_milestones) is bool,
                 "invalid native capture requirement")
        if self.main_milestones:
            _require(self.native_capture and self.path == "observation"
                     and {self.reference_profile, self.candidate_profile} <= {"off", "sampled"},
                     "MAIN milestones require independently audited observation scopes")
        _require(self.path in PATHS and self.candidate_profile in PROFILES and
                 self.reference_profile in PROFILES, "unknown trial path or profile")
        _require(self.mode in {"aa", "pilot", "decision"}, "unknown experiment mode")
        same_capture = self.reference_profile == self.candidate_profile
        if self.candidate_id is None:
            # Older callers supplied only the capture profile for A/A and OFF/ON.
            candidate = self.baseline_id if self.mode == "aa" or not same_capture else "candidate"
            object.__setattr__(self, "candidate_id", candidate)
        _require(_id(self.baseline_id) and _id(self.candidate_id), "invalid comparison identity")
        same_variant = self.baseline_id == self.candidate_id
        _require((self.mode == "aa") == (same_capture and same_variant),
                 "A/A must compare the same variant and capture profile")
        _require(same_capture or same_variant, "capture change requires the same variant")
        _require(all(_sha(value) for value in (
            self.workload_sha256, self.environment_sha256, self.oracle_sha256, self.stop_policy_sha256,
        )), "missing design digest")
        _require(self.owner_binding_sha256 is None or _sha(self.owner_binding_sha256),
                 "invalid owner binding")
        _require(all(_uint(value) for value in (
            self.horizon_ns, self.arrival_tolerance_ns, self.min_worthwhile_ns,
            self.max_tail_harm_ns, self.seed, self.min_blocks, self.resamples,
        )), "invalid integer design parameter")
        minimum = MIN_PILOT_BLOCKS if self.mode == "pilot" else MIN_DECISION_BLOCKS
        _require(self.min_blocks >= minimum and self.resamples >= 200, "insufficient preregistered precision")
        _require(self.horizon_ns > self.arrival_tolerance_ns, "invalid timing bounds")
        _require(self.aa_resolution_ns is None or
                 (_uint(self.aa_resolution_ns) and self.aa_resolution_ns > 0), "invalid clock resolution")
        _require(self.stat_authority_id is None or (_id(self.stat_authority_id) and
                 self.stat_authority_id not in {self.witness_id, self.collector_id}),
                 "independent STAT authority required")
        _require(self.stat_schedule_sha256 is None or
                 (self.stat_authority_id is not None and _sha(self.stat_schedule_sha256)),
                 "invalid preregistered STAT schedule")
        _require(_finite(self.min_coverage) and 0 < self.min_coverage <= 1 and
                 _finite(self.max_overhead_pct) and 0 < self.max_overhead_pct <= 3 and
                 _finite(self.max_relative_ci_width_pct) and self.max_relative_ci_width_pct > 0,
                 "invalid coverage or overhead limits")


@dataclass(frozen=True)
class Block:
    """One independent session with the same externally offered slots in both arms."""

    block_id: str
    session_id: str
    stratum: str
    offsets_ns: tuple[int, ...]

    def __post_init__(self):
        _require(all(_id(value) for value in (
            self.block_id, self.session_id, self.stratum,
        )), "invalid block identity")
        _require(type(self.offsets_ns) is tuple and self.offsets_ns and
                 all(_uint(value) for value in self.offsets_ns) and
                 tuple(sorted(self.offsets_ns)) == self.offsets_ns,
                 "expected immutable sorted scheduled offsets")


def _design_record(design):
    record = asdict(design)
    for field in ("native_capture", "main_milestones"):
        if not record[field]:
            del record[field]
    for field in ("aa_resolution_ns", "stat_authority_id", "stat_schedule_sha256"):
        if record[field] is None:
            del record[field]
    return record


def preregister(design, blocks):
    blocks = tuple(blocks)
    _require(blocks and len({block.block_id for block in blocks}) == len(blocks) and
             len({block.session_id for block in blocks}) == len(blocks),
             "blocks and independent sessions must be unique")
    ordered = sorted(blocks, key=lambda block: block.block_id)
    return _seal(
        PREREGISTRATION, design=_design_record(design), blocks=[asdict(block) for block in ordered],
        endpoints={
            "primary": "verified_outer_p95_ns",
            "secondary": ["paired_median_ns", "paired_median_pct", "work_wall_pct", "full_wall_pct",
                          "work_goodput_loss_pct", "full_goodput_loss_pct", "p50_delta_ns",
                          "p50_delta_pct", "cpu_pct"],
            "estimator": "nearest_rank", "confidence": 0.95,
            "resampling": "paired_whole_blocks_within_stratum",
            "reference": design.reference_profile,
        },
    )


def _registration(seal):
    record = seal.record(PREREGISTRATION)
    design = Design(**record["design"])
    blocks = [Block(**{**block, "offsets_ns": tuple(block["offsets_ns"])}) for block in record["blocks"]]
    rebuilt = preregister(design, blocks)
    new_fields = ("reference_profile", "baseline_id", "candidate_id")
    if all(field not in record["design"] for field in new_fields) and (
        design.candidate_profile == "off"
    ) == (design.mode == "aa"):
        legacy = rebuilt.record(PREREGISTRATION)
        for field in new_fields:
            del legacy["design"][field]
        del legacy["endpoints"]["secondary"][-3:]
        rebuilt = Seal(_canonical(legacy))
    _require(rebuilt == seal, "invalid preregistration")
    return design, blocks


def assign(registration):
    """Randomize balanced AB/BA within each stratum, before outcomes exist."""
    design, blocks = _registration(registration)
    rng = random.Random(design.seed)
    strata = defaultdict(list)
    for block in blocks:
        strata[block.stratum].append(block)
    output = []
    for stratum in sorted(strata):
        cohort = strata[stratum]
        orders = ["AB", "BA"] * (len(cohort) // 2)
        if len(cohort) % 2:
            orders.append(rng.choice(("AB", "BA")))
        rng.shuffle(orders)
        for block, order in zip(cohort, orders):
            attempts = [
                {"attempt_id": f"{block.block_id}:{arm}:{slot}", "arm": arm,
                 "slot": slot, "offset_ns": offset}
                for arm in order for slot, offset in enumerate(block.offsets_ns)
            ]
            output.append({"block_id": block.block_id, "session_id": block.session_id,
                           "stratum": stratum, "order": order, "attempts": attempts})
    return _seal(ASSIGNMENTS, registration=registration.digest, blocks=output)


@dataclass(frozen=True)
class Source:
    cut_id: str
    digest: str
    line: int

    def __post_init__(self):
        _require(_sha(self.cut_id) and _sha(self.digest) and _uint(self.line) and self.line > 0,
                 "sealed source coordinate required")


@dataclass(frozen=True)
class Tick:
    clock: str
    ns: int

    def __post_init__(self):
        _require(_id(self.clock) and _uint(self.ns), "invalid monotonic tick")


@dataclass(frozen=True)
class Arrival:
    attempt_id: str
    witness_id: str
    offered: Tick
    source: Source


@dataclass(frozen=True)
class Finish:
    """Lifecycle finish and independent oracle outcome.

    An oracle rejection after native COMPLETED uses disposition="completed"
    with oracle_verified=False. It stays in the scheduled denominator and
    earns no verified success.
    """

    attempt_id: str
    witness_id: str
    started: Tick | None
    finished: Tick
    disposition: str
    source: Source
    output_sha256: str | None = None
    oracle_sha256: str | None = None
    oracle_verified: bool = False

    def __post_init__(self):
        _require(self.disposition in {"completed", "rejected", "failed", "stopped", "censored"},
                 "unknown terminal disposition")
        _require(all(value is None or _sha(value) for value in (
            self.output_sha256, self.oracle_sha256,
        )) and type(self.oracle_verified) is bool, "invalid terminal oracle fields")


@dataclass(frozen=True)
class Window:
    block_id: str
    arm: str
    session_id: str
    witness_id: str
    opened: Tick
    work_end: Tick
    workflow_end: Tick
    source: Source
    process_cpu_ns: int | None = None
    collector_cpu_ns: int | None = None
    peak_buffer_bytes: int | None = None
    written_bytes: int | None = None
    flush_ns: int | None = None
    reducer_ns: int | None = None
    deferred_reducer_cpu_ns: int | None = None
    deferred_reducer_io_bytes: int | None = None
    owned_memory_psi_us: int | None = None
    owned_major_faults: int | None = None
    owned_minor_faults: int | None = None
    owned_workingset_refaults: int | None = None
    host_swap_in_pages: int | None = None
    host_swap_out_pages: int | None = None
    peak_rss_bytes: int | None = None
    min_host_mem_available_bytes: int | None = None

    def __post_init__(self):
        _require(all(value is None or _uint(value) for value in (
            getattr(self, field) for field in DIAGNOSTICS
        )), "invalid window diagnostic")


_RESOURCE_DIAGNOSTICS = (
    "owned_memory_psi_us", "owned_major_faults", "owned_minor_faults",
    "owned_workingset_refaults", "host_swap_in_pages", "host_swap_out_pages",
    "peak_rss_bytes", "min_host_mem_available_bytes",
)
DIAGNOSTICS = (
    "process_cpu_ns", "collector_cpu_ns", "peak_buffer_bytes", "written_bytes",
    "flush_ns", "reducer_ns", "deferred_reducer_cpu_ns", "deferred_reducer_io_bytes",
) + _RESOURCE_DIAGNOSTICS


@dataclass(frozen=True)
class Drain:
    block_id: str
    arm: str
    producer_id: str
    profile: str
    closed: Tick
    source: Source
    offered: int
    unsampled: int
    sampled: int
    emitted: int
    dropped: int
    drained: int
    disposition: str

    def __post_init__(self):
        _require(self.profile in PROFILES and self.disposition in {
            "ABSENT", "COMPLETE", "NO_SAMPLED_RECORDS", "OVERFLOW", "OPEN_CUT",
            "PENDING_DRAIN", "INVALID_REPLAY",
        }, "invalid recorder profile or close disposition")
        _require(all(_uint(getattr(self, field)) for field in DRAIN_COUNTS),
                 "invalid recorder counters")


DRAIN_COUNTS = ("offered", "unsampled", "sampled", "emitted", "dropped", "drained")
_ROW_CLASSES = {"arrivals": Arrival, "finishes": Finish, "windows": Window, "drains": Drain}
_TICK_FIELDS = {"clock": str, "ns": int}
NATIVE_GRAMMAR = {
    "kind": str, "native_key": str,
    "body": {
        "attempt_id": str, "witness_id": str, "block_id": str, "arm": str,
        "session_id": str, "producer_id": str, "profile": str, "disposition": str,
        "output_sha256": (str, type(None)), "oracle_sha256": (str, type(None)),
        "oracle_verified": bool,
        **dict.fromkeys(("finished", "opened", "work_end", "workflow_end", "closed"), _TICK_FIELDS),
        "started": (_TICK_FIELDS, type(None)), "offered": (_TICK_FIELDS, int),
        **dict.fromkeys(DIAGNOSTICS, (int, type(None))),
        **dict.fromkeys(DRAIN_COUNTS[1:], int),
    },
}


def export_policy(path, producer):
    """Register the allowlisted native trials JSONL format with custody."""
    from copy import deepcopy
    from engine.custody.archive import ExportPolicy

    return ExportPolicy(Path(path), producer, NATIVE_EVIDENCE, deepcopy(NATIVE_GRAMMAR),
                        ("native_key",), required=("kind", "body"))


def native_row(row):
    """Project the typed record to the harness export stored by custody."""
    kind = next((name for name, cls in _ROW_CLASSES.items() if type(row) is cls), None)
    _require(kind is not None, "unexpected trial evidence row")
    body = asdict(row)
    del body["source"]
    identity = row.attempt_id if kind in {"arrivals", "finishes"} else f"{row.block_id}:{row.arm}"
    return {"kind": kind, "native_key": f"{kind}:{identity}", "body": body}


def _decode_row(cls, record):
    props = dict(record)
    props["source"] = Source(**props["source"])
    for name in ("offered", "started", "finished", "opened", "work_end", "workflow_end", "closed"):
        if isinstance(props.get(name), dict):
            props[name] = Tick(**props[name])
    row = cls(**props)
    _require(
        _id(row.witness_id if cls is not Drain else row.producer_id) and (
            isinstance(row.attempt_id, str) if cls in (Arrival, Finish) else
            _id(row.block_id) and row.arm in ARMS
        ) and (cls is not Window or _id(row.session_id)),
        "invalid evidence identity",
    )
    ticks = {
        Arrival: ("offered",), Finish: ("finished",), Window: ("opened", "work_end", "workflow_end"),
        Drain: ("closed",),
    }
    _require(all(type(getattr(row, name)) is Tick for name in ticks[cls]) and
             (cls is not Finish or row.started is None or type(row.started) is Tick),
             "invalid evidence tick")
    return row


def seal_evidence(assignments, *, arrivals, finishes, windows, drains, origin, capture=None, stat_cut=None):
    """Seal typed evidence after owner-approved export. Origin is fixture or live."""
    assignments.record(ASSIGNMENTS)
    _require(origin in {"fixture", "live"}, "explicit evidence origin required")
    fields = {}
    for (name, cls), rows in zip(_ROW_CLASSES.items(), (arrivals, finishes, windows, drains)):
        encoded = []
        for row in rows:
            _require(type(row) is cls, "unexpected trial evidence row")
            record = asdict(row)
            _decode_row(cls, record)
            encoded.append(record)
        fields[name] = sorted(encoded, key=_canonical)
    if capture is not None:
        fields["capture"] = [
            {"block_id": block, "arm": arm, **asdict(binding)}
            for (block, arm), binding in sorted(capture.items())
        ]
        _capture_bindings(fields)
    if stat_cut is not None:
        _require(_sha(stat_cut), "invalid STAT authority cut")
        fields["stat_cut"] = stat_cut
    return _seal(EVIDENCE, assignments=assignments.digest, origin=origin, **fields)


def _capture_bindings(receipt):
    bindings, cuts = {}, set()
    for row in receipt.get("capture", ()):
        data = dict(row)
        block, arm = data.pop("block_id"), data.pop("arm")
        binding = CaptureBinding(**data)
        _require(_id(block) and arm in ARMS and (block, arm) not in bindings and
                 all(_id(value) for value in (binding.capture_source, binding.terminal_source, binding.generation)) and
                 all(_sha(value) and value not in cuts for value in (binding.capture_cut, binding.terminal_cut)),
                 "invalid native capture arm binding")
        bindings[block, arm] = binding
        cuts.update((binding.capture_cut, binding.terminal_cut))
    return bindings


def capture_cut_ids(evidence):
    """Return the native parents pinned by this trial evidence."""
    return {cut for binding in _capture_bindings(evidence.record(EVIDENCE)).values()
            for cut in (binding.capture_cut, binding.terminal_cut)}


def stat_cut_ids(evidence):
    digest = evidence.record(EVIDENCE).get("stat_cut")
    return {digest} if digest is not None else set()


def _indexed(rows, key, allowed):
    index = {}
    for row in rows:
        identity = key(row)
        _require(identity in allowed, "evidence refers to an unassigned attempt or arm")
        previous = index.setdefault(identity, row)
        _require(previous == row or native_row(previous) == native_row(row),
                 "conflicting immutable trial evidence")
    return index


def _offset(start, end):
    if start.clock != end.clock or end.ns < start.ns:
        return None
    return end.ns - start.ns


def _window_issue(window, block, design):
    if window is None:
        return "missing_window"
    if window.witness_id != design.witness_id or window.session_id != block["session_id"]:
        return "unbound_work_witness"
    if (_offset(window.opened, window.work_end) or 0) <= 0 or _offset(
        window.work_end, window.workflow_end
    ) is None:
        return "incomparable_or_invalid_window"
    return None


def _drain_issue(drain, window, design, arm):
    if drain is None:
        return "missing_close_witness"
    profile = design.reference_profile if arm == "A" else design.candidate_profile
    expected_producer = design.witness_id if profile == "off" else design.collector_id
    if drain.producer_id != expected_producer or drain.profile != profile:
        return "unbound_close_witness"
    if (_offset(window.work_end, drain.closed) is None or
            _offset(drain.closed, window.workflow_end) is None):
        return "close_outside_workflow_window"
    if (drain.offered != drain.unsampled + drain.sampled or
            drain.sampled != drain.emitted + drain.dropped or drain.drained > drain.emitted):
        return "counter_mismatch"
    if drain.drained != drain.emitted or drain.disposition in {"PENDING_DRAIN", "OPEN_CUT"}:
        return "incomplete_tail_drain"
    if drain.dropped or drain.disposition == "OVERFLOW":
        return "recorder_loss"
    if profile in ACTIVE_PROFILES:
        if drain.sampled and drain.disposition == "COMPLETE":
            return None
        return "missing_complete_sample"
    expected = "ABSENT" if profile == "off" else "NO_SAMPLED_RECORDS"
    if drain.disposition != expected or drain.offered:
        return "unexpected_reference_capture"
    return None


def _attempt(assignment, arrival, finish, window, design, *, floor_only=False):
    row = {**assignment, "offered": False, "started": False, "completed": False,
           "latency_ns": None, "time_to_failure_ns": None, "disposition": "pending", "reason": None,
           "arrival_source": None if arrival is None else asdict(arrival.source),
           "finish_source": None if finish is None else asdict(finish.source)}
    if finish is not None:
        row["terminal_disposition"] = finish.disposition
    elapsed = None if arrival is None or window is None else _offset(window.opened, arrival.offered)
    row["offered"] = elapsed is not None and arrival.witness_id == design.witness_id
    if finish is not None and finish.witness_id == design.witness_id and finish.disposition == "stopped":
        row.update(disposition="stopped", reason="owner_stop")
        if row["offered"]:
            row["time_to_failure_ns"] = _offset(arrival.offered, finish.finished)
            row["started"] = finish.started is not None
        return row
    if arrival is not None and (
        arrival.witness_id != design.witness_id or (window is not None and elapsed is None)
    ):
        row.update(disposition="rejected", reason="unbound_or_incomparable_arrival")
        return row
    if finish is not None and finish.witness_id != design.witness_id:
        row.update(disposition="rejected", reason="unbound_terminal")
        return row
    if window is None:
        row["reason"] = "missing_valid_window"
        return row
    followup = window.work_end.ns - (window.opened.ns + assignment["offset_ns"])
    if arrival is None:
        row["disposition"] = "missed" if followup >= design.horizon_ns else "pending"
        row["reason"] = "terminal_without_arrival" if finish is not None else "missing_arrival"
        return row
    off_schedule = abs(elapsed - assignment["offset_ns"]) > design.arrival_tolerance_ns
    if finish is None:
        if off_schedule:
            row.update(disposition="rejected", reason="off_schedule_arrival")
            return row
        row["disposition"] = "censored" if followup >= design.horizon_ns else "pending"
        row["reason"] = "missing_terminal"
        return row
    scheduled = Tick(window.opened.clock, window.opened.ns + assignment["offset_ns"])
    latency = _offset(scheduled if floor_only else arrival.offered, finish.finished)
    if (latency is None or _offset(finish.finished, window.work_end) is None or
            (finish.started is not None and (
                _offset(arrival.offered, finish.started) is None or
                _offset(finish.started, finish.finished) is None
            ))):
        row.update(disposition="rejected", reason="incomparable_or_invalid_terminal")
        return row
    row["started"] = finish.started is not None
    row["completed"] = finish.disposition == "completed"
    if off_schedule:
        row.update(disposition="rejected", reason="off_schedule_arrival")
    elif not floor_only and latency > design.horizon_ns:
        row.update(disposition="censored", reason="past_horizon")
    elif finish.disposition != "completed":
        row.update(disposition=finish.disposition, reason=finish.disposition,
                   time_to_failure_ns=latency if finish.disposition != "censored" else None)
        if floor_only and finish.disposition == "censored" and latency >= design.horizon_ns:
            row["reason"] = "horizon_timeout"
    elif (not row["started"] or not finish.oracle_verified or
          finish.oracle_sha256 != design.oracle_sha256 or finish.output_sha256 is None):
        row.update(disposition="rejected", reason="missing_or_failed_oracle")
    elif latency > design.horizon_ns:
        row.update(disposition="censored", reason="past_horizon")
    else:
        row.update(disposition="verified", latency_ns=latency, output_sha256=finish.output_sha256)
    return row


def _rank(ordered, probability):
    return ordered[math.ceil(probability * len(ordered)) - 1] if ordered else None


def _timing(values):
    ordered = sorted(values)
    return {
        "count": len(values),
        "p50_ns": _rank(ordered, .50),
        "p95_ns": _rank(ordered, .95),
        "p99_ns": _rank(ordered, .99),
    }


def _arm_rows(assigned, arrivals, finishes, windows, drains, design, *, floor_only=False):
    output = []
    for arm in ARMS:
        key = assigned["block_id"], arm
        window, drain = windows.get(key), drains.get(key)
        issue = _window_issue(window, assigned, design)
        attempts = [attempt for attempt in assigned["attempts"] if attempt["arm"] == arm]
        if issue is None and window.work_end.ns - window.opened.ns < attempts[-1]["offset_ns"]:
            issue = "window_ends_before_schedule"
        valid_window = window if issue is None else None
        attempts = [
            _attempt(item, arrivals.get(item["attempt_id"]), finishes.get(item["attempt_id"]),
                     valid_window, design, floor_only=floor_only)
            for item in attempts
        ]
        output.append({
            "arm": arm,
            "attempts": attempts,
            "window_issue": issue,
            "drain_issue": None if valid_window is None else _drain_issue(drain, window, design, arm),
            "window": None if window is None else asdict(window),
            "drain": None if drain is None else asdict(drain),
            "work_ns": None if valid_window is None else window.work_end.ns - window.opened.ns,
            "full_ns": None if valid_window is None else window.workflow_end.ns - window.opened.ns,
        })
    return output


def _reconcile(assignment, arrivals, finishes, windows, drains, design, *, floor_only=False):
    arms = _arm_rows(assignment, arrivals, finishes, windows, drains, design, floor_only=floor_only)
    by_arm = {row["arm"]: row for row in arms}
    order_issue = None
    if all(row["window_issue"] is None for row in arms):
        first, second = (by_arm[arm]["window"] for arm in assignment["order"])
        if _offset(Tick(**first["workflow_end"]), Tick(**second["opened"])) is None:
            order_issue = "incomparable_or_overlapping_block_order"
    pairs = []
    for a, b in zip(by_arm["A"]["attempts"], by_arm["B"]["attempts"]):
        reason = order_issue
        if reason is None and (a["disposition"] != "verified" or b["disposition"] != "verified"):
            reason = "unverified_arm"
        if reason is None and a["output_sha256"] != b["output_sha256"]:
            reason = "output_mismatch"
        pairs.append({
            "slot": a["slot"], "attempts": [a["attempt_id"], b["attempt_id"]],
            "reason": reason,
            "latencies_ns": None if reason else [a["latency_ns"], b["latency_ns"]],
        })
    return {**{key: assignment[key] for key in ("block_id", "session_id", "stratum", "order")},
            "order_issue": order_issue, "arms": arms, "pairs": pairs}


def _window_complete(block):
    return block["order_issue"] is None and all(
        not (row["window_issue"] or row["drain_issue"]) for row in block["arms"]
    )


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _difference(a, b):
    return None if a is None or b is None else b - a


def _relative(a, b):
    return None if a is None or b is None or a == 0 else 100 * (b - a) / a


_CPU_FIELDS = ("process_cpu_ns", "collector_cpu_ns", "deferred_reducer_cpu_ns")


def _total_cpu(arm):
    window = arm["window"]
    process, collector, deferred = (window[field] for field in _CPU_FIELDS)
    # Process CPU excludes the independently attributed collector and deferred reducer.
    if arm["drain"]["profile"] == "off":
        collector = 0 if collector is None else collector
        deferred = 0 if deferred is None else deferred
    if None in (process, collector, deferred):
        return None
    return process + collector + deferred


@dataclass(frozen=True)
class _BlockStats:
    stratum: str
    latencies: tuple
    differences: tuple
    relative: tuple
    unpaired: int
    work: tuple | None
    full: tuple | None
    useful: tuple | None
    cpu: tuple | None
    assigned_ranks: tuple = ()
    order: str | None = None


def _common_censoring(attempt):
    return attempt["disposition"] == "censored" and attempt["reason"] in {
        "past_horizon", "missing_terminal", "horizon_timeout",
    }


def _block_stats(block, *, floor_only=False):
    paired = [pair["latencies_ns"] for pair in block["pairs"] if pair["latencies_ns"] is not None]
    arms = block["arms"]
    complete = _window_complete(block)
    ranks = ()
    if floor_only:
        ranks = tuple(tuple(assigned_rank(
            [(row["attempt_id"], row["latency_ns"]) for row in arm["attempts"]
             if row["latency_ns"] is not None],
            len(arm["attempts"]), probability,
            common_censoring=complete and all(row["disposition"] == "verified" or _common_censoring(row)
                                 for row in arm["attempts"]),
        ) for arm in arms) for probability in (Fraction(19, 20), Fraction(1, 2)))
    return _BlockStats(
        block["stratum"],
        tuple(tuple(sorted(pair[i] for pair in paired)) for i in range(2)),
        tuple(sorted(b - a for a, b in paired)),
        tuple(sorted(_relative(a, b) for a, b in paired if a)),
        len(block["pairs"]) - len(paired),
        tuple(arm["work_ns"] for arm in arms) if complete else None,
        tuple(arm["full_ns"] for arm in arms) if complete else None,
        tuple(sum(row["disposition"] == "verified" for row in arm["attempts"])
              for arm in arms) if complete else None,
        tuple(_total_cpu(arm) for arm in arms) if complete else None,
        ranks,
        block["order"] if floor_only else None,
    )


def _tail_estimate(blocks, impute=None, *, floor_only=False):
    if floor_only:
        result = {}
        for index, name in enumerate(("p95", "p50")):
            ranks = [[rank["value_ns"] for rank in block.assigned_ranks[index]] for block in blocks]

            def middle(values):
                return median(map(Fraction, values)) if values and None not in values else None

            baseline, candidate = (middle([row[arm] for row in ranks]) for arm in range(2))
            paired = [None if None in row else row[1] - row[0] for row in ranks]
            relative = [_relative(*row) for row in ranks]
            key = "tail" if name == "p95" else name
            result.update({
                f"baseline_{name}_ns": baseline, f"candidate_{name}_ns": candidate,
                f"{key}_delta_ns": middle(paired),
                f"{key}_delta_pct": median(relative) if relative and None not in relative else None,
            })
        return result
    samples = [list(chain.from_iterable(block.latencies[i] for block in blocks)) for i in range(2)]
    if impute is not None:
        missing = sum(block.unpaired for block in blocks)
        for sample, value in zip(samples, impute, strict=True):
            sample.extend([value] * missing)
    for sample in samples:
        sample.sort()
    base_tail, candidate_tail = (_rank(sample, .95) for sample in samples)
    base_median, candidate_median = (_rank(sample, .50) for sample in samples)
    return {
        "baseline_p95_ns": base_tail, "candidate_p95_ns": candidate_tail,
        "tail_delta_ns": _difference(base_tail, candidate_tail),
        "tail_delta_pct": _relative(base_tail, candidate_tail),
        "baseline_p50_ns": base_median, "candidate_p50_ns": candidate_median,
        "p50_delta_ns": _difference(base_median, candidate_median),
        "p50_delta_pct": _relative(base_median, candidate_median),
    }


def _workflow_estimate(blocks):
    complete = [block for block in blocks if block.useful is not None]
    useful = [sum(block.useful[i] for block in complete) for i in range(2)]
    cpu = [sum(block.cpu[i] for block in complete)
           if complete and all(block.cpu[i] is not None for block in complete) else None
           for i in range(2)]
    stats = {
        "baseline_cpu_ns": cpu[0], "candidate_cpu_ns": cpu[1], "cpu_pct": _relative(*cpu),
    }
    for prefix in ("work", "full"):
        elapsed = [sum(getattr(block, prefix)[i] for block in complete) for i in range(2)]
        goodput = [_ratio(count * 10**9, duration) for count, duration in zip(useful, elapsed)]
        goodput_change = _relative(*goodput)
        stats.update({
            f"{prefix}_baseline_elapsed_ns": elapsed[0] if complete else None,
            f"{prefix}_candidate_elapsed_ns": elapsed[1] if complete else None,
            f"{prefix}_baseline_goodput_per_s": goodput[0],
            f"{prefix}_candidate_goodput_per_s": goodput[1],
            f"{prefix}_wall_pct": _relative(*elapsed),
            f"{prefix}_goodput_loss_pct": None if goodput_change is None else -goodput_change,
        })
    return stats


def _estimate(blocks, *, floor_only=False):
    relative = list(chain.from_iterable(block.relative for block in blocks))
    differences = list(chain.from_iterable(block.differences for block in blocks))
    if floor_only:
        differences = list(map(Fraction, differences))
    return {
        **_tail_estimate(blocks, floor_only=floor_only), **_workflow_estimate(blocks),
        "paired_median_ns": median(differences) if differences else None,
        "paired_median_pct": median(relative) if relative else None,
        "relative_pairs": len(relative),
    }


INTERVAL_METRICS = (
    "tail_delta_ns", "tail_delta_pct", "paired_median_ns", "paired_median_pct", "work_wall_pct",
    "full_wall_pct", "work_goodput_loss_pct", "full_goodput_loss_pct",
    "p50_delta_ns", "p50_delta_pct", "cpu_pct",
)
BUDGET_METRICS = (
    "tail_delta_pct", "work_wall_pct", "full_wall_pct",
    "work_goodput_loss_pct", "full_goodput_loss_pct",
)


def _bootstrap(blocks, design, *, sensitivity=False, floor_only=False):
    """Resample whole independent sessions, paired within each load stratum."""
    strata = defaultdict(list)
    for block in blocks:
        key = (block.stratum, block.order) if floor_only else block.stratum
        strata[key].append(block)
    strata = [strata[stratum] for stratum in sorted(strata)]
    rng = random.Random(design.seed)
    estimates = {metric: [] for metric in INTERVAL_METRICS}
    extremes = {"optimistic": (design.horizon_ns, 0), "pessimistic": (0, design.horizon_ns)}
    sensitivity_values = {
        case: {metric: [] for metric in ("tail_delta_ns", "tail_delta_pct")} for case in extremes
    } if sensitivity else {}
    for _ in range(design.resamples):
        sample = [rng.choice(group) for group in strata for _ in group]
        stats = _estimate(sample, floor_only=floor_only)
        _collect(estimates, stats)
        for case, values in sensitivity_values.items():
            _collect(values, _tail_estimate(sample, extremes[case]))
    return _intervals(estimates, design.resamples, floor_only=floor_only), {
        case: _intervals(values, design.resamples) for case, values in sensitivity_values.items()
    }


def _collect(estimates, stats):
    for metric, values in estimates.items():
        value = stats[metric]
        if value is not None:
            values.append(value)


def _intervals(estimates, resamples, *, floor_only=False):
    lower, upper = (Fraction(1, 40), Fraction(39, 40)) if floor_only else (.025, .975)
    for values in estimates.values():
        values.sort()
    return {
        metric: {
            "interval": None if len(values) != resamples else [
                _rank(values, lower), _rank(values, upper),
            ],
            "defined_resamples": len(values),
        }
        for metric, values in estimates.items()
    }


_DIAGNOSTIC_REDUCERS = {
    "peak_buffer_bytes": max, "peak_rss_bytes": max, "min_host_mem_available_bytes": min,
}


def _diagnostics(windows):
    diagnostics = {}
    for field in DIAGNOSTICS:
        observed = [row["window"][field] for row in windows
                    if row["window_issue"] is None and row["window"][field] is not None]
        reduce = _DIAGNOSTIC_REDUCERS.get(field, sum)
        diagnostics[field] = {"value": reduce(observed) if observed else None,
                              "observed_windows": len(observed), "expected_windows": len(windows)}
    return diagnostics


def _counts(blocks, arm):
    windows = [row for block in blocks for row in block["arms"] if row["arm"] == arm]
    attempts = [attempt for row in windows for attempt in row["attempts"]]
    dispositions = Counter(attempt["disposition"] for attempt in attempts)
    scheduled = len(attempts)
    verified = dispositions["verified"]
    paired = sum(pair["latencies_ns"] is not None for block in blocks for pair in block["pairs"])
    completed = sum(attempt["completed"] for attempt in attempts)
    counters = {
        field: sum(row["drain"][field] for row in windows if row["drain"] is not None)
        for field in DRAIN_COUNTS
    }
    observed_drains = sum(row["drain"] is not None for row in windows)
    matched_cpu = [row for row in windows
                   if row["window_issue"] is None and row["drain_issue"] is None and
                   row["window"]["collector_cpu_ns"] is not None]
    return {
        "scheduled": scheduled,
        "offered": sum(attempt["offered"] for attempt in attempts),
        "started": sum(attempt["started"] for attempt in attempts),
        "completed": completed, "completion_share": _ratio(completed, scheduled),
        "verified": verified, "verified_share": _ratio(verified, scheduled),
        "paired": paired, "paired_share": _ratio(paired, scheduled),
        "dispositions": {key: dispositions[key] for key in (
            "verified", "failed", "rejected", "stopped", "censored", "missed", "pending",
        )},
        "reasons": dict(Counter(attempt["reason"] for attempt in attempts if attempt["reason"])),
        "verified_latency": _timing([row["latency_ns"] for row in attempts if row["latency_ns"] is not None]),
        "time_to_failure": _timing([row["time_to_failure_ns"] for row in attempts
                                    if row["time_to_failure_ns"] is not None]),
        "diagnostics": _diagnostics(windows),
        "capture": {"counts": counters if observed_drains else None,
                    "observed_windows": observed_drains, "expected_windows": len(windows),
                    "drop_share_per_emitted": _ratio(counters["dropped"], counters["emitted"]),
                    "drop_share_per_sampled": _ratio(counters["dropped"], counters["sampled"]),
                    "collector_cpu_ns_per_emitted": _ratio(
                        sum(row["window"]["collector_cpu_ns"] for row in matched_cpu),
                        sum(row["drain"]["emitted"] for row in matched_cpu),
                    )},
    }


def _resolution(design, blocks, stats, counts, intervals, sensitivity, *, floor_only=False, origin=None):
    if any(row["dispositions"]["stopped"] for row in counts.values()):
        return "SAFETY_STOP"
    if any(not _window_complete(block) for block in blocks):
        return "INCOMPLETE_WORKFLOW"
    paired_blocks = sum(any(pair["latencies_ns"] is not None for pair in block["pairs"])
                        for block in blocks)
    if paired_blocks < design.min_blocks:
        return "INSUFFICIENT_PAIRS"
    observed = None
    if floor_only and design.mode == "decision":
        observed = _budget_resolution(design, intervals, floor_only=True)
        if observed == "EXCEEDS_TARGET":
            return observed
    if any(row["paired_share"] < design.min_coverage for row in counts.values()):
        return "INSUFFICIENT_COVERAGE"
    if design.mode == "pilot":
        return "PILOT"
    if floor_only and any(block.unpaired for block in stats):
        if design.mode == "aa" or any(
            pair["reason"] == "output_mismatch" for block in blocks for pair in block["pairs"]
        ):
            return "ATTRITION_UNRESOLVED"
    if design.mode == "aa":
        # A/A is a calibration witness. Use only complete paired latencies.
        if sensitivity:
            return "ATTRITION_UNRESOLVED"
        return _aa_floor_resolution(design, blocks, stats, intervals, floor_only=floor_only, origin=origin)

    if observed is None:
        observed = _budget_resolution(design, intervals, floor_only=floor_only)
    if not sensitivity:
        return observed
    resolutions = {
        _budget_resolution(design, {**intervals, **tail})
        for tail in sensitivity.values()
    }
    if resolutions == {observed}:
        return observed
    return "ATTRITION_UNRESOLVED"


def _aa_floor_resolution(design, blocks, stats, intervals, *, floor_only=False, origin=None):
    if len(blocks) < design.min_blocks:
        return "INSUFFICIENT_PAIRS"
    tail = intervals["tail_delta_ns"]["interval"]
    relative = [intervals[metric]["interval"] for metric in BUDGET_METRICS]
    if tail is None or any(bounds is None for bounds in relative):
        return "UNDEFINED_EFFECT"
    lo, hi = (tuple(exact_ns(bound) if isinstance(bound, dict) else bound for bound in tail)
              if floor_only else tail)
    margin = max(abs(lo), abs(hi), design.aa_resolution_ns or 0) if floor_only else design.min_worthwhile_ns
    if floor_only and origin == "live" and lo == hi and design.aa_resolution_ns is None:
        return "AA_CLOCK_RESOLUTION_UNPROVED"
    if not floor_only and (lo < -margin or hi > margin):
        return "AA_OUTSIDE_EQUIVALENCE"
    if (not floor_only and hi - lo > margin) or any(upper - lower > design.max_relative_ci_width_pct
                               for lower, upper in relative):
        return "INSUFFICIENT_PRECISION"

    strata = defaultdict(lambda: {"AB": [], "BA": []})
    for block, stat in zip(blocks, stats, strict=True):
        strata[stat.stratum][block["order"]].append(stat)
    for orders in strata.values():
        ab, ba = (_tail_estimate(cohort, floor_only=floor_only)["tail_delta_ns"] for cohort in orders.values())
        if ab is None or ba is None or abs(ab - ba) > margin:
            return "ORDER_SENSITIVE"

    if not floor_only and not _aa_tail_stable(stats, margin):
        return "INSUFFICIENT_TAIL_SUPPORT"
    return "NOISE_FLOOR"


def _aa_tail_stable(stats, margin):
    for arm in range(len(ARMS)):
        samples = [stat.latencies[arm] for stat in stats]
        pooled = sorted(chain.from_iterable(samples))
        tail = _rank(pooled, .95)
        low, high = tail - margin, tail + margin
        below, within = bisect_left(pooled, low), bisect_right(pooled, high)
        for block in samples:
            # Locate the leave-one-block-out rank using the remaining counts.
            rank = math.ceil(.95 * (len(pooled) - len(block)))
            if not below - bisect_left(block, low) < rank <= within - bisect_right(block, high):
                return False
    return True


def _budget_resolution(design, intervals, *, floor_only=False):
    adverse = [intervals[metric]["interval"] for metric in BUDGET_METRICS]
    tail = intervals["tail_delta_ns"]["interval"]
    if (any(bounds is not None and bounds[0] >= design.max_overhead_pct for bounds in adverse)
            or (tail is not None and tail[0] > design.max_tail_harm_ns)):
        return "EXCEEDS_TARGET"
    if tail is None or any(bounds is None for bounds in adverse):
        return "UNDEFINED_EFFECT"
    lo, hi = tail
    if (not floor_only and design.baseline_id != design.candidate_id and hi - lo > design.min_worthwhile_ns
            or any(upper - lower > design.max_relative_ci_width_pct for lower, upper in adverse)):
        return "INSUFFICIENT_PRECISION"
    if all(upper < design.max_overhead_pct for _, upper in adverse) and hi <= design.max_tail_harm_ns:
        return "UNDER_TARGET"
    return "TARGET_UNRESOLVED"


_AA_MATCH = (
    "path", "cell", "workload_sha256", "environment_sha256", "oracle_sha256",
    "stop_policy_sha256", "witness_id", "collector_id", "owner_binding_sha256",
    "horizon_ns", "arrival_tolerance_ns", "min_coverage", "baseline_id", "reference_profile",
)


def _noise_floor(aa, design, origin, blocks, *, floor_only=False):
    if aa is None:
        return None
    summary = aa.record(SUMMARY)
    prior = summary["design"]
    if (summary["resolution"] != "NOISE_FLOOR" or prior["mode"] != "aa" or
            summary["origin"] != origin or
             (origin == "live" and not summary["live_workflow_verified"]) or
            any(prior[field] != getattr(design, field) for field in _AA_MATCH) or
            any(prior.get(field, False) != getattr(design, field)
                for field in ("native_capture", "main_milestones")) or
            _load_weights(summary["blocks"]) != _load_weights(blocks) or
            set(summary["sessions"]).intersection(block["session_id"] for block in blocks)):
        return None
    by_stratum = summary["by_stratum"]
    eligible = {stratum: result["intervals"] for stratum, result in by_stratum.items()}
    if len(by_stratum) > 1:
        aa_design = Design(**prior)
        cohorts = defaultdict(list)
        for block in summary["blocks"]:
            cohorts[block["stratum"]].append(block)
        for stratum, cohort in cohorts.items():
            stats = [_block_stats(block, floor_only=floor_only) for block in cohort]
            if _aa_floor_resolution(aa_design, cohort, stats, eligible[stratum],
                                    floor_only=floor_only, origin=origin) != "NOISE_FLOOR":
                del eligible[stratum]
    result = {"summary": aa.digest, "bounds": summary["intervals"], "by_stratum": eligible}
    if floor_only:
        result["resolution_ns"] = prior.get("aa_resolution_ns")
    return result


def _load_profiles(blocks):
    return Counter(
        (block["stratum"], tuple(attempt["offset_ns"] for attempt in block["arms"][0]["attempts"]))
        for block in blocks
    )


def _load_weights(blocks):
    profiles = _load_profiles(blocks)
    divisor = math.gcd(*profiles.values())
    return {profile: count // divisor for profile, count in profiles.items()}


def _load_signature(blocks):
    return [[stratum, list(offsets)] for stratum, offsets in sorted(_load_profiles(blocks))]


def _native_parts(row):
    kind, body = row["kind"], row["body"]
    if kind in {"arrivals", "finishes"}:
        _require(isinstance(body["attempt_id"], str), "invalid native attempt")
        return kind, body["attempt_id"], body["witness_id"]
    if kind in {"windows", "drains"}:
        _require(_id(body["block_id"]) and body["arm"] in ARMS, "invalid native arm")
        producer = body["producer_id"] if kind == "drains" else body["witness_id"]
        return kind, (body["block_id"], body["arm"]), producer
    raise ValueError("unknown custody row kind")


def _closed_sources(archive, decoded, attempts, arms, witness_id):
    """Audit all referenced cuts and return issues and verified owner stop coordinates."""
    by_cut = defaultdict(dict)
    issues = set()
    for kind, rows in decoded.items():
        for row in rows:
            coordinate = row.source
            producer = row.producer_id if kind == "drains" else row.witness_id
            expected = (coordinate.digest, producer, native_row(row))
            if by_cut[coordinate.cut_id].setdefault(coordinate.line, expected) != expected:
                issues.add("conflicting_selected_coordinate")
    if not by_cut:
        issues.add("trial_source_coordinate_absent")

    variants = {}
    stops = []
    for cut_id, selected in sorted(by_cut.items()):
        try:
            cut = archive.read_cut(cut_id)
        except (ValueError, OSError):
            issues.add("unreadable_custody_cut")
            continue
        manifest = cut["manifest"]
        if manifest["status"] != "CLOSED" or manifest["native_schema"] != NATIVE_EVIDENCE:
            issues.add("unclosed_or_foreign_custody_cut")
            continue
        producer = manifest["producer"]
        seen_lines = set()
        for entry in cut["rows"]:
            row, coordinate = entry["row"], entry["coordinate"]
            line = coordinate["line"]
            try:
                kind, identity, row_producer = _native_parts(row)
                key_identity = ":".join(identity) if isinstance(identity, tuple) else identity
                _require(row["native_key"] == f"{kind}:{key_identity}" and row_producer == producer,
                         "unbound native custody row")
            except (KeyError, TypeError, ValueError):
                issues.add("invalid_native_custody_identity")
                continue
            if kind == "windows":
                # Older exports may omit diagnostic fields whose values were unknown.
                row = {**row, "body": {**dict.fromkeys(DIAGNOSTICS), **row["body"]}}
            matched = selected.get(line) == (coordinate["digest"], producer, row)
            if matched:
                seen_lines.add(line)
            key = producer, row["native_key"]
            if variants.setdefault(key, row) != row:
                issues.add("immutable_native_key_conflict")
            if identity not in (attempts if kind in {"arrivals", "finishes"} else arms):
                continue
            if not matched:
                issues.add("omitted_relevant_native_row")
            if kind == "finishes" and producer == witness_id and row["body"].get("disposition") == "stopped":
                stops.append({"kind": "independent_trial_stop", "attempt_id": identity,
                              "coordinate": coordinate})
                if not matched:
                    issues.add("omitted_owner_stop")
        if selected.keys() - seen_lines:
            issues.add("unverified_selected_coordinate")
    return issues, stops


def _audit_capture(archive, capture, assigned, design, finishes, windows, drains):
    issues, stops = set(), []
    arm_attempts = defaultdict(list)
    for block in assigned:
        for row in block["attempts"]:
            arm_attempts[block["block_id"], row["arm"]].append(row["attempt_id"])
    if capture.keys() != arm_attempts.keys():
        issues.add("capture_arm_coverage_unverified")
    if archive is None:
        return issues | {"capture_archive_required"}, stops

    native_attempts, native_windows = set(), defaultdict(list)
    for binding in capture.values():
        keys = {(binding.producer, attempt) for attempt in binding.attempts.values()}
        if native_attempts.intersection(keys):
            issues.add("capture_native_attempt_reused")
        native_attempts.update(keys)
        if binding.first:
            native_windows[binding.producer].append((binding.first, binding.last))
    for windows_by_producer in native_windows.values():
        ordered = sorted(windows_by_producer)
        if any(first <= previous_last for (_, previous_last), (first, _) in zip(ordered, ordered[1:])):
            issues.add("capture_native_window_overlaps")

    for arm, binding in capture.items():
        window, drain = windows.get(arm), drains.get(arm)
        attempts = arm_attempts.get(arm, ())
        if binding.attempts.keys() != set(attempts) or window is None or drain is None:
            issues.add("capture_arm_unbound")
            continue
        try:
            terminals = read_terminals(archive, binding, witness=design.witness_id)
        except (ValueError, OSError) as exc:
            issues.add(str(exc) if isinstance(exc, ValueError) else "capture_terminal_unreadable")
            continue
        expected = set(binding.attempts.values())
        if expected - terminals.keys():
            issues.add("capture_missing_terminal")
        if terminals.keys() - expected:
            issues.add("capture_unbound_terminal")
        for attempt, native in binding.attempts.items():
            if native not in terminals:
                continue
            entry = terminals[native]
            terminal, finish = entry["row"], finishes.get(attempt)
            if terminal["disposition"] == "STOPPED":
                stops.append({"kind": "native_capture_stop", "attempt_id": attempt,
                              "coordinate": entry["coordinate"]})
            if (finish is None or finish.started is None or finish.witness_id != design.witness_id
                    or finish.started.clock != window.opened.clock or finish.finished.clock != window.opened.clock
                    or (finish.started.ns, finish.finished.ns, finish.disposition.upper()) != (
                        terminal["start_ns"], terminal["finish_ns"], terminal["disposition"],
                    )):
                issues.add("capture_terminal_disagrees")
        try:
            counts, boundaries = read_capture(archive, binding, terminals, collector=design.collector_id)
        except (ValueError, OSError) as exc:
            issues.add(str(exc) if isinstance(exc, ValueError) else "capture_cut_unreadable")
            continue
        if counts != {field: getattr(drain, field) for field in DRAIN_COUNTS}:
            issues.add("capture_drain_disagrees")
        # Custody reconciles nonempty offers plus exclusions to the native window.
        sealed_count = binding.last - binding.first + 1 - counts["offered"] if counts["offered"] else None
        disposition = replay_status(counts, sealed_count)["disposition"]
        if drain.profile == "off" and disposition == "NO_SAMPLED_RECORDS":
            # The compiled-out arm records an independent ABSENT close witness.
            disposition = "ABSENT"
        if drain.disposition != disposition:
            issues.add("capture_drain_disposition_disagrees")
        if design.main_milestones and drain.profile == "sampled":
            selected = [binding.attempts[attempt] for attempt in attempts[::MAIN_MILESTONE_STRIDE]]
            if counts["offered"] != len(selected) or counts["sampled"] != len(selected) or (
                sorted(row["attempt"] for row in boundaries) != sorted(selected)
            ):
                issues.add("main_milestone_selection_unverified")
    return issues, stops


def _stratum_results(blocks, stats, design, point, intervals, noise, *, floor_only=False):
    strata = defaultdict(list)
    for block, stat in zip(blocks, stats, strict=True):
        strata[stat.stratum].append((block, stat))
    results = {}
    for stratum, group in sorted(strata.items()):
        strata_point, strata_intervals = point, intervals
        cohort, cohort_stats = zip(*group, strict=True)
        if len(strata) > 1:
            strata_point = _estimate(cohort_stats, floor_only=floor_only)
            strata_intervals, _ = _bootstrap(cohort_stats, design, floor_only=floor_only)
        aa = None
        if noise is not None and stratum in noise["by_stratum"]:
            aa = noise["by_stratum"][stratum]["tail_delta_pct"]["interval"]
        results[stratum] = {
            "blocks": len(group),
            "point": strata_point, "intervals": strata_intervals,
            "aa_relative_noise_floor_pct": None if aa is None else max(map(abs, aa)),
            "arm_diagnostics": {arm: _diagnostics([block["arms"][i] for block in cohort])
                                for i, arm in enumerate(ARMS)},
        }
    return results


def _stat_authority(archive, receipt, design, registration, assignments, blocks, finishes):
    digest = receipt.get("stat_cut")
    if archive is None or digest is None or design.stat_authority_id is None or design.stat_schedule_sha256 is None:
        return None, "stat_authority_missing"
    try:
        cut = archive.read_cut(digest)
        manifest = cut["manifest"]
        row, = cut["rows"]
        proof = row["row"]
        _require(manifest["status"] == "CLOSED" and manifest["native_schema"] == STAT_AUTHORITY
                 and manifest["producer"] == design.stat_authority_id
                 and (manifest["exact_field"] is None or proof.get(manifest["exact_field"]) == "EXACT")
                 and proof["registration_sha256"] == registration.digest
                 and proof["assignments_sha256"] == assignments.digest, "stat_authority_unbound")
        scheduled, observations = [], []
        proof_blocks = {row["block_id"]: row for row in proof["blocks"]}
        _require({key: (row["stratum"], row["order"]) for key, row in proof_blocks.items()}
                 == {row["block_id"]: (row["stratum"], row["order"]) for row in blocks},
                 "stat_block_roster_mismatch")
        captures = {entry["occurrence_id"]: entry for entry in proof["captures"]}
        _require(len(captures) == len(proof["captures"]), "stat_capture_inventory_conflict")
        referenced = set()
        for block in blocks:
            for arm in block["arms"]:
                window = arm["window"]
                _require(window is not None, "stat_schedule_window_missing")
                for attempt in arm["attempts"]:
                    identity = attempt["attempt_id"]
                    scheduled.append({"occurrence_id": identity, "block_id": block["block_id"],
                                      "position": block["order"].index(arm["arm"]), "arm": arm["arm"],
                                      "slot": attempt["slot"],
                                      "scheduled_ns": window["opened"]["ns"] + attempt["offset_ns"]})
                    if identity not in finishes:
                        status = "timeout" if _common_censoring(attempt) else "unresolved"
                        observations.append({"occurrence_id": identity, "status": status})
                        continue
                    finish = finishes[identity]
                    source = finish.source
                    coordinate = (source.cut_id, source.line, source.digest)
                    native = captures[identity]
                    _require(tuple(native["raw_coordinate"]) == coordinate, "stat_capture_coordinate_mismatch")
                    referenced.add(identity)
                    status = attempt["disposition"]
                    if status == "censored":
                        status = ("late" if attempt["reason"] == "past_horizon" else
                                  "timeout" if _common_censoring(attempt) else "failed")
                    elif status in {"rejected", "pending", "missed", "stopped"}:
                        status = "failed"
                    observations.append({"occurrence_id": identity, "status": status, **{
                        key: native[key] for key in ("raw_coordinate", "physical_id", "clock")
                    }, "verified_ns": finish.finished.ns})
        _require(proof["schedule"] == scheduled and captures.keys() == referenced and
                 sha256(canonical_bytes(proof["schedule"])).hexdigest() == design.stat_schedule_sha256,
                 "stat_external_schedule_or_capture_mismatch")
        certificate = certify(proof["blocks"], scheduled, observations, replication_unit=proof["replication_unit"],
                              horizon_ns=design.horizon_ns, clock=proof["clock"],
                              independent_leases=proof["independent_leases"])
        for block in blocks:
            windows = {arm["arm"]: arm["window"] for arm in block["arms"]}
            prior_end = None
            for arm, reset in zip(block["order"], proof_blocks[block["block_id"]]["resets"], strict=True):
                window = windows[arm]
                completed = reset["completed_ns"]
                _require(completed <= window["opened"]["ns"]
                         and (prior_end is None or prior_end <= completed), "unproved_lease_reset")
                prior_end = window["workflow_end"]["ns"]
        # The paired bootstrap samples whole blocks. A lease can supply one such block.
        _require(len(certificate["unit_ids"]) == len(blocks), "unproved_lease_independence")
        return {"cut_id": digest, "unit_ids": certificate["unit_ids"], "clock": certificate["clock"],
                "lease_ids": sorted(proof["independent_leases"]),
                "physical_ids": [row["physical_id"] for row in certificate["rows"]
                                 if row["physical_id"] is not None]}, None
    except (KeyError, TypeError, ValueError, OSError) as exc:
        reason = exc.args[0] if type(exc) is ValueError and exc.args else None
        return None, reason if _id(reason) else "stat_authority_unverified"


def matched_tail_floor(intervals, decision_resolution, aa_resolution):
    bounds = intervals["tail_delta_ns"]["interval"]
    if bounds is None:
        return None
    return max(decision_resolution or 0, aa_resolution or 0,
               *(abs(exact_ns(bound) if isinstance(bound, dict) else bound) for bound in bounds))


def _floor_gain(design, resolution, intervals, noise, strata):
    if resolution != "UNDER_TARGET":
        return "protected_outcome_or_support_unresolved"
    if noise is None or any(stratum not in noise["by_stratum"] for stratum in strata):
        return "matched_aa_floor_unavailable"
    resolutions = (design.aa_resolution_ns, noise["resolution_ns"])
    pooled_floor = matched_tail_floor(noise["bounds"], *resolutions)
    if pooled_floor is None:
        return "matched_aa_floor_unavailable"
    bounds = intervals["tail_delta_ns"]["interval"]
    if bounds is None:
        return "assigned_tail_unavailable"
    margins = [bounds[1] + pooled_floor]
    for stratum, result in strata.items():
        local = result["intervals"]["tail_delta_ns"]["interval"]
        local_floor = matched_tail_floor(noise["by_stratum"][stratum], *resolutions)
        if local_floor is None:
            return "matched_aa_floor_unavailable"
        if (local is None or local[1] > design.max_tail_harm_ns
                or local[0] > local_floor):
            return "protected_stratum_tail_unresolved"
        margins.append(local[1] + local_floor)
    worst = max(margins)
    if worst < 0:
        return "benefit_clears_matched_aa_floor"
    return "benefit_at_matched_aa_floor" if worst == 0 else "benefit_not_resolved_above_matched_aa_floor"


def summarize(registration, assignments, evidence, *, aa_trial=None, archive=None,
              verified_owner_binding_sha256=None, floor_only=False):
    """Reduce sealed inputs into assignment denominators, effects and provenance.

    Pass A/A as its three sealed inputs so it is reduced from original receipts.
    With an archive, audit each trial's referenced cuts and report discovered stops.
    Live labeling requires closed native rows and the digest supplied by the
    caller that independently verified the owner binding.
    """
    design, _ = _registration(registration)
    _require(floor_only or design.min_worthwhile_ns > 0, "invalid historical minimum worthwhile timing bound")
    _require(assign(registration) == assignments, "assignment disagrees with preregistration")
    assigned = assignments.record(ASSIGNMENTS)["blocks"]
    receipt = evidence.record(EVIDENCE)
    _require(receipt["assignments"] == assignments.digest and receipt["origin"] in {"fixture", "live"},
             "evidence disagrees with assignments")
    decoded = {kind: [_decode_row(cls, row) for row in receipt[kind]]
               for kind, cls in _ROW_CLASSES.items()}
    attempts = {row["attempt_id"] for block in assigned for row in block["attempts"]}
    arms = {(block["block_id"], arm) for block in assigned for arm in ARMS}
    arrivals = _indexed(decoded["arrivals"], lambda row: row.attempt_id, attempts)
    finishes = _indexed(decoded["finishes"], lambda row: row.attempt_id, attempts)
    windows = _indexed(decoded["windows"], lambda row: (row.block_id, row.arm), arms)
    drains = _indexed(decoded["drains"], lambda row: (row.block_id, row.arm), arms)
    blocks = [_reconcile(block, arrivals, finishes, windows, drains, design, floor_only=floor_only)
              for block in assigned]
    counts = {arm: _counts(blocks, arm) for arm in ARMS}
    stats = [_block_stats(block, floor_only=floor_only) for block in blocks]
    point = _estimate(stats, floor_only=floor_only)
    sensitivity_needed = (
        not floor_only and design.mode != "pilot" and counts["A"]["paired_share"] >= design.min_coverage
        and any(block.unpaired for block in stats)
    )
    origin = receipt["origin"]
    intervals, sensitivity = _bootstrap(stats, design, sensitivity=sensitivity_needed, floor_only=floor_only)
    resolution = _resolution(design, blocks, stats, counts, intervals, sensitivity,
                             floor_only=floor_only, origin=origin)
    custody_issues, custody_stops = set(), []
    if archive is not None:
        custody_issues, custody_stops = _closed_sources(archive, decoded, attempts, arms, design.witness_id)
    _require(aa_trial is None or design.mode == "decision", "A/A is a decision comparator")
    aa_summary = None if aa_trial is None else summarize(
        *aa_trial, archive=archive, verified_owner_binding_sha256=verified_owner_binding_sha256,
        floor_only=floor_only,
    )
    capture = _capture_bindings(receipt)
    if design.native_capture or capture:
        capture_issues, capture_stops = _audit_capture(
            archive, capture, assigned, design, finishes, windows, drains,
        )
        custody_issues.update(capture_issues)
        custody_stops.extend(capture_stops)
        if not design.native_capture:
            custody_issues.add("capture_not_preregistered")
    stat = None
    if floor_only and (origin == "live" or design.stat_authority_id is not None or receipt.get("stat_cut") is not None):
        stat, issue = _stat_authority(archive, receipt, design, registration, assignments, blocks, finishes)
        if issue:
            custody_issues.add(issue)
    if aa_summary is not None:
        if capture and capture_cut_ids(evidence).intersection(capture_cut_ids(aa_trial[2])):
            custody_issues.add("capture_native_cut_reused_by_aa")
        comparator = aa_summary.record(SUMMARY)
        custody_issues.update(comparator["custody_issues"])
        custody_stops.extend(comparator.get("custody_stops", ()))
        aa_stat = comparator.get("stat_authority")
        aa_resolution = comparator["design"].get("aa_resolution_ns")
        if (floor_only and design.aa_resolution_ns is not None and aa_resolution is not None
                and design.aa_resolution_ns != aa_resolution):
            custody_issues.add("aa_resolution_mismatch")
        if bool(stat) != bool(aa_stat):
            custody_issues.add("matched_aa_stat_authority_missing")
        if stat and aa_stat:
            if design.stat_authority_id != comparator["design"].get("stat_authority_id"):
                custody_issues.add("aa_stat_authority_mismatch")
            aa_physical = {tuple(native) for native in aa_stat["physical_ids"]}
            if aa_physical.intersection(map(tuple, stat["physical_ids"])):
                custody_issues.add("physical_capture_reused_by_aa")
            if stat["clock"] != aa_stat["clock"]:
                custody_issues.add("aa_stat_clock_mismatch")
            if set(stat["lease_ids"]).intersection(aa_stat["lease_ids"]):
                custody_issues.add("lease_reused_by_aa")
    if custody_stops:
        resolution = "SAFETY_STOP"
    elif custody_issues and resolution != "SAFETY_STOP":
        resolution = "UNVERIFIED_CUSTODY"
    noise = _noise_floor(aa_summary, design, origin, blocks, floor_only=floor_only)
    live_workflow_verified = (
        origin == "live" and archive is not None and verified_owner_binding_sha256 is not None and
        verified_owner_binding_sha256 == design.owner_binding_sha256 and not custody_issues and
        resolution not in {"INCOMPLETE_WORKFLOW", "SAFETY_STOP"}
    )
    measured = live_workflow_verified and design.baseline_id == design.candidate_id
    missing = []
    if not live_workflow_verified:
        missing.append("qualified_live_workflow")
    if noise is None and design.mode == "decision":
        missing.append("comparable_independent_aa")
    live_budget = resolution if measured and noise is not None and resolution in {
        "UNDER_TARGET", "EXCEEDS_TARGET",
    } else None
    tail_bounds = intervals["tail_delta_ns"]["interval"]
    pessimistic = sensitivity.get("pessimistic")
    if pessimistic is not None:
        tail_bounds = pessimistic["tail_delta_ns"]["interval"]
    if noise is not None and not floor_only:
        noise_delta = noise["bounds"]["tail_delta_ns"]["interval"]
        noise_floor = max(abs(bound) for bound in noise_delta)
    else:
        noise_floor = None
    worthwhile = (
        tail_bounds is not None and noise_floor is not None and
        tail_bounds[1] <= -design.min_worthwhile_ns and tail_bounds[1] < -noise_floor and
        resolution == "UNDER_TARGET"
    )
    if origin == "live" and not live_workflow_verified:
        worthwhile = False
    strata = _stratum_results(blocks, stats, design, point, intervals, noise, floor_only=floor_only)
    for block, block_stat in zip(blocks, stats, strict=True):
        workflow = _workflow_estimate([block_stat])
        block["ratios"] = {key: workflow[key] for key in (
            "work_wall_pct", "full_wall_pct", "work_goodput_loss_pct", "full_goodput_loss_pct",
        )}
        if floor_only:
            block["assigned_ranks"] = dict(zip(("p95", "p50"), block_stat.assigned_ranks, strict=True))
    overhead = {metric: {"point": point[metric], **intervals[metric]} for metric in BUDGET_METRICS}
    custody = {"custody_issues": sorted(custody_issues)}
    if custody_stops:
        custody["custody_stops"] = custody_stops
    result = dict(
        design=_design_record(design), origin=origin,
        registration=registration.digest, assignments=assignments.digest, evidence=evidence.digest,
        offered_load=_load_signature(blocks), sessions=[block["session_id"] for block in blocks],
        resolution=resolution, arms=counts, point=point, intervals=intervals, blocks=blocks,
        order_sensitivity={order: _estimate([stat for block, stat in zip(blocks, stats, strict=True)
                                            if block["order"] == order], floor_only=floor_only)
                           for order in ("AB", "BA")},
        by_stratum=strata, noise_floor=noise,
        tail_supports_worthwhile_gain=worthwhile,
        attrition_sensitivity=sensitivity,
        discordant_pairs=dict(Counter(pair["reason"] for block in blocks for pair in block["pairs"]
                                      if pair["reason"] is not None)),
        physical_overhead={"status": "MEASURED" if measured else MISSING,
                           "budget_resolution": live_budget, "metrics": overhead if measured else None},
        live_workflow_verified=live_workflow_verified, missing=missing, **custody,
    )
    if floor_only:
        reason = _floor_gain(design, resolution, intervals, noise, strata)
        result.update(gain_reason=reason, stat_authority=stat,
                      tail_supports_worthwhile_gain=reason == "benefit_clears_matched_aa_floor"
                      and (origin == "fixture" or live_workflow_verified))
        result = _wire_exact(result)
    return _seal(SUMMARY, **result)


def replay(summary, registration, assignments, evidence, *, aa_trial=None, archive=None,
           verified_owner_binding_sha256=None, floor_only=False):
    """Regenerate a summary from its pinned trial inputs and compare exact bytes."""
    rebuilt = summarize(
        registration, assignments, evidence, aa_trial=aa_trial, archive=archive,
        verified_owner_binding_sha256=verified_owner_binding_sha256,
        floor_only=floor_only,
    )
    _require(rebuilt == summary, "trial replay differs from sealed summary")
    return summary.record(SUMMARY)
