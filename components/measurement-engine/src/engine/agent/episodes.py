"""Replay owner-projected REA evidence from sealed custody cuts.

The projection contains opaque keys, digests, ticks and verdicts. Its schema
belongs to this reducer. A live producer binding must specify how the native
dispatch, independent oracle and durable receipt populate it.
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from types import MappingProxyType

from engine.contract.events import make_event
from engine.custody.archive import ArchiveError, ExportPolicy


def native_schema(role):
    return f"viewpoint.agent.{role}.v1"


_DIGEST = re.compile(r"[0-9a-f]{64}")
_OPAQUE = re.compile(r"[A-Za-z0-9_/][A-Za-z0-9_.:/@+-]{0,255}")
_TICK = {"clock_domain": str, "tick_ns": int}
_WINDOW = {"start": _TICK, "end": _TICK}
_OCCURRENCE = {
    "event_id": str, "frame_index": int, "pts_ns": int,
    "recording_sha256": str, "decoded_frame_sha256": str,
}
_BOUNDARIES = {
    "episode_start": _TICK, "dispatch": _TICK, "usable_result": _TICK, "episode_finish": _TICK,
}
_STAGES = (
    "queue", "planning", "model_selection", "discovery", "binding", "provider",
    "incorporation", "record", "replay", "journal_check", "timeline_compare",
    "vision_queue", "visual_compare", "decode_hash", "compare_marks",
    "segmentation", "ocr", "publication", "pose_witness", "pose_compare",
)
_BINDING = {
    "schema": str, "role": str, "episode_id": str, "attempt_id": str,
    "dispatch_key": str, "input_sha256": str,
}
_FRAME_ANALYSIS = {
    "frame_index": int, "pts_ns": int, "decode_hash_ns": int, "compare_marks_ns": int,
    "segmentation_ns": int, "ocr_ns": int, "publication_ns": int,
}
_QUALITY = {
    "widget_f1_ppm": int, "boundary_f1_ppm": int, "bordered_precision_ppm": int,
    "ocr_error_ppm": int, "ocr_errors": int, "missed_short_events": int,
}
_DISPATCH_EVIDENCE = {
    "call_count": int, "retry_count": int, "relaunch_of": str, "comparator_verdict": str,
    "fault_class": str, "frame_analysis": [_FRAME_ANALYSIS],
}
_ORACLE_EVIDENCE = {
    "max_pts_error_ns": int, "pose_error_world": (int, float), "quality": _QUALITY,
}
_CAPTURE_STATUS = frozenset({
    "COMPLETE", "OVERFLOW", "NO_SAMPLED_RECORDS", "OPEN_CUT", "PENDING_DRAIN", "INVALID_REPLAY",
})
_REQUIRED = {
    "assignment": {"requires_media": bool},
    "dispatch": {"outside_capsule": bool, "outcome": str, "occurrences": [_OCCURRENCE]},
    "oracle": {"independent": bool, "witness_id": str, "verdict": str, "occurrences": [_OCCURRENCE]},
    "receipt": {"receipt_id": str, "durable": bool, "repair_ids": [str]},
    "repair": {"repair_id": str, "bytes_written": int},
}
_OPTIONAL = {
    "assignment": {"parent_episode_id": str, "fault_class": str},
    "dispatch": {
        "result_sha256": str, "abstain_reason": str, "ticks": _BOUNDARIES,
        "stages": {stage: _WINDOW for stage in _STAGES},
        "stage_capture_status": str, "stage_capture_dropped": int, **_DISPATCH_EVIDENCE,
    },
    "oracle": {"result_sha256": str, "abstain_reason": str, **_ORACLE_EVIDENCE},
    "receipt": {"result_sha256": str, "committed": _TICK},
    "repair": {"window": _WINDOW},
}


def export_policy(path, role, producer):
    """Register a respective role's approved work-only export with custody."""
    required = _BINDING | _REQUIRED[role]
    keys = ("episode_id", "repair_id") if role == "repair" else ("episode_id",)
    return ExportPolicy(
        Path(path), producer, native_schema(role), required | _OPTIONAL[role], keys, tuple(required)
    )


