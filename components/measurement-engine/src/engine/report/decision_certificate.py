"""Independently reopen a custodian's decision inputs and verify a submitted value.

The caller obtains spec_id and evidence_id from custody, independently of the
report, and provides a digest-to-original-bytes reader. The spec fixes the
roster, ordered parent roles, analysis method, draw tape and protected metrics.
The evidence manifest binds raw objects to those roles for one run. The report
contains the submitted value and its canonical digest. All new values use JSON
integers or reduced rational strings. The historical Cell 1 reader explicitly
adapts the old float representation at its comparison boundary.
"""

from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import groupby
import json
from math import comb
from random import Random
import re
from statistics import median

from engine.report.claims import validate_claim_rows


SPEC_SCHEMA = "viewpoint.decision-certificate.spec/v1"
EVIDENCE_SCHEMA = "viewpoint.decision-certificate.evidence/v1"
VALUE_SCHEMA = "viewpoint.decision-certificate.value/v1"
OBLIGATIONS = ("parents", "roster", "primary", "floor", "protected", "claims", "decision")
_SCOPE_KEYS = ("stratum", "venue", "route", "build", "observer", "load", "cache", "reset", "workload")
_SLOT_KEYS = ("role", "source", "origin", "clock")
_TERMINALS = ("success", "failure", "timeout", "no_dispatch")
_PPM = 1_000_000
_DIGEST = re.compile(r"[0-9a-f]{64}")
_RATIONAL = re.compile(r"-?(?:0|[1-9][0-9]*)/[1-9][0-9]*")
_METHODS = ("pooled_b_minus_a_ppm", "ratio_b_over_a_minus_one", "median_block_b_minus_a_ppm")
_CELL1_OPERANDS = "874ad693eeff1740f3fc891fee1b0ee8c15829bbce35343c00e08c768e82449e"
_CELL1_REDUCTION = "a1a0828ff4a9cf9b23c79f0f4419b24fa30a34ea7918526669cfa8a7edf190b6"


class _Divergence(ValueError):
    def __init__(self, obligation, expected, observed):
        self.details = {"obligation": obligation, "expected": expected, "observed": observed}


def _require(condition, obligation, expected, observed):
    if not condition:
        raise _Divergence(obligation, expected, observed)


def _same(obligation, expected, observed):
    _require(expected == observed, obligation, expected, observed)


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")


def _digest(value):
    return sha256(_json_bytes(value)).hexdigest()


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key}")
        result[key] = value
    return result


def _refuse_constant(constant):
    raise ValueError(f"invalid JSON constant {constant}")


def _read(read_object, digest, obligation):
    _require(isinstance(digest, str) and _DIGEST.fullmatch(digest),
             obligation, "sha256 object digest", digest)
    try:
        raw = read_object(digest)
    except (OSError, KeyError, ValueError) as error:
        reason = getattr(error, "reason", type(error).__name__)
        raise _Divergence(obligation, digest, f"unavailable: {reason}") from error
    _require(isinstance(raw, bytes), obligation, "original bytes", type(raw).__name__)
    _same(obligation, digest, sha256(raw).hexdigest())
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_json_object,
                           parse_constant=_refuse_constant)
    except (ValueError, RecursionError) as error:
        raise _Divergence(obligation, "valid UTF-8 JSON", type(error).__name__) from error
    return value, len(raw)


