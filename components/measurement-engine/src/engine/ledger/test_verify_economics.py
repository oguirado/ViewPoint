from types import SimpleNamespace

import pytest

from engine.contract.events import make_event
from engine.ledger.verify import economics_window, verify_accepted_work_roster


WINDOW = {"started_at_utc": 100, "ended_at_utc": 200}


def finished(identity, timestamp):
    return SimpleNamespace(event_id=identity), {"kind": "attempt_finished", "observed_at_utc": timestamp}


def test_window_counts_transport_once_charges_retry_and_keeps_all_claims():
    first, retry = finished("first", 100), finished("retry", 199)
    closed = finished("closed", 200)
    packs = [{"digest": "a" * 64, "claims": ["a", "b", "c", "d"], "verdict": "NEEDS_RECURATION",
              "decisions": [{"claim_id": "a", "disposition": "KEEP"},
                            {"claim_id": "b", "disposition": "FIX"},
                            {"claim_id": "c", "disposition": "DROP"}]}]
    billed, reviewed, issues = economics_window(
        [first, retry, first, closed], {"first", "retry", "closed"}, WINDOW,
        {"billed_event_ids": ["first", "retry"], "packs": packs},
    )
    assert billed == {"first", "retry"}
    assert reviewed[0]["shares"] == {
        disposition: {"numerator": 1, "denominator": 4} for disposition in ("KEEP", "FIX", "DROP", "unresolved")
    }
    assert issues == ["carbon_claim_verdict_missing"]


@pytest.mark.parametrize("recorded,time,reason", [
    (["first"], 120, "billed_attempt_window_mismatch"),
    (["first", "retry"], None, "billed_attempt_window_membership_unverified"),
    (["first", "first"], 120, "invalid_billed_attempt_inventory"),
])
def test_window_rejects_missing_retry_missing_clock_and_duplicate_inventory(recorded, time, reason):
    _, _, issues = economics_window(
        [finished("first", 100), finished("retry", time)], {"first", "retry"}, WINDOW,
        {"billed_event_ids": recorded, "packs": []},
    )
    assert reason in issues


def test_missing_carbon_pack_verdict_and_conflicting_claim_are_visible():
    pack = {"digest": "a" * 64, "claims": ["a"], "decisions": [{"claim_id": "a", "disposition": "KEEP"}]}
    _, reviewed, reasons = economics_window([], set(), WINDOW, {"billed_event_ids": [], "packs": [pack]})
    assert reviewed[0]["verdict"] is None and reasons == ["carbon_pack_verdict_missing"]
    pack["decisions"].append({"claim_id": "a", "disposition": "DROP"})
    _, reviewed, reasons = economics_window([], set(), WINDOW, {"billed_event_ids": [], "packs": [pack]})
    assert reviewed == [] and reasons == ["duplicate_carbon_claim_verdict"]


def test_accepted_revisions_count_against_the_frozen_assignment_roster():
    verify_accepted_work_roster(["work", "work"], ["work", "unaccepted"])
    with pytest.raises(ValueError, match="accepted_work_outside_roster"):
        verify_accepted_work_roster(["foreign"], ["work"])
    with pytest.raises(ValueError, match="sealed_offered_work_roster_missing_or_invalid"):
        verify_accepted_work_roster([], None)


def test_duplicate_billing_with_different_native_values_is_conflicting():
    duplicate = finished("first", 101)
    duplicate[1]["cost_micro_usd"] = 2
    original = finished("first", 101)
    original[1]["cost_micro_usd"] = 1
    billed, _, issues = economics_window([original, duplicate, duplicate], {"first"}, WINDOW,
                                         {"billed_event_ids": ["first"], "packs": []})
    assert billed == set()
    assert issues == ["billed_attempt_identity_conflict", "billed_attempt_window_mismatch"]


@pytest.mark.parametrize("variant", [{}, {"t_end_ms": 250}, {"outcome": "running"},
                                    {"outcome": "pending"}, {"launched": False}])
