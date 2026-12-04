"""Offline count endpoints over independent scene/reset blocks.

Each row supplies (block_id, stratum, arm, numerator, denominator, excluded).
Denominators are assigned counts. Exclusions are reported separately. Rows for
the same block, stratum and arm are summed before any resampling.
"""

from collections import defaultdict
from collections.abc import Mapping
from fractions import Fraction
import math
import random
from statistics import median


MISSING = "AUSENTE — no inventar"
LOCATION_DEPENDENT_IDENTITY_KEYS = ("ocr_binary_path",)
MIN_DECISION_BLOCKS = 10
MIN_PILOT_BLOCKS = 3
BOOTSTRAP_DRAWS = 4000
PPM = 1_000_000
_TAIL = 0.025
_SUPPORT_ORDER = {"BLOCKED": 0, "PILOT": 1, "DECISION": 2}


def _count(value):
    return type(value) is int and value >= 0


def _group(rows):
    groups = defaultdict(lambda: defaultdict(dict))
    for block_id, stratum, arm, numerator, denominator, excluded in rows:
        if not (type(block_id) is int or isinstance(block_id, str) and block_id):
            raise ValueError("block_id must be an integer or nonempty string")
        if not all(isinstance(label, str) and label for label in (stratum, arm)):
            raise ValueError("stratum and arm must be nonempty strings")
        if not all(map(_count, (numerator, denominator, excluded))) or numerator > denominator:
            raise ValueError("invalid proportion counts")
        blocks = groups[stratum][arm]
        block = blocks.setdefault(block_id, [0, 0, 0])
        block[0] += numerator
        block[1] += denominator
        block[2] += excluded
    return groups


def _block_order(block_id):
    return isinstance(block_id, str), block_id


def _support(defined_blocks, *, defined):
    if not defined:
        return {"status": "BLOCKED", "reason": "undefined_denominator"}
    if defined_blocks < MIN_PILOT_BLOCKS:
        return {"status": "BLOCKED", "reason": "fewer_than_minimum_pilot_blocks"}
    if defined_blocks < MIN_DECISION_BLOCKS:
        return {"status": "PILOT", "reason": "fewer_than_minimum_decision_blocks"}
    return {"status": "DECISION", "reason": "minimum_decision_blocks_met"}


def _summary(by_stratum, cells, seed):
    """Report support and interval availability for the supplied cells."""
    cells = list(cells)
    support = min(
        cells, key=lambda cell: (not cell["defined"], _SUPPORT_ORDER[cell["status"]]),
        default=None,
    )
    return {
        "status": support["status"] if support else "BLOCKED",
        "reason": support["reason"] if support else "no_blocks",
        "seed": seed,
        "resamples": BOOTSTRAP_DRAWS,
        "all_intervals_available": bool(cells) and all(
            cell["ci_95_ppm"] is not None for cell in cells
        ),
        "by_stratum": by_stratum,
    }


def _rate(numerator, denominator):
    return numerator * PPM / denominator if denominator else None


def _rate_exact(numerator, denominator):
    if not denominator:
        return None
    ppm = Fraction(numerator * PPM, denominator)
    return f"{ppm.numerator}/{ppm.denominator}"


def _pooled_rate(blocks):
    numerator, denominator, _ = map(sum, zip(*blocks))
    return _rate(numerator, denominator)


def _pooled_difference(pairs, *, rate=_rate):
    a, b = zip(*pairs)
    a_num, a_den, _ = map(sum, zip(*a))
    b_num, b_den, _ = map(sum, zip(*b))
    return rate(b_num * a_den - a_num * b_den, a_den * b_den)


def _bootstrap(blocks, estimate, seed):
    rng = random.Random(seed)
    values = []
    for _ in range(BOOTSTRAP_DRAWS):
        value = estimate(rng.choices(blocks, k=len(blocks)))
        if value is not None:
            values.append(value)
    if len(values) != BOOTSTRAP_DRAWS:
        return None, len(values)
    values.sort()
    lower_rank = math.ceil(_TAIL * len(values)) - 1
    # Mirror the lower rank so negating all draws reflects the interval exactly.
    return [values[lower_rank], values[-1 - lower_rank]], len(values)


def _binomial_upper_tail(successes, trials, probability):
    """Sum the upper tail for probability <= successes / trials."""
    term = math.exp(
        math.lgamma(trials + 1) - math.lgamma(successes + 1)
        - math.lgamma(trials - successes + 1) + successes * math.log(probability)
        + (trials - successes) * math.log1p(-probability)
    )
    total = term
    odds = probability / (1 - probability)
    for count in range(successes, trials):
        term *= (trials - count) / (count + 1) * odds
        updated = total + term
        if updated == total:
            break
        total = updated
    return total


