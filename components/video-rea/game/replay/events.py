# SPDX-License-Identifier: AGPL-3.0-only
"""Event bracketing, guarded rules and exact periodic occurrence counts."""
from collections import Counter, defaultdict, deque
from fractions import Fraction


def periodic_count(start, end, epoch, period):
    if period <= 0 or end < start:
        raise ValueError("invalid period or event interval")
    return (end - epoch) // period - (start - epoch) // period


def event_brackets(observations):
    """Bracket observed flag changes on (last qualified old PTS, new PTS]."""
    previous = {}
    last_pts = None
    brackets = []
    for pts, entity, kind, flag in observations:
        if not isinstance(pts, Fraction) or (last_pts is not None and pts < last_pts):
            raise ValueError("event observations must carry ordered rational PTS")
        last_pts = pts
        if flag is None:
            continue
        if type(flag) is not bool:
            raise ValueError("observed flag must be boolean or unknown")
        key = entity, kind
        if key in previous:
            old_pts, old_flag = previous[key]
            if flag != old_flag:
                if pts == old_pts:
                    raise ValueError("contradictory transitions at identical PTS")
                brackets.append((old_pts, pts, entity, "lose" if kind == "loss" else kind, flag))
        previous[key] = pts, flag
    return brackets


def mine_rules(rows, minimum_support):
    """Infer unique effects for observed (prestate, action, guard) groups.

    Retain the full counterexample effect inventory for falsified candidates.
    """
    if type(minimum_support) is not int or minimum_support <= 0:
        raise ValueError("positive rule support required")
    groups = defaultdict(Counter)
    for prestate, action, guard, effect in rows:
        if guard is not None and effect is not None:
            groups[prestate, action, guard][effect] += 1
    return {
        key: {"support": sum(effects.values()),
              "effect": next(iter(effects)) if len(effects) == 1 and sum(effects.values()) >= minimum_support else None,
              "counterexamples": dict(effects) if len(effects) > 1 else {}}
        for key, effects in groups.items()
    }


def align_events(brackets, predicted):
    """Match ordered same-kind/entity events, returning all misses and extras."""
    groups = defaultdict(deque)
    for i, (_, _, entity, kind, flag) in enumerate(brackets):
        groups[entity, kind, flag].append(i)
    consumed = set()
    extras = []
    previous = None
    for pts, entity, kind, flag in predicted:
        if not isinstance(pts, Fraction) or (previous is not None and pts < previous):
            raise ValueError("predicted events require ordered rational PTS")
        previous = pts
        indexes = groups[entity, "lose" if kind == "loss" else kind, flag]
        while indexes and brackets[indexes[0]][1] < pts:
            indexes.popleft()
        if indexes and brackets[indexes[0]][0] < pts <= brackets[indexes[0]][1]:
            consumed.add(indexes.popleft())
        else:
            extras.append((pts, entity, kind, flag))
    return {"matched": len(consumed), "misses": [row for i, row in enumerate(brackets) if i not in consumed],
            "extras": extras}