def test_real_adapted_billing_distinguishes_transport_and_conflicting_receipts(tmp_path, variant):
    from engine.report.test_decision import Store
    from engine.upstream import adapters

    def change(attempts):
        attempts[-1].update(variant)

    store = Store(tmp_path)
    evidence = store.economic_cuts(cost=7, attempt_times=(101, 102), adjust_attempts=change)
    reads = adapters.read_upstream(
        store.archive, evidence["upstream_cuts"], ingested_at_utc=300,
        bindings={"swarm": adapters.SourceBinding(**evidence["upstream_bindings"]["swarm"])},
    )
    rows = [(event, event.as_dict()) for event in reads.events]
    first = rows[0][0].event_id
    assert first == rows[2][0].event_id and rows[0][1]["source_line"] != rows[2][1]["source_line"]
    in_window, _, issues = economics_window(rows, reads.attempt_event_ids, WINDOW, {
        "billed_event_ids": sorted(reads.attempt_event_ids), "packs": [],
    })
    assert in_window == (reads.attempt_event_ids - {first} if variant else reads.attempt_event_ids)
    assert issues == (["billed_attempt_identity_conflict", "billed_attempt_window_mismatch"] if variant else [])


@pytest.mark.parametrize("identity", ["", " ", "\t"])
def test_blank_billed_identity_is_an_invalid_inventory(identity):
    _, _, issues = economics_window([], set(), WINDOW, {"billed_event_ids": [identity], "packs": []})
    assert issues == ["invalid_billed_attempt_inventory"]


def _attempt(*, exact, line, time=101):
    event = make_event(
        kind="attempt_finished", producer="swarm", producer_version="fixture",
        native_schema="swarm.receipt.v1", native_key=("wave", "slot", 1),
        native_row={"outcome": "done"}, closed=True,
        attribution_grade="exact" if exact else "partial",
        attribution_reason=None if exact else "inexact_attribution",
        ingested_at_utc=300, observed_at_utc=time,
        source_digest="a" * 64, source_line=line,
    )
    return event, event.as_dict()


@pytest.mark.parametrize("case", ["partial", "upgraded", "conflict", "transport"])
def test_window_counts_only_exact_unconflicted_billing_evidence(case):
    partial, exact, conflict = (
        _attempt(exact=False, line=1),
        _attempt(exact=True, line=2),
        _attempt(exact=False, line=3, time=250),
    )
    rows = {
        "partial": [partial], "upgraded": [partial, exact],
        "conflict": [partial, exact, conflict, conflict],
        "transport": [exact, _attempt(exact=True, line=4)],
    }[case]
    identity = exact[0].event_id
    billed, _, issues = economics_window(rows, {identity}, WINDOW, {"billed_event_ids": [identity], "packs": []})
    assert billed == ({identity} if case in {"upgraded", "transport"} else set())
    assert issues == {
        "partial": ["billed_attempt_window_membership_unverified", "billed_attempt_window_mismatch"],
        "conflict": ["billed_attempt_identity_conflict", "billed_attempt_window_mismatch"],
        "upgraded": [], "transport": [],
    }[case]


@pytest.mark.parametrize("window", [
    None, {}, {"started_at_utc": True, "ended_at_utc": 200},
    {"started_at_utc": 0, "ended_at_utc": True},
    {"started_at_utc": -1, "ended_at_utc": 200},
    {"started_at_utc": 200, "ended_at_utc": 200}, {"started_at_utc": 200, "ended_at_utc": 100},
])
def test_window_requires_ordered_nonnegative_integer_bounds(window):
    billed, _, issues = economics_window([finished("a", 101)], {"a"}, window,
                                         {"billed_event_ids": [], "packs": []})
    assert billed == set()
    assert issues == ["invalid_elapsed_window"]


@pytest.mark.parametrize("missing", [False, True])
def test_window_verifies_all_billed_members_and_nonnegative_timestamps(missing):
    retry = [] if missing else [finished("retry", -1)]
    billed, _, issues = economics_window([finished("first", 101), *retry], {"first", "retry"}, WINDOW,
                                         {"billed_event_ids": ["first"], "packs": []})
    assert billed == {"first"}
    assert issues == ["billed_attempt_window_membership_unverified"]


def _review_pack(dispositions):
    return {"digest": "a" * 64, "claims": list("abcd"), "verdict": "READY_FOR_WORKERS",
            "decisions": [{"claim_id": claim, "disposition": item}
                          for claim, item in zip("abcd", dispositions, strict=True)]}


@pytest.mark.parametrize("dispositions,shares", [
    (["KEEP", "KEEP", "FIX", "FIX"], {
        "KEEP": {"numerator": 1, "denominator": 2}, "FIX": {"numerator": 1, "denominator": 2},
        "DROP": 0, "unresolved": 0,
    }),
    (["KEEP"] * 4, {"KEEP": 1, "FIX": 0, "DROP": 0, "unresolved": 0}),
])
def test_healthy_pack_review_has_exact_reduced_shares(dispositions, shares):
    _, reviewed, issues = economics_window([], set(), WINDOW, {
        "billed_event_ids": [], "packs": [_review_pack(dispositions)],
    })
    assert issues == []
    assert reviewed[0]["shares"] == shares


