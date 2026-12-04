import json
import unittest
from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

# Isolated Python omits the repository root when executing this file directly.
if __name__ == "__main__" and __package__ is None:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.trials import proportions


def paired_rows(a, b, *, blocks=10, stratum="scene"):
    return [(block, stratum, arm, *counts, 0) for block in range(blocks)
            for arm, counts in (("A", a), ("B", b))]


def heterogeneous_rows(deltas):
    return [(block, "scene", arm, numerator, 1000, 0)
            for block, delta in enumerate(deltas)
            for arm, numerator in (("A", 500), ("B", 500 + delta))]


def _binary_pairs(outcomes, *, symmetric_null=False):
    return [(block, "scene", arm, numerator, 1, 0)
            for block, success in enumerate(outcomes)
            for arm, numerator in (("A", 1 - success if symmetric_null else 0),
                                   ("B", success))]


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-01: percentile intervals undercover rare events")
def test_ap01_rare_bernoulli_coverage():
    probability = Fraction(1, 20)
    true_ppm = probability * proportions.PPM
    rate_coverage = difference_coverage = Fraction(0)
    for outcomes in product((0, 1), repeat=10):
        successes = sum(outcomes)
        mass = probability**successes * (1 - probability)**(len(outcomes) - successes)
        rows = _binary_pairs(outcomes)
        rate = proportions.reduce_proportions(rows)["by_stratum"]["scene"]["B"]
        difference = proportions.paired_difference(rows)["by_stratum"]["scene"]
        rate_lower, rate_upper = rate["ci_95_ppm"]
        diff_lower, diff_upper = difference["ci_95_ppm"]
        if rate_lower <= true_ppm <= rate_upper:
            rate_coverage += mass
        if diff_lower <= true_ppm <= diff_upper:
            difference_coverage += mass

    assert min(rate_coverage, difference_coverage) >= Fraction(95, 100), (
        f"rate coverage={float(rate_coverage):.2%}, "
        f"paired coverage={float(difference_coverage):.2%}"
    )


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-01: rare heavy blocks can reverse adoption")
def test_ap01_rare_heavy_blocks_false_adoption():
    common_a, common_b = (0, 100), (30, 100)
    rare_a, rare_b = (10_000, 10_000), (0, 10_000)
    blocks = 32
    rare_probability = Fraction(1, 50)
    common_probability = 1 - rare_probability
    population_difference = (
        common_probability * (common_b[0] - common_a[0])
        + rare_probability * (rare_b[0] - rare_a[0])
    ) / (common_probability * common_a[1] + rare_probability * rare_a[1])
    probability_missing_all_rare_blocks = common_probability**blocks
    assert population_difference < 0
    assert probability_missing_all_rare_blocks > Fraction(1, 40)

    rows = paired_rows(common_a, common_b, blocks=blocks)
    cell = proportions.paired_difference(rows)["by_stratum"]["scene"]
    result = proportions.decide(cell, 0, "increase", 250_000)
    assert result["status"] != "ADOPT"


def test_ap02_preregistered_target_is_advisory_at_bound():
    cell = {
        "status": "DECISION",
        "defined": True,
        "diff_ppm": 260_000,
        "ci_95_ppm": [50_000, 450_000],
    }
    floor = 0
    minimum_gain = 250_000
    assert cell["diff_ppm"] >= minimum_gain
    assert cell["ci_95_ppm"][0] > floor
    outcome = proportions.decide(cell, floor, "increase", minimum_gain)
    assert outcome["status"] == "ADOPT"
    assert outcome["meets_advisory_target"] is False


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-03: renaming rows can qualify one capture")
def test_ap03_renaming_a_single_physical_capture():
    capture = paired_rows((0, 1), (1, 1), blocks=1)
    original = proportions.paired_difference(capture)["by_stratum"]["scene"]
    assert original["status"] == "BLOCKED"

    relabeled = [(f"alias-{alias}", *fields)
                 for alias in range(10) for _, *fields in capture]
    result = proportions.paired_difference(relabeled)["by_stratum"]["scene"]
    assert result["status"] == "BLOCKED", (
        f"{result['status']} with interval {result['ci_95_ppm']}"
    )


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-04: differential loss can reward missing opportunities")
def test_ap04_assigned_opportunity_loss():
    intact = paired_rows((50, 100), (50, 100))
    assigned = intact + [(block, "scene", arm, 0, 100, 0)
                         for block in range(10, 20) for arm in ("A", "B")]
    recorded = intact + [(block, "scene", arm, 0, denominator, excluded)
                         for block in range(10, 20)
                         for arm, denominator, excluded in (("A", 100, 0), ("B", 0, 100))]
    complete = proportions.paired_difference(assigned)["by_stratum"]["scene"]
    assert proportions.decide(complete, 0, "increase", 0)["status"] == "HOLD"

    incomplete = proportions.paired_difference(recorded)["by_stratum"]["scene"]
    assert proportions.decide(incomplete, 0, "increase", 0)["status"] != "ADOPT"