def _exact_lower(successes, trials):
    if successes == 0:
        return 0.0
    if successes == trials:
        return math.exp(math.log(_TAIL) / trials)
    low, high = 0.0, successes / trials
    for _ in range(64):
        midpoint = (low + high) / 2
        if _binomial_upper_tail(successes, trials, midpoint) < _TAIL:
            low = midpoint
        else:
            high = midpoint
    return (low + high) / 2


def _clopper_pearson(numerator, denominator):
    if numerator == 0:
        return [0.0, -math.expm1(math.log(_TAIL) / denominator) * PPM]
    return [
        _exact_lower(numerator, denominator) * PPM,
        (1 - _exact_lower(denominator - numerator, denominator)) * PPM,
    ]


def reduce_proportions(rows, *, seed=0):
    """Return pooled rates and whole-block intervals by stratum and arm.

    Input block IDs must identify independent units within each stratum/arm.
    Clopper–Pearson is a reference interval for one assigned observation per
    block. It is unavailable when any block in a cell has another cardinality.
    """
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    by_stratum = {}
    for stratum, arms in sorted(_group(rows).items()):
        by_stratum[stratum] = {}
        for arm, blocks in sorted(arms.items()):
            counts = [blocks[block] for block in sorted(blocks, key=_block_order)]
            numerator, denominator, excluded = map(sum, zip(*counts))
            defined = denominator > 0
            defined_blocks = sum(block[1] > 0 for block in counts)
            support = _support(defined_blocks, defined=defined)
            interval, defined_draws, exact = None, 0, None
            if support["status"] != "BLOCKED":
                interval, defined_draws = _bootstrap(counts, _pooled_rate, seed)
                if all(block[1] == 1 for block in counts):
                    exact = _clopper_pearson(numerator, denominator)
            by_stratum[stratum][arm] = {
                **support, "stratum": stratum, "blocks": len(counts), "defined_blocks": defined_blocks,
                "numerator": numerator, "denominator": denominator, "excluded": excluded,
                "defined": defined,
                "rate_ppm": _rate(numerator, denominator),
                "rate_ppm_exact": _rate_exact(numerator, denominator), "ci_95_ppm": interval,
                "defined_draws": defined_draws, "clopper_pearson_95_ppm": exact,
            }
    cells = (cell for arms in by_stratum.values() for cell in arms.values())
    return _summary(by_stratum, cells, seed)


def paired_difference(rows, *, seed=0):
    """Return B minus A in ppm, pairing whole blocks within each stratum.

    Pool counts within each arm before taking the difference in each draw.
    A missing arm blocks the stratum. Arm totals include every recorded block.
    Paired support counts matched blocks with a positive denominator in both arms.
    """
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    by_stratum = {}
    for stratum, arms in sorted(_group(rows).items()):
        if arms.keys() - {"A", "B"}:
            raise ValueError("paired comparison requires arms A and B")
        a, b = arms.get("A", {}), arms.get("B", {})
        matched = sorted(a.keys() & b.keys(), key=_block_order)
        unmatched = sorted(a.keys() ^ b.keys(), key=_block_order)
        pairs = [(a[block], b[block]) for block in matched]
        defined_blocks = sum(a_block[1] > 0 and b_block[1] > 0 for a_block, b_block in pairs)
        point = _pooled_difference(pairs) if pairs and not unmatched else None
        support = _support(defined_blocks, defined=point is not None)
        if unmatched:
            support = {"status": "BLOCKED", "reason": "missing_paired_arm"}
        interval, defined_draws = None, 0
        if support["status"] != "BLOCKED":
            interval, defined_draws = _bootstrap(pairs, _pooled_difference, seed)
        by_stratum[stratum] = {
            **support, "stratum": stratum, "blocks": len(pairs),
            "defined_blocks": defined_blocks, "unmatched_blocks": unmatched,
            "arms": {
                arm: {field: sum(block[index] for block in blocks.values())
                      for index, field in enumerate(("numerator", "denominator", "excluded"))}
                for arm, blocks in (("A", a), ("B", b))
            },
            "by_block": [
                {"block_id": block, "diff_ppm": _pooled_difference([pair]),
                 "diff_ppm_exact": _pooled_difference([pair], rate=_rate_exact)}
                for block, pair in zip(matched, pairs)
            ],
            "defined": point is not None, "diff_ppm": point,
            "diff_ppm_exact": _pooled_difference(pairs, rate=_rate_exact) if point is not None else None,
            "ci_95_ppm": interval,
            "defined_draws": defined_draws,
        }
    return _summary(by_stratum, by_stratum.values(), seed)