def project_event(manifest, entry, *, producer_version, ingested_at_utc):
    """Project an authenticated closed Archive.read_cut row.

    The common fields are row-level claims. Decision coverage, episode binding
    and optional metrics remain available through replay and native coordinates.
    """
    if manifest["status"] != "CLOSED":
        raise ValueError("agent_cut_not_closed")
    row, coordinate = entry["row"], entry["coordinate"]
    role = row.get("role")
    if role not in _REQUIRED or manifest["native_schema"] != native_schema(role):
        raise ValueError("unbound_agent_role")
    policy = export_policy(".", role, manifest["producer"])
    policy.validate(row)
    if (not _valid_row(role, row) or manifest["key_fields"] != list(policy.key_fields)
            or coordinate["digest"] != manifest["object_digest"]
            or coordinate["source"] != manifest["source"]
            or coordinate["generation"] != manifest["generation"]
            or type(coordinate["line"]) is not int
            or not 1 <= coordinate["line"] <= manifest["rows"]):
        raise ValueError("invalid_agent_evidence")
    kinds = {
        "assignment": "trial_assigned", "dispatch": "tool_observed", "oracle": "reviewed",
        "receipt": "submitted", "repair": "tool_observed",
    }
    fields = {"work_id": row["episode_id"], "dispatch_key": row["dispatch_key"], "role": role}
    fields.update({key: row[key] for key in ("result_sha256", "relaunch_of") if key in row})
    abstaining = row.get("outcome") == "abstain" or row.get("verdict") == "abstain"
    if abstaining and "abstain_reason" in row:
        fields["reason"] = row["abstain_reason"]
    key = tuple(row[name] for name in policy.key_fields)
    return make_event(
        kind=kinds[role], producer=manifest["producer"], producer_version=producer_version,
        native_schema=manifest["native_schema"], native_key=key[0] if len(key) == 1 else key,
        native_row=row, closed=True, attribution_grade="exact", ingested_at_utc=ingested_at_utc,
        source_digest=coordinate["digest"], source_line=coordinate["line"], fields=fields,
        field_origins={name: {"grade": "observed"} for name in fields},
    )


@dataclass(frozen=True)
class Span:
    ns: int | None
    reason: str | None = None


def _valid_tick(tick):
    return bool(tick and tick.keys() == _TICK.keys() and tick["tick_ns"] >= 0)


def _span(start, end):
    if not (_valid_tick(start) and _valid_tick(end)):
        return Span(None, "missing_tick")
    if start["clock_domain"] != end["clock_domain"]:
        return Span(None, "incomparable_clocks")
    delta = end["tick_ns"] - start["tick_ns"]
    if delta < 0:
        return Span(None, "reversed_ticks")
    return Span(delta)


@dataclass(frozen=True)
class RepairCost:
    expected: int | None
    observed: int
    timed: int
    bytes_written: int | None
    total_ns: int | None
    spans: tuple[tuple[str, Span], ...]


def _repair_cost(receipt, repairs):
    expected = None if receipt is None else receipt["repair_ids"]
    spans = []
    for row in repairs:
        window = row.get("window", {})
        spans.append((row["repair_id"], _span(window.get("start"), window.get("end"))))
    spans.sort(key=lambda item: item[0])
    complete = expected is not None and len(expected) == len(repairs) and (
        set(expected) == {row["repair_id"] for row in repairs}
    )
    timed = [span.ns for _, span in spans if span.ns is not None]
    return RepairCost(
        None if expected is None else len(expected),
        len(repairs), len(timed),
        sum(row["bytes_written"] for row in repairs) if complete else None,
        sum(timed) if complete and len(timed) == len(repairs) else None,
        tuple(spans),
    )


