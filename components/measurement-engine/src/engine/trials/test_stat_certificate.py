from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path

import pytest

from engine.trials import stat_certificate as stat


def test_cell1_exact_estimands_and_rank_interval():
    path = Path(__file__).resolve().parents[3] / "fixtures/dual/cell1_operands.json"
    fields = ("block_id", "stratum", "arm", "numerator", "denominator", "excluded")
    rows = [tuple(row[key] for key in fields) for row in json.loads(path.read_bytes())["rows"]]
    cell = stat.exact_effects(rows)["cell1.success"]
    assert cell["pooled_arm_proportions"] == {"A": Fraction(97, 120), "B": Fraction(5, 8)}
    assert cell["pooled_difference_ppm"] == Fraction(-550_000, 3)
    assert cell["paired_median_ppm"] == -200_000
    effects = [row["effect_ppm"] for row in cell["block_effects_ppm"]]
    assert effects == [-400_000, -200_000, -300_000, -100_000, -200_000, -200_000,
                       -100_000, -100_000, 0, -100_000, -300_000, -200_000]
    assert stat.median_rank_interval(effects) == {
        "ranks": [3, 10], "interval": [-300_000, -100_000], "coverage": Fraction(1969, 2048),
    }


def test_exact_bytes_preserve_array_order_and_utf8_keys():
    assert stat.canonical_bytes({"é": [Fraction(-2, 6), 4], "a": Fraction(6, 3)}) == (
        '{"a":2,"é":[{"denominator":3,"numerator":-1},4]}'.encode()
    )
    with pytest.raises(ValueError, match="non_exact"):
        stat.canonical_bytes({"value": 0.1})


@pytest.mark.parametrize("common,reason", [(True, "rank_in_unobserved_tail"),
                                            (False, "arbitrary_missingness")])
def test_assigned_p95_with_90_timely_is_undefined(common, reason):
    observed = [(f"{i:03}", i) for i in range(90)]
    result = stat.assigned_rank(observed, 100, Fraction(19, 20), common_censoring=common)
    assert result == {"rank": 95, "assigned": 100, "timely": 90, "value_ns": None,
                      "occurrence_id": None, "reason": reason}
    available = stat.assigned_rank([("é", 2), ("z", 2)], 2, Fraction(1, 2), common_censoring=True)
    assert available["occurrence_id"] == "z"
    assert stat.assigned_rank([], 0, Fraction(19, 20), common_censoring=True)["reason"] == "zero_assigned"


def test_exchange_uses_registered_ranks_and_refuses_undefined_draws():
    draws = [[[0, 0]]] * 100 + [[[0, 1]]] * 3800 + [[[1, 1]]] * 100
    result = stat.exchange_interval(iter([[0, 3]]), draws)
    assert result == {"draws": draws, "draw_issues": [], "interval": [0, Fraction(3, 2)]}
    extra = stat.exchange_interval([[0, 3]], draws + draws[:1])
    assert extra["interval"] is None
    assert extra["draw_issues"] == [{"draw": 4000, "reason": "unexpected_draw"}]
    broken = deepcopy(draws)
    broken[12] = [[2, 0]]
    invalid = stat.exchange_interval([[0, 3]], broken[:-1])
    assert invalid["interval"] is None
    assert invalid["draw_issues"] == [{"draw": 12, "reason": "invalid_draw_membership"},
                                     {"draw": 3999, "reason": "missing_draw"}]
    undefined = stat.exchange_interval([[None, 3]], [[[1, 1]]] * 3999 + [[[0, 1]]])
    assert undefined["draw_issues"] == [{"draw": 3999, "reason": "undefined_block_effect"}]
    assert undefined["interval"] is None
    assert stat.exchange_interval([[0, 3]], [[[0, 1]]] * 4000)["interval"] == [Fraction(3, 2)] * 2



@pytest.mark.parametrize("strata", ["12", b"12", [b"12"], [[True, False]], [[0.1, 0.2]], [["1", "2"]]])
def test_exchange_rejects_non_exact_block_effects(strata):
    with pytest.raises(ValueError, match="invalid_block_effect"):
        stat.exchange_interval(strata, [[[0, 1]]] * 4000)