@pytest.mark.parametrize("field,value", [
    ("digest", "bad"), ("digest", "g" * 64), ("digest", "A" * 64), ("claims", ["a", "a"]),
    ("claims", []), ("claims", [" "]), ("decisions", [{"claim_id": "foreign", "disposition": "KEEP"}]),
    ("decisions", [{"claim_id": "a", "disposition": "PROMOTE"}]), ("verdict", "UNREGISTERED"),
])
def test_malformed_pack_review_inventory(field, value):
    pack = {**_review_pack(["KEEP"] * 4), field: value}
    if value == [" "]:
        pack["decisions"] = [{"claim_id": " ", "disposition": "KEEP"}]
    _, reviewed, issues = economics_window([], set(), WINDOW, {"billed_event_ids": [], "packs": [pack]})
    assert reviewed == []
    assert issues == ["invalid_pack_review_inventory"]


def test_sealed_pack_inventory_is_required():
    _, reviewed, issues = economics_window([], set(), WINDOW, {"billed_event_ids": [], "packs": None})
    assert reviewed is None
    assert issues == ["sealed_pack_inventory_missing"]


@pytest.mark.parametrize("first_valid", [False, True])
def test_duplicate_pack_digest_never_admits_second_pack(first_valid):
    valid, malformed = _review_pack(["KEEP"] * 4), _review_pack(["KEEP"] * 4)
    malformed.update(claims=[], decisions=[])
    first = valid if first_valid else malformed
    _, reviewed, issues = economics_window([], set(), WINDOW, {"billed_event_ids": [], "packs": [first, valid]})
    assert len(reviewed) == int(first_valid)
    assert issues == ["invalid_pack_review_inventory"] * (1 if first_valid else 2)


@pytest.mark.parametrize("expected", [["work", "work"], [" "], [""]])
def test_offered_roster_rejects_duplicate_and_blank_identities(expected):
    with pytest.raises(ValueError, match="sealed_offered_work_roster_missing_or_invalid"):
        verify_accepted_work_roster([], expected)


@pytest.mark.parametrize("ids", [{"first"}, ["first"], ("first",)])
def test_billing_window_accepts_zero_and_sequence_ids(ids):
    assert economics_window(
        [finished("first", 0)], ids, {"started_at_utc": 0, "ended_at_utc": 1},
        {"billed_event_ids": ["first"], "packs": []},
    ) == ({"first"}, [], [])


@pytest.mark.parametrize("ids", [None, "first", [" "], [[]]])
def test_billing_window_rejects_invalid_observed_ids(ids):
    assert economics_window([], ids, WINDOW, {"billed_event_ids": [], "packs": []}) == (
        set(), [], ["billed_attempt_window_membership_unverified"],
    )


@pytest.mark.parametrize("inventory", [None, [], "unsealed"])
def test_billing_window_requires_dictionary_inventory(inventory):
    assert economics_window([], set(), WINDOW, inventory) == (set(), None, ["sealed_billing_inventory_missing"])


@pytest.mark.parametrize("timestamp", [True, None, -1])
def test_billing_window_rejects_unverified_timestamp(timestamp):
    assert economics_window(
        [finished("first", timestamp)], {"first"}, {"started_at_utc": 0, "ended_at_utc": 2},
        {"billed_event_ids": [], "packs": []},
    ) == (set(), [], ["billed_attempt_window_membership_unverified"])


@pytest.mark.parametrize("exact,status", [(True, "EXACT"), (True, "PARTIAL"), (False, "EXACT")])
def test_fallback_receipt_deduplicates_transport_and_requires_exact_coverage(exact, status):
    event = SimpleNamespace(event_id="first", exact=exact)
    row = {"kind": "attempt_finished", "observed_at_utc": 101, "coverage_status": status}
    originals = [(event, {**row, "source_line": line, "source_byte_range": [line, line + 1],
                          "source_digest": str(line), "ingested_at_utc": line + 100}) for line in (1, 2)]
    valid = exact and status == "EXACT"
    assert economics_window(originals, {"first"}, WINDOW, {
        "billed_event_ids": ["first"] if valid else [], "packs": [],
    }) == ({"first"} if valid else set(), [], [] if valid else ["billed_attempt_window_membership_unverified"])
