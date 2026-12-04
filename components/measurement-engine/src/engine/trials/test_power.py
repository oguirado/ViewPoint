from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from inspect import getsource
from types import SimpleNamespace

import pytest

from engine.trials import power_calibration as power
from engine.trials.power_fixture import (
    AB, BA, BENEFIT, FLOOR, ordered_oracle, qualified_block, small_design, small_model,
)


def assert_small_oracle():
    forecast = power.compile_power(small_design(), small_model(), expected="ADOPT")
    actual = defaultdict(Fraction)
    for outcome, weight in forecast.outcomes:
        primary, stage = outcome.assessments
        assert (primary.ranks, stage.ranks) == ((1, 6, Fraction(31, 32)),) * 2
        assert primary.aa_interval == (FLOOR, FLOOR)
        assert stage.aa_interval == (0, 0)
        key = (outcome.status, primary.interval, stage.interval, outcome.charged_ns,
               outcome.attempted, outcome.losses)
        actual[key] += weight
    expected = ordered_oracle()
    assert dict(actual) == expected
    assert forecast.expected_charge_ns == sum(key[3] * mass for key, mass in expected.items())
    return forecast


def test_exact_small_design_agrees_on_joint_decisions_intervals_and_cost():
    forecast = assert_small_oracle()
    assert forecast.physical_pairs == 0
    assert forecast.status == "SCENARIO_ONLY"
    assert forecast.evidence_scope == "synthetic_shift_model"
    assert forecast.physical_mde is None
    assert dict(forecast.decisions) == {
        "ADOPT": Fraction(1, 64),
        "REJECT": Fraction(65, 262144),
        "HOLD": Fraction(257983, 262144),
    }


def one_path(design, block, *, expected="ADOPT", pilot=None):
    model = power.JointPaths((((block,) * len(design.slots), Fraction(1)),))
    forecast = power.compile_power(design, model, expected=expected, pilot=pilot)
    ((outcome, weight),) = forecast.outcomes
    assert weight == 1
    return outcome, forecast


@pytest.mark.parametrize(("effect", "stage", "aa", "disposition", "status", "reason"), [
    (BENEFIT, 0, FLOOR, "complete", "ADOPT", None),
    (Fraction(1, 10**12), 0, 0, "complete", "ADOPT", None),
    (0, 0, 0, "complete", "HOLD", "unresolved"),
    (FLOOR, 0, FLOOR, "complete", "HOLD", "unresolved"),
    (-FLOOR, 0, FLOOR, "complete", "HOLD", "unresolved"),
    (-BENEFIT, 0, FLOOR, "complete", "REJECT", "harm"),
    (BENEFIT, 10, FLOOR, "complete", "REJECT", "decode:harm"),
    (BENEFIT, None, FLOOR, "complete", "HOLD", "missing_effect_or_floor"),
    (BENEFIT, 0, None, "complete", "HOLD", "missing_effect_or_floor"),
    (BENEFIT, 0, FLOOR, "timeout", "HOLD", "assigned_block_loss"),
])
def test_both_directions_strict_floor_sham_and_joint_veto(effect, stage, aa, disposition, status, reason):
    block = qualified_block((effect, stage), (aa, 0), 2, disposition)
    outcome, _ = one_path(small_design(), block)
    assert outcome.status == status
    if reason is not None:
        assert any(issue.endswith(reason) for issue in outcome.reasons)


@pytest.mark.parametrize("stage_effects,expected,assessment_status", [
    ((2,) * 6, "ADOPT", "protected"),
    ((-1, 2, 2, 2, 2, 2), "ADOPT", "protected"),
    ((5,) * 6, "ADOPT", "protected"),
    ((2, 6) * 3, "HOLD", "possible_harm"),
    ((6,) * 6, "REJECT", "harm"),
])
def test_protected_margin_applies_to_the_entire_interval(stage_effects, expected, assessment_status):
    design = replace(small_design(), protected=(power.Metric("decode", "decrease", Fraction(5)),))
    path = tuple(qualified_block((BENEFIT, stage), (FLOOR, 0), 2) for stage in stage_effects)
    forecast = power.compile_power(design, power.JointPaths(((path, 1),)), expected=expected)
    ((outcome, weight),) = forecast.outcomes
    stage = outcome.assessments[1]
    assert (outcome.status, weight) == (expected, 1)
    assert (stage.interval, stage.status) == ((min(stage_effects), max(stage_effects)), assessment_status)