def test_ap04_documented_pooled_effect_reverses_block_sign():
    rows = paired_rows((80, 100), (9, 10), blocks=5)
    rows += [(block + 5, *fields)
             for block, *fields in paired_rows((1, 10), (20, 100), blocks=5)]
    cell = proportions.paired_difference(rows)["by_stratum"]["scene"]
    assert cell["diff_ppm"] == pytest.approx(-52 / 110 * proportions.PPM)
    assert [block["diff_ppm"] for block in cell["by_block"]] == [100_000] * 10


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-05: a scalar floor loses pilot qualification")
def test_ap05_pilot_floor_scalar_loses_qualification():
    rows = paired_rows((1, 2), (2, 4), blocks=3)
    pilot = proportions.aa_floor(rows)["by_stratum"]["scene"]
    benefit = proportions.paired_difference(
        paired_rows((0, 1), (1, 1))
    )["by_stratum"]["scene"]
    assert (pilot["status"], pilot["floor_ppm"]) == ("PILOT", 0)
    assert proportions.decide(benefit, pilot, "increase", 250_000)["status"] == "HOLD"
    assert proportions.decide(benefit, pilot["floor_ppm"], "increase", 250_000)["status"] == "HOLD"


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-07: selecting any positive candidate inflates error")
def test_ap07_selecting_a_winner_inflates_directional_error():
    adoptions = total = 0
    for outcomes in product((0, 1), repeat=10):
        rows = _binary_pairs(outcomes, symmetric_null=True)
        cell = proportions.paired_difference(rows)["by_stratum"]["scene"]
        adoptions += proportions.decide(cell, 0, "increase", 0)["status"] == "ADOPT"
        total += 1

    fixed_error = Fraction(adoptions, total)
    # Accepting any independent candidate fails only when all candidates do.
    selected_error = 1 - (1 - fixed_error)**3
    target = Fraction(1, 40)
    assert fixed_error <= target
    assert selected_error <= target, (
        f"fixed directional error={float(fixed_error):.2%}, "
        f"selected directional error={float(selected_error):.2%}"
    )


def test_ap09_frozen_counts_cannot_distinguish_out_of_roster_false_moved():
    frozen = {"card_dismiss_open/false_MOVED": 0}
    new_negative = "identical_twins/false_MOVED"
    healthy = {**frozen, new_negative: 0}
    planted = {**healthy, new_negative: 1}

    for observed in (healthy, planted):
        frozen_counts = {key: observed[key] for key in frozen}
        assert proportions.check_exact(frozen, frozen_counts)["status"] == "PASS"

    assert proportions.check_exact(healthy, healthy)["status"] == "PASS"
    result = proportions.check_exact(healthy, planted)
    assert result["status"] == "FAIL"
    assert result["diff"][new_negative] == {
        "expected": 0, "observed": 1, "delta": 1, "equal": False,
    }


def test_stage_a_unequal_blocks_distinguish_population_pool_and_paired_median():
    rows = [(1, "s", "A", 0, 1, 0), (1, "s", "B", 1, 1, 0),
            (2, "s", "A", 9, 9, 0), (2, "s", "B", 0, 9, 0)]
    result = proportions.exact_effects(rows)["s"]
    assert result["pooled_difference_ppm"] == -800_000
    assert result["paired_median_ppm"] == 0
    assert proportions.exact_effects(rows[:-1])["s"]["paired_median_ppm"] is None
    assert proportions.exact_effects([(1, "s", "A", 0, 0, 0),
                                      (1, "s", "B", 0, 0, 0)])["s"]["pooled_difference_ppm"] is None


def test_cell1_exact_ppm_from_recovered_operands():
    path = Path(__file__).resolve().parents[3] / "fixtures/dual/cell1_operands.json"
    fields = ("block_id", "stratum", "arm", "numerator", "denominator", "excluded")
    rows = [tuple(row[field] for field in fields)
            for row in json.loads(path.read_text(encoding="utf-8"))["rows"]]
    cell = proportions.paired_difference(rows)["by_stratum"]["cell1.success"]
    assert cell["diff_ppm_exact"] == "-550000/3"
    assert [block["diff_ppm_exact"] for block in cell["by_block"]] == [
        "-400000/1", "-200000/1", "-300000/1", "-100000/1", "-200000/1", "-200000/1",
        "-100000/1", "-100000/1", "0/1", "-100000/1", "-300000/1", "-200000/1",
    ]
    arms = proportions.reduce_proportions(rows)["by_stratum"]["cell1.success"]
    assert arms["A"]["rate_ppm_exact"] == "2425000/3"
    assert arms["B"]["rate_ppm_exact"] == "625000/1"
    same_build = paired_rows((1, 3), (1, 3))
    floor = proportions.aa_floor(same_build)["by_stratum"]["scene"]
    assert floor["diff_ppm_exact"] == "0/1"
    assert all(block["diff_ppm_exact"] == "0/1" for block in floor["by_block"])


def test_paired_block_difference_preserves_nonintegral_exact_ppm():
    rows = paired_rows((0, 3), (1, 3), blocks=1)
    cell = proportions.paired_difference(rows)["by_stratum"]["scene"]
    block, = cell["by_block"]
    assert block["diff_ppm_exact"] == "1000000/3"


