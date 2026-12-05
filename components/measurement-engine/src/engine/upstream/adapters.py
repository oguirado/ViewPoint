"""Read allowlisted custody cuts into the common envelope and count evidenced work.

Raw source registration and publication belong to custody. Native projections
retain coordinates into the sealed object. A Memory unit can carry its
producer-joined sync generation and journal anchor in the safe export.
Acceptance and consumption are
separate common events from the decision owner and its downstream consumers.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import math
import re

from engine.contract.events import (
    Event, EventLedger, _canonical, _digest, _validate_projection, make_event,
)
from engine.custody.archive import Archive, ArchiveError


_SCHEMAS = {
    "swarm.receipt.v1": ("swarm", "attempt_finished", ("wave_id", "slot_id", "attempt")),
    "swarm.wave.v1": ("swarm", "wave_closed", ("wave_id",)),
    "swarm.mark.v1": ("swarm", "reviewed", ()),
    "swarm.dag.v1": ("swarm", "tool_observed", ()),
    "newton.call/v1": ("newton-py", "tool_observed", ("row_id",)),
    "newton-ledger-summary/v1": ("newton-py", "tool_observed", ()),
    "newton-py-advice/v1": ("newton-py", "tool_observed", ()),
    "rumbo.campaign.v1": ("strategy", "planned", ()),
    "rumbo.strategy.v1": ("strategy", "planned", ("strategy_sha256",)),
    "rumbo.launch.v1": ("strategy", "planned", ("key",)),
    "rumbo.row.v1": ("strategy", "tool_observed", ("seq",)),
    "mem.unit.v2": ("memory", "tool_observed", ("id",)),
}
_ATTEMPT_KEY = ("wave_id", "slot_id", "attempt")
_SWARM_ATTEMPT_SCHEMA = "swarm.receipt.v1"
_SWARM_WAVE_SCHEMA = "swarm.wave.v1"
_LANE_COUNTS = frozenset("""
    lanes_total lanes_requested lanes_launched lanes_not_launched
    lanes_done lanes_failed lanes_no_pude lanes_censored
""".split())
_LANE_IDS = frozenset("""
    lanes_done_ids lanes_failed_ids lanes_no_pude_ids
""".split())
_NATIVE_LIFECYCLE_FIELDS = (
    _LANE_COUNTS | _LANE_IDS | frozenset("""
        cause worker_rc launched t_start_ms t_end_ms not_launched_why
        code outcome status partial submission_status
    """.split())
)
_APPEND_SCHEMAS = {"swarm.mark.v1", "newton-py-advice/v1"}
_PICO_PER_MICRO = 1_000_000
_SHA256 = re.compile(r"[0-9a-f]{64}")
_COUNTS = frozenset("""
    stdout_bytes stdout_lines uncached_in cache_read cache_write total_in out
    cost_micro_usd cost_rem_pico flights_missing_usage flights_missing_cost
""".split())
_TIMES = frozenset("wall_ms duration_ms host_elapsed_ms provider_duration_ms provider_cost_usd".split())
_WORK_FIELDS = """
    dispatch_key logical_wave_id unit_id work_id revision_id parent_revision_id
    spec_sha256 artifact_sha256
""".split()
_TIMING_FIELDS = """
    duration_ms duration_observed censored wall_ms host_elapsed_ms provider_duration_ms clock_source
""".split()
_AUTHORITY_FIELDS = "actor role scope decision_policy effective_at_utc".split()
_SWARM_FIELDS = """
    wave_id slot_id attempt relaunch_of seat seat_model model effort host route phase loop_mode
    permissions account cache_mechanism prefix_id seed_id pair_id arm order corpus_sha256 rubric_sha256
    pack_sha256 task_sha256 result_sha256 rc usage_raw cost_micro_usd cost_rem_pico
    cost_meaning cost_source provider_cost_present provider_cost_usd billing tariff tariff_date
    usage_missing usage_status cost_status accounting_status
""".split() + _WORK_FIELDS + _TIMING_FIELDS
_CALL_FIELDS = """
    dispatch_key wave_id slot_id attempt stdout_bytes stdout_lines rc capped continuation wall_ms
""".split()
_STRATEGY_FIELDS = """
    wave_id strategy_sha256 task_sha256 pack_sha256 result_sha256 seat effort relaunch_of reason
