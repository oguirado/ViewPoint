"""Project an approved native row to work.event.v1 and reconcile immutable keys.

Call make_event after the producer adapter has authenticated the export and
established row closure and field provenance. The archive owns the original
bytes. The envelope stores their coordinate and a fingerprint of the native
JSON row, so identical rows in separate cuts have the same identity.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Any


SCHEMA = "work.event.v1"
KINDS = frozenset("""
    planned trial_assigned queued dispatched attempt_started tool_observed
    attempt_finished submitted reviewed revision_requested accepted
    used_downstream turn_observed wave_closed memory_synced
""".split())

PROJECTED_FIELDS = frozenset("""
    campaign_id logical_wave_id unit_id work_id revision_id parent_revision_id
    consumer_id dispatch_key wave_id slot_id attempt relaunch_of
    strategy_sha256 spec_sha256 task_sha256 pack_sha256 result_sha256
    artifact_sha256 actor role reason scope decision_policy effective_at_utc
    accepter acceptance_scope consumption_witness
    seat seat_model model effort permissions host route account phase loop_mode
    cache_mechanism prefix_id seed_id pair_id arm order corpus_sha256 rubric_sha256
    session_id message_id turn_id work_allocations duration_ms clock_source
    duration_observed censored wall_ms host_elapsed_ms provider_duration_ms
    stdout_bytes stdout_lines rc capped continuation target_equality
    usage_raw uncached_in cache_read cache_write total_in out cost_micro_usd
    cost_rem_pico cost_meaning cost_source provider_cost_present provider_cost_usd
    billing tariff tariff_date usage_missing flights_missing_usage
    flights_missing_cost usage_status cost_status accounting_status
    occurrence_id generation
