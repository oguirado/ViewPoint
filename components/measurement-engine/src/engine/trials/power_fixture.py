"""Small rational POWER scenario and independent ordered enumeration."""

from collections import defaultdict
from fractions import Fraction
from itertools import product
from math import prod

from engine.trials.power_calibration import Block, Design, IndependentBlocks, Metric


AB = ("fixture", "AB")
BA = ("fixture", "BA")
FLOOR = Fraction(1, 20)
BENEFIT = Fraction(1, 10)


def qualified_block(effects, aa, charge_ns, disposition="complete"):
    return Block(effects, aa, charge_ns, disposition, quality_ok=True, resources_ok=True)


def small_design():
    return Design("qualified-fixture-scope", (AB, BA) * 3, Metric("benefit", "increase"),
                  (Metric("decode", "decrease"),), "pooled", 40, 4)


def small_law():
    aa = (FLOOR, Fraction(0))
    return (
        (qualified_block((BENEFIT, 0), aa, 3), Fraction(1, 2)),
        (qualified_block((BENEFIT, 10), aa, 4), Fraction(1, 4)),
        (qualified_block((FLOOR, 0), aa, 5), Fraction(1, 8)),
        (qualified_block((-BENEFIT, 0), aa, 6), Fraction(1, 8)),
    )


def small_model():
    return IndependentBlocks(((AB, small_law()), (BA, small_law())))


def ordered_oracle():
    """Enumerate ordered paths directly using the hand-derived six-block extremes."""
    law = small_law()
    outcomes = defaultdict(Fraction)
    for path in product(range(len(law)), repeat=6):
        primary = [law[index][0].effects[0] for index in path]
        stage = [law[index][0].effects[1] for index in path]
        primary_interval = min(primary), max(primary)
        stage_interval = min(stage), max(stage)
        if stage_interval[0] > 0 or primary_interval[1] < -FLOOR:
            status = "REJECT"
        elif stage_interval[1] == 0 and primary_interval[0] > FLOOR:
            status = "ADOPT"
        else:
            status = "HOLD"
        charge = 4 + sum(law[index][0].charge_ns for index in path)
        key = status, primary_interval, stage_interval, charge, 6, ()
        outcomes[key] += prod(law[index][1] for index in path)
    return dict(outcomes)