def test_primary_floor_uses_the_larger_absolute_aa_endpoint():
    aa = (-2 * FLOOR, FLOOR) * 3
    path = tuple(qualified_block((BENEFIT, 0), (value, 0), 2) for value in aa)
    forecast = power.compile_power(small_design(), power.JointPaths(((path, 1),)), expected="HOLD")
    ((outcome, weight),) = forecast.outcomes
    primary = outcome.assessments[0]
    assert (outcome.status, weight) == ("HOLD", 1)
    assert (primary.aa_interval, primary.floor) == ((-2 * FLOOR, FLOOR), 2 * FLOOR)


def test_protected_harm_must_also_clear_its_aa_floor():
    design = replace(small_design(), protected=(power.Metric("decode", "decrease", Fraction(5)),))
    block = qualified_block((BENEFIT, 6), (FLOOR, 7), 2)
    outcome, _ = one_path(design, block, expected="HOLD")
    assert outcome.status == "HOLD"
    assert outcome.assessments[1].status == "possible_harm"


def test_protected_harm_clears_the_larger_of_floor_and_limit():
    design = replace(small_design(), protected=(power.Metric("decode", "decrease", Fraction(5)),))
    block = qualified_block((BENEFIT, Fraction(6)), (FLOOR, Fraction(3)), 2)
    outcome, _ = one_path(design, block, expected="REJECT")
    assert outcome.status == "REJECT"
    assert outcome.assessments[1].status == "harm"


def test_decrease_qualifies_and_pilot_must_cover_registered_scope():
    design = replace(small_design(), primary=power.Metric("latency", "decrease"))
    good = qualified_block((-BENEFIT, 0), (FLOOR, 0), 2)
    pilot = power.Pilot(design.scope, "b" * 64, frozenset((AB, BA)))
    result, forecast = one_path(design, good, pilot=pilot)
    assert result.status == "ADOPT"
    assert forecast.evidence_scope == "pilot_conditioned_model" and forecast.pilot_root == "b" * 64
    assert forecast.physical_mde is None and forecast.physical_pairs == 0
    for bad in (replace(pilot, scope="different-observer"), replace(pilot, qualified_cells=frozenset((AB,)))):
        with pytest.raises(ValueError, match="pilot"):
            one_path(design, good, pilot=bad)


@pytest.mark.parametrize("evidence_root", ["short", "B" * 64])
def test_pilot_evidence_root_must_be_lowercase_sha256(evidence_root):
    design = small_design()
    pilot = power.Pilot(design.scope, evidence_root, frozenset((AB, BA)))
    with pytest.raises(ValueError, match="pilot"):
        power.compile_power(design, small_model(), expected="ADOPT", pilot=pilot)


def test_pilot_must_have_immutable_qualified_cells():
    with pytest.raises(ValueError, match="pilot"):
        power.Pilot(small_design().scope, "b" * 64, {AB, BA})


def test_power_requires_a_pilot_reference():
    design = small_design()
    pilot = SimpleNamespace(scope=design.scope, evidence_root="b" * 64, qualified_cells=frozenset((AB, BA)))
    with pytest.raises(ValueError, match="pilot"):
        power.compile_power(design, small_model(), expected="ADOPT", pilot=pilot)


def test_exact_rank_jumps_and_reciprocal_support():
    assert power.exact_ranks(5) is None
    assert power.exact_ranks(6)[:2] == (1, 6)
    assert power.exact_ranks(10)[:2] == (2, 9)
    assert power.exact_ranks(20)[:2] == (6, 15)
    design, good = small_design(), qualified_block((BENEFIT, 0), (0, 0), 2)
    split = replace(design, order_policy="pooled_and_split")
    outcome, _ = one_path(split, good)
    assert outcome.status == "HOLD"
    assert {row.order for row in outcome.assessments if row.status == "missing_support"} == {"AB", "BA"}
    outcome, _ = one_path(replace(design, slots=(AB,) * 6), good)
    assert (outcome.status, outcome.reasons) == ("HOLD", ("fixture:reciprocal_order_missing",))