""".split())

_ORIGIN_GRADES = frozenset(("observed", "derived", "attested", "missing"))
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(encoded: str) -> str:
    return sha256(encoded.encode("ascii")).hexdigest()


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _native_key(value: Any) -> str | int | tuple:
    parts = value if isinstance(value, (list, tuple)) else (value,)
    if not parts or not all(
        _nonempty(part) or (type(part) is int and part >= 0) for part in parts
    ):
        raise ValueError("native_key requires nonempty strings or nonnegative integers")
    return tuple(parts) if isinstance(value, (list, tuple)) else value


def _coordinate(
    digest: str | None, line: int | None, byte_range: Sequence[int] | None
) -> dict:
    if digest is not None and (
        not isinstance(digest, str) or not _SHA256.fullmatch(digest)
    ):
        raise ValueError("source_digest must be a lowercase SHA-256 digest")
    if line is not None and (type(line) is not int or line < 1):
        raise ValueError("source_line must be a positive integer")
    if byte_range is not None:
        if (
            not isinstance(byte_range, (list, tuple))
            or len(byte_range) != 2
            or any(type(offset) is not int for offset in byte_range)
            or not 0 <= byte_range[0] < byte_range[1]
        ):
            raise ValueError("source_byte_range must be a nonempty half-open range")
        byte_range = tuple(byte_range)
    coordinate = {"source_digest": digest}
    if line is not None or byte_range is None:
        coordinate["source_line"] = line
    if byte_range is not None:
        coordinate["source_byte_range"] = byte_range
    return coordinate


def _validate_projection(values: Mapping[str, Any], origins: Mapping[str, Mapping]) -> None:
    if values.keys() != origins.keys():
        raise ValueError("each projected field requires its own origin")
    for name, value in values.items():
        if name == "occurrence_id" and value is not None and not _nonempty(value):
            raise ValueError("occurrence_id must be nonempty")
        if name == "generation" and value is not None and (type(value) is not int or value < 0):
            raise ValueError("generation must be a nonnegative integer")
        if value is not None and name.endswith("_sha256") and (
            not isinstance(value, str) or not _SHA256.fullmatch(value)
        ):
            raise ValueError(f"{name} must be a lowercase SHA-256 digest")
        if name == "effective_at_utc" and value is not None and type(value) is not int:
            raise ValueError("effective_at_utc requires integer epoch milliseconds")
        origin = origins[name]
        if not isinstance(origin, Mapping) or origin.get("grade") not in _ORIGIN_GRADES:
            raise ValueError("invalid field origin grade")
        grade = origin["grade"]
        if grade == "missing":
            if value is not None or not _nonempty(origin.get("reason")):
                raise ValueError("missing fields require a null value and a reason")
        elif value is None:
            raise ValueError("null fields require a missing origin")
        if grade == "derived" and (
            not _nonempty(origin.get("reducer"))
            or not isinstance(origin.get("inputs"), (list, tuple))
            or not origin["inputs"]
            or origin.get("coverage") is None
        ):
            raise ValueError("derived fields require reducer, inputs and coverage")
        if grade == "attested" and not _nonempty(origin.get("actor")):
            raise ValueError("attested fields require the actor")


@dataclass(frozen=True, slots=True)
class Event:
    """Immutable snapshot. as_dict returns an independent JSON-compatible copy."""

    event_id: str
    native_row_digest: str
    claim_digest: str
    exact: bool
    _evidence_envelope: str
    ingested_at_utc: int

    def as_dict(self) -> dict:
        envelope = json.loads(self._evidence_envelope)
        envelope["ingested_at_utc"] = self.ingested_at_utc
        return envelope


def make_event(
    *,
    kind: str,
    producer: str,
    producer_version: str,
    native_schema: str,
    native_key: str | int | Sequence,
    native_row: Mapping[str, Any],
    closed: bool,
    attribution_grade: str,
    ingested_at_utc: int,
    observed_at_utc: int | None = None,
    source_digest: str | None = None,
    source_line: int | None = None,
    source_byte_range: Sequence[int] | None = None,
    attribution_reason: str | None = None,
    fields: Mapping[str, Any] | None = None,
    field_origins: Mapping[str, Mapping] | None = None,
) -> Event:
    """Build a closed-row envelope. UTC timestamps use epoch milliseconds.

    Only the grade "exact" can qualify for exact accounting and its reason
    must be null. Other grades require a reason. Coordinates refer to an
    immutable source, using a one-based line, a zero-based half-open byte
    range, or both. Missing coordinates leave a queryable partial event.
    """
    if closed is not True:
        raise ValueError("the native row must be closed")
    if kind not in KINDS:
        raise ValueError("unknown event kind")
    if not all(map(_nonempty, (producer, producer_version, native_schema, attribution_grade))):
        raise ValueError("producer, producer_version, native_schema and attribution_grade are required")
    if attribution_grade == "exact" and attribution_reason is not None:
        raise ValueError("exact attribution requires a null reason")
    if attribution_grade != "exact" and not _nonempty(attribution_reason):
        raise ValueError("an inexact attribution requires a reason")
    if type(ingested_at_utc) is not int or (
        observed_at_utc is not None and type(observed_at_utc) is not int
    ):
        raise ValueError("UTC timestamps require integer epoch milliseconds")
    if not isinstance(native_row, Mapping):
        raise ValueError("native_row must be a JSON object")

    native_key = _native_key(native_key)
    event_id = _digest(_canonical((producer, native_schema, native_key)))
    native_row_digest = _digest(_canonical(dict(native_row)))
    coordinate = _coordinate(source_digest, source_line, source_byte_range)
    values = dict(fields or {})
    origins = dict(field_origins or {})
    if not values.keys() <= PROJECTED_FIELDS:
        raise ValueError("unsupported projected field")
    origins.setdefault(
        "observed_at_utc",
        {"grade": "missing", "reason": "producer observation time absent"}
        if observed_at_utc is None else {"grade": "observed"},
    )
    _validate_projection({"observed_at_utc": observed_at_utc, **values}, origins)
    claim_digest = _digest(_canonical((kind, observed_at_utc, values)))

    coverage_reasons = []
    if source_digest is None:
        coverage_reasons.append("missing_source_digest")
    if source_line is None and source_byte_range is None:
        coverage_reasons.append("missing_source_position")
    if attribution_grade != "exact":
        coverage_reasons.append("inexact_attribution")
    exact = not coverage_reasons

    envelope = {
        "schema": SCHEMA,
        "event_id": event_id,
        "kind": kind,
        "producer": producer,
        "producer_version": producer_version,
        "native_schema": native_schema,
        "native_key": native_key,
        "native_row_digest": native_row_digest,
        **coordinate,
        "observed_at_utc": observed_at_utc,
        "attribution_grade": attribution_grade,
        "attribution_reason": attribution_reason,
        "coverage_status": "EXACT" if exact else "PARTIAL",
        "coverage_reasons": coverage_reasons,
        **values,
        "field_origins": origins,
    }
    return Event(
        event_id, native_row_digest, claim_digest, exact, _canonical(envelope), ingested_at_utc
    )


class EventLedger:
    """In-memory reconciliation over a closed input cut.

    Finalize the input cut before aggregating exact_events. Importing a
    contradictory native payload or projected claim retracts the identity from that view.
    The evidence view retains distinct coordinates and grades for inspection.
    """

    def __init__(self) -> None:
        self._events: dict[str, dict[tuple[str, str], dict[str, Event]]] = {}
        self._duplicate_count = 0

    def add(self, event: Event) -> str:
        """Return INSERTED, DUPLICATE or CONFLICT for the native identity."""
        variants = self._events.setdefault(event.event_id, {})
        variant = (event.native_row_digest, event.claim_digest)
        copies = variants.get(variant)
        duplicate = copies is not None
        if copies is None:
            copies = {}
            variants[variant] = copies
        else:
            self._duplicate_count += 1
        copies.setdefault(event._evidence_envelope, event)
        if len(variants) > 1:
            return "CONFLICT"
        return "DUPLICATE" if duplicate else "INSERTED"

    @property
    def duplicate_count(self) -> int:
        """Count copies of known variants, including retries of conflicted keys."""
        return self._duplicate_count

    def event_ids(self) -> tuple[str, ...]:
        """Return all native identities, including partial and conflicting ones."""
        return tuple(sorted(self._events))

    def evidence(self, event_id: str) -> tuple[Event, ...]:
        return tuple(
            event
            for copies in self._events.get(event_id, {}).values()
            for event in copies.values()
        )

    def conflicts(self) -> dict[str, tuple[Event, ...]]:
        return {
            event_id: self.evidence(event_id)
            for event_id, variants in self._events.items()
            if len(variants) > 1
        }

    def exact_events(self) -> tuple[Event, ...]:
        exact = []
        for event_id in self.event_ids():
            variants = self._events[event_id]
            if len(variants) == 1:
                copies = next(iter(variants.values()))
                first = min((key for key, copy in copies.items() if copy.exact), default=None)
                if first is not None:
                    exact.append(copies[first])
        return tuple(exact)

    def partial_events(self) -> tuple[Event, ...]:
        """Return each retained partial copy, including upgraded or conflicted identities."""
        return tuple(
            event
            for event_id in self.event_ids()
            for event in self.evidence(event_id)
            if not event.exact
        )