def _valid_row(role, row):
    if (row["role"] != role or not _DIGEST.fullmatch(row["input_sha256"])
            or row.get("parent_episode_id") == row["episode_id"]):
        return False
    if "result_sha256" in row and not _DIGEST.fullmatch(row["result_sha256"]):
        return False
    if role == "repair":
        return row["bytes_written"] >= 0
    if role not in ("dispatch", "oracle"):
        return True
    if not all(
        occurrence.keys() == _OCCURRENCE.keys()
        and occurrence["frame_index"] >= 0 and occurrence["pts_ns"] >= 0
        and _DIGEST.fullmatch(occurrence["recording_sha256"])
        and _DIGEST.fullmatch(occurrence["decoded_frame_sha256"])
        for occurrence in row["occurrences"]
    ):
        return False
    if role == "dispatch":
        status = row.get("stage_capture_status")
        if status is not None and status not in _CAPTURE_STATUS:
            return False
        if any(row.get(name, 0) < 0 for name in ("call_count", "retry_count", "stage_capture_dropped")):
            return False
        frames = row.get("frame_analysis", [])
        return all(
            {"frame_index", "pts_ns"} <= frame.keys() and all(value >= 0 for value in frame.values())
            for frame in frames
        ) and all(
            left["frame_index"] < right["frame_index"] and left["pts_ns"] <= right["pts_ns"]
            for left, right in zip(frames, frames[1:])
        )
    return (row.get("max_pts_error_ns", 0) >= 0 and row.get("pose_error_world", 0) >= 0
            and all(0 <= value <= 1_000_000 if name.endswith("_ppm") else value >= 0
                    for name, value in row.get("quality", {}).items()))


def _ordered(occurrences):
    if len({item["event_id"] for item in occurrences}) != len(occurrences):
        return False
    return all(
        left["recording_sha256"] == right["recording_sha256"]
        and (
            (left["frame_index"] < right["frame_index"] and left["pts_ns"] <= right["pts_ns"])
            or (left["frame_index"] == right["frame_index"] and left["pts_ns"] == right["pts_ns"])
        )
        for left, right in zip(occurrences, occurrences[1:])
    )


def _identity(row):
    return row["attempt_id"], row["dispatch_key"], row["input_sha256"]


Interval = tuple[int, int]


@dataclass(frozen=True)
class StageAttribution:
    """Attribution within the outer episode for the stage windows that were recorded."""

    clock_domain: str | None = None
    stage_intervals: Mapping[str, Interval] = field(default_factory=lambda: MappingProxyType({}))
    exclusive_intervals: tuple[Interval, ...] = ()
    overlap_intervals: tuple[Interval, ...] = ()
    reason: str | None = "no_stage_windows"

    @property
    def exclusive_ns(self):
        if self.reason is None:
            return sum(end - start for start, end in self.exclusive_intervals)
        return None

    @property
    def overlap_ns(self):
        if self.reason is None:
            return sum(end - start for start, end in self.overlap_intervals)
        return None


def _stage_intervals(start, end, windows):
    """Return time outside the stage union and segments with coincident stages."""
    changes = {start: 0, end: 0}
    for low, high in windows:
        changes[low] = changes.get(low, 0) + 1
        changes[high] = changes.get(high, 0) - 1
    exclusive, overlap = [], []
    cursor, active = start, 0
    for at, delta in sorted(changes.items()):
        if cursor < at and active != 1:
            segments = exclusive if active == 0 else overlap
            if segments and segments[-1][1] == cursor:
                segments[-1] = (segments[-1][0], at)
            else:
                segments.append((cursor, at))
        cursor, active = at, active + delta
    return tuple(exclusive), tuple(overlap)


def _capture_unavailable(dispatch):
    status = dispatch.get("stage_capture_status")
    if status == "OVERFLOW" or dispatch.get("stage_capture_dropped", 0):
        return "collector_loss"
    if status not in (None, "COMPLETE"):
        return "collector_" + status.lower()
    return None


