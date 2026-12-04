import json

import pytest

from engine.contract.events import EventLedger, make_event


SOURCE = "a" * 64
OTHER_CUT = "b" * 64


def row(**changes):
    native = {
        "row_id": "call-21",
        "dispatch_key": "dispatch-7",
        "wall_ms": 38,
        "stdout_bytes": 0,
        "provider_cost_usd": None,
    }
    native.update(changes)
    return native


def project(native=None, **changes):
    native = row() if native is None else native
    fields = {key: native[key] for key in (
        "dispatch_key", "wall_ms", "stdout_bytes", "provider_cost_usd",
    )}
    origins = {name: {"grade": "observed"} for name in fields}
    origins["provider_cost_usd"] = {
        "grade": "missing",
        "reason": "provider did not return price",
    }
    kwargs = {
        "kind": "tool_observed",
        "producer": "newton-py",
        "producer_version": "fixture-build",
        "native_schema": "newton.call/v1",
        "native_key": native["row_id"],
        "native_row": native,
        "closed": True,
        "attribution_grade": "exact",
        "observed_at_utc": 1795438800000,
        "ingested_at_utc": 1795438800100,
        "source_digest": SOURCE,
        "source_line": 7,
        "fields": fields,
        "field_origins": origins,
    }
    kwargs.update(changes)
    return make_event(**kwargs)


def test_closed_native_row_projects_to_common_envelope():
    event = project()
    envelope = event.as_dict()
    assert envelope == {
        "schema": "work.event.v1",
        "event_id": event.event_id,
        "kind": "tool_observed",
        "producer": "newton-py",
        "producer_version": "fixture-build",
        "native_schema": "newton.call/v1",
        "native_key": "call-21",
        "native_row_digest": event.native_row_digest,
        "source_digest": SOURCE,
        "source_line": 7,
        "observed_at_utc": 1795438800000,
        "ingested_at_utc": 1795438800100,
        "attribution_grade": "exact",
        "attribution_reason": None,
        "coverage_status": "EXACT",
        "coverage_reasons": [],
        "dispatch_key": "dispatch-7",
        "wall_ms": 38,
        "stdout_bytes": 0,
        "provider_cost_usd": None,
        "field_origins": {
            "dispatch_key": {"grade": "observed"},
            "wall_ms": {"grade": "observed"},
            "stdout_bytes": {"grade": "observed"},
            "observed_at_utc": {"grade": "observed"},
            "provider_cost_usd": {
                "grade": "missing",
                "reason": "provider did not return price",
            },
        },
    }
    assert json.loads(json.dumps(envelope)) == envelope
    assert event.exact

    with pytest.raises(ValueError, match="must be closed"):
        project(closed=False)


def test_retry_in_another_cut_keeps_one_exact_identity_and_distinct_coordinates():
    ledger = EventLedger()
    first = project()
    retry = project(ingested_at_utc=1795438800200)
    copy = project(
        dict(reversed(tuple(row().items()))),
        source_digest=OTHER_CUT,
        source_line=2,
    )
    assert first.event_id == retry.event_id == copy.event_id
    assert first.native_row_digest == copy.native_row_digest
    assert ledger.add(first) == "INSERTED"
    assert ledger.add(retry) == ledger.add(copy) == "DUPLICATE"
    assert ledger.exact_events() == (first,)
    assert ledger.evidence(first.event_id) == (first, copy)

    reversed_ledger = EventLedger()
    reversed_ledger.add(copy)
    reversed_ledger.add(first)
    assert reversed_ledger.exact_events() == (first,)


def test_conflicting_native_payload_retracts_identity_and_keeps_both_parents():
    ledger = EventLedger()
    first = project(row(native_only="original"))
    conflict = project(row(native_only="different"), source_digest=OTHER_CUT)
    unrelated = project(row(row_id="call-22"))
    for event in (first, unrelated):
        assert ledger.add(event) == "INSERTED"
    assert first.event_id == conflict.event_id
    assert conflict.native_row_digest != first.native_row_digest
    assert ledger.add(conflict) == "CONFLICT"
    assert ledger.add(first) == "CONFLICT"
    assert ledger.exact_events() == (unrelated,)
    assert ledger.conflicts() == {first.event_id: (first, conflict)}
    assert [
        entry.as_dict()["source_digest"] for entry in ledger.evidence(first.event_id)
    ] == [SOURCE, OTHER_CUT]


@pytest.mark.parametrize(("overrides", "reason"), [
    ({"source_digest": None}, "missing_source_digest"),
    ({"source_line": None}, "missing_source_position"),
    ({"attribution_grade": "thread_only", "attribution_reason": "resumed thread overlap"},
     "inexact_attribution"),
])
def test_incomplete_attribution_is_queryable_but_ineligible(overrides, reason):
    ledger = EventLedger()
    event = project(**overrides)
    assert ledger.add(event) == "INSERTED"
    assert ledger.exact_events() == ()
    assert ledger.evidence(event.event_id) == (event,)
    assert not event.exact
    assert event.as_dict()["coverage_status"] == "PARTIAL"
    assert event.as_dict()["coverage_reasons"] == [reason]