@pytest.mark.parametrize("identity", ["", "   ", 0])
def test_assigned_rank_requires_nonblank_string_identity(identity):
    with pytest.raises(ValueError, match="invalid_assigned_rank_operands"):
        stat.assigned_rank([(identity, 1)], 1, 1, common_censoring=True)


def inventory():
    clock = ["CLOCK_MONOTONIC", "boot", "namespace"]
    blocks, schedule, captures = [], [], []
    for index, order in enumerate(("AB", "BA")):
        block = f"block-{index}"
        blocks.append({"block_id": block, "lease_id": "lease", "stratum": "load", "order": order,
                       "resets": [{"arm": arm, "witness_id": f"{block}-{arm}-reset", "clean": True,
                                   "completed_ns": (index * 2 + position) * 100}
                                  for position, arm in enumerate(order)]})
        for position, arm in enumerate(order):
            seq = index * 2 + position
            scheduled = seq * 100
            occurrence = f"{block}-{arm}"
            schedule.append({"occurrence_id": occurrence, "block_id": block, "position": position,
                             "arm": arm, "slot": 0, "scheduled_ns": scheduled})
            captures.append({"occurrence_id": occurrence, "raw_coordinate": ["cut", seq, "digest"],
                             "physical_id": ["boot", "process", seq], "clock": clock, "status": "verified",
                             "verified_ns": scheduled + (10 if arm == "A" else 9)})
    return blocks, schedule, captures, clock


def test_witnessed_reset_retains_reciprocal_order_and_lease_replay_counts_once():
    blocks, schedule, captures, clock = inventory()

    def reduce(unit):
        roster = [{**block, "lease_id": block["block_id"] if unit == "reset_block" else "lease"}
                  for block in blocks]
        return stat.certify(roster, schedule, captures, horizon_ns=10, clock=clock,
                            replication_unit=unit, independent_leases=sorted({b["lease_id"] for b in roster}))

    block_result = reduce("reset_block")
    lease_result = reduce("lease")
    assert block_result["unit_ids"] == ["block-0", "block-1"]
    assert lease_result["unit_ids"] == ["lease"]
    assert {row["order"] for row in lease_result["support"]} == {"AB", "BA"}
    ranks = stat.reduce_certificate(block_result)["ranks"]
    assert len(ranks) == 4 and [row["p95"]["value_ns"] for row in ranks] == [10, 9, 9, 10]
    assert ranks[0]["p95"]["reason"] is None  # Equality at the deadline is timely.
    clustered = stat.reduce_certificate(lease_result)
    assert len(clustered["ranks"]) == 2
    assert {row["unit_id"] for row in clustered["ranks"]} == {"lease"}
    assert clustered["proportions"]["load"]["paired_rank_interval"]["interval"] is None


@pytest.mark.parametrize("identity,status", [("   ", "verified"), ("", "late"), (0, "verified"), ([], "verified")])
def test_certificate_refuses_invalid_occurrence_id_before_reduction(identity, status):
    blocks, schedule, captures, clock = inventory()
    schedule[0]["occurrence_id"] = captures[0]["occurrence_id"] = identity
    captures[0].update(status=status, verified_ns=11 if status == "late" else 10)
    with pytest.raises(ValueError, match="invalid_occurrence_identity"):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases=["lease"])


@pytest.mark.parametrize("field,value,reason", [
    ("raw_coordinate", {"cut": 1, 99: 2, "digest": 3}, "invalid_physical_capture_identity"),
    ("physical_id", {"boot": 1, "proc": 2, 99: 3}, "invalid_physical_capture_identity"),
    ("raw_coordinate", [" ", 99, "digest"], "invalid_physical_capture_identity"),
    ("raw_coordinate", ["cut", 99, " "], "invalid_physical_capture_identity"),
    ("physical_id", ["boot", " ", 99], "invalid_physical_capture_identity"),
    ("clock", dict.fromkeys(["CLOCK_MONOTONIC", "boot", "namespace"]), "incomparable_capture_clock"),
])
def test_certificate_requires_typed_native_coordinates(field, value, reason):
    blocks, schedule, captures, clock = inventory()
    captures[0][field] = value
    with pytest.raises(ValueError, match=reason):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases=["lease"])


def test_certificate_checks_registered_clock_identity():
    blocks, schedule, captures, clock = inventory()
    clock[2] = " "
    with pytest.raises(ValueError, match="invalid_stat_registration"):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases=["lease"])