def _label(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _sequence(value, obligation):
    _require(isinstance(value, list), obligation, "ordered array", value)
    return value


def _rational(value):
    return f"{value.numerator}/{value.denominator}"


def _fraction(text, obligation):
    _require(isinstance(text, str) and _RATIONAL.fullmatch(text),
             obligation, "reduced rational string", text)
    value = Fraction(text)
    _same(obligation, _rational(value), text)
    return value


def _pairs(roster, raw, slot, seen, resets, role):
    """Account for every assignment, including each non-success terminal."""
    expected = {}
    for row in _sequence(roster, f"roster.{role}.spec"):
        assignment, block, arm, order, reset = (row[key] for key in ("assignment", "block", "arm", "order", "reset"))
        _require(all(map(_label, (assignment, block, reset))) and arm in ("A", "B")
                 and order in ("AB", "BA", "ABBA", "BAAB") and assignment not in expected,
                 f"roster.{role}.spec", "unique assignments and registered paired order", row)
        expected[assignment] = row

    observed = {}
    for row in _sequence(raw, f"roster.{role}"):
        assignment = row["assignment"]
        _require(assignment in expected and assignment not in observed,
                 f"roster.{role}.{assignment}", "one terminal for a registered assignment", row)
        occurrence = row["physical"]
        _require(isinstance(occurrence, list) and len(occurrence) == 3 and all(map(_label, occurrence)),
                 f"roster.{role}.{assignment}.physical", "source, generation and coordinate", occurrence)
        _same(f"roster.{role}.{assignment}.source", slot["source"], occurrence[0])
        physical = tuple(occurrence)
        _require(physical not in seen, f"roster.{role}.{assignment}.physical",
                 "unique physical occurrence", occurrence)
        _same(f"roster.{role}.{assignment}.clock", slot["clock"], row["clock"])
        _same(f"roster.{role}.{assignment}.reset", expected[assignment]["reset"], row["reset"])
        _require(row["terminal"] in _TERMINALS, f"roster.{role}.{assignment}.terminal", _TERMINALS, row)
        seen.add(physical)
        observed[assignment] = row

    blocks = {}
    census = []
    for assignment, planned in expected.items():
        obligation = f"roster.{role}.{assignment}"
        _require(assignment in observed, obligation, "terminal for frozen assignment", None)
        name, reset = planned["block"], planned["reset"]
        if name not in blocks:
            _require(reset not in resets, f"{obligation}.reset", "distinct block reset", reset)
            resets.add(reset)
            blocks[name] = {"order": planned["order"], "reset": reset, "arms": [], "A": [], "B": []}
        block = blocks[name]
        _same(f"{obligation}.reset", block["reset"], reset)
        _same(f"{obligation}.order", block["order"], planned["order"])
        terminal = observed[assignment]["terminal"]
        block["arms"].append(planned["arm"])
        block[planned["arm"]].append(terminal)
        census.append({
            "assignment": assignment, "block": name, "arm": planned["arm"], "order": block["order"],
            "reset": reset, "terminal": terminal, "physical": observed[assignment]["physical"],
            "clock": slot["clock"],
        })
    for name, block in blocks.items():
        order, arms = block["order"], block["arms"]
        # AB and BA allow a batch of assignments in each of their two phases.
        if order in ("AB", "BA"):
            arms = [arm for arm, _ in groupby(arms)]
        _same(f"roster.{role}.{name}.order", order, "".join(arms))
    return blocks, census


def _totals(blocks):
    totals = {}
    for arm in ("A", "B"):
        terminals = Counter(terminal for block in blocks for terminal in block[arm])
        totals[arm] = {"assigned": sum(terminals.values()),
                       **{terminal: terminals[terminal] for terminal in _TERMINALS}}
    return totals


def _point(totals, method, obligation, *, allow_undefined=False):
    a, b = (Fraction(totals[arm]["success"], totals[arm]["assigned"]) for arm in ("A", "B"))
    if method == "ratio_b_over_a_minus_one":
        if a == 0 and allow_undefined:
            return None
        _require(a != 0, obligation, "positive reference rate", 0)
        return b / a - 1
    return _PPM * (b - a)


def _estimate(blocks, design, method, role):
    obligation = f"{role}.design"
    minimum = design["minimum_blocks"]
    _require(type(minimum) is int and minimum > 0, obligation, "positive minimum support", minimum)
    _require(len(blocks) >= minimum, f"{role}.support", minimum, len(blocks))
    names = list(blocks)
    ordered = list(blocks.values())
    totals = _totals(ordered)
    block_totals = [_totals([block]) for block in ordered]
    points = [_point(arms, method, f"{role}.{name}", allow_undefined=True)
              for name, arms in zip(names, block_totals)]
    use_median = method == "median_block_b_minus_a_ppm"
    point = median(points) if use_median else _point(totals, method, role)
    draws = _sequence(design["draws"], f"{role}.draws")
    values = []
    for offset, draw in enumerate(draws):
        _require(isinstance(draw, list) and len(draw) == len(names)
                 and all(type(index) is int and 0 <= index < len(names) for index in draw),
                 f"{role}.draws.{offset}", "whole-block draw with zero-based indices", draw)
        if use_median:
            values.append(median(points[index] for index in draw))
        else:
            values.append(_point(_totals([ordered[index] for index in draw]), method, f"{role}.draws.{offset}"))
    lower, upper = design["ranks"]
    _require(type(lower) is int and type(upper) is int and 1 <= lower <= upper <= len(values),
             f"{role}.ranks", "one-based ranks in the draw distribution", design["ranks"])
    distribution = sorted(values)
    interval = (distribution[lower - 1], distribution[upper - 1])
    return {
        "arms": totals,
        "blocks": [{"block": name, "order": blocks[name]["order"], "arms": arms,
                    "point": _rational(effect) if effect is not None else None}
                   for name, arms, effect in zip(names, block_totals, points)],
        "point": _rational(point), "interval": list(map(_rational, interval)),
        "defined_draws": len(values), "ranks": [lower, upper],
        "draw_digest": _digest({"indices": draws, "points": list(map(_rational, values))}),
    }, interval


def _floor(raw, spec, slot, seen, resets):
    _same("floor.scope", spec["scope"], raw["scope"])
    _same("floor.candidate_build", spec["scope"]["build"], raw["candidate_build"])
    blocks, census = _pairs(spec["aa_roster"], raw["rows"], slot, seen, resets, "floor")
    estimate, interval = _estimate(blocks, spec["aa_design"], spec["method"], "floor")
    treatment = spec["aa_design"].get("resolution")
    resolution = Fraction(0)
    if treatment is not None:
        resolution = _fraction(treatment, "floor.resolution")
        _require(resolution > 0, "floor.resolution", "positive registered resolution", treatment)
    if spec["floor_kind"] == "physical" and interval[0] == interval[1] and treatment is None:
        floor = None
        qualifier = "resolution_limited"
    else:
        floor = max(abs(interval[0]), abs(interval[1]), resolution)
        qualifier = "qualified"
    return {"scope": raw["scope"], "roster": census, "estimate": estimate, "qualification": qualifier,
            "bound": _rational(floor) if floor is not None else None}, floor


def _protected(expected, observed, clock):
    metrics = [row["metric"] for row in _sequence(expected, "protected.spec")]
    _require(len(set(metrics)) == len(metrics) and all(map(_label, metrics)),
             "protected.spec", "unique protected metric IDs", metrics)
    _same("protected.roster", metrics, [row["metric"] for row in _sequence(observed, "protected")])
    checked = []
    for rule, row in zip(expected, observed):
        obligation = f"protected.{rule['metric']}"
        _same(f"{obligation}.fields", ["clock", "interval", "metric", "unit"], sorted(row))
        _same(f"{obligation}.unit", rule["unit"], row["unit"])
        _same(f"{obligation}.clock", clock, row["clock"])
        interval_key = f"{obligation}.interval"
        interval = _sequence(row["interval"], interval_key)
        _same(interval_key, 2, len(interval))
        lower, upper = (_fraction(value, interval_key) for value in interval)
        tolerance = _fraction(rule["tolerance"], obligation)
        harm = rule["harm"]
        _require(lower <= upper and tolerance >= 0 and harm in ("increase", "decrease"),
                 obligation, "ordered bounds, nonnegative tolerance and harm direction", row)
        worst, best = (upper, lower) if harm == "increase" else (-lower, -upper)
        disposition = "veto" if best > tolerance else "uncertain" if worst > tolerance else "clear"
        checked.append({**row, "disposition": disposition})
    return checked


def _decision(interval, floor, direction, protected):
    lower, upper = interval
    if direction == "decrease":
        lower, upper = -upper, -lower
    dispositions = {row["disposition"] for row in protected}
    if "veto" in dispositions:
        return "REJECT", "protected_metric_harm"
    if floor is None:
        return "HOLD", "floor_resolution_limited"
    if upper < -floor:
        return "REJECT", "interval_clears_floor_in_harmful_direction"
    if "uncertain" in dispositions:
        return "HOLD", "protected_metric_uncertain"
    if lower > floor:
        return "ADOPT", "benefit_clears_matched_floor"
    return "HOLD", "interval_does_not_clear_floor"


def _parents(read_object, spec, manifest):
    slots = _sequence(spec["parents"], "parents.spec")
    bindings = _sequence(manifest["parents"], "parents.manifest")
    roles = [slot["role"] for slot in slots]
    _same("parents.spec", ["primary", "floor", "protected", "claims"], roles)
    _same("parents.order", roles, [binding["role"] for binding in bindings])
    objects = {}
    for slot, binding in zip(slots, bindings):
        role = slot["role"]
        obligation = f"parents.{role}"
        for key in _SLOT_KEYS:
            _same(f"{obligation}.{key}", slot[key], binding[key])
        for key in ("source", "clock"):
            _require(_label(slot[key]), f"{obligation}.{key}", "registered identity", slot[key])
        _same(f"{obligation}.origin", spec["origin"], slot["origin"])
        raw, size = _read(read_object, binding["digest"], obligation)
        _require(type(binding["bytes"]) is int and size == binding["bytes"],
                 f"{obligation}.bytes", binding["bytes"], size)
        objects[role] = raw
    _require(len({binding["digest"] for binding in bindings}) == len(bindings),
             "parents.identity", "distinct original parents", bindings)
    return dict(zip(roles, slots)), objects


def _report_matches(expected, observed, obligation="value"):
    if isinstance(expected, dict) and isinstance(observed, dict):
        for key in expected:
            _require(key in observed, f"{obligation}.{key}", expected[key], None)
            _report_matches(expected[key], observed[key], f"{obligation}.{key}")
        _same(f"{obligation}.fields", sorted(expected), sorted(observed))
    elif isinstance(expected, list) and isinstance(observed, list):
        _same(f"{obligation}.length", len(expected), len(observed))
        for index, (left, right) in enumerate(zip(expected, observed)):
            _report_matches(left, right, f"{obligation}.{index}")
    else:
        _require(type(expected) is type(observed) and expected == observed, obligation, expected, observed)


def verify_decision(read_object, *, spec_id, evidence_id, report):
    """Return CERTIFIED or a fail-closed AUSENTE with the first divergence.

    Custody establishes the authenticity of the two supplied digests and the
    source identities, clocks and evidence-origin bindings sealed by them.
    Raw assignments in this schema have one terminal and no replacement retry.
    Protected parents carry observed intervals in the registered units.
    A live spec pins the primary DERIVED claim by primary_claim_id.
    """
    try:
        spec, _ = _read(read_object, spec_id, "spec")
        manifest, _ = _read(read_object, evidence_id, "evidence")
        _same("spec.schema", SPEC_SCHEMA, spec["schema"])
        _same("spec.obligations", list(OBLIGATIONS), spec["obligations"])
        _same("evidence.schema", EVIDENCE_SCHEMA, manifest["schema"])
        _same("evidence.spec_id", spec_id, manifest["spec_id"])
        _require(_label(manifest["run_id"]), "evidence.run_id", "physical run identity", manifest["run_id"])
        _require(spec["origin"] in ("fixture", "replay", "live"), "spec.origin", "registered origin", spec["origin"])
        floor_kind = spec["floor_kind"]
        allowed_floors = ("physical",) if spec["origin"] == "live" else ("physical", "deterministic_fixture")
        _require(floor_kind in allowed_floors, "spec.floor_kind", allowed_floors, floor_kind)
        _require(spec["method"] in _METHODS, "spec.method", _METHODS, spec["method"])
        _require(spec["direction"] in ("increase", "decrease"), "spec.direction", "increase or decrease", spec["direction"])
        scope = spec["scope"]
        _require(set(scope) == set(_SCOPE_KEYS) and all(map(_label, scope.values())),
                 "spec.scope", _SCOPE_KEYS, scope)
        slots, raw = _parents(read_object, spec, manifest)
        _same("roster.scope", scope, raw["primary"]["scope"])
        _same("floor.clock", slots["primary"]["clock"], slots["floor"]["clock"])
        seen, resets = set(), set()
        blocks, census = _pairs(spec["roster"], raw["primary"]["rows"], slots["primary"], seen, resets, "primary")
        primary, interval = _estimate(blocks, spec["design"], spec["method"], "primary")
        floor_result, floor = _floor(raw["floor"], spec, slots["floor"], seen, resets)
        protected = _protected(spec["protected"], raw["protected"], slots["protected"]["clock"])
        claims = _sequence(raw["claims"], "claims")
        _same("claims.roster", spec["claim_ids"], [row["claim_id"] for row in claims])
        bindings = manifest["evidence_origins"]
        _require(isinstance(bindings, dict), "claims.bindings", "object keyed by evidence reference", bindings)
        for row in claims:
            if row["type"] != "TARGET":
                _same(f"claims.{row['claim_id']}.origin", spec["origin"], row["origin"])
        if spec["origin"] == "live":
            claim_id = spec.get("primary_claim_id")
            _require(_label(claim_id) and any(
                row["claim_id"] == claim_id and row["type"] == "DERIVED" for row in claims
            ), "claims.primary", "registered primary live DERIVED claim", claim_id)
        try:
            validate_claim_rows(claims, evidence_origins=bindings)
        except ValueError as error:
            raise _Divergence("claims.provenance", "bound claim provenance", str(error)) from error
        verdict, reason = _decision(interval, floor, spec["direction"], protected)
        value = {
            "schema": VALUE_SCHEMA, "spec_id": spec_id, "run_id": manifest["run_id"],
            "analysis_id": _digest({"spec_id": spec_id, "evidence_id": evidence_id}),
            "estimand": {"method": spec["method"], "direction": spec["direction"]},
            "roster": census, "primary": primary, "floor": floor_result, "protected": protected,
            "claims": claims, "verdict": verdict, "reason": reason,
        }
        _report_matches(value, report["value"])
        value_id = _digest(value)
        _same("value_id", value_id, report["value_id"])
    except _Divergence as error:
        return _withdraw(error.details)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError, ArithmeticError) as error:
        return _withdraw({"obligation": "schema", "expected": "well-formed certificate inputs",
                          "observed": str(error)})
    return {"status": "CERTIFIED", "result": {"value": value, "value_id": value_id}}