def _stage_attribution(stages, start, finish, spans, issues, unavailable):
    if unavailable:
        spans.update({name: Span(None, unavailable) for name in stages})
        return StageAttribution(reason=unavailable)
    if not stages:
        return StageAttribution(reason="no_stage_windows")

    outer_available = spans["episode_total"].ns is not None
    domain = start["clock_domain"] if outer_available else None
    intervals = {}
    for name, window in stages.items():
        low, high = window.get("start"), window.get("end")
        stage = _span(low, high)
        if stage.ns is not None and domain == low["clock_domain"]:
            interval = low["tick_ns"], high["tick_ns"]
            if start["tick_ns"] <= interval[0] <= interval[1] <= finish["tick_ns"]:
                intervals[name] = interval
            else:
                issues.add("stage_outside_episode")
                stage = Span(None, "stage_outside_episode")
        spans[name] = stage
    frozen = MappingProxyType(intervals)
    if intervals.keys() != stages.keys():
        return StageAttribution(domain, frozen, reason="unproven_stage_containment")
    exclusive, overlap = _stage_intervals(start["tick_ns"], finish["tick_ns"], intervals.values())
    return StageAttribution(domain, frozen, exclusive, overlap, reason=None)


def _timings(dispatch, receipt, issues, capture_unavailable):
    ticks = dispatch.get("ticks", {})
    start, finish = ticks.get("episode_start"), ticks.get("episode_finish")
    dispatched, usable = ticks.get("dispatch"), ticks.get("usable_result")
    endpoint_pairs = {
        "episode_to_usable": (start, usable),
        "episode_total": (start, finish),
        "episode_to_dispatch": (start, dispatched),
        "dispatch_to_usable": (dispatched, usable),
        "dispatch_to_finish": (dispatched, finish),
        "usable_to_finish": (usable, finish),
        "finish_to_durable_commit": (finish, (receipt or {}).get("committed")),
    }
    spans = {name: _span(*endpoints) for name, endpoints in endpoint_pairs.items()}
    if dispatch:
        boundary_reason = spans["episode_total"].reason
        if boundary_reason == "missing_tick":
            issues.add("missing_boundary_ticks")
        elif boundary_reason == "incomparable_clocks":
            issues.add("incomparable_boundary_clocks")
        if dispatched is not None or dispatch["outcome"] == "complete":
            reason = spans["episode_to_dispatch"].reason
            if reason == "missing_tick":
                issues.add("missing_dispatch_tick")
            elif reason == "incomparable_clocks":
                issues.add("incomparable_dispatch_clock")
    stages = _stage_attribution(
        dispatch.get("stages", {}), start, finish, spans, issues, capture_unavailable,
    )
    if any(span.reason == "reversed_ticks" for span in spans.values()):
        issues.add("reversed_ticks")
    return MappingProxyType(spans), stages


@dataclass(frozen=True)
class Episode:
    episode_id: str
    attempt_id: str | None
    parent_episode_id: str | None
    disposition: str
    issues: tuple[str, ...]
    abstain_reason: str | None
    spans: Mapping[str, Span]
    repair: RepairCost
    coordinates: tuple[dict, ...]
    dispatch_key: str | None = None
    input_sha256: str | None = None
    result_sha256: str | None = None
    witness_id: str | None = None
    receipt_id: str | None = None
    dispatch_outcome: str | None = None
    oracle_verdict: str | None = None
    abstain_source: str | None = None
    stage_capture_status: str | None = None
    stage_capture_dropped: int | None = None
    stage_attribution: StageAttribution = field(default_factory=StageAttribution)
    evidence: Mapping = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True)
class Replay:
    episodes: tuple[Episode, ...]
    cut_issues: tuple[tuple[str, str], ...]
    unassigned: tuple[dict, ...]

    @property
    def scheduled(self):
        return len(self.episodes)

    @property
    def verified(self):
        return sum(episode.disposition == "VERIFIED" for episode in self.episodes)


def _resolve(groups, assignment, issues):
    matched = {}
    for key, versions in groups.items():
        role, _ = key
        if len(versions) != 1:
            issues.add(f"conflicting_{role}")
            continue
        row = next(iter(versions.values()))
        if _identity(row) != _identity(assignment):
            issues.add(f"binding_mismatch_{role}")
            continue
        matched[key] = row
    return matched