def test_exact_copy_can_supply_missing_coordinate_for_same_payload():
    ledger = EventLedger()
    incomplete = project(source_line=None)
    verified = project(source_line=None, source_byte_range=(0, 43))
    assert ledger.add(incomplete) == "INSERTED"
    assert ledger.add(verified) == "DUPLICATE"
    assert ledger.exact_events() == (verified,)
    assert ledger.evidence(verified.event_id) == (incomplete, verified)
    assert verified.as_dict()["source_byte_range"] == [0, 43]


def test_missing_reason_is_required_and_zero_stays_observed():
    with pytest.raises(ValueError, match="null value and a reason"):
        project(
            fields={"provider_cost_usd": None},
            field_origins={"provider_cost_usd": {"grade": "missing"}},
        )
    with pytest.raises(ValueError, match="null fields require a missing origin"):
        project(
            fields={"provider_cost_usd": None},
            field_origins={"provider_cost_usd": {"grade": "observed"}},
        )
    with pytest.raises(ValueError, match="null value and a reason"):
        project(
            fields={"stdout_bytes": 0},
            field_origins={"stdout_bytes": {"grade": "missing", "reason": "absent"}},
        )


def test_swarm_native_tuple_keeps_attempts_and_producers_distinct():
    common = dict(
        native_schema="swarm.receipt.v1",
        native_key=("wave-1", "slot-3", 0),
    )
    swarm = project(producer="swarm", **common)
    copy = project(producer="swarm", **{**common, "native_key": ["wave-1", "slot-3", 0]})
    other_producer = project(producer="archive", **common)
    other_attempt = project(producer="swarm", **{**common, "native_key": ("wave-1", "slot-3", 1)})
    assert swarm.event_id == copy.event_id
    assert len({swarm.event_id, other_producer.event_id, other_attempt.event_id}) == 3
    assert swarm.as_dict()["native_key"] == ["wave-1", "slot-3", 0]


def test_derived_and_attested_origins_are_independent_of_mutable_input():
    fields = {"duration_ms": 24, "actor": "authorized-reviewer"}
    origins = {
        "duration_ms": {
            "grade": "derived", "reducer": "elapsed/v1", "inputs": ["clock-pair"],
            "coverage": {"observed": 2, "expected": 2},
        },
        "actor": {"grade": "attested", "actor": "authorized-reviewer"},
    }
    event = project(fields=fields, field_origins=origins)
    fields["duration_ms"] = 25
    origins["duration_ms"]["inputs"].clear()
    copy = event.as_dict()
    copy["field_origins"]["actor"]["actor"] = "changed"
    assert event.as_dict()["duration_ms"] == 24
    assert event.as_dict()["field_origins"]["duration_ms"]["inputs"] == ["clock-pair"]
    assert event.as_dict()["field_origins"]["actor"]["actor"] == "authorized-reviewer"

    with pytest.raises(ValueError, match="reducer, inputs and coverage"):
        project(fields=fields, field_origins=origins)


@pytest.mark.parametrize("occurrence,generation,invalid", [
    ("frame-1", 0, False), ("", 1, True), ("   ", 1, True), (123, 1, True),
    ("frame-1", True, True), ("frame-1", -1, True), (None, None, False),
])
def test_c1_occurrence_and_generation_preserve_exact_identity(occurrence, generation, invalid):
    values = {"occurrence_id": occurrence, "generation": generation}
    fields = dict(fields=values, field_origins={
        key: {"grade": "missing", "reason": "identity unobserved"} if value is None
        else {"grade": "observed"} for key, value in values.items()
    })
    if invalid:
        with pytest.raises(ValueError):
            project(**fields)
    elif occurrence is None:
        projected = project(**fields).as_dict()
        assert {key: projected[key] for key in values} == values
        assert {key: projected["field_origins"][key] for key in values} == fields["field_origins"]
    else:
        ledger = EventLedger()
        assert ledger.add(project(**fields)) == "INSERTED"
        changed = {**fields, "fields": {**values, "generation": 1}}
        assert ledger.add(project(**changed)) == "CONFLICT"
        assert ledger.exact_events() == ()


@pytest.mark.parametrize("original,replacement,case", [
    ("not _nonempty(value)", 'value == ""', ("   ", 1, True)),
    ("not _nonempty(value)", "not value", (123, 1, True)),
    ('"occurrence_id" and value is not None', '"occurrence_id"', (None, None, False)),
    ('"generation" and value is not None', '"generation"', (None, None, False)),
])
def test_c1_projection_controls_kill_weakened_identity(monkeypatch, original, replacement, case):
    from engine.contract.events import _validate_projection
    from engine.custody.test_c1_ipc_frames import weaken

    weaken(monkeypatch, _validate_projection, original, replacement)
    with pytest.raises((ValueError, pytest.fail.Exception)):
        test_c1_occurrence_and_generation_preserve_exact_identity(*case)