def test_split_intersection_withholds_a_benefit_that_clears_the_pooled_rank():
    design = replace(small_design(), slots=(AB,) * 10 + (BA,) * 10, budget_ns=60)
    good = qualified_block((BENEFIT, 0), (FLOOR, 0), 2)
    tie = replace(good, effects=(FLOOR, 0))
    path = (good,) * 10 + (tie, good) * 2 + (good,) * 6
    model = power.JointPaths(((path, 1),))
    pooled, = power.compile_power(design, model, expected="ADOPT").outcomes
    split, = power.compile_power(replace(design, order_policy="pooled_and_split"),
                                model, expected="ADOPT").outcomes
    assert pooled[0].status == "ADOPT"
    assert split[0].status == "HOLD"
    assert split[0].reasons == ("fixture:BA:benefit:unresolved",)


def test_dependent_orders_and_charged_prefix_budget_are_exact():
    design = replace(small_design(), budget_ns=20)
    good = qualified_block((BENEFIT, 0), (0, 0), 2)
    bad = replace(good, quality_ok=False)
    expensive = replace(good, charge_ns=5, disposition="refused")
    model = power.JointPaths((
        ((good,) * 6, Fraction(1, 3)),
        ((bad,) * 6, Fraction(1, 6)),
        ((expensive,) * 6, Fraction(1, 2)),
    ))
    result = power.compile_power(design, model, expected="ADOPT")
    assert dict(result.correctness) == {"correct": Fraction(1, 3), "wrong": Fraction(1, 6),
                                        "unresolved": Fraction(1, 2)}
    outcome, = [outcome for outcome, _ in result.outcomes if outcome.status == "HOLD"]
    assert (outcome.reasons, outcome.charged_ns, outcome.attempted, outcome.losses) == (
        ("budget_exhausted_before_fixed_stop",), 24, 4, (("refused", 4),))
    laws = power.IndependentBlocks(((AB, ((expensive, 1),)), (BA, ((expensive, 1),))))
    assert power.compile_power(design, laws, expected="ADOPT").outcomes == ((outcome, 1),)
    assert result.expected_charge_ns == 20


def test_resource_veto_and_unknown_resources_have_different_verdicts():
    good = qualified_block((BENEFIT, 0), (0, 0), 2)
    assert one_path(small_design(), good)[0].status == "ADOPT"
    assert one_path(small_design(), replace(good, resources_ok=False))[0].status == "REJECT"
    assert one_path(small_design(), replace(good, resources_ok=None))[0].status == "HOLD"
    assert one_path(small_design(), power.Block(good.effects, good.aa, good.charge_ns))[0].status == "HOLD"


def test_same_build_sham_has_zero_wrong_decision_probability():
    sham = qualified_block((0, 0), (0, 0), 2)
    outcome, forecast = one_path(small_design(), sham, expected="HOLD")
    assert outcome.status == "HOLD"
    assert dict(forecast.correctness) == {"correct": 1, "wrong": 0, "unresolved": 0}


@pytest.mark.parametrize("expected", ("REJECT", "HOLD"))
def test_false_adoption_counts_as_wrong(expected):
    benefit = qualified_block((BENEFIT, 0), (FLOOR, 0), 2)
    outcome, forecast = one_path(small_design(), benefit, expected=expected)
    assert outcome.status == "ADOPT"
    assert dict(forecast.correctness) == {"correct": 0, "wrong": 1, "unresolved": 0}


def test_malformed_models_and_bounded_enumeration():
    design, model = small_design(), small_model()
    for bad in (replace(model, laws=model.laws[:1]),
                power.JointPaths((((), 1),)),
                power.JointPaths((((power.Block((0,), (0,), 2),) * 6, 0.9),))):
        with pytest.raises(ValueError):
            power.compile_power(design, bad, expected="ADOPT")
    capped = power.compile_power(design, model, expected="ADOPT", max_states=1)
    assert capped.status == "STATE_LIMIT"
    assert not capped.outcomes and capped.expected_charge_ns is None