class ProportionTests(unittest.TestCase):
    def test_planted_proportion_and_exact_reference(self):
        rows = [(block, "single", "A", block % 2, 1, 0) for block in range(10)]
        result = proportions.reduce_proportions(rows, seed=17)
        single = result["by_stratum"]["single"]["A"]
        self.assertEqual(result["status"], "DECISION")
        self.assertEqual(result["resamples"], 4000)
        self.assertEqual(single["defined_draws"], 4000)
        self.assertEqual((single["numerator"], single["denominator"]), (5, 10))
        self.assertEqual(single["rate_ppm"], 500_000)
        lower, upper = single["ci_95_ppm"]
        self.assertLess(lower, 500_000)
        self.assertGreater(upper, 500_000)
        lower, upper = single["clopper_pearson_95_ppm"]
        self.assertAlmostEqual(lower, 187_086.0284, places=4)
        self.assertAlmostEqual(upper, 812_913.9716, places=4)

    def test_exact_reference_at_binomial_boundaries(self):
        rows = paired_rows((0, 1), (1, 1))
        arms = proportions.reduce_proportions(rows)["by_stratum"]["scene"]
        self.assertEqual(arms["A"]["clopper_pearson_95_ppm"][0], 0)
        self.assertEqual(arms["B"]["clopper_pearson_95_ppm"][1], 1_000_000)
        self.assertAlmostEqual(arms["A"]["clopper_pearson_95_ppm"][1], 308_497.1078, places=4)
        self.assertAlmostEqual(arms["B"]["clopper_pearson_95_ppm"][0], 691_502.8922, places=4)

    def test_exact_zero_successes_at_extreme_denominator(self):
        n = 10**18
        lower, upper = proportions._clopper_pearson(0, n)
        self.assertEqual(lower, 0)
        self.assertGreater(upper, 0)
        self.assertAlmostEqual(upper * n / 1_000_000, 3.688879454113936, places=14)

    def test_correlated_rows_resample_as_whole_blocks(self):
        rows = [(block, "tiles", "B", block % 2, 1, 0)
                for block in range(12) for _ in range(128)]
        tiles = proportions.reduce_proportions(rows, seed=17)["by_stratum"]["tiles"]["B"]
        self.assertEqual((tiles["blocks"], tiles["numerator"], tiles["denominator"]), (12, 768, 1536))
        self.assertIsNone(tiles["clopper_pearson_95_ppm"])
        lower, upper = tiles["ci_95_ppm"]
        naive_lower, naive_upper = proportions._clopper_pearson(768, 1536)
        self.assertLess(lower, naive_lower)
        self.assertGreater(upper, naive_upper)

    def test_zero_denominator_is_retained_and_exclusions_are_reported(self):
        rows = paired_rows((2, 4), (3, 4))
        rows += [(block, "texture", arm, 0, 0, 2) for block in range(10) for arm in ("A", "B")]
        rows.append((0, "scene", "A", 0, 0, 3))
        result = proportions.reduce_proportions(rows)
        self.assertEqual(result["status"], "DECISION")
        strata = result["by_stratum"]
        texture = strata["texture"]["A"]
        self.assertEqual(texture["stratum"], "texture")
        self.assertEqual((texture["numerator"], texture["denominator"], texture["excluded"]), (0, 0, 20))
        self.assertIsNone(texture["rate_ppm"])
        self.assertIsNone(texture["rate_ppm_exact"])
        self.assertEqual(strata["scene"]["A"]["denominator"], 40)
        self.assertEqual(strata["scene"]["A"]["excluded"], 3)
        difference = proportions.paired_difference(rows)
        floor = proportions.aa_floor(rows)
        self.assertEqual((difference["status"], floor["status"]), ("DECISION", "DECISION"))
        paired = difference["by_stratum"]["texture"]
        aa = floor["by_stratum"]["texture"]
        for cell in (texture, paired, aa):
            self.assertEqual(cell["status"], "BLOCKED")
            self.assertEqual(cell["reason"], "undefined_denominator")
            self.assertFalse(cell["defined"])
            self.assertIsNone(cell["ci_95_ppm"])
        self.assertEqual(paired["arms"]["A"], {"numerator": 0, "denominator": 0, "excluded": 20})
        self.assertIsNone(paired["diff_ppm"])
        self.assertIsNone(paired["diff_ppm_exact"])
        self.assertTrue(all(block["diff_ppm"] is None for block in paired["by_block"]))
        self.assertTrue(all(block["diff_ppm_exact"] is None for block in paired["by_block"]))
        self.assertIsNone(aa["floor_ppm"])

    def test_undefined_bootstrap_draw_leaves_interval_unavailable(self):
        rows = paired_rows((0, 0), (0, 0))
        rows += [(block, "scene", arm, numerator, 1, 0)
                 for block in range(3) for arm, numerator in (("A", 1), ("B", 0))]
        arm = proportions.reduce_proportions(rows, seed=17)["by_stratum"]["scene"]["A"]
        pair = proportions.paired_difference(rows, seed=17)["by_stratum"]["scene"]
        for result in (arm, pair):
            self.assertTrue(result["defined"])
            self.assertIsNone(result["ci_95_ppm"])
            self.assertGreater(result["defined_draws"], 0)
            self.assertLess(result["defined_draws"], 4000)
        self.assertEqual(pair["diff_ppm"], -1_000_000)
        self.assertIsNone(pair["by_block"][3]["diff_ppm"])

    def test_summary_reports_unavailable_interval_with_decision_support(self):
        complete = paired_rows((0, 1), (1, 1), stratum="complete")
        sparse = [(block, "sparse", arm, 0, 0, 0)
                  for block in range(10, 64) for arm in ("A", "B")]
        rows = complete + paired_rows((0, 1), (1, 1), stratum="sparse") + sparse

        for reducer in (proportions.reduce_proportions, proportions.paired_difference,
                        proportions.aa_floor):
            with self.subTest(reducer=reducer.__name__):
                result = reducer(rows, seed=2)
                cell = result["by_stratum"]["sparse"]
                if reducer is proportions.reduce_proportions:
                    cell = cell["B"]
                self.assertEqual((result["status"], cell["status"]), ("DECISION", "DECISION"))
                self.assertEqual(cell["defined_draws"], result["resamples"] - 1)
                self.assertIsNone(cell["ci_95_ppm"])
                if reducer is proportions.aa_floor:
                    self.assertIsNone(cell["floor_ppm"])
                if reducer is proportions.paired_difference:
                    self.assertEqual(proportions.decide(cell, 0, "increase", 0)["status"], "HOLD")
                self.assertIs(result.get("all_intervals_available"), False)
                self.assertIs(reducer(complete)["all_intervals_available"], True)
                self.assertIs(reducer([])["all_intervals_available"], False)

    def test_block_support_thresholds(self):
        cases = ((0, "BLOCKED"), (2, "BLOCKED"), (3, "PILOT"),
                 (7, "PILOT"), (9, "PILOT"), (10, "DECISION"))
        for count, status in cases:
            rows = paired_rows((1, 2), (2, 2), blocks=count)
            rows += [(block, "scene", arm, 0, 0, 2)
                     for block in range(count, 10) for arm in ("A", "B")]
            for reducer in (proportions.reduce_proportions, proportions.paired_difference, proportions.aa_floor):
                with self.subTest(count=count, reducer=reducer.__name__):
                    self.assertEqual(reducer([])["reason"], "no_blocks")
                    result = reducer(rows)
                    self.assertEqual(result["status"], status)
                    cell = result["by_stratum"]["scene"]
                    if reducer is proportions.reduce_proportions:
                        cell = cell["A"]
                    self.assertEqual((cell["blocks"], cell["defined_blocks"]), (10, count))
                    self.assertEqual(cell["defined"], count > 0)
                    if status == "BLOCKED":
                        self.assertIsNone(cell["ci_95_ppm"])

    def test_paired_qualification_requires_positive_denominators_in_both_arms(self):
        rows = paired_rows((1, 2), (2, 2), blocks=7)
        rows += [(block, "scene", arm, numerator, denominator, excluded)
                 for block in range(7, 10)
                 for arm, numerator, denominator, excluded in (("A", 1, 2, 0), ("B", 0, 0, 2))]
        arms = proportions.reduce_proportions(rows)["by_stratum"]["scene"]
        self.assertEqual((arms["A"]["status"], arms["B"]["status"]), ("DECISION", "PILOT"))
        diff = proportions.paired_difference(rows)["by_stratum"]["scene"]
        floor = proportions.aa_floor(rows)["by_stratum"]["scene"]
        for cell in (diff, floor):
            self.assertEqual((cell["blocks"], cell["defined_blocks"], cell["status"]), (10, 7, "PILOT"))
        self.assertEqual(proportions.decide(diff, 1, "increase", 10_000)["status"], "HOLD")

    def test_swapping_paired_arms_reflects_bootstrap_interval(self):
        rows = heterogeneous_rows((-40, -20, -10, -5, 5, 12, 21, 31, 47, 60))
        swapped = [(block, stratum, {"A": "B", "B": "A"}[arm], numerator, denominator, excluded)
                   for block, stratum, arm, numerator, denominator, excluded in rows]
        original = proportions.paired_difference(rows)["by_stratum"]["scene"]
        reflected = proportions.paired_difference(swapped)["by_stratum"]["scene"]
        lower, upper = original["ci_95_ppm"]
        self.assertLess(lower, 0)
        self.assertGreater(upper, 0)
        self.assertEqual(reflected["ci_95_ppm"], [-upper, -lower])

    def test_seed_and_row_order_produce_byte_identical_json(self):
        rows = paired_rows((1, 2), (2, 2)) + [(1, "scene", "A", 4, 4, 1), (2, "quiet", "A", 0, 0, 0)]
        for reducer in (proportions.reduce_proportions, proportions.paired_difference, proportions.aa_floor):
            with self.subTest(reducer=reducer.__name__):
                first = json.dumps(reducer(rows, seed=23), allow_nan=False).encode()
                self.assertEqual(first, json.dumps(reducer(rows, seed=23), allow_nan=False).encode())
                self.assertEqual(first, json.dumps(reducer(reversed(rows), seed=23), allow_nan=False).encode())