def exact_effects(rows):
    """Return separate population-pooled and equal-weight paired estimands."""
    groups = _group(rows)
    if not groups:
        return {}
    output = {}
    for stratum, arms in sorted(groups.items()):
        if arms.keys() - {"A", "B"}:
            raise ValueError("paired comparison requires arms A and B")
        a, b = arms.get("A", {}), arms.get("B", {})
        ids = sorted(a.keys() | b.keys(), key=_block_order)

        def exact_rate(counts):
            numerator = sum(row[0] for row in counts)
            denominator = sum(row[1] for row in counts)
            return Fraction(numerator, denominator) if denominator else None

        arm_rates = {"A": exact_rate(a.values()), "B": exact_rate(b.values())}
        effects = []
        for block in ids:
            left = exact_rate([a[block]]) if block in a else None
            right = exact_rate([b[block]]) if block in b else None
            effects.append(None if left is None or right is None else (right - left) * PPM)
        pooled = None if None in effects else (arm_rates["B"] - arm_rates["A"]) * PPM
        output[stratum] = {
            "pooled_arm_proportions": arm_rates,
            "pooled_difference_ppm": pooled,
            "block_effects_ppm": [dict(block_id=block, effect_ppm=effect)
                                  for block, effect in zip(ids, effects, strict=True)],
            "paired_median_ppm": None if None in effects else median(effects),
        }
    return output


def aa_floor(rows, *, seed=0):
    """Reduce independently reset same-build arms to an absolute A/A bound.

    The caller supplies same-build evidence from the corresponding stratum.
    The floor is the upper endpoint of the image of the signed CI under abs().
    """
    summary = paired_difference(rows, seed=seed)
    for cell in summary["by_stratum"].values():
        bounds = cell["ci_95_ppm"]
        floor = max(map(abs, bounds)) if bounds is not None else None
        cell.update(seed=seed, floor_ppm=floor)
    return summary


def _number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def _decision_bounds(diff_ci, aa_floor, direction):
    if direction not in ("increase", "decrease"):
        raise ValueError("direction must be increase or decrease")
    if diff_ci is not None and not isinstance(diff_ci, Mapping):
        raise ValueError("diff_ci must be a paired stratum cell")
    if any(isinstance(cell, Mapping) and "by_stratum" in cell for cell in (diff_ci, aa_floor)):
        raise ValueError("select a stratum cell from the reducer summary")
    if (diff_ci is not None and isinstance(aa_floor, Mapping)
            and "stratum" in diff_ci and "stratum" in aa_floor
            and diff_ci["stratum"] != aa_floor["stratum"]):
        raise ValueError("comparison and A/A floor strata must match")
    if diff_ci is None:
        return None, None, "undefined_difference_or_interval"
    if diff_ci.get("status") != "DECISION":
        return None, None, "comparison_not_decision_qualified"
    point, interval = diff_ci.get("diff_ppm"), diff_ci.get("ci_95_ppm")
    if diff_ci.get("defined") is False or point is None or interval is None:
        return None, None, "undefined_difference_or_interval"
    if isinstance(aa_floor, Mapping):
        if aa_floor.get("status") != "DECISION":
            return None, None, "aa_floor_not_decision_qualified"
        if aa_floor.get("defined") is False:
            return None, None, "undefined_aa_floor"
        aa_floor = aa_floor.get("floor_ppm")
    if aa_floor is None:
        return None, None, "undefined_aa_floor"
    if not _number(aa_floor) or aa_floor < 0:
        raise ValueError("aa_floor must be finite and nonnegative")
    lower, upper = interval
    if not all(map(_number, (point, lower, upper))) or lower > upper:
        raise ValueError("invalid difference or interval")
    if direction == "decrease":
        lower, upper = -upper, -lower
    return (lower, upper), aa_floor, None


