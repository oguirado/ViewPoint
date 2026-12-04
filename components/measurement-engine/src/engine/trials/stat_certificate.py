"""Exact STAT reductions over independently supplied assignment and capture inventories."""

from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import ceil, comb
from statistics import median

from engine.trials.proportions import BOOTSTRAP_DRAWS, exact_effects


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _uint(value):
    return type(value) is int and value >= 0


def _identity(value):
    return type(value) is str and bool(value.strip())


def canonical_bytes(value):
    """Encode exact Stage A values, retaining all array order."""
    def project(item):
        if isinstance(item, Fraction):
            if item.denominator == 1:
                return item.numerator
            return {"numerator": item.numerator, "denominator": item.denominator}
        if item is None or type(item) in (str, bool, int):
            return item
        if isinstance(item, (list, tuple)):
            return [project(element) for element in item]
        if isinstance(item, dict) and all(type(key) is str for key in item):
            return {key: project(element) for key, element in item.items()}
        raise ValueError("non_exact_canonical_value")

    return json.dumps(project(value), sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def assigned_rank(timely, assigned, probability, *, common_censoring):
    """Reduce (occurrence ID, latency ns) rows with an inclusive common horizon."""
    timely = list(timely)
    _require(_uint(assigned) and len(timely) <= assigned and
             type(probability) in (Fraction, int) and 0 < probability <= 1
             and all(_identity(identity) and _uint(ns) for identity, ns in timely)
             and len({identity for identity, _ in timely}) == len(timely),
             "invalid_assigned_rank_operands")
    rank = ceil(probability * assigned) if assigned else None
    result = {"rank": rank, "assigned": assigned, "timely": len(timely),
              "value_ns": None, "occurrence_id": None}
    if rank is None:
        return {**result, "reason": "zero_assigned"}
    if not common_censoring and len(timely) < assigned:
        return {**result, "reason": "arbitrary_missingness"}
    if rank > len(timely):
        return {**result, "reason": "rank_in_unobserved_tail"}
    identity, ns = sorted(timely, key=lambda row: (row[1], row[0].encode("utf-8")))[rank - 1]
    return {**result, "value_ns": ns, "occurrence_id": identity, "reason": None}


def median_rank_interval(effects):
    """Return exact symmetric median ranks conditional on independent sign trials."""
    values = sorted(effects)
    n = len(values)
    tail = 0
    best = {"ranks": None, "interval": None, "coverage": None}
    for rank in range(1, (n + 1) // 2 + 1):
        tail += comb(n, rank - 1)
        if 40 * tail > 2**n:
            break
        best = {"ranks": [rank, n - rank + 1],
                "interval": [values[rank - 1], values[n - rank]],
                "coverage": 1 - Fraction(2 * tail, 2**n)}
    return best


def exchange_interval(strata, draws):
    """Replay the registered zero-based draw vector over whole paired blocks.

    Strata are ordered lists of block effects. Each draw stores a list of
    indices per stratum in that order. An undefined block effect is None.
    """
    _require(not isinstance(strata, (str, bytes)), "invalid_block_effect")
    strata = tuple(strata)
    _require(not any(isinstance(effects, (str, bytes)) for effects in strata), "invalid_block_effect")
    strata = tuple(tuple(effects) for effects in strata)
    _require(strata and all(strata), "empty_draw_stratum")
    _require(all(item is None or type(item) in (int, Fraction)
                 for effects in strata for item in effects), "invalid_block_effect")
    draws = list(draws)
    problems, estimates = [], []
    for index, vector in enumerate(draws):
        if (type(vector) not in (tuple, list) or len(vector) != len(strata) or any(
            type(indices) not in (tuple, list) or len(indices) != len(effects)
            or any(not _uint(i) or i >= len(effects) for i in indices)
            for effects, indices in zip(strata, vector)
        )):
            problems.append({"draw": index, "reason": "invalid_draw_membership"})
            continue
        selected = [effects[i] for effects, indices in zip(strata, vector) for i in indices]
        if None in selected:
            problems.append({"draw": index, "reason": "undefined_block_effect"})
        else:
            estimates.append(median(map(Fraction, selected)))
    if len(draws) < BOOTSTRAP_DRAWS:
        problems.extend({"draw": i, "reason": "missing_draw"}
                        for i in range(len(draws), BOOTSTRAP_DRAWS))
    elif len(draws) > BOOTSTRAP_DRAWS:
        problems.extend({"draw": i, "reason": "unexpected_draw"}
                        for i in range(BOOTSTRAP_DRAWS, len(draws)))
    ordered = sorted(estimates)
    return {"draws": draws, "draw_issues": problems, "interval": None if problems else
            [ordered[ceil(q * BOOTSTRAP_DRAWS) - 1] for q in (Fraction(1, 40), Fraction(39, 40))]}


def certify(blocks, assignments, observations, *, replication_unit, horizon_ns, clock,
            independent_leases=()):
    """Reconcile external block/slot authority with native occurrences.

    Block authority carries order, lease, stratum and the independently
    witnessed clean initial and intervening resets (in arm-run order). Slot
    authority carries the scheduled offer. Observations bind a raw coordinate,
    immutable physical ID, clock and state. Unresolved slots are explicit.
    The caller reopens the independent authority and raw roots before reduction.
    """
    blocks, assignments, observations = tuple(blocks), tuple(assignments), tuple(observations)
    _require(replication_unit in {"reset_block", "lease"} and _uint(horizon_ns) and horizon_ns > 0
             and type(clock) in (tuple, list) and len(clock) == 3 and clock[0] == "CLOCK_MONOTONIC"
             and all(map(_identity, clock)),
             "invalid_stat_registration")
    _require(all(_identity(row.get(key)) for row in blocks for key in ("block_id", "lease_id", "stratum")),
             "invalid_stat_block_identity")
    by_block = {row["block_id"]: row for row in blocks}
    _require(all(_identity(row.get("occurrence_id")) for group in (assignments, observations) for row in group),
             "invalid_occurrence_identity")
    by_occurrence = {row["occurrence_id"]: row for row in assignments}
    observed = {row["occurrence_id"]: row for row in observations}
    _require(blocks and assignments and len(by_block) == len(blocks)
             and len(by_occurrence) == len(assignments) and len(observed) == len(observations)
             and by_occurrence.keys() == observed.keys(), "assigned_occurrence_inventory_mismatch")
    leases = {row["lease_id"] for row in blocks}
    independent_leases = tuple(independent_leases)
    _require(all(map(_identity, independent_leases)) and len(leases) == len(independent_leases)
             and leases == set(independent_leases)
             and (replication_unit == "lease" or len(leases) == len(blocks)), "unproved_lease_independence")
    resets = set()
    for block in blocks:
        order = block["order"]
        _require(order in {"AB", "BA", "ABBA", "BAAB"}, "invalid_block_order")
        proofs = block["resets"]
        _require(len(proofs) == len(order), "unproved_lease_reset")
        for arm, proof in zip(order, proofs):
            witness = proof["witness_id"]
            _require(_identity(witness) and witness not in resets and _uint(proof.get("completed_ns")) and proof["arm"] == arm and
                     proof["clean"] is True, "unproved_lease_reset")
            resets.add(witness)

    coordinates, physical, slots = set(), set(), set()
    slots_by_position = defaultdict(set)
    offers = defaultdict(list)
    terminal_bounds = defaultdict(list)
    rows = []
    for assignment in assignments:
        identity = assignment["occurrence_id"]
        row = observed[identity]
        block = by_block.get(assignment["block_id"])
        position = assignment["position"]
        scheduled = assignment["scheduled_ns"]
        slot = assignment["block_id"], position, assignment["slot"]
        _require(block and _uint(position) and position < len(block["order"])
                 and block["order"][position] == assignment["arm"] and _uint(scheduled)
                 and _uint(assignment["slot"]) and slot not in slots, "invalid_assigned_slot")
        slots.add(slot)
        slots_by_position[block["block_id"], position].add(assignment["slot"])
        offers[block["block_id"], position].append(scheduled)
        status = row["status"]
        _require(status in {"verified", "late", "failed", "refused", "timeout", "unresolved"},
                 "invalid_occurrence_status")
        latency = None
        end = row.get("verified_ns")
        expired = status == "timeout" and row.get("raw_coordinate") is None
        if status == "unresolved" or expired:
            _require(all(row.get(key) is None for key in ("raw_coordinate", "physical_id", "verified_ns")),
                     "unresolved_occurrence_has_terminal")
        else:
            _require(_uint(end) and end >= scheduled, "invalid_verification_time")
            if status == "timeout":
                _require(end >= scheduled + horizon_ns, "verification_deadline_mismatch")
            coordinate, native = row.get("raw_coordinate"), row.get("physical_id")
            _require(type(coordinate) in (tuple, list) and len(coordinate) == 3
                     and _identity(coordinate[0]) and _uint(coordinate[1]) and _identity(coordinate[2])
                     and type(native) in (tuple, list) and len(native) == 3
                     and _identity(native[0]) and native[0] == clock[1] and _identity(native[1])
                     and _uint(native[2]), "invalid_physical_capture_identity")
            coordinate, native = tuple(coordinate), tuple(native)
            _require(coordinate not in coordinates and native not in physical,
                     "duplicate_physical_capture")
            coordinates.add(coordinate)
            physical.add(native)
            observed_clock = row.get("clock")
            _require(type(observed_clock) in (tuple, list) and all(map(_identity, observed_clock))
                     and tuple(observed_clock) == tuple(clock), "incomparable_capture_clock")
            if status in {"verified", "late"}:
                _require((end <= scheduled + horizon_ns) == (status == "verified"),
                         "verification_deadline_mismatch")
                if status == "verified":
                    latency = end - scheduled
        terminal_bounds[block["block_id"], position].append(
            end if end is not None else scheduled + horizon_ns,
        )
        rows.append({**assignment, "lease_id": block["lease_id"], "stratum": block["stratum"],
                     "order": block["order"], "status": status, "latency_ns": latency,
                     "raw_coordinate": row.get("raw_coordinate"), "physical_id": row.get("physical_id")})
    lease_spans = defaultdict(list)
    for block in blocks:
        block_id = block["block_id"]
        positions = [offers[block_id, position] for position in range(len(block["order"]))]
        rosters = [slots_by_position[block_id, position] for position in range(len(positions))]
        _require(all(positions) and all(roster == rosters[0] for roster in rosters)
                 and all(max(left) < min(right) for left, right in zip(positions, positions[1:])),
                 "incomplete_or_misordered_pair_roster")
        for position, reset in enumerate(block["resets"]):
            previous = terminal_bounds[block_id, position - 1]
            _require(reset["completed_ns"] <= min(positions[position])
                     and (not previous or max(previous) <= reset["completed_ns"]), "unproved_lease_reset")
        lease_spans[block["lease_id"]].append((
            min(positions[0]), max(terminal_bounds[block_id, len(positions) - 1]),
            block["resets"][0]["completed_ns"],
        ))
    for spans in lease_spans.values():
        spans.sort()
        for (_, prior_end, _), (offer, _, reset) in zip(spans, spans[1:]):
            _require(prior_end < offer and prior_end <= reset, "unproved_lease_reset")
    unit_ids = list(dict.fromkeys(row["block_id"] if replication_unit == "reset_block"
                                else row["lease_id"] for row in blocks))
    return {"replication_unit": replication_unit, "unit_ids": unit_ids, "clock": list(clock),
            "horizon_ns": horizon_ns, "blocks": blocks, "rows": rows,
            "support": [{"stratum": stratum, "order": order, "arm": arm, "outcome": status,
                         "assigned": count} for (stratum, order, arm, status), count in sorted(Counter(
                             (row["stratum"], row["order"], row["arm"], row["status"]) for row in rows
                         ).items())],
            "coverage_assumption": "independent registered units and a common inclusive censoring horizon"}


def reduce_certificate(certificate):
    """Reduce only the reconciled roster; unresolved slots count as assigned."""
    groups = defaultdict(list)
    counts = []
    unit_key = "lease_id" if certificate["replication_unit"] == "lease" else "block_id"
    for row in certificate["rows"]:
        unit = row[unit_key]
        groups[unit, row["stratum"], row["arm"]].append(row)
        counts.append((unit, row["stratum"], row["arm"], int(row["status"] == "verified"), 1, 0))
    ranks = []
    for (unit, stratum, arm), rows in groups.items():
        timely = [(row["occurrence_id"], row["latency_ns"]) for row in rows
                  if row["latency_ns"] is not None]
        common = all(row["status"] in {"verified", "late", "timeout"} for row in rows)
        ranks.append({"unit_id": unit, "stratum": stratum, "arm": arm, **{
            name: assigned_rank(timely, len(rows), probability, common_censoring=common)
            for name, probability in (("p50", Fraction(1, 2)), ("p95", Fraction(19, 20)))
        }})
    effects = exact_effects(counts)
    unit_order = {unit: index for index, unit in enumerate(certificate["unit_ids"])}
    for result in effects.values():
        result["block_effects_ppm"].sort(key=lambda row: unit_order[row["block_id"]])
        values = [row["effect_ppm"] for row in result["block_effects_ppm"]]
        result["paired_rank_interval"] = median_rank_interval(values if None not in values else [])
    return {"ranks": ranks, "proportions": effects}