class PairedDecisionTests(unittest.TestCase):
    def test_paired_estimate_pools_counts_before_differencing(self):
        rows = [(block, "scene", arm, *counts, 0) for block in range(10)
                for arm, counts in (("A", (10, 20) if block % 2 else (0, 1)),
                                    ("B", (12, 20) if block % 2 else (1, 1)))]
        result = proportions.paired_difference(rows, seed=17)["by_stratum"]["scene"]
        self.assertAlmostEqual(result["diff_ppm"], 15 / 105 * 1_000_000)
        self.assertEqual([block["diff_ppm"] for block in result["by_block"]], [1_000_000, 100_000] * 5)
        low, high = result["ci_95_ppm"]
        self.assertLess(low, result["diff_ppm"])
        self.assertGreater(high, result["diff_ppm"])

    def test_missing_arm_blocks_comparison(self):
        rows = paired_rows((1, 2), (2, 2), blocks=10) + [(10, "scene", "A", 1, 2, 3)]
        result = proportions.paired_difference(rows)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["reason"], "missing_paired_arm")
        cell = result["by_stratum"]["scene"]
        self.assertEqual(cell["blocks"], 10)
        self.assertEqual(cell["unmatched_blocks"], [10])
        self.assertIsNone(cell["diff_ppm"])
        self.assertIsNone(cell["diff_ppm_exact"])
        self.assertEqual(cell["arms"], {
            "A": {"numerator": 11, "denominator": 22, "excluded": 3},
            "B": {"numerator": 20, "denominator": 20, "excluded": 0},
        })

    def test_aa_floor_uses_the_larger_absolute_endpoint(self):
        cases = (
            ((-40, -36, -21, -19, -9, 0, 8, 9, 14, 15), True),
            ((-60, -55, -47, -38, -35, -25, -14, -5, 6, 8), False),
        )
        for deltas, straddles_zero in cases:
            with self.subTest(straddles_zero=straddles_zero):
                aa = proportions.aa_floor(heterogeneous_rows(deltas))["by_stratum"]["scene"]
                lower, upper = aa["ci_95_ppm"]
                self.assertLess(lower, upper)
                self.assertEqual(upper > 0, straddles_zero)
                self.assertGreater(-lower, abs(upper))
                self.assertEqual(aa["floor_ppm"], -lower)

    def test_gain_above_aa_floor_and_precision_harm(self):
        floor = proportions.aa_floor(paired_rows((100, 200), (101, 200)), seed=19)["by_stratum"]["scene"]
        gain = proportions.paired_difference(paired_rows((110, 200), (112, 200)), seed=19)["by_stratum"]["scene"]
        precision = proportions.paired_difference(paired_rows((180, 200), (150, 200)))["by_stratum"]["scene"]
        self.assertEqual((floor["floor_ppm"], floor["blocks"], floor["seed"]), (5_000, 10, 19))
        self.assertEqual(proportions.decide(gain, floor, "increase", 10_000)["status"], "ADOPT")
        self.assertEqual(proportions.decide(gain, floor, "increase", 10_001)["status"], "ADOPT")
        guard = {"diff_ci": precision, "aa_floor": floor, "direction": "increase", "max_harm_ppm": 0}
        outcome = proportions.decide(gain, floor, "increase", 10_000, protected=[guard])
        self.assertEqual(outcome, {
            "status": "REJECT", "reason": "protected_metric_harm", "meets_advisory_target": True,
        })
        self.assertEqual(proportions.decide(precision, floor, "decrease", 10_000)["status"], "ADOPT")
        self.assertEqual(proportions.decide(precision, floor, "increase", 10_000), {
            "status": "REJECT",
            "reason": "interval_clears_floor_in_harmful_direction",
            "meets_advisory_target": False,
        })

    def test_protected_metrics_require_qualified_evidence_within_tolerance(self):
        gain = {"status": "DECISION", "diff_ppm": 40_000, "ci_95_ppm": [25_000, 55_000]}
        guard_cell = {"status": "DECISION", "diff_ppm": -8_000, "ci_95_ppm": [-20_000, 4_000]}
        guard = {"diff_ci": guard_cell, "aa_floor": 5_000, "direction": "increase", "max_harm_ppm": 20_000}
        decrease = {**guard, "direction": "decrease", "max_harm_ppm": 4_000}
        cases = (
            (None, "ADOPT", "interval_clears_floor_in_beneficial_direction"),
            ((guard, decrease), "ADOPT", "interval_clears_floor_in_beneficial_direction"),
            ((guard, {**decrease, "max_harm_ppm": 3_999}), "HOLD", "protected_metric_inconclusive"),
            ((guard, {**guard, "max_harm_ppm": 19_999}), "HOLD", "protected_metric_inconclusive"),
            ((guard, {**guard, "aa_floor": None}), "HOLD", "protected_metric_undefined_or_unqualified"),
            ((guard, {**guard, "diff_ci": None}), "HOLD", "protected_metric_undefined_or_unqualified"),
            (({**guard, "diff_ci": {**guard_cell, "status": "PILOT"}},),
             "HOLD", "protected_metric_undefined_or_unqualified"),
            (({**guard, "diff_ci": {**guard_cell, "ci_95_ppm": None}},),
             "HOLD", "protected_metric_undefined_or_unqualified"),
        )
        for protected, status, reason in cases:
            with self.subTest(protected=protected):
                result = proportions.decide(gain, 5_000, "increase", 25_000, protected=protected)
                self.assertEqual(result, {"status": status, "reason": reason, "meets_advisory_target": True})

    def test_protected_rejection_uses_its_own_floor_and_takes_priority_over_hold(self):
        gain = {"status": "DECISION", "diff_ppm": 40_000, "ci_95_ppm": [25_000, 55_000]}
        positive = {"status": "DECISION", "diff_ppm": 8_000, "ci_95_ppm": [6_000, 20_000]}
        guard = {"diff_ci": positive, "aa_floor": 5_000, "direction": "decrease", "max_harm_ppm": 20_000}
        undefined = {**guard, "diff_ci": None}
        outcome = proportions.decide(gain, 5_000, "increase", 25_000, protected=(undefined, guard))
        self.assertEqual(outcome, {
            "status": "REJECT", "reason": "protected_metric_harm", "meets_advisory_target": True,
        })
        at_floor = {**guard, "aa_floor": 6_000}
        outcome = proportions.decide(gain, 5_000, "increase", 25_000, protected=(at_floor,))
        self.assertEqual(outcome["status"], "ADOPT")

    def test_whole_interval_must_clear_aa_floor(self):
        cell = {"status": "DECISION", "diff_ppm": 30_000, "ci_95_ppm": [5_000, 55_000]}
        for floor in (5_000, 10_000):
            with self.subTest(floor=floor):
                outcome = proportions.decide(cell, floor, "increase", 5_000)
                self.assertEqual(outcome["status"], "HOLD")
        cell["ci_95_ppm"] = [25_000, 35_000]
        self.assertEqual(proportions.decide(cell, 40_000, "increase", 20_000)["status"], "HOLD")

    def test_gain_target_is_advisory_and_floor_and_harm_still_gate(self):
        cell = {"status": "DECISION", "diff_ppm": 30_000, "ci_95_ppm": [5_001, 55_000]}
        outcome = proportions.decide(cell, 5_000, "increase", 25_000)
        self.assertEqual(outcome, {
            "status": "ADOPT", "reason": "interval_clears_floor_in_beneficial_direction",
            "meets_advisory_target": False,
        })
        self.assertIs(proportions.decide(cell, 5_000, "increase", 5_001)["meets_advisory_target"], True)
        self.assertIsNone(proportions.decide(cell, None, "increase", 25_000)["meets_advisory_target"])
        self.assertEqual(proportions.decide(cell, 5_002, "increase", 25_000)["status"], "HOLD")
        guard = {
            "diff_ci": {"status": "DECISION", "diff_ppm": -50, "ci_95_ppm": [-101, 0]},
            "aa_floor": 100, "direction": "increase", "max_harm_ppm": 100,
        }
        outcome = proportions.decide(cell, 5_000, "increase", 25_000, protected=[guard])
        self.assertEqual(outcome, {
            "status": "HOLD", "reason": "protected_metric_inconclusive", "meets_advisory_target": False,
        })

    def test_decrease_uses_the_endpoint_closest_to_zero(self):
        rows = heterogeneous_rows((-60, -55, -47, -38, -35, -25, -14, -5, 6, 8))
        cell = proportions.paired_difference(rows)["by_stratum"]["scene"]
        lower, upper = cell["ci_95_ppm"]
        self.assertLess(-upper, 12_000)
        self.assertGreater(-lower, 20_000)
        self.assertEqual(proportions.decide(cell, 12_000, "decrease", 20_000),
                         {"status": "HOLD", "reason": "interval_does_not_clear_floor",
                          "meets_advisory_target": False})
        self.assertEqual(proportions.decide(cell, 10_000, "decrease", -upper)["status"], "ADOPT")
        outcome = proportions.decide(cell, 10_000, "decrease", 20_000)
        self.assertEqual((outcome["status"], outcome["meets_advisory_target"]), ("ADOPT", False))

    def test_two_sided_interval_does_not_establish_harm(self):
        rows = heterogeneous_rows((-40, -36, -21, -19, -9, 0, 8, 9, 14, 15))
        cell = proportions.paired_difference(rows)["by_stratum"]["scene"]
        lower, upper = cell["ci_95_ppm"]
        self.assertLess(lower, -10_000)
        self.assertGreater(upper, 0)
        self.assertEqual(proportions.decide(cell, 10_000, "increase", 10_000),
                         {"status": "HOLD", "reason": "interval_does_not_clear_floor",
                          "meets_advisory_target": False})

    def test_decide_rejects_reducer_summaries_and_mismatched_strata(self):
        diff = proportions.paired_difference(paired_rows((1, 4), (3, 4), stratum="scroll_large"))
        aa = proportions.aa_floor(paired_rows((1, 4), (1, 4), stratum="clean_static"))
        diff_cell = diff["by_stratum"]["scroll_large"]
        floor_cell = aa["by_stratum"]["clean_static"]
        self.assertEqual((diff_cell["stratum"], floor_cell["stratum"]), ("scroll_large", "clean_static"))
        for comparison, floor in ((diff, floor_cell), (diff_cell, aa), (diff_cell, floor_cell)):
            with self.subTest(comparison=comparison.keys(), floor=floor.keys()):
                with self.assertRaises(ValueError):
                    proportions.decide(comparison, floor, "increase", 10_000)

    def test_identical_aa_has_zero_floor_and_never_adopts(self):
        rows = [(block, "scene", arm, block, 10, 0) for block in range(10) for arm in ("A", "B")]
        floor = proportions.aa_floor(rows, seed=31)["by_stratum"]["scene"]
        self.assertEqual(floor["floor_ppm"], 0)
        self.assertEqual(floor["ci_95_ppm"], [0, 0])
        self.assertEqual(floor["seed"], 31)
        for direction in ("increase", "decrease"):
            self.assertEqual(proportions.decide(floor, floor, direction, 0)["status"], "HOLD")

    def test_pilot_comparison_and_aa_floor_cannot_support_adoption(self):
        rows = paired_rows((1, 4), (3, 4))
        qualified = proportions.paired_difference(rows)["by_stratum"]["scene"]
        pilot = proportions.paired_difference(rows[:6])["by_stratum"]["scene"]
        pilot_floor = proportions.aa_floor(rows[:6])["by_stratum"]["scene"]
        self.assertEqual(proportions.decide(pilot, 1, "increase", 10_000)["status"], "HOLD")
        self.assertEqual(proportions.decide(qualified, pilot_floor, "increase", 10_000)["status"], "HOLD")
        self.assertEqual(proportions.decide(qualified, None, "increase", 10_000)["status"], "HOLD")