@pytest.mark.parametrize("mutant", ("accept_floor_tie", "drop_protected_harm"))
def test_joint_oracle_kills_weakened_decision(monkeypatch, mutant):
    assess = power._assess

    def weakened(*args):
        result = assess(*args)
        if mutant == "accept_floor_tie" and result.metric == "benefit" and result.status == "unresolved":
            if result.interval[0] == result.floor:
                return replace(result, status="benefit")
        if mutant == "drop_protected_harm" and result.metric == "decode" and result.status == "harm":
            return replace(result, status="protected")
        return result

    monkeypatch.setattr(power, "_assess", weakened)
    with pytest.raises(AssertionError):
        assert_small_oracle()


@pytest.mark.parametrize("mutant", (
    "zero_protected_limit", "upper_aa_endpoint_only", "ignore_primary_harm_floor", "reject_negative_floor_tie",
    "add_protected_floor_and_limit",
))
def test_margin_oracles_kill_weakened_assessments(monkeypatch, mutant):
    if mutant == "zero_protected_limit":
        assess = power._assess

        def weakened(stratum, order, blocks, index, metric):
            result = assess(stratum, order, blocks, index, metric)
            if index and result.status == "protected":
                lower = result.interval[0] if metric.direction == "increase" else -result.interval[1]
                if lower < 0:
                    return replace(result, status="possible_harm")
            return result

        monkeypatch.setattr(power, "_assess", weakened)
        with pytest.raises(AssertionError):
            test_protected_margin_applies_to_the_entire_interval((2,) * 6, "ADOPT", "protected")
    elif mutant == "upper_aa_endpoint_only":
        monkeypatch.setattr(power, "abs", lambda value: value, raising=False)
        with pytest.raises(AssertionError):
            test_primary_floor_uses_the_larger_absolute_aa_endpoint()
    else:
        original = power._assess
        source = getsource(original)
        if mutant == "add_protected_floor_and_limit":
            before, after = "-max(floor, metric.max_harm)", "-(floor + metric.max_harm)"
            check = test_protected_harm_clears_the_larger_of_floor_and_limit
        else:
            before = "if upper < -floor:"
            after = "if upper < 0:" if mutant == "ignore_primary_harm_floor" else "if upper <= -floor:"

            def check():
                test_both_directions_strict_floor_sham_and_joint_veto(
                    -FLOOR, 0, FLOOR, "complete", "HOLD", "unresolved")

        assert source.count(before) == 1
        scope = {}
        exec(compile(source.replace(before, after), original.__code__.co_filename, "exec"), vars(power), scope)
        monkeypatch.setattr(power, "_assess", scope["_assess"])
        with pytest.raises(AssertionError):
            check()


@pytest.mark.parametrize("mutant", ("accept_bad_evidence_root", "accept_duck_typed_pilot", "accept_mutable_cells"))
def test_pilot_oracles_kill_weakened_validation(monkeypatch, mutant):
    if mutant == "accept_mutable_cells":
        monkeypatch.setattr(power.Pilot, "__post_init__", lambda self: None)
        check = test_pilot_must_have_immutable_qualified_cells
    else:
        original = power.compile_power
        source = getsource(original)
        if mutant == "accept_bad_evidence_root":
            before = ('\n                              or not isinstance(pilot.evidence_root, str)'
                      '\n                              or len(pilot.evidence_root) != 64'
                      '\n                              or any(c not in "0123456789abcdef" for c in pilot.evidence_root)')

            def check():
                test_pilot_evidence_root_must_be_lowercase_sha256("B" * 64)
        else:
            before = "not isinstance(pilot, Pilot) or "
            check = test_power_requires_a_pilot_reference
        assert source.count(before) == 1
        scope = {}
        exec(compile(source.replace(before, ""), original.__code__.co_filename, "exec"), vars(power), scope)
        monkeypatch.setattr(power, "compile_power", scope["compile_power"])
    with pytest.raises(pytest.fail.Exception):
        check()


def test_correctness_oracle_kills_ignored_false_adoption(monkeypatch):
    original = power.compile_power
    source = getsource(original)
    before = 'in ("ADOPT", "REJECT") if status != expected'
    assert source.count(before) == 1
    scope = {}
    exec(compile(source.replace(before, 'in ("REJECT",) if status != expected'),
                 original.__code__.co_filename, "exec"), vars(power), scope)
    monkeypatch.setattr(power, "compile_power", scope["compile_power"])
    with pytest.raises(AssertionError):
        test_false_adoption_counts_as_wrong("REJECT")