""".split() + _WORK_FIELDS + _TIMING_FIELDS + _AUTHORITY_FIELDS
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True, slots=True)
class SourceBinding:
    """Trusted registration metadata supplied alongside the custody allowlist."""

    producer_version: str
    campaign_id: str | None = None
    authoritative_journal: bool = False

    def __post_init__(self):
        if not _named(self.producer_version):
            raise ValueError("source binding requires a producer version")
        if self.campaign_id is not None and not _named(self.campaign_id):
            raise ValueError("source campaign identity must be nonempty")


@dataclass(frozen=True, slots=True)
class Ingestion:
    events: tuple[Event, ...]
    issues: tuple[dict, ...]
    attempt_event_ids: frozenset[str] | None = None

    def __post_init__(self):
        # Callers constructing a filtered view can supply matching IDs or let it derive them.
        if self.attempt_event_ids is None:
            object.__setattr__(self, "attempt_event_ids", frozenset(
                row["event_id"] for row in (event.as_dict() for event in self.events)
                if row["native_schema"] == _SWARM_ATTEMPT_SCHEMA and not _prelaunch(row)
            ))


def _named(value):
    return isinstance(value, str) and bool(value.strip())


def _key_part(name, value):
    if name in {"attempt", "seq", "last_seq"}:
        return type(value) is int and value >= 1
    if name.endswith("_sha256"):
        return isinstance(value, str) and _SHA256.fullmatch(value) is not None
    return _named(value)


def _terminal(row):
    outcome = row.get("outcome")
    return _named(outcome) and outcome not in {"pending", "running"}


def _budget_refusal(row):
    origins = row.get("field_origins")
    origin = origins.get("worker_rc", {}) if origins is not None else {}
    reported_worker_rc = (
        "worker_rc" in row if origins is None
        else origin.get("source_field") == "worker_rc" and origin.get("grade") == "missing"
        and origin.get("reason") == "producer_value_missing"
    )
    return (
        type(row.get("rc")) is int and row["rc"] == 6
        and row.get("cause") == "budget_reached"
        and reported_worker_rc and row["worker_rc"] is None
    )


def _prelaunch(row):
    return _terminal(row) and (
        row.get("launched") is False or _budget_refusal(row)
        or (_named(row.get("not_launched_why")) and row.get("worker_rc") is None)
    )


def _valid_native_field(name, value):
    if name in _LANE_COUNTS or name in {"t_start_ms", "t_end_ms"}:
        return type(value) is int and value >= 0
    if name in _LANE_IDS:
        return isinstance(value, list) and all(map(_named, value)) and len(set(value)) == len(value)
    if name in {"launched", "partial"}:
        return type(value) is bool
    if name == "worker_rc":
        return type(value) is int
    return _named(value)


def _millis(row):
    for name in ("observed_at_utc", "t_end_ms", "now_ms"):
        if type(row.get(name)) is int and row[name] >= 0:
            return row[name]
    stamp = row.get("timestamp")
    if _named(stamp):
        try:
            dt = datetime.fromisoformat(stamp)
        except ValueError:
            return None
        if dt.utcoffset() is not None:
            elapsed = dt - _EPOCH
            return elapsed.days * 86_400_000 + elapsed.seconds * 1000 + elapsed.microseconds // 1000
    return None


def _projection(schema, row, binding):
    fields, origins = {}, {}

    def put(name, value, source=None):
        reason = "producer_value_missing"
        if value is not None and (
            (name in _COUNTS and (type(value) is not int or value < 0))
            or (name == "cost_rem_pico" and value >= _PICO_PER_MICRO)
            or (name == "effective_at_utc" and type(value) is not int)
            or (name.endswith("_sha256") and (
                not isinstance(value, str) or not _SHA256.fullmatch(value)
            ))
            or (name in _TIMES and (
                type(value) not in (int, float) or value < 0
                or (type(value) is float and not math.isfinite(value))
            ))
        ):
            value, reason = None, "invalid_producer_value"
        fields[name] = value
        if value is None:
            origins[name] = {"grade": "missing", "reason": reason}
        else:
            origins[name] = {"grade": "observed"}
            if source:
                origins[name]["source_field"] = source

    def copy(names):
        for name in names:
            if name in row:
                put(name, row[name])

    if binding.campaign_id is not None:
        fields["campaign_id"] = binding.campaign_id
        origins["campaign_id"] = {"grade": "attested", "actor": "custody_export_registrar"}

    def copy_reason(fallback):
        if "reason" in row:
            put("reason", row["reason"])
        else:
            put("reason", row.get(fallback), fallback)

    if schema == _SWARM_ATTEMPT_SCHEMA:
        copy(_SWARM_FIELDS)
        copy_reason("outcome")
        for target, source in (("effort", "effort_requested"), ("clock_source", "wall_source")):
            if source in row:
                put(target, row[source], source)
        put("cost_micro_usd", row.get("cost_micro_usd"))
        usage = row.get("usage_norm")
        usage = usage if isinstance(usage, dict) else {}
        for name in ("uncached_in", "cache_read", "cache_write", "total_in", "out"):
            put(name, usage.get(name), f"usage_norm.{name}")
    elif schema in {_SWARM_WAVE_SCHEMA, "swarm.dag.v1"}:
        copy(_SWARM_FIELDS)
        fallback = "status" if schema == _SWARM_WAVE_SCHEMA else "state"
        copy_reason("submission_status" if "submission_status" in row else fallback)
    elif schema == "swarm.mark.v1":
        copy(("wave_id", "slot_id", "attempt", "revision_id", "seat", "seat_model", "model",
              "work_id", "unit_id", *_AUTHORITY_FIELDS))
        copy_reason("label")
    elif schema == "newton.call/v1":
        copy(_CALL_FIELDS)
        put("session_id", row.get("session"), "session")
        put("target_equality", row.get("read_target"), "read_target")
    elif schema == "newton-py-advice/v1":
        copy(("seat", "arm"))
        put("session_id", row.get("sid"), "sid")
    elif schema == "newton-ledger-summary/v1":
        copy(("usage_status", "cost_status", "accounting_status", "flights_missing_usage",
              "flights_missing_cost"))
    elif schema.startswith("rumbo."):
        copy(_STRATEGY_FIELDS)
        subject = row.get("subject")
        detail = row.get("detail")
        if schema == "rumbo.row.v1" and row.get("kind") == "decision" and row.get("rule") == "CLOSE":
            if isinstance(subject, dict):
                put("logical_wave_id", subject.get("wave"), "subject.wave")
            if isinstance(detail, dict):
                if "reason" not in row:
                    put("reason", detail.get("exit_state"), "detail.exit_state")
                put("strategy_sha256", detail.get("strategy_sha256"), "detail.strategy_sha256")
        elif "wave" in row:
            put("logical_wave_id", row["wave"], "wave")
        if schema == "rumbo.row.v1" and row.get("kind") == "dispatch":
            put("dispatch_key", row.get("key"), "key")
        pack = row.get("pack")
        if schema == "rumbo.launch.v1" and isinstance(pack, dict):
            put("pack_sha256", pack.get("sha256"), "pack.sha256")
    elif schema == "mem.unit.v2":
        put("unit_id", row.get("id"), "id")
        put("reason", row.get("status"), "status")
        put("revision_id", row.get("sync_generation"), "sync_generation")
    if schema in {_SWARM_ATTEMPT_SCHEMA, _SWARM_WAVE_SCHEMA, "swarm.dag.v1"}:
        for name in sorted(_NATIVE_LIFECYCLE_FIELDS):
            value = row.get(name)
            source = {"source_field": name} if name in row else {}
            if value is None:
                origin = {"grade": "missing", "reason": "producer_value_missing"}
            elif not _valid_native_field(name, value):
                value = None
                origin = {"grade": "missing", "reason": "invalid_producer_value"}
            else:
                origin = {"grade": "observed"}
            fields[name], origins[name] = value, {**origin, **source}
    return fields, origins


def _make_upstream_event(*, fields, field_origins, **kwargs):
    # The shared fix5 envelope has a fixed projection allowlist. Extend only
    # Swarm adapter events, retaining the common validation and claim digest.
    common = {name: value for name, value in fields.items() if name not in _NATIVE_LIFECYCLE_FIELDS}
    event = make_event(
        fields=common, field_origins={name: field_origins[name] for name in common}, **kwargs,
    )
    if len(common) == len(fields):
        return event
    envelope = event.as_dict()
    del envelope["ingested_at_utc"]
    observed = envelope["observed_at_utc"]
    origins = envelope["field_origins"] | field_origins
    _validate_projection({"observed_at_utc": observed, **fields}, origins)
    return replace(
        event,
        claim_digest=_digest(_canonical((envelope["kind"], observed, fields))),
        _evidence_envelope=_canonical({**envelope, **fields, "field_origins": origins}),
    )


def _adapt(manifest, entry, binding, ingested_at):
    row, coordinate = entry["row"], entry["coordinate"]
    schema = manifest["native_schema"]
    producer, kind, key_fields = _SCHEMAS[schema]
    append_key = (
        "append", coordinate["source"], coordinate["generation"], coordinate["source_byte_range"][0],
    )
    if key_fields:
        native_key = tuple(row.get(name) for name in key_fields)
        has_native_key = all(_key_part(name, value) for name, value in zip(key_fields, native_key))
    else:
        # Custody verifies the sealed registration and its key values on read.
        native_key = () if schema in _APPEND_SCHEMAS else tuple(
            row[name] for name in manifest["key_fields"]
        )
        has_native_key = bool(native_key)
    reason = None
    if not has_native_key:
        native_key = append_key
        reason = "native_identity_unbound"
    if schema == _SWARM_WAVE_SCHEMA and "submission_status" in row:
        if has_native_key:
            native_key = (*native_key, "submit")
        kind = "dispatched" if row.get("accepted") is True else "tool_observed"
    if schema == _SWARM_ATTEMPT_SCHEMA:
        if not _terminal(row):
            kind, reason = "tool_observed", "attempt_terminal_unproven"
        elif _prelaunch(row):
            kind = "tool_observed"
            if row.get("launched") is True or type(row.get("worker_rc")) is int:
                reason = "contradictory_launch_evidence"
    if schema == "swarm.mark.v1":
        reason = None if (
            binding.authoritative_journal
            and all(_key_part(name, row.get(name)) for name in _ATTEMPT_KEY)
            and _named(row.get("revision_id"))
        ) else "mark_journal_or_exact_revision_unbound"
    if schema == "newton.call/v1" and not (
        _named(row.get("dispatch_key"))
        and all(_key_part(name, row.get(name)) for name in _ATTEMPT_KEY)
    ):
        reason = "thread_overlap_only" if _named(row.get("session")) else "attempt_binding_missing"
    if schema == "newton-py-advice/v1":
        reason = "advice_exposure_only"
    if schema == "rumbo.row.v1":
        if binding.campaign_id is None or not binding.authoritative_journal:
            reason = "strategy_journal_or_campaign_unbound"
        if row.get("kind") == "dispatch":
            kind = "dispatched"
        elif row.get("kind") == "decision" and row.get("rule") == "CLOSE":
            detail = row.get("detail")
            if isinstance(detail, dict) and detail.get("exit_state") in ("met", "partial", "open"):
                kind = "wave_closed"
            else:
                reason = "invalid_close_exit_state"
    elif producer == "strategy" and binding.campaign_id is None:
        reason = "strategy_campaign_unbound"
    if schema == "mem.unit.v2":
        generation = row.get("sync_generation")
        if _named(generation) and _named(row.get("journal_anchor")):
            kind = "memory_synced"
            if has_native_key:
                native_key = (*native_key, generation)
        else:
            reason = "sync_generation_or_journal_anchor_missing"
        if binding.campaign_id is None:
            reason = "memory_campaign_unbound"
    if (producer == "strategy" or schema == "mem.unit.v2") and has_native_key:
        native_key = (binding.campaign_id, *native_key) if binding.campaign_id else append_key
    if len(native_key) == 1:
        native_key = native_key[0]
    if manifest["exact_field"] is not None and row.get(manifest["exact_field"]) != "EXACT":
        reason = reason or "producer_attribution_inexact"

    fields, origins = _projection(schema, row, binding)
    return _make_upstream_event(
        kind=kind, producer=producer, producer_version=binding.producer_version,
        native_schema=schema, native_key=native_key, native_row=row, closed=True,
        attribution_grade="partial" if reason else "exact", attribution_reason=reason,
        observed_at_utc=_millis(row), ingested_at_utc=ingested_at,
        source_digest=coordinate["digest"], source_line=coordinate["line"],
        source_byte_range=coordinate["source_byte_range"],
        fields=fields, field_origins=origins,
    )


def read_upstream(
    archive: Archive, cut_ids, *, bindings: dict[str, SourceBinding], ingested_at_utc: int,
) -> Ingestion:
    """Read sealed prefixes. Keep cut-level faults alongside available rows."""
    events, issues = [], []
    attempt_ids = set()
    for cut_id in dict.fromkeys(cut_ids):
        try:
            cut = archive.read_cut(cut_id)
        except ArchiveError as exc:
            issues.append({"cut_id": cut_id, "reason": str(exc)})
            continue
        manifest = cut["manifest"]
        schema = _SCHEMAS.get(manifest["native_schema"])
        binding = bindings.get(manifest["source"])
        if schema is None or schema[0] != manifest["producer"] or binding is None:
            issues.append({"cut_id": cut_id, "reason": "source_binding_missing_or_mismatched"})
            continue
        if manifest["status"] != "CLOSED":
            issues.append({"cut_id": cut_id, "reason": manifest["reason"]})
        is_attempt_cut = manifest["native_schema"] == _SWARM_ATTEMPT_SCHEMA
        for entry in cut["rows"]:
            event = _adapt(manifest, entry, binding, ingested_at_utc)
            events.append(event)
            if is_attempt_cut and not _prelaunch(entry["row"]):
                attempt_ids.add(event.event_id)
    return Ingestion(tuple(events), tuple(issues), frozenset(attempt_ids))


def _wave_key(row):
    return row.get("campaign_id"), row.get("wave_id")


def _revision_attempt_key(row):
    names = (*_ATTEMPT_KEY, "campaign_id", "work_id", "revision_id")
    if all(_key_part(name, row.get(name)) for name in names):
        return tuple(row[name] for name in names)
    return None


def _wave_throughput(waves, completed, accepted, consumed, incomplete):
    result = []
    for key, wave in sorted(waves.items(), key=lambda item: (item[0][0] or "", item[0][1])):
        start, end = wave.get("t_start_ms"), wave.get("t_end_ms")
        elapsed = end - start if start is not None and end is not None and end > start else None
        attempts = completed[key]
        slots = {row.get("slot_id") for row in attempts}
        done_ids = wave.get("lanes_done_ids")
        id_origin = wave["field_origins"].get("lanes_done_ids", {})
        joins = {_revision_attempt_key(row) for row in attempts}
        covered = (
            key not in incomplete and bool(attempts) and len(attempts) == len(slots) == wave.get("lanes_done")
            and id_origin.get("reason") != "invalid_producer_value"
            and (done_ids is None or slots == set(done_ids)) and None not in joins
        )
        accepted_revisions = (
            sorted({join[-2:] for join in joins}) if covered and joins <= accepted else None
        )
        used_revisions = accepted_revisions if joins <= consumed else None
        result.append({
            "campaign_id": key[0], "wave_id": key[1], "elapsed_ms": elapsed,
            "accepted_revisions": accepted_revisions, "used_revisions": used_revisions,
            "accepted_per_wave_hour": (
                len(accepted_revisions) * 3_600_000 / elapsed
                if elapsed is not None and accepted_revisions is not None else None
            ),
            "used_per_wave_hour": (
                len(used_revisions) * 3_600_000 / elapsed
                if elapsed is not None and used_revisions is not None else None
            ),
        })
    return result


def summarize(ingestion: Ingestion, *, lifecycle_events=(), authorized_accepters=frozenset()) -> dict:
    """Reduce a finalized cut. Accepter authority is a set of (campaign, actor) pairs."""
    ledger = EventLedger()
    identities = 0
    for events in (ingestion.events, lifecycle_events):
        for event in events:
            if ledger.add(event) == "INSERTED":
                identities += 1

    exact_by_schema = Counter()
    cost_pico_by_meaning = Counter()
    attempts = prelaunch_refusals = priced = incomplete_remainders = 0
    eligible_input = cache_read = covered_cache = invalid_cache = 0
    accepted, accepted_waves = set(), set()
    unlocated_acceptances, unlocated_uses = set(), set()
    waves, completed = {}, defaultdict(list)
    accepted_attempts, consumed_attempts = set(), set()
    lead_turns = 0
    for event in ledger.exact_events():
        row = event.as_dict()
        exact_by_schema[row["native_schema"]] += 1
        kind = row["kind"]
        if row["native_schema"] == _SWARM_WAVE_SCHEMA and kind == "wave_closed":
            waves[_wave_key(row)] = row
        if row["native_schema"] == _SWARM_ATTEMPT_SCHEMA and _prelaunch(row):
            prelaunch_refusals += 1
        if kind == "attempt_finished" and event.event_id in ingestion.attempt_event_ids:
            attempts += 1
            if row.get("outcome") == "done":
                completed[_wave_key(row)].append(row)
            if row.get("cost_micro_usd") is not None:
                priced += 1
                meaning = row.get("cost_meaning")
                meaning = meaning if _named(meaning) else "unspecified"
                # Earlier rows reported only whole micro-USD. Explicit nulls leave precision unknown.
                remainder = row.get("cost_rem_pico", 0)
                incomplete_remainders += remainder is None
                cost_pico_by_meaning[meaning] += row["cost_micro_usd"] * _PICO_PER_MICRO + (remainder or 0)
            read, total = row.get("cache_read"), row.get("total_in")
            origins = row["field_origins"]
            if (
                (read is not None and total is not None and read > total)
                or any(origins.get(name, {}).get("reason") == "invalid_producer_value"
                       for name in ("cache_read", "total_in"))
            ):
                invalid_cache += 1
            elif read is not None and total is not None:
                cache_read += read
                eligible_input += total
                covered_cache += 1
        elif kind == "turn_observed":
            lead_turns += 1
        elif kind in ("accepted", "used_downstream"):
            campaign = row.get("campaign_id")
            revision = (campaign, row.get("work_id"), row.get("revision_id"))
            if kind == "accepted":
                accepter, actor = row.get("accepter"), row.get("actor")
                explicit_scope, scope = row.get("acceptance_scope"), row.get("scope")
                if (
                    (accepter is not None and actor is not None and accepter != actor)
                    or (explicit_scope is not None and scope is not None and explicit_scope != scope)
                ):
                    continue
                accepter = actor if accepter is None else accepter
                scope = scope if explicit_scope is None else explicit_scope
                if not (_named(campaign) and _named(accepter) and (campaign, accepter) in authorized_accepters):
                    continue
                if scope == "wave":
                    wave = row.get("logical_wave_id") or row.get("wave_id")
                    if _named(wave):
                        accepted_waves.add((campaign, wave))
                elif scope in ("work", "revision") and all(map(_named, revision)):
                    accepted.add(revision)
                    join = _revision_attempt_key(row)
                    if join is not None:
                        accepted_attempts.add(join)
                    elif all(row.get(name) is None for name in _ATTEMPT_KEY):
                        unlocated_acceptances.add(revision)
            elif (
                all(map(_named, revision)) and _named(row.get("consumer_id"))
                and _named(row.get("consumption_witness"))
            ):
                join = _revision_attempt_key(row)
                if join is not None:
                    consumed_attempts.add(join)
                elif all(row.get(name) is None for name in _ATTEMPT_KEY):
                    unlocated_uses.add(revision)

    total_cost = total_remainder = None
    observed_attempts = len(ingestion.attempt_event_ids)
    if (
        not ingestion.issues and priced and priced == attempts == observed_attempts
        and not incomplete_remainders
        and len(cost_pico_by_meaning) == 1 and "unspecified" not in cost_pico_by_meaning
    ):
        total_cost, total_remainder = divmod(next(iter(cost_pico_by_meaning.values())), _PICO_PER_MICRO)

    conflicts = {
        key: [event.as_dict() for event in copies] for key, copies in ledger.conflicts().items()
    }
    incomplete_waves = (
        set(waves) if ingestion.issues
        else {_wave_key(row) for copies in conflicts.values() for row in copies}
    )
    used = (unlocated_acceptances & unlocated_uses) | {
        join[-3:] for join in accepted_attempts & consumed_attempts
    }
    return {
        "exact_by_schema": dict(exact_by_schema),
        "inexact_identities": identities - sum(exact_by_schema.values()) - len(conflicts),
        "conflicts": conflicts,
        "cut_issues": list(ingestion.issues),
        "attempts": attempts,
        "prelaunch_refusals": prelaunch_refusals,
        "observed_attempt_identities": observed_attempts,
        "priced_attempts": priced,
        "missing_price_attempts": attempts - priced,
        "incomplete_cost_remainder_attempts": incomplete_remainders,
        "known_cost_micro_usd_by_meaning": {
            meaning: pico // _PICO_PER_MICRO for meaning, pico in cost_pico_by_meaning.items()
        },
        "known_cost_rem_pico_by_meaning": {
            meaning: pico % _PICO_PER_MICRO for meaning, pico in cost_pico_by_meaning.items()
        },
        "total_cost_micro_usd": total_cost,
        "total_cost_rem_pico": total_remainder,
        "cache_share": cache_read / eligible_input if eligible_input else None,
        "cache_covered_attempts": covered_cache,
        "invalid_cache_attempts": invalid_cache,
        "accepted_work": len({revision[:2] for revision in accepted}),
        "accepted_waves": len(accepted_waves),
        "lead_turns": lead_turns,
        "used_work": len({revision[:2] for revision in used}),
        "wave_throughput": _wave_throughput(
            waves, completed, accepted_attempts, consumed_attempts, incomplete_waves,
        ),
    }


def replay_c1_fixture(cas, manifest, verdict_id, *, archive=None, run_dir=None, ingested_at_utc=0):
    """Reopen ordered C1 cuts against a separately held CAS manifest."""
    from engine.custody.c1_ipc_frames import (
        FIXTURE_SCHEMA, FRAME, IPC, ROLES, TIMING, TIMING_ROLES,
        _check_closed_loop, _fixture_metrics, _index, fixture_cut, reduce_fixture,
    )
    from engine.custody.capture import _uint
    from engine.lifecycle.stages import Assignment, Boundary, Cohort, Ownership, reconcile_cuts

    cas.verify(manifest)
    try:
        binding = manifest["verdicts"][verdict_id]
    except KeyError as exc:
        raise ArchiveError("c1_missing_binding") from exc
    spec = binding["recompute_spec"]
    if (not isinstance(spec, dict) or spec.get("schema") != FIXTURE_SCHEMA
            or not all(_named(spec.get(key)) for key in ("run", "clock"))):
        raise ArchiveError("c1_invalid_spec")
    roles = TIMING_ROLES if spec.get("cell") == TIMING else ROLES
    sources = spec.get("sources")
    digests = binding["operand_digests"]
    if (not isinstance(sources, dict) or sources.keys() != set(roles) or len(digests) != len(roles)
            or len(set(digests)) != len(roles)):
        raise ArchiveError("c1_role_binding")
    owners = [sources[role].get("owner") if isinstance(sources[role], dict) else None for role in roles]
    if not all(map(_named, owners)) or len(set(owners)) != len(roles):
        raise ArchiveError("c1_independent_owner_required")

    cuts, ledger = {}, EventLedger()
    for role, owner, digest in zip(roles, owners, digests, strict=True):
        source = sources[role]
        if not _named(source.get("producer_version")):
            raise ArchiveError("c1_role_binding")
        version = SourceBinding(source["producer_version"], campaign_id=spec["run"])
        encoded = cas.get(digest)
        cut = fixture_cut(encoded, cell=spec["cell"], run=spec["run"], role=role,
                          owner=owner, clock=spec["clock"])
        cuts[role] = cut
        for row in cut["rows"]:
            values = {key: row.get(key) for key in ("occurrence_id", "generation")}
            if not _named(values["occurrence_id"]) or not _uint(values["generation"]):
                raise ArchiveError("c1_unbound_occurrence")
            key = (spec["run"], role, values["occurrence_id"])
            if role == "collector":
                key += (row.get("op"),)
            if role == "witness" and spec["cell"] == FRAME:
                key += (row.get("reader"),)
            if not all(map(_named, key)):
                raise ArchiveError("c1_unbound_event_key")
            event = make_event(
                kind="trial_assigned" if role == "schedule" else "tool_observed",
                producer=owner, producer_version=version.producer_version, native_schema=FIXTURE_SCHEMA,
                native_key=key, native_row=row, closed=True, attribution_grade="exact",
                ingested_at_utc=ingested_at_utc, source_digest=digest,
                fields=values, field_origins={key: {"grade": "observed"} for key in values},
                source_byte_range=(0, len(encoded)),
            )
            if ledger.add(event) != "INSERTED":
                raise ArchiveError("c1_duplicate_occurrence")
    result = reduce_fixture(spec["cell"], cuts)
    result["events"] = ledger.exact_events()
    if "sink" in spec:
        if run_dir is None:
            raise ArchiveError("c1_missing_sink_directory")
        _replay_c1_sink(spec["cell"], spec["sink"], run_dir, cuts, result, ingested_at_utc)
    result["lifecycle"] = None
    if "lifecycle_cut_ids" in spec:
        if archive is None or spec["cell"] != IPC:
            raise ArchiveError("c1_missing_lifecycle_archive")
        ids = spec["lifecycle_cut_ids"]
        if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)):
            raise ArchiveError("c1_lifecycle_binding")
        boundaries = {}
        for cut_id in ids:
            sealed = archive.read_cut(cut_id)
            if (sealed["manifest"]["start_offset"] != 0
                    or sealed["manifest"]["status"] != "CLOSED"
                    or sealed["manifest"]["producer"] not in owners
                    or sealed["manifest"]["generation"] != spec["run"]):
                raise ArchiveError("c1_lifecycle_binding")
            for item in sealed["rows"]:
                try:
                    boundary = Boundary.from_archive(item)
                except (KeyError, TypeError, ValueError) as exc:
                    raise ArchiveError("c1_lifecycle_binding") from exc
                key = (boundary.attempt_id, boundary.stage)
                if key in boundaries or boundary.clock != spec["clock"]:
                    raise ArchiveError("c1_lifecycle_binding")
                boundaries[key] = boundary
        if any(row.get("reserved_bytes") is None for row in cuts["schedule"]["rows"]):
            raise ArchiveError("c1_invalid_lifecycle_assignment")
        try:
            assignments = [
                Assignment(row["occurrence_id"], Cohort("ssh", "local", reader="normal"),
                           owners[1], owners[2], owners[0], Ownership(row["session"], row["generation"]),
                           row["reserved_bytes"], row["image_id"], row["service_id"],
                           operation_id=row["operation_id"])
                for row in cuts["schedule"]["rows"]
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise ArchiveError("c1_invalid_lifecycle_assignment") from exc
        if {attempt for attempt, _ in boundaries} - {row.attempt_id for row in assignments}:
            raise ArchiveError("c1_lifecycle_unassigned")
        output = {row["occurrence_id"]: row for row in cuts["product"]["rows"]}
        witness = {row["occurrence_id"]: row for row in cuts["witness"]["rows"]}
        for row in cuts["schedule"]["rows"]:
            occurrence = row["occurrence_id"]
            finished = boundaries.get((occurrence, "finished"))
            if finished is None and result["dispositions"][occurrence] in ("verified", "partial_envelope"):
                result["dispositions"][occurrence] = "missing_lifecycle_terminal"
            for stage, tick in {
                "queued": row["due_ns"],
                "admitted": output.get(occurrence, {}).get("admission_ns"),
                "dispatched": output.get(occurrence, {}).get("work_ns"),
                "returned": output.get(occurrence, {}).get("work_end_ns"),
                "verified_effect": witness.get(occurrence, {}).get("terminal_ns"),
                "retired": witness.get(occurrence, {}).get("retired_ns"),
            }.items():
                boundary = boundaries.get((occurrence, stage))
                if boundary is not None and boundary.tick_ns != tick:
                    raise ArchiveError("c1_lifecycle_boundary_mismatch")
        lifecycle = reconcile_cuts(archive, assignments, ids)
        result["lifecycle"] = lifecycle
        for key, reason in result["dispositions"].items():
            attempt = lifecycle.attempts[key]
            if reason == "verified" and not attempt.verified_success:
                result["dispositions"][key] = "unverified_lifecycle"
            elif reason == "partial_envelope" and (
                attempt.admitted or not attempt.settled or attempt.outcome != "refused" or attempt.issues
            ):
                result["dispositions"][key] = "unverified_lifecycle"
    if "sink" in spec or result["lifecycle"] is not None:
        cell = spec["cell"]
        config = cuts["schedule"]["config"]
        schedule = _index(cuts["schedule"]["rows"])
        witnesses = _index(cuts["witness"]["rows"], reader=cell == FRAME)
        dispositions = result["dispositions"]
        _check_closed_loop(cell, config, schedule, witnesses, dispositions)
        result["stage_timings"] = {
            key: value for key, value in result["stage_timings"].items()
            if dispositions[key] == "verified"
        }
        if cell == FRAME:
            for (occurrence, _), reason in dispositions.items():
                if reason != "verified":
                    result["all_reader_elapsed_ns"][occurrence] = None
        result.update(_fixture_metrics(cell, config, schedule, witnesses, dispositions))
    return result


def _replay_c1_sink(cell, sink, run_dir, cuts, result, ingested_at_utc):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.capture import _require, _uint

    _require(isinstance(sink, dict) and sink.keys() == {"run_id", "manifest_sha256", "builds"}
             and isinstance(sink["builds"], dict)
             and all(_named(version) for version in sink["builds"].values()), "c1_sink_registration")
    replay = read_c1_sink(
        run_dir, run_id=sink["run_id"], manifest_sha256=sink["manifest_sha256"],
        bindings={name: SourceBinding(version) for name, version in sink["builds"].items()},
        ingested_at_utc=ingested_at_utc,
    )
    observed = {(row["producer"], row["native_key"][1]): row
                for row in (event.as_dict() for event in replay["events"])}
    expected = {row["occurrence_id"]: row for row in cuts["schedule"]["rows"]}
    linked, unjoined = set(), set()
    for row in cuts["product"]["rows"]:
        occ = row["occurrence_id"]
        if (cell == IPC and row.get("admitted") is False
                and not ({"sink_component", "sink_seq", "sink_row_digest"} & row.keys())):
            continue
        assigned = expected[occ]
        component, seq = row.get("sink_component"), row.get("sink_seq")
        _require(_named(component) and _uint(seq), "c1_sink_occurrence_unbound")
        key = component, seq
        native = observed.get(key)
        _require(native is not None and key not in linked and component == assigned.get("sink_component")
                 and native["native_row_digest"] == row.get("sink_row_digest")
                 and replay["streams"][component] == "ok", "c1_sink_occurrence_unbound")
        linked.add(key)
        if key in replay["coverage_gaps"]:
            _require(replay["coverage_gaps"][key] == assigned.get("sink_span"),
                     "c1_sink_occurrence_unbound")
            unjoined.add(occ)
            continue
        corr = assigned.get("sink_corr")
        _require(isinstance(corr, dict) and replay["spans"].get(key) == (assigned.get("sink_span"), corr)
                 and (corr.get("capsule_id"), corr.get("incarnation"), corr.get("proposal_id"))
                 == (assigned.get("session"), assigned["generation"], assigned.get("operation_id")),
                 "c1_sink_occurrence_unbound")
    for key, reason in result["dispositions"].items():
        if reason == "verified" and (key[0] if isinstance(key, tuple) else key) in unjoined:
            result["dispositions"][key] = "missing_sink_correlation"
    result["sink_events"] = replay["events"]
    result["sink_coverage_gaps"] = replay["coverage_gaps"]


def read_c1_sink(run_dir, *, run_id, manifest_sha256, bindings, ingested_at_utc=0):
    """Read the exact externally pinned CLOSED sink run and project native coordinates.

    Bindings are keyed by registered component. Product rows are observations
    suitable for joining with an external cut.
    """
    from hashlib import sha256
    from pathlib import Path
    from tools import sink_check
    from engine.custody.archive import _open_export
    from engine.custody.capture import _require, _uint

    names = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
    schema = sink_check.SCHEMA

    def reject(code, _detail):
        raise ArchiveError(f"c1_sink_contract:{code}")
    _require(isinstance(run_id, str) and names.fullmatch(run_id)
             and isinstance(manifest_sha256, str) and sink_check.SHA256.fullmatch(manifest_sha256)
             and isinstance(bindings, dict) and bindings and all(isinstance(component, str) and names.fullmatch(component)
                                  and isinstance(binding, SourceBinding)
                                  and sink_check.BUILD_HASH.fullmatch(binding.producer_version)
                                  for component, binding in bindings.items()), "c1_sink_registration")
    root = Path(run_dir).absolute()
    with _open_export(root / f"{run_id}.manifest.json") as (opened, _):
        data = opened.read()
    _require(sha256(data).hexdigest() == manifest_sha256.lower(), "c1_sink_manifest_digest")
    manifest = sink_check.parse_json(data, reject)
    sink_check.check_content(manifest, reject, manifest=True)
    paths = {f"{component}/{run_id}.jsonl": component for component in bindings}
    _require(isinstance(manifest, dict) and manifest.get("status") == "CLOSED"
             and isinstance(manifest.get("files"), dict) and manifest["files"].keys() == paths.keys(),
             "c1_sink_unclosed")
    env = manifest.get("env")
    _require(manifest.keys() == {"status", "files", "env"} and isinstance(env, dict)
             and all(name.startswith("VP_MEAS_") and isinstance(value, str)
                     for name, value in env.items()), "c1_sink_manifest_env")
    streams, spans, gaps, ledger = {}, {}, {}, EventLedger()
    for relative, component in paths.items():
        pin = manifest["files"][relative]
        version = bindings[component]
        with _open_export(root / relative) as (opened, _):
            data = opened.read()
        digest = sha256(data).hexdigest()
        _require(isinstance(pin, dict) and pin.keys() == {"sha256", "rows"} and data.endswith(b"\n")
                 and isinstance(pin["sha256"], str) and digest == pin["sha256"].lower(),
                 "c1_sink_stream_digest")
        lines = data.split(b"\n")[:-1]
        _require(len(lines) >= 2 and type(pin.get("rows")) is int and len(lines) == pin["rows"],
                 "c1_sink_stream_count")
        latest, offset, counters = 0, 0, {}
        for number, line in enumerate(lines, start=1):
            start, offset = offset, offset + len(line) + 1
            row = sink_check.parse_json(line + b"\n", reject, jsonl=True)
            sink_check.check_content(row, reject)
            _require(isinstance(row, dict) and
                     (row.get("schema"), row.get("component"), row.get("run_id"), row.get("clock"),
                      row.get("build")) == (schema, component, run_id, "monotonic", version.producer_version)
                     and type(row.get("seq")) is int and row["seq"] == number - 1
                     and _uint(row.get("pid"), minimum=1)
                     and _uint(row.get("t_mono_ns")) and row["t_mono_ns"] >= latest,
                     "c1_sink_stream_binding")
            latest = row["t_mono_ns"]
            kind = row.get("kind")
            allowed = (("run_open",) if number == 1 else ("run_close",) if number == len(lines)
                       else ("span", "counter", "gauge", "censored"))
            _require(kind in allowed, "c1_sink_stream_boundary")
            if kind == "run_close":
                _require(type(row.get("rows")) is int and row["rows"] == len(lines)
                         and row.get("status") in ("ok", "error", "killed"), "c1_sink_close")
                streams[component] = row["status"]
            sink_check.check_fields(row, kind, component, run_id, reject)
            key = component, row["seq"]
            missing_corr = kind == "span" and "corr" not in row
            if missing_corr:
                gaps[key] = row["name"]
            elif kind == "span":
                spans[key] = (row["name"], row["corr"])
            if kind == "counter":
                counter = row["pid"], row["name"]
                value = row["value"]
                _require(value >= counters.get(counter, value), "c1_sink_counter_decrease")
                counters[counter] = value
            event = make_event(
                kind="tool_observed", producer=component, producer_version=version.producer_version,
                native_schema=schema, native_key=(run_id, row["seq"]), native_row=row,
                attribution_grade="partial" if missing_corr else "exact",
                attribution_reason="missing_sink_correlation" if missing_corr else None,
                closed=True, ingested_at_utc=ingested_at_utc,
                source_digest=digest, source_line=number, source_byte_range=(start, offset),
            )
            if ledger.add(event) != "INSERTED":
                raise ArchiveError("c1_sink_duplicate_event")
    return {"streams": streams, "spans": spans, "coverage_gaps": gaps,
            "events": ledger.exact_events() + ledger.partial_events()}