class AccountingTests(unittest.TestCase):
    def test_exact_lv_p2_targets_and_negative_controls(self):
        expected = {"dense_marks": 64, "dense_marks_omitted": 40, "sparse_marks": 24,
                    "sparse_marks_omitted": 0, "regions": 25, "regions_lost": 9,
                    "crop_eligible": 16, "crop_lost": 8}
        result = proportions.check_exact(expected, expected.copy())
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["claim"], "ACCOUNTING_ONLY")
        self.assertTrue(all(item["equal"] for item in result["diff"].values()))
        for key in expected:
            with self.subTest(key=key):
                off_by_one = proportions.check_exact(expected, {**expected, key: expected[key] + 1})
                self.assertEqual(off_by_one["status"], "FAIL")
                self.assertEqual(off_by_one["diff"][key]["delta"], 1)
                missing = proportions.check_exact(expected, {k: v for k, v in expected.items() if k != key})
                self.assertEqual(missing["status"], "FAIL")
                self.assertIsNone(missing["diff"][key]["observed"])
        extra = proportions.check_exact(expected, {**expected, "unknown": 0})
        self.assertEqual(extra["status"], "FAIL")
        self.assertIsNone(extra["diff"]["unknown"]["expected"])

    def test_exact_requires_a_nonempty_expected_roster_and_valid_keys(self):
        for expected, observed in (({}, {}), ({}, {"count": 0}), ({"": 0}, {"count": 0}),
                                   ({"count": 0}, {"": 0}), ([], {}), ({"count": 0}, None)):
            with self.subTest(expected=expected, observed=observed):
                with self.assertRaises(ValueError):
                    proportions.check_exact(expected, observed)
        self.assertEqual(proportions.check_exact({"count": 0}, {})["status"], "FAIL")

    def test_conservation(self):
        passed = proportions.check_conservation(10_000, 9_970, 30)
        self.assertEqual(passed["status"], "PASS")
        self.assertEqual(passed["claim"], "ACCOUNTING_ONLY")
        failed = proportions.check_conservation(10_000, 9_970, 29)
        self.assertEqual(failed["status"], "FAIL")
        self.assertEqual(failed["diff"]["attempted"]["delta"], -1)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        # LV P6 full installation roster with a local test path.
        self.expected = {
            "native_lib_sha256": "absent",
            "ocr_binary_path": "/lv/installations/full/tesseract",
            "ocr_binary_sha256": "5a887c5a32a7014e09bd9c68fe58d2161c72399dc1d88743bd9aab5cf475f02a",
            "params_sha256": "1ccdb6e4353e0eaedf2c5884019fb31ec8d73f455f1bdcbe23dc5cec1539458f",
            "producer_id": "lv-ve-vserve",
            "python_version": "3.12.3",
            "schema": "vqa.measurer-identity/v1",
            "tessdata_eng_sha256": "04ed09d774391d7788525718835d0b435e45ef3cc154d01189afe7daf64cc84e",
            "ve_commit": "35ad21bc6dfae32d8d85806b7ee00f5f2f3dccdc",
            "ve_worktree_state": "clean",
        }

    def test_equal_rosters_pass(self):
        observed = dict(reversed(self.expected.items()))
        self.assertEqual(proportions.check_identity(self.expected, observed), {
            "status": "PASS",
            "claim": "ACCOUNTING_ONLY",
            "diff": {key: {"expected": value, "observed": value}
                     for key, value in self.expected.items()},
            "missing": [],
            "extra": [],
            "ignored": [],
        })

    def test_changed_digests_fail(self):
        for key, value in (
            ("ocr_binary_sha256", "a" * 64),
            ("tessdata_eng_sha256", "e82d80a5de1b234c1d792ef0aa6f7c335b6e0755c1fe1ee4eec006b8b37d1199"),
        ):
            with self.subTest(key=key):
                observed = {**self.expected, key: value}
                result = proportions.check_identity(self.expected, observed)
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["diff"][key], {"expected": self.expected[key], "observed": value})

    def test_extra_key_fails(self):
        result = proportions.check_identity(self.expected, {**self.expected, "unknown": "value"})
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["extra"], ["unknown"])
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["diff"]["unknown"], {"expected": None, "observed": "value"})

    def test_missing_key_fails(self):
        key = "producer_id"
        observed = self.expected.copy()
        del observed[key]
        result = proportions.check_identity(self.expected, observed)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["extra"], [])
        self.assertEqual(result["missing"], [key])
        self.assertEqual(result["diff"][key], {"expected": self.expected[key], "observed": None})

    def test_invalid_values_fail_even_when_rosters_agree(self):
        key = "producer_id"
        for value in ("", 42, {"name": "lv-ve-vserve"}):
            with self.subTest(value=value):
                roster = {**self.expected, key: value}
                result = proportions.check_identity(roster, roster.copy())
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["diff"][key], {"expected": value, "observed": value})

    def test_invalid_keys_and_container_fail(self):
        for roster in ({**self.expected, "": "value"}, {**self.expected, 42: "value"}, list(self.expected.items())):
            with self.subTest(roster=roster):
                self.assertEqual(proportions.check_identity(roster, roster)["status"], "FAIL")

    def test_invalid_expected_roster_fails_against_valid_observed(self):
        path_key = "ocr_binary_path"
        invalid_expected = (
            list(self.expected.items()),
            {**self.expected, 42: "value"},
            {**self.expected, path_key: ""},
            {**self.expected, path_key: 42},
        )
        for expected in invalid_expected:
            with self.subTest(expected=expected):
                result = proportions.check_identity(expected, self.expected, ignore=(path_key,))
                self.assertEqual(result["status"], "FAIL")

    def test_empty_comparison_fails(self):
        path_key = "ocr_binary_path"
        cases = (
            ({}, {}, ()),
            ({path_key: "/a"}, {}, (path_key,)),
            ({}, {path_key: "/b"}, (path_key,)),
            ({path_key: "/a"}, {path_key: "/b"}, (path_key,)),
        )
        for expected, observed, ignore in cases:
            with self.subTest(expected=expected, observed=observed, ignore=ignore):
                result = proportions.check_identity(expected, observed, ignore=ignore)
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["diff"], {})
                self.assertEqual(result["ignored"], list(ignore))

    def test_strings_compare_without_normalization(self):
        result = proportions.check_identity({"name": "\u00e9"}, {"name": "e\u0301"})
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["diff"]["name"], {"expected": "\u00e9", "observed": "e\u0301"})

    def test_ignore_install_path_still_checks_binary_sha(self):
        path_key = "ocr_binary_path"
        sha_key = "ocr_binary_sha256"
        ignore = proportions.LOCATION_DEPENDENT_IDENTITY_KEYS
        self.assertEqual(ignore, (path_key,))
        observed = {**self.expected, path_key: "/lv/installations/other/tesseract"}
        self.assertEqual(proportions.check_identity(self.expected, observed)["status"], "FAIL")
        result = proportions.check_identity(self.expected, observed, ignore=ignore)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["ignored"], [path_key])
        self.assertNotIn(path_key, result["diff"])

        observed[sha_key] = "a" * 64
        result = proportions.check_identity(self.expected, observed, ignore=ignore)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["diff"][sha_key], {"expected": self.expected[sha_key], "observed": observed[sha_key]})

    def test_measurer_identity_refuses_to_ignore_digest(self):
        key = "ocr_binary_sha256"
        observed = {**self.expected, key: "a" * 64}
        result = proportions.check_identity(self.expected, observed, ignore=(key,))
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["claim"], "ACCOUNTING_ONLY")
        self.assertEqual(result["ignored"], [])
        self.assertEqual(result["diff"][key], {"expected": self.expected[key], "observed": observed[key]})

    def test_ignore_handles_a_key_present_on_only_one_side(self):
        path_key = "ocr_binary_path"
        without_path = self.expected.copy()
        del without_path[path_key]
        for expected, observed in ((self.expected, without_path), (without_path, self.expected)):
            result = proportions.check_identity(expected, observed, ignore=(path_key,))
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["ignored"], [path_key])
            self.assertEqual(result["missing"], [])
            self.assertEqual(result["extra"], [])

    def test_ignore_cannot_hide_invalid_value(self):
        path_key = "ocr_binary_path"
        observed = {**self.expected, path_key: ""}
        result = proportions.check_identity(self.expected, observed, ignore=(path_key,))
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["ignored"], [path_key])

    def test_invalid_ignore_raises_value_error(self):
        expected = {"a": "1", "ocr_binary_path": "/p"}
        observed = {**expected, "a": "2"}
        for ignore in ("ocr_binary_path", b"ocr_binary_path", None, 42, ("",), (42,), ([],)):
            with self.subTest(ignore=ignore):
                with self.assertRaisesRegex(ValueError, "ignore must be an iterable of nonempty string keys"):
                    proportions.check_identity(expected, observed, ignore=ignore)

    def test_ignore_accepts_one_shot_iterator(self):
        path_key = "ocr_binary_path"
        observed = {**self.expected, path_key: "/different/install"}
        ignore = iter((path_key, path_key, "absent_field"))
        result = proportions.check_identity(self.expected, observed, ignore=ignore)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["ignored"], [path_key])
        self.assertNotIn(path_key, result["diff"])

    @pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-08: incomplete rosters can pass without a schema")
    def test_ap08_incomplete_roster_without_schema(self):
        incomplete = {"producer_id": self.expected["producer_id"]}
        result = proportions.check_identity(incomplete, incomplete.copy())
        self.assertEqual(result["status"], "FAIL")

    @pytest.mark.xfail(strict=True, reason="DESIGN_GAP AP-08: equal malformed digests can pass")
    def test_ap08_malformed_digest_equal_on_both_sides(self):
        malformed = {**self.expected, "ocr_binary_sha256": "not-a-sha256"}
        result = proportions.check_identity(malformed, malformed.copy())
        self.assertEqual(result["status"], "FAIL")

    def test_difference_lists_are_sorted(self):
        expected = {"missing_z": "v", "ignored_z": "v", "missing_a": "v"}
        observed = {"extra_z": "v", "ignored_a": "v", "extra_a": "v"}
        result = proportions.check_identity(expected, observed, ignore=("ignored_z", "ignored_a"))
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["missing"], ["missing_a", "missing_z"])
        self.assertEqual(result["extra"], ["extra_a", "extra_z"])
        self.assertEqual(result["ignored"], ["ignored_a", "ignored_z"])


if __name__ == "__main__":
    unittest.main()


def test_exact_pooled_effect_requires_matched_block_rosters():
    rows = [(1, "s", "A", 0, 1, 0), (1, "s", "B", 1, 1, 0),
            (2, "s", "A", 9, 9, 0), (2, "s", "B", 3, 9, 0)]
    assert proportions.exact_effects(rows)["s"]["pooled_difference_ppm"] == -500_000
    for incomplete in (rows[:-1], rows[1:],
                       [*rows[:-1], (2, "s", "B", 0, 0, 9)],
                       [*rows[:2], (2, "s", "A", 0, 0, 9), rows[3]]):
        result = proportions.exact_effects(incomplete)["s"]
        assert result["pooled_difference_ppm"] is None
        assert result["paired_median_ppm"] is None
