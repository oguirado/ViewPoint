"""Exact offline feasibility of a frozen signed-effect decision."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from math import comb


_ORDERS = ("AB", "BA")
_DISPOSITIONS = ("ADOPT", "REJECT", "HOLD")


def _named(value):
    return isinstance(value, str) and bool(value.strip())


def _exact(value):
    return type(value) in (int, Fraction)


def _ns(value):
    return type(value) is int and value >= 0


@lru_cache(maxsize=256)
def exact_ranks(n):
    """Return one-based central sign-interval ranks and exact coverage."""
    if not _ns(n):
        raise ValueError("support must be a nonnegative integer")
    total, tail, ranks = 2 ** n, 0, None
    for k in range(1, (n + 1) // 2 + 1):
        tail += comb(n, k - 1)
        if 40 * tail > total:
            break
        ranks = (k, n - k + 1, Fraction(total - 2 * tail, total))
    return ranks


@dataclass(frozen=True)
class Metric:
    name: str
    direction: str
    max_harm: Fraction = Fraction(0)

    def __post_init__(self):
        if (not _named(self.name) or self.direction not in ("increase", "decrease")
                or not _exact(self.max_harm) or self.max_harm < 0):
            raise ValueError("invalid metric")


@dataclass(frozen=True)
class Design:
    """Slots are fixed, in execution order, with one whole reset block or lease per slot."""

    scope: str
    slots: tuple[tuple[str, str], ...]
    primary: Metric
    protected: tuple[Metric, ...]
    order_policy: str
    budget_ns: int
    fixed_charge_ns: int

    def __post_init__(self):
        if (not _named(self.scope) or not isinstance(self.slots, tuple) or not self.slots
                or any(not isinstance(slot, tuple) or len(slot) != 2 or not _named(slot[0])
                       or slot[1] not in _ORDERS for slot in self.slots)
                or not isinstance(self.primary, Metric) or not isinstance(self.protected, tuple)
                or any(not isinstance(metric, Metric) for metric in self.protected)
                or self.order_policy not in ("pooled", "pooled_and_split")
                or not _ns(self.budget_ns) or not _ns(self.fixed_charge_ns)):
            raise ValueError("invalid fixed POWER design")
        names = {metric.name for metric in (self.primary, *self.protected)}
        if len(names) != 1 + len(self.protected):
            raise ValueError("duplicate POWER metric")


@dataclass(frozen=True)
class Block:
    """Joint B−A effects and disjoint matched A/A effects in registered metric order.

    charge_ns covers the whole attempted block, including reset, drain and reopen.
    """

    effects: tuple[Fraction | None, ...]
    aa: tuple[Fraction | None, ...]
    charge_ns: int
    disposition: str = "complete"
    quality_ok: bool | None = None
    resources_ok: bool | None = None

    def __post_init__(self):
        if (not isinstance(self.effects, tuple) or not isinstance(self.aa, tuple)
                or any(value is not None and not _exact(value) for value in (*self.effects, *self.aa))
                or not _ns(self.charge_ns) or self.disposition not in (
                    "complete", "refused", "timeout", "lost", "unresolved")
                or any(value is not None and type(value) is not bool
                       for value in (self.quality_ok, self.resources_ok))):
            raise ValueError("invalid joint POWER block")


@dataclass(frozen=True)
class Pilot:
    """Qualification reference supplied by the pilot custodian for the exact design scope."""

    scope: str
    evidence_root: str
    qualified_cells: frozenset[tuple[str, str]]

    def __post_init__(self):
        if not isinstance(self.qualified_cells, frozenset):
            raise ValueError("pilot qualified cells must be a frozenset")


@dataclass(frozen=True)
class IndependentBlocks:
    """Registered model with independent slots conditional on their stratum and order."""

    laws: tuple[tuple[tuple[str, str], tuple[tuple[Block, Fraction], ...]], ...]


@dataclass(frozen=True)
class JointPaths:
    """Explicit weighted campaign paths, including dependence across slots or orders."""

    paths: tuple[tuple[tuple[Block, ...], Fraction], ...]


@dataclass(frozen=True)
class Assessment:
    stratum: str
    order: str
    metric: str
    support: int
    ranks: tuple[int, int, Fraction] | None
    interval: tuple[Fraction, Fraction] | None
    aa_interval: tuple[Fraction, Fraction] | None
    floor: Fraction | None
    status: str


@dataclass(frozen=True)
class Outcome:
    status: str
    reasons: tuple[str, ...]
    assessments: tuple[Assessment, ...]
    charged_ns: int
    attempted: int
    losses: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Forecast:
    status: str
    evidence_scope: str
    pilot_root: str | None
    assigned: int
    outcomes: tuple[tuple[Outcome, Fraction], ...]
    decisions: tuple[tuple[str, Fraction], ...]
    correctness: tuple[tuple[str, Fraction], ...]
    expected_charge_ns: Fraction | None
    physical_pairs: int = 0
    physical_mde: None = None


def _interval(values, ranks):
    if ranks is None or None in values:
        return None
    ordered = sorted(values)
    return Fraction(ordered[ranks[0] - 1]), Fraction(ordered[ranks[1] - 1])


def _assess(stratum, order, blocks, index, metric):
    ranks = exact_ranks(len(blocks))
    interval = _interval([block.effects[index] for block in blocks], ranks)
    aa = _interval([block.aa[index] for block in blocks], ranks)
    floor = max(map(abs, aa)) if aa is not None else None
    status = "missing_support" if ranks is None else "missing_effect_or_floor"
    if interval is not None and floor is not None:
        lower, upper = interval if metric.direction == "increase" else (-interval[1], -interval[0])
        if index == 0:
            if upper < -floor:
                status = "harm"
            else:
                status = "benefit" if lower > floor else "unresolved"
        elif upper < -max(floor, metric.max_harm):
            status = "harm"
        else:
            status = "protected" if lower >= -metric.max_harm else "possible_harm"
    return Assessment(stratum, order, metric.name, len(blocks), ranks, interval, aa, floor, status)


def _counts(key):
    return tuple(sorted(Counter(block.disposition for _, block in key
                                if block.disposition != "complete").items()))


def _evaluate(design, records, charged):
    blocks = defaultdict(list)
    for cell, block in records:
        blocks[cell].append(block)
    assessments = []
    reasons = []
    harms = []
    if any(block.quality_ok is False or block.resources_ok is False for _, block in records):
        harms.append("quality_or_resource_veto")
    if any(block.quality_ok is None or block.resources_ok is None for _, block in records):
        reasons.append("quality_or_resource_evidence_missing")
    losses = _counts(records)
    if losses:
        reasons.append("assigned_block_loss")

    for stratum in dict.fromkeys(stratum for stratum, _ in design.slots):
        ab, ba = (blocks[(stratum, order)] for order in _ORDERS)
        if not ab or not ba:
            reasons.append(f"{stratum}:reciprocal_order_missing")
        groups = [("pooled", ab + ba)]
        if design.order_policy == "pooled_and_split":
            groups.extend(zip(_ORDERS, (ab, ba)))
        for order, group in groups:
            complete = all(block.disposition == "complete" for block in group)
            for index, metric in enumerate((design.primary, *design.protected)):
                assessment = _assess(stratum, order, group if complete else (), index, metric)
                assessments.append(assessment)
                label = f"{stratum}:{order}:{metric.name}:{assessment.status}"
                if assessment.status == "harm":
                    harms.append(label)
                elif assessment.status not in ("benefit", "protected"):
                    reasons.append(label)
    if harms:
        status = "REJECT"
    elif reasons:
        status = "HOLD"
    else:
        status = "ADOPT"
    return Outcome(status, tuple(harms + reasons), tuple(assessments), charged, len(records), losses)


def _validate_law(law, validate):
    if (not law or any(not _exact(weight) or weight <= 0 for _, weight in law)
            or sum(weight for _, weight in law) != 1):
        raise ValueError("model weights must be positive exact probabilities summing to one")
    for value, _ in law:
        validate(value)


def _budget_outcome(records, charge):
    return Outcome("HOLD", ("budget_exhausted_before_fixed_stop",), (), charge,
                   len(records), _counts(records))


class _StateLimit(Exception):
    pass


def _enumerate(design, model, outcomes, max_states):
    if isinstance(model, JointPaths):
        if len(model.paths) > max_states:
            raise _StateLimit
        for path, weight in model.paths:
            records, charge = [], design.fixed_charge_ns
            for cell, block in zip(design.slots, path):
                if charge > design.budget_ns:
                    break
                charge += block.charge_ns
                records.append((cell, block))
            outcome = (_budget_outcome(records, charge) if charge > design.budget_ns
                       else _evaluate(design, records, charge))
            outcomes[outcome] += weight
        return

    laws = dict(model.laws)
    # Equal multiplicities within a stratum/order have the same complete rule
    # and cost. Preserve execution order until the prefix budget check is done.
    states = {(frozenset(), design.fixed_charge_ns): Fraction(1)}
    for cell in design.slots:
        next_states = defaultdict(Fraction)
        for (members, charge), mass in states.items():
            if charge > design.budget_ns:
                outcomes[_budget_outcome(tuple(Counter(dict(members)).elements()), charge)] += mass
                continue
            counts = dict(members)
            for block, weight in laws[cell]:
                key = (cell, block)
                updated = counts | {key: counts.get(key, 0) + 1}
                state = (frozenset(updated.items()), charge + block.charge_ns)
                next_states[state] += mass * weight
                if len(next_states) + len(outcomes) > max_states:
                    raise _StateLimit
        states = next_states

    for (members, charge), mass in states.items():
        records = tuple(Counter(dict(members)).elements())
        outcome = (_budget_outcome(records, charge) if charge > design.budget_ns
                   else _evaluate(design, records, charge))
        outcomes[outcome] += mass


def compile_power(design: Design, model: IndependentBlocks | JointPaths, *,
                  expected: str, pilot: Pilot | None = None, max_states: int = 100_000) -> Forecast:
    """Enumerate the complete fixed-stop rule with exact model probabilities."""
    if expected not in _DISPOSITIONS or not _ns(max_states) or max_states == 0:
        raise ValueError("expected decision and positive state limit are required")
    cells = set(design.slots)
    width = 1 + len(design.protected)

    def validate_block(block):
        if not isinstance(block, Block) or len(block.effects) != width or len(block.aa) != width:
            raise ValueError("block must cover the registered metric roster")

    if isinstance(model, IndependentBlocks):
        laws = dict(model.laws)
        if len(laws) != len(model.laws) or set(laws) != cells:
            raise ValueError("model must cover the registered order and stratum roster")
        for law in laws.values():
            _validate_law(law, validate_block)
    elif isinstance(model, JointPaths):
        def validate_path(path):
            if not isinstance(path, tuple) or len(path) != len(design.slots):
                raise ValueError("joint path must cover the entire fixed roster")
            for block in path:
                validate_block(block)
        _validate_law(model.paths, validate_path)
    else:
        raise ValueError("unsupported POWER model")

    if pilot is not None and (not isinstance(pilot, Pilot) or pilot.scope != design.scope
                              or pilot.qualified_cells != cells
                              or not isinstance(pilot.evidence_root, str)
                              or len(pilot.evidence_root) != 64
                              or any(c not in "0123456789abcdef" for c in pilot.evidence_root)):
        raise ValueError("pilot must bind every cell to the registered scope and evidence root")
    scope = "synthetic_shift_model" if pilot is None else "pilot_conditioned_model"
    root = pilot.evidence_root if pilot else None
    outcomes = defaultdict(Fraction)
    try:
        _enumerate(design, model, outcomes, max_states)
    except _StateLimit:
        return Forecast("STATE_LIMIT", scope, root, len(design.slots), (), (), (), None)
    probabilities = dict.fromkeys(_DISPOSITIONS, Fraction(0))
    charged = Fraction(0)
    for outcome, weight in outcomes.items():
        probabilities[outcome.status] += weight
        charged += outcome.charged_ns * weight
    wrong = sum(probabilities[status] for status in ("ADOPT", "REJECT") if status != expected)
    unresolved = probabilities["HOLD"] if expected != "HOLD" else Fraction(0)
    correctness = (("correct", probabilities[expected]), ("wrong", wrong),
                   ("unresolved", unresolved))
    ordered = tuple(sorted(outcomes.items(), key=lambda item: repr(item[0])))
    return Forecast("SCENARIO_ONLY" if pilot is None else "MODELLED", scope, root,
                    len(design.slots), ordered, tuple(probabilities.items()), correctness, charged)
