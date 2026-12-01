# SPDX-License-Identifier: AGPL-3.0-only
"""Infer a fixed-step clock only where independent simulation anchors identify it."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Clock:
    step_ns: int
    max_frame_ns: int
    max_substeps: int

    def __post_init__(self):
        for value in (self.step_ns, self.max_frame_ns, self.max_substeps):
            if type(value) is not int or value <= 0:
                raise ValueError("positive integer clock bounds required")


def infer_clock(pts, time_base, presentation, anchors, candidates):
    """Bind every occurrence to exact PTS and leave presentation effects opaque.

    Anchors are independently observed simulation tick numbers from a witnessed
    reset at the first occurrence. Candidates include the frozen clamp policy.
    Unspent accumulator time carries forward, including after a substep clamp.
    """
    if (len(pts) != len(presentation) or not pts
            or any(type(value) is not int for value in pts)
            or any(a > b for a, b in zip(pts, pts[1:]))):
        raise ValueError("invalid presentation occurrences")
    if not isinstance(time_base, Fraction) or time_base <= 0:
        raise ValueError("positive rational time base required")
    if presentation[0] != "normal" or any(effect not in ("normal", "hit_stop", "shake", "easing")
                                          for effect in presentation):
        raise ValueError("invalid presentation annotation")
    if (anchors.get(0) != 0 or len(set(anchors.values())) < 2
            or any(type(i) is not int or type(tick) is not int or tick < 0
                   or not 0 <= i < len(pts) or presentation[i] not in ("normal", "hit_stop")
                   for i, tick in anchors.items())):
        raise ValueError("independent simulation tick anchors AUSENTE")

    matches = {}
    for candidate in candidates:
        elapsed = Fraction(0)
        tick = 0
        ticks = [tick]
        for old, new, effect in zip(pts, pts[1:], presentation[1:]):
            if effect != "hit_stop":
                elapsed += min((new - old) * time_base * 10**9, candidate.max_frame_ns)
                steps = min(elapsed // candidate.step_ns, candidate.max_substeps)
                tick += steps
                elapsed -= steps * candidate.step_ns
            ticks.append(tick)
        if all(ticks[index] == wanted for index, wanted in anchors.items()):
            matches[candidate] = ticks
    if len(matches) != 1:
        raise ValueError("simulation clock unresolved: ambiguous or contradicted anchors")

    clock, ticks = next(iter(matches.items()))
    return clock, [
        {"pts_ticks": raw, "tick": ticks[index] if effect in ("normal", "hit_stop") else None,
         "status": ("occluded" if effect in ("shake", "easing") else
                    "observed" if index in anchors else "inferred"), "presentation": effect}
        for index, (raw, effect) in enumerate(zip(pts, presentation, strict=True))
    ]