def decide(diff_ci, aa_floor, direction, smallest_useful_gain, *, protected=None):
    """Decide from a paired stratum and a matching A/A cell or qualified ppm floor.

    The conservative endpoint in the beneficial direction must strictly clear
    the floor. Report whether that endpoint meets the advisory gain target,
    or None when qualified bounds are unavailable. All thresholds are in ppm.
    Protected metrics, when supplied, are a list or tuple of mappings with
    diff_ci, aa_floor, direction and max_harm_ppm for each metric. A protected
    interval wholly beyond its harmful floor forces rejection. Missing evidence
    or a possible loss greater than max_harm_ppm prevents adoption.
    """
    if not _number(smallest_useful_gain) or smallest_useful_gain < 0:
        raise ValueError("smallest_useful_gain must be finite and nonnegative")
    bounds, aa_floor, unavailable = _decision_bounds(diff_ci, aa_floor, direction)
    advisory = {"meets_advisory_target": None if bounds is None else bounds[0] >= smallest_useful_gain}
    if protected is not None and not isinstance(protected, (list, tuple)):
        raise ValueError("protected must be a list or tuple of metric mappings")
    protected_hold = None
    for metric in protected or ():
        if not isinstance(metric, Mapping):
            raise ValueError("protected metrics must be mappings")
        tolerance = metric.get("max_harm_ppm")
        if not _number(tolerance) or tolerance < 0:
            raise ValueError("max_harm_ppm must be finite and nonnegative")
        guard, guard_floor, _ = _decision_bounds(
            metric.get("diff_ci"), metric.get("aa_floor"), metric.get("direction"),
        )
        if guard is None:
            protected_hold = protected_hold or "protected_metric_undefined_or_unqualified"
        elif guard[1] < -guard_floor:
            return {"status": "REJECT", "reason": "protected_metric_harm", **advisory}
        elif guard[0] < -tolerance:
            protected_hold = protected_hold or "protected_metric_inconclusive"
    if bounds is None:
        return {"status": "HOLD", "reason": protected_hold or unavailable, **advisory}
    lower, upper = bounds
    if upper < -aa_floor:
        return {"status": "REJECT", "reason": "interval_clears_floor_in_harmful_direction", **advisory}
    if protected_hold:
        return {"status": "HOLD", "reason": protected_hold, **advisory}
    if lower > aa_floor:
        return {"status": "ADOPT", "reason": "interval_clears_floor_in_beneficial_direction", **advisory}
    return {"status": "HOLD", "reason": "interval_does_not_clear_floor", **advisory}


def check_exact(expected, observed):
    """Check unsigned integer counts and identical key sets for accounting only."""
    for counts in (expected, observed):
        if not isinstance(counts, Mapping):
            raise ValueError("exact counts must be mappings")
        if not all(isinstance(key, str) and key and _count(value) for key, value in counts.items()):
            raise ValueError("exact counts require nonempty string keys and nonnegative integers")
    if not expected:
        raise ValueError("expected counts must be nonempty")
    diff = {}
    for key in sorted(expected.keys() | observed.keys()):
        want, got = expected.get(key), observed.get(key)
        delta = got - want if want is not None and got is not None else None
        diff[key] = {"expected": want, "observed": got, "delta": delta, "equal": delta == 0}
    return {
        "status": "PASS" if all(item["equal"] for item in diff.values()) else "FAIL",
        "diff": diff, "claim": "ACCOUNTING_ONLY",
    }


def check_identity(expected, observed, *, ignore=()):
    """Compare roster fields for accounting, allowing local path differences.

    For vqa.measurer-identity/v1, only location-dependent fields may be ignored.
    """
    invalid_ignore = "ignore must be an iterable of nonempty string keys"
    if isinstance(ignore, (str, bytes)):
        raise ValueError(invalid_ignore)
    try:
        ignore_items = tuple(ignore)
    except TypeError as exc:
        raise ValueError(invalid_ignore) from exc
    if not all(type(key) is str and key for key in ignore_items):
        raise ValueError(invalid_ignore)
    ignore_keys = set(ignore_items)

    rosters = []
    valid = True
    for roster in (expected, observed):
        if isinstance(roster, dict):
            fields = {key: value for key, value in roster.items() if type(key) is str}
            valid = valid and bool(roster) and len(fields) == len(roster) and all(
                key and type(value) is str and value for key, value in fields.items()
            )
        else:
            fields = {}
            valid = False
        rosters.append(fields)

    expected_fields, observed_fields = rosters
    ignored = (expected_fields.keys() | observed_fields.keys()) & ignore_keys
    if any(fields.get("schema") == "vqa.measurer-identity/v1" for fields in rosters):
        allowed_ignored = ignored.intersection(LOCATION_DEPENDENT_IDENTITY_KEYS)
        valid = valid and ignored == allowed_ignored
        ignored = allowed_ignored
    expected_keys = expected_fields.keys() - ignored
    observed_keys = observed_fields.keys() - ignored
    missing = sorted(expected_keys - observed_keys)
    extra = sorted(observed_keys - expected_keys)
    diff = {
        key: {"expected": expected_fields.get(key), "observed": observed_fields.get(key)}
        for key in sorted(expected_keys | observed_keys)
    }
    equal = valid and bool(diff) and not missing and not extra and all(
        item["expected"] == item["observed"] for item in diff.values()
    )
    return {
        "status": "PASS" if equal else "FAIL",
        "claim": "ACCOUNTING_ONLY",
        "diff": diff,
        "missing": missing,
        "extra": extra,
        "ignored": sorted(ignored),
    }


def check_conservation(attempted, written, dropped):
    """Check attempted == written + dropped for one process/epoch."""
    if not all(map(_count, (attempted, written, dropped))):
        raise ValueError("conservation counts must be nonnegative integers")
    result = check_exact({"attempted": attempted}, {"attempted": written + dropped})
    return {**result, "attempted": attempted, "written": written, "dropped": dropped}