def _verdict(dispatch, oracle, assignment, issues, diagnostics):
    outcome = dispatch["outcome"]
    if outcome == "abstain":
        return "ABSTAINED"
    if outcome == "timeout":
        return "UNCERTAIN"
    if outcome == "failed":
        return "REJECTED"
    if outcome != "complete":
        issues.add("invalid_dispatch_outcome")
        return "INCOMPLETE"
    if oracle is None or not oracle["independent"]:
        issues.add("missing_independent_oracle")
        return "INCOMPLETE"

    digest = dispatch.get("result_sha256")
    oracle_digest = oracle.get("result_sha256")
    verdict = oracle["verdict"]
    if verdict == "abstain":
        if oracle_digest is not None and oracle_digest != digest:
            issues.add("oracle_result_mismatch")
        return "ABSTAINED"
    if not digest:
        issues.add("missing_dispatch_result")
    if not digest or oracle_digest != digest:
        issues.add("oracle_result_mismatch")
        return "INCOMPLETE"

    occurrences = dispatch["occurrences"]
    if assignment["requires_media"] and not occurrences:
        issues.add("missing_occurrences")
    if verdict == "mismatch":
        diagnostics.add("oracle_mismatch")
        return "REJECTED"
    if verdict != "match":
        issues.add("invalid_oracle_verdict")
        return "INCOMPLETE"
    if "reordered_oracle_occurrences" in diagnostics or occurrences != oracle["occurrences"]:
        diagnostics.add("oracle_occurrence_mismatch")
    return "REJECTED" if diagnostics else "VERIFIED"


def _stated(groups, role):
    candidates = groups.get((role, None), {})
    return next(iter(candidates.values())) if len(candidates) == 1 else {}


def _question_evidence(assignment, dispatch, oracle, capture_unavailable):
    evidence = {name: dispatch[name] for name in _DISPATCH_EVIDENCE if name in dispatch}
    evidence.update({name: oracle[name] for name in _ORACLE_EVIDENCE if name in oracle})
    if "fault_class" in assignment:
        evidence["fault_class"] = assignment["fault_class"]
    if capture_unavailable is not None:
        evidence.pop("frame_analysis", None)
    elif "frame_analysis" in evidence:
        evidence["frame_analysis"] = tuple(MappingProxyType(frame) for frame in evidence["frame_analysis"])
    if "quality" in evidence:
        evidence["quality"] = MappingProxyType(evidence["quality"])
    return MappingProxyType(evidence)