def _withdraw(details):
    return {"status": "AUSENTE", "reason": "replay_mismatch", "result": None,
            "first_divergence": details}


def _order_interval(values):
    ordered = sorted(values)
    count = len(ordered)
    eligible = []
    tail = 0
    for rank in range(1, (count + 1) // 2 + 1):
        tail += comb(count, rank - 1)
        if Fraction(tail, 2 ** count) > Fraction(1, 40):
            break
        eligible.append((rank, tail))
    if not eligible:
        return None
    rank, tail = eligible[-1]
    return {
        "median": _rational(median(ordered)),
        "interval": list(map(_rational, (ordered[rank - 1], ordered[-rank]))),
        "ranks": [rank, count + 1 - rank],
        "coverage": _rational(1 - Fraction(2 * tail, 2 ** count)),
    }


def verify_recovered_cell1(operands, reduction):
    """Check the pinned historical Cell 1 originals and return both exact intervals."""
    read = {_CELL1_OPERANDS: operands, _CELL1_REDUCTION: reduction}.__getitem__
    try:
        raw, _ = _read(read, _CELL1_OPERANDS, "cell1.operands")
        report, _ = _read(read, _CELL1_REDUCTION, "cell1.reduction")
        stratum = "cell1.success"
        blocks = {}
        for row in raw["rows"]:
            blocks.setdefault(row["block_id"], {})[row["arm"]] = (
                row["numerator"], row["denominator"], row["excluded"],
            )

        def aggregate(sample):
            return {arm: dict(zip(("numerator", "denominator", "excluded"),
                                  map(sum, zip(*(block[arm] for block in sample)))))
                    for arm in ("A", "B")}

        def difference(arms):
            return _PPM * (Fraction(arms["B"]["numerator"], arms["B"]["denominator"])
                           - Fraction(arms["A"]["numerator"], arms["A"]["denominator"]))

        ordered = list(blocks.values())
        arms = aggregate(ordered)
        point = difference(arms)
        points = {block_id: difference(aggregate([block])) for block_id, block in blocks.items()}
        seed, draw_count = 1202, 4000
        rng = Random(seed)
        draws = sorted(difference(aggregate(rng.choices(ordered, k=len(ordered)))) for _ in range(draw_count))
        indices = (99, 3900)
        interval = [draws[index] for index in indices]
        count = len(ordered)
        _require(count >= 10, "cell1.support", "at least 10 complete blocks", count)
        summary = {"status": "DECISION", "reason": "minimum_decision_blocks_met"}
        _report_matches({
            **summary, "resamples": draw_count, "seed": seed, "all_intervals_available": True,
            "by_stratum": {stratum: {
                **summary, "stratum": stratum, "defined": True, "arms": arms,
                "blocks": count, "defined_blocks": count, "defined_draws": len(draws),
                "unmatched_blocks": [], "diff_ppm": float(point), "ci_95_ppm": list(map(float, interval)),
                "by_block": [{"block_id": name, "diff_ppm": float(effect)} for name, effect in points.items()],
            }},
        }, report, "cell1.reduction")
        exact = _order_interval(points.values())
        return {"status": "CERTIFIED", "result": {
            "operand_sha256": _CELL1_OPERANDS, "reduction_sha256": _CELL1_REDUCTION,
            "arms": arms, "point_ppm": _rational(point),
            "blocks": [{"block_id": name, "point_ppm": _rational(effect)} for name, effect in points.items()],
            "bootstrap": {"interval_ppm": list(map(_rational, interval)), "defined_draws": len(draws),
                          "indices": list(indices), "status": summary["status"]},
            "order_statistic": {"median_ppm": exact["median"], "interval_ppm": exact["interval"],
                                "ranks": exact["ranks"], "coverage": exact["coverage"]},
        }}
    except _Divergence as error:
        return _withdraw(error.details)


def reopen_cell6_exact(read_object, *, operands_id, orders, scenario, metric, order_policy):
    """Audit the independent rank interval of P3's exported process summaries.

    The caller supplies the custodian's original operand digest and full order
    schedule. This audit leaves floor qualification and raw frame provenance
    to their own evidence. A split order requires every order's interval.
    """
    try:
        operands, _ = _read(read_object, operands_id, "cell6.operands")
        _same("cell6.schema", "medicion.dual.cell6-operands/v1", operands["schema"])
        _require(scenario in ("scroll", "clean_static"), "cell6.scenario", "registered P3 scenario", scenario)
        _require(metric in ("median_service_time_ns", "verified_outer_p95_ns"),
                 "cell6.metric", "registered P3 service-time metric", metric)
        _require(order_policy in ("pooled", "split"), "cell6.order_policy", "pooled or split", order_policy)
        _require(len(orders) == 22 and tuple(orders[-2:]) == ("ABBA", "ABBA")
                 and all({orders[index], orders[index + 1]} == {"ABBA", "BAAB"} for index in range(0, 20, 2)),
                 "cell6.schedule", "twenty reciprocal orders and two ABBA plants", orders)
        rows = _sequence(operands["rows"], "cell6.roster")
        _same("cell6.roster", list(range(1, 23)), [row["block"] for row in rows])
        blocks, excluded, planted = {}, {}, {}
        for index, (row, order) in enumerate(zip(rows, orders), 1):
            obligation = f"cell6.block.{index}"
            _require(type(row["block"]) is int and row["planted"] is (index > 20),
                     obligation, "registered block and cohort", row)
            _same(f"{obligation}.order", order, row["order"])
            positions = _sequence(row["positions"], f"{obligation}.positions")
            _report_matches([{"position": pos, "arm": arm} for pos, arm in enumerate(order, 1)],
                            [{key: entry[key] for key in ("position", "arm")} for entry in positions],
                            f"{obligation}.positions")
            status = row["status"]
            if status == "EXCLUDED":
                _require(_label(row.get("reason")) and all(pos["scenarios"] is None for pos in positions),
                         f"{obligation}.excluded", "reason and no included measurements", row)
                excluded[index] = row["reason"]
                continue
            _same(f"{obligation}.status", "INCLUDED", status)
            totals = Counter()
            for entry in positions:
                reading = entry["scenarios"][scenario][metric]
                _require(type(reading) is int and reading >= 0,
                         f"{obligation}.reading", "nonnegative integer ns", reading)
                totals[entry["arm"]] += reading
            difference = Fraction(totals["B"] - totals["A"], 2)
            (planted if index > 20 else blocks)[index] = difference

        if order_policy == "pooled":
            intervals = {"pooled": _order_interval(blocks.values())}
        else:
            intervals = {order: _order_interval(value for block, value in blocks.items() if orders[block - 1] == order)
                         for order in ("ABBA", "BAAB")}
        return {
            "status": "REOPENED", "result": {
                "operands_id": operands_id, "scenario": scenario, "metric": metric, "order_policy": order_policy,
                "blocks": [{"block": block, "difference_ns": _rational(value)} for block, value in blocks.items()],
                "planted": [{"block": block, "difference_ns": _rational(value)} for block, value in planted.items()],
                "excluded": [{"block": block, "reason": reason} for block, reason in excluded.items()],
                "intervals": intervals, "defined": all(interval is not None for interval in intervals.values()),
            },
        }
    except _Divergence as error:
        return _withdraw(error.details)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as error:
        return _withdraw({"obligation": "cell6.schema", "expected": "well-formed P3 operands", "observed": str(error)})