@pytest.mark.parametrize("fault,reason", [
    ("native_alias", "duplicate_physical_capture"), ("raw_copy", "duplicate_physical_capture"),
    ("missing_reset", "unproved_lease_reset"), ("sticky_reset", "unproved_lease_reset"),
    ("omitted", "assigned_occurrence_inventory_mismatch"), ("foreign_clock", "incomparable_capture_clock"),
    ("outside", "verification_deadline_mismatch"),
])
def test_stat_authority_controls(fault, reason):
    blocks, schedule, captures, clock = inventory()
    if fault == "native_alias":
        captures[1]["physical_id"] = captures[0]["physical_id"]
    elif fault == "raw_copy":
        captures[1]["raw_coordinate"] = captures[0]["raw_coordinate"]
    elif fault == "missing_reset":
        blocks[1]["resets"].pop()
    elif fault == "sticky_reset":
        blocks[1]["resets"][1]["clean"] = False
    elif fault == "omitted":
        captures.pop()
    elif fault == "foreign_clock":
        captures[1]["clock"] = ["CLOCK_MONOTONIC", "foreign", "namespace"]
    elif fault == "outside":
        captures[0]["verified_ns"] += 1
    with pytest.raises(ValueError, match=reason):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases=["lease"])


@pytest.mark.parametrize("status,offset", [
    ("verified", 0), ("verified", 10), ("late", 11), ("late", 47),
    ("failed", 1), ("failed", 47), ("refused", 1), ("refused", 47),
    ("timeout", 10), ("timeout", 47), ("expired", None), ("unresolved", None),
])
@pytest.mark.parametrize("capture_index", [0, 1])
def test_reset_follows_terminal_or_horizon_across_positions_and_blocks(status, offset, capture_index):
    blocks, schedule, captures, clock = inventory()
    for block in blocks:
        for reset in block["resets"]:
            reset["completed_ns"] += 500
    for offer, capture in zip(schedule, captures, strict=True):
        offer["scheduled_ns"] += 500
        capture["verified_ns"] += 500
    capture = captures[capture_index]
    capture["status"] = "timeout" if status == "expired" else status
    offer = schedule[capture_index]["scheduled_ns"]
    if offset is None:
        for field in ("raw_coordinate", "physical_id", "clock", "verified_ns"):
            del capture[field]
    else:
        capture["verified_ns"] = offer + offset
    reset = blocks[0]["resets"][1] if capture_index == 0 else blocks[1]["resets"][0]
    bound = offer + 10 if offset is None else offer + offset

    def certify():
        return stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                            replication_unit="lease", independent_leases=["lease"])

    reset["completed_ns"] = bound
    assert certify()["rows"][capture_index]["status"] == capture["status"]
    reset["completed_ns"] = bound - 1
    with pytest.raises(ValueError, match="unproved_lease_reset"):
        certify()


@pytest.mark.parametrize("status", ["verified", "late", "failed", "refused", "timeout"])
@pytest.mark.parametrize("end", [None, -1, True, 99])
def test_every_terminal_needs_a_timestamp_at_or_after_offer(status, end):
    blocks, schedule, captures, clock = inventory()
    captures[1].update(status=status, verified_ns=end)
    with pytest.raises(ValueError, match="invalid_verification_time"):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases=["lease"])


@pytest.mark.parametrize("end", [0, 1, 9])
def test_timeout_before_inclusive_deadline_cannot_claim_common_censoring(end):
    blocks, schedule, captures, clock = inventory()
    captures[0].update(status="timeout", verified_ns=end)
    with pytest.raises(ValueError, match="verification_deadline_mismatch"):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases=["lease"])


@pytest.mark.parametrize("gap", [-110, -1, 0, 1, 77])
@pytest.mark.parametrize("replication_unit", ["reset_block", "lease"])
def test_shared_lease_requires_sequential_blocks_and_counts_once(gap, replication_unit):
    blocks, schedule, captures, clock = inventory()
    shift = captures[1]["verified_ns"] + gap - schedule[2]["scheduled_ns"]
    for i in range(2):
        schedule[2 + i]["scheduled_ns"] += shift
        captures[2 + i]["verified_ns"] += shift
        blocks[1]["resets"][i]["completed_ns"] += shift

    def certify():
        return stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                            replication_unit=replication_unit, independent_leases=["lease"])

    if replication_unit == "reset_block":
        with pytest.raises(ValueError, match="unproved_lease_independence"):
            certify()
    elif gap <= 0:
        with pytest.raises(ValueError, match="unproved_lease_reset"):
            certify()
    else:
        assert certify()["unit_ids"] == ["lease"]
        blocks[1]["resets"][0]["completed_ns"] = captures[1]["verified_ns"] - 1
        with pytest.raises(ValueError, match="unproved_lease_reset"):
            certify()