def _episode(episode_id, groups, coordinates, incomplete_cuts, invalid_assignment):
    issues = {"incomplete_cut_set"} if incomplete_cuts else set()
    if invalid_assignment:
        issues.add("invalid_assignment")
    assignments = groups.get(("assignment", None), {})
    dispatch_outcome = _stated(groups, "dispatch").get("outcome")
    oracle_verdict = _stated(groups, "oracle").get("verdict")
    if len(assignments) != 1:
        if assignments:
            issues.add("conflicting_assignment")
        return Episode(
            episode_id, None, None, "INCOMPLETE", tuple(sorted(issues)), None,
            MappingProxyType({}), _repair_cost(None, []), coordinates,
            dispatch_outcome=dispatch_outcome, oracle_verdict=oracle_verdict,
        )
    assignment = next(iter(assignments.values()))
    rows = _resolve(groups, assignment, issues)
    dispatch = rows.get(("dispatch", None))
    oracle = rows.get(("oracle", None))
    receipt = rows.get(("receipt", None))
    repairs = [row for (role, _), row in rows.items() if role == "repair"]
    for role, row in (("dispatch", dispatch), ("receipt", receipt)):
        if row is None:
            issues.add(f"missing_{role}")
    if oracle is not None and not oracle["independent"]:
        issues.add("missing_independent_oracle")
    if receipt is not None and not receipt["durable"]:
        issues.add("receipt_not_durable")
    dispatch_data = dispatch or {}
    oracle_data = oracle or {}
    receipt_data = receipt or {}
    result = dispatch_data.get("result_sha256")
    if dispatch is not None:
        if not dispatch["outside_capsule"]:
            issues.add("inside_capsule")
        if receipt is not None and receipt.get("result_sha256") != result:
            issues.add("receipt_result_mismatch")
    repair = _repair_cost(receipt, repairs)
    if receipt is not None and repair.bytes_written is None:
        issues.add("repair_lineage_incomplete")
    if any(span.reason == "reversed_ticks" for _, span in repair.spans):
        issues.add("reversed_repair_ticks")
    capture_unavailable = _capture_unavailable(dispatch_data)
    spans, stages = _timings(
        dispatch_data, receipt_data if receipt_data.get("durable") else None, issues, capture_unavailable,
    )
    diagnostics = set()
    if dispatch is not None and not _ordered(dispatch["occurrences"]):
        diagnostics.add("reordered_occurrences")
    if oracle is not None and not _ordered(oracle["occurrences"]):
        diagnostics.add("reordered_oracle_occurrences")
    disposition = _verdict(dispatch, oracle, assignment, issues, diagnostics) if dispatch else "INCOMPLETE"
    if diagnostics and (dispatch_data.get("outcome") != "complete" or disposition == "ABSTAINED"):
        disposition = "INCOMPLETE"
    source = reason = None
    if dispatch_data.get("outcome") == "abstain":
        source, reason = "dispatch", dispatch_data.get("abstain_reason")
    elif dispatch_data.get("outcome") == "complete" and oracle_data.get("verdict") == "abstain":
        source, reason = "oracle", oracle_data.get("abstain_reason")
    if source is not None and reason is None:
        issues.add("missing_abstain_reason")
    return Episode(
        episode_id, assignment["attempt_id"], assignment.get("parent_episode_id"),
        "INCOMPLETE" if issues else disposition, tuple(sorted(issues | diagnostics)),
        reason, spans, repair, coordinates, dispatch_key=assignment["dispatch_key"],
        input_sha256=assignment["input_sha256"], result_sha256=result,
        witness_id=oracle_data.get("witness_id"), receipt_id=receipt_data.get("receipt_id"),
        dispatch_outcome=dispatch_outcome, oracle_verdict=oracle_verdict, abstain_source=source,
        stage_capture_status=dispatch_data.get("stage_capture_status"),
        stage_capture_dropped=dispatch_data.get("stage_capture_dropped"), stage_attribution=stages,
        evidence=_question_evidence(assignment, dispatch_data, oracle_data, capture_unavailable),
    )


def _independent_oracle(oracle, *participants):
    return oracle not in participants


def valid_action_binding(assignment):
    """Check the registered identities, target state and fence requirement."""
    return (
        isinstance(assignment, Mapping)
        and all(isinstance(value, str) and value.strip() for value in (
            assignment.get(field) for field in ("actor", "reader", "occurrence", "target", "clock")
        ))
        and assignment["actor"] != assignment["reader"]
        and assignment.get("state") is not None
        and type(assignment.get("fence_required", False)) is bool
    )