@pytest.mark.parametrize("order", ["ABBA", "BAAB"])
@pytest.mark.parametrize("rosters", [
    ((0, 2),) * 4, ((0, 1), (0,), (1, 2), (2,)), ((0,), (1,), (0,), (1,)),
])
def test_roster_is_identical_at_every_position(order, rosters):
    clock = ["CLOCK_MONOTONIC", "boot", "namespace"]
    block = {"block_id": "block", "lease_id": "lease", "stratum": "load", "order": order, "resets": [
        {"arm": arm, "witness_id": str(pos), "clean": True, "completed_ns": pos * 10}
        for pos, arm in enumerate(order)
    ]}
    schedule, captures = [], []
    for pos, (arm, slots) in enumerate(zip(order, rosters, strict=True)):
        for slot in slots:
            seq = len(schedule)
            schedule.append({"occurrence_id": str(seq), "block_id": "block", "position": pos,
                             "arm": arm, "slot": slot, "scheduled_ns": pos * 10})
            captures.append({"occurrence_id": str(seq), "raw_coordinate": ["cut", seq, "digest"],
                             "physical_id": ["boot", "process", seq], "clock": clock, "status": "verified",
                             "verified_ns": pos * 10 + 1})

    def certify():
        return stat.certify([block], schedule, captures, horizon_ns=10, clock=clock,
                            replication_unit="reset_block", independent_leases=["lease"])

    if len(set(rosters)) == 1:
        assert len(certify()["rows"]) == 8
    else:
        with pytest.raises(ValueError, match="incomplete_or_misordered_pair_roster"):
            certify()


@pytest.mark.parametrize("replication_unit", ["reset_block", "lease"])
def test_certificate_effects_preserve_registered_draw_indices(replication_unit):
    blocks, schedule, captures, clock = inventory()
    for block, label in zip(blocks, ("z", "a"), strict=True):
        block["block_id"] = block["lease_id"] = label
    for slot, label in zip(schedule, ("z", "z", "a", "a"), strict=True):
        slot["block_id"] = label
    captures[1].update(status="late", verified_ns=111)
    captures[3].update(status="late", verified_ns=311)
    certificate = stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                               replication_unit=replication_unit, independent_leases=["z", "a"])
    effects = stat.reduce_certificate(certificate)["proportions"]["load"]["block_effects_ppm"]
    assert [(row["block_id"], row["effect_ppm"]) for row in effects] == [("z", -1_000_000), ("a", 1_000_000)]
    result = stat.exchange_interval((iter(row["effect_ppm"] for row in effects),), [[[0, 0]]] * 4000)
    assert result["interval"] == [-1_000_000, -1_000_000]


@pytest.mark.parametrize("leases", [["lease", "lease"], [""], [True], ["another"]])
def test_lease_inventory_must_contain_distinct_witnessed_identities(leases):
    blocks, schedule, captures, clock = inventory()
    with pytest.raises(ValueError, match="unproved_lease_independence"):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases=leases)


@pytest.mark.parametrize("key,bad", [("block_id", True), ("lease_id", ""), ("stratum", 2),
                                    ("witness_id", True)])
def test_stat_identities_are_nonempty_strings(key, bad):
    blocks, schedule, captures, clock = inventory()
    if key == "witness_id":
        blocks[0]["resets"][0][key] = bad
    else:
        blocks[0][key] = bad
        if key == "block_id":
            for row in schedule[:2]:
                row[key] = bad
    with pytest.raises(ValueError, match="invalid_stat_block_identity|unproved_lease_reset"):
        stat.certify(blocks, schedule, captures, horizon_ns=10, clock=clock,
                     replication_unit="lease", independent_leases={row["lease_id"] for row in blocks})