def verify_action_readback(assignment, action, readback):
    """Verify one scheduled action against an independent target observation."""
    if not valid_action_binding(assignment):
        return "invalid_action_assignment"
    if not isinstance(action, Mapping):
        return "action_unverified"
    if not isinstance(readback, Mapping):
        return "observer_loss"
    if not _independent_oracle(readback.get("producer"), assignment["actor"]):
        return "nonindependent_readback"
    if not readback.get("producer") or readback["producer"] != assignment["reader"]:
        return "wrong_reader"
    for row in (action, readback):
        if row.get("occurrence") != assignment["occurrence"]:
            return "wrong_action_occurrence"
        if row.get("target") != assignment["target"]:
            return "wrong_action_target"
        if row.get("clock") != assignment["clock"]:
            return "incomparable_clocks"
    if action.get("producer") != assignment["actor"] or action.get("status") != "completed":
        return "action_unverified"
    expected_state, actual_state = assignment["state"], readback.get("state")
    if actual_state != expected_state or (
        bool in (type(expected_state), type(actual_state)) and type(actual_state) is not type(expected_state)
    ):
        return "wrong_target_state"
    fence = action.get("fence")
    if assignment.get("fence_required") and (
        not isinstance(fence, str) or not fence.strip() or readback.get("fence") != fence
    ):
        return "action_fence_unverified"
    ticks = (assignment.get("offer_ns"), action.get("tick_ns"), readback.get("tick_ns"))
    if not all(type(tick) is int and tick >= 0 for tick in ticks) or not (
        ticks[0] <= ticks[1] < ticks[2]
    ):
        return "invalid_action_order"
    deadline = assignment.get("deadline_ns")
    if type(deadline) is not int or deadline < ticks[0]:
        return "invalid_action_deadline"
    if ticks[2] > deadline:
        return "late_readback"
    return None


def replay(archive, cut_ids, *, producers):
    """Replay assigned episodes with a trusted producer identifier for each role.

    The oracle producer must be separate from all other roles. Comparisons are
    local to a recorded monotonic domain. Unknown cross-domain time remains
    visible even when the content verdict can be independently verified.
    """
    required = _REQUIRED.keys() - {"repair"}
    if not required <= producers.keys() <= _REQUIRED.keys():
        raise ValueError("missing_or_unknown_producer_role")
    participants = (producer for role, producer in producers.items() if role != "oracle")
    if not _independent_oracle(producers["oracle"], *participants):
        raise ValueError("oracle_producer_must_be_independent")
    policies = {
        (producer, native_schema(role)): (role, export_policy(".", role, producer))
        for role, producer in producers.items()
    }
    episodes = defaultdict(lambda: defaultdict(dict))
    coordinates = defaultdict(list)
    cut_issues = set()
    invalid_assignments = set()
    for cut_id in sorted(set(cut_ids)):
        try:
            cut = archive.read_cut(cut_id)
        except ArchiveError as error:
            cut_issues.add((cut_id, str(error)))
            continue
        manifest = cut["manifest"]
        bound = policies.get((manifest["producer"], manifest["native_schema"]))
        if bound is None:
            cut_issues.add((cut_id, "unbound_producer_or_schema"))
            continue
        role, policy = bound
        if manifest["key_fields"] != list(policy.key_fields):
            cut_issues.add((cut_id, "unbound_native_key"))
            continue
        if manifest["status"] != "CLOSED":
            cut_issues.add((cut_id, manifest["reason"]))
        for entry in cut["rows"]:
            row, coordinate = entry["row"], entry["coordinate"]
            episode_id = row.get("episode_id") if isinstance(row, dict) else None
            safe_key = isinstance(episode_id, str) and _OPAQUE.fullmatch(episode_id) is not None
            if safe_key:
                coordinates[episode_id].append(coordinate)
            try:
                policy.validate(row)
                valid = _valid_row(role, row)
            except ArchiveError:
                valid = False
            if not valid:
                cut_issues.add((cut_id, "invalid_episode_row"))
                if safe_key and role == "assignment":
                    invalid_assignments.add(episode_id)
                continue
            key = role, row.get("repair_id")
            payload = json.dumps(row, sort_keys=True, separators=(",", ":"))
            episodes[episode_id][key][payload] = row

    results = []
    unassigned = []
    for episode_id, source_rows in sorted(coordinates.items()):
        groups = episodes.get(episode_id, {})
        invalid_assignment = episode_id in invalid_assignments
        if ("assignment", None) in groups or invalid_assignment:
            results.append(_episode(episode_id, groups, tuple(source_rows), bool(cut_issues), invalid_assignment))
        else:
            unassigned.extend(source_rows)
    return Replay(tuple(results), tuple(sorted(cut_issues)), tuple(unassigned))
