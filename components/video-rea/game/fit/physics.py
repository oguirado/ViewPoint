# SPDX-License-Identifier: AGPL-3.0-only
"""Identify a bounded Q16.16 model from controlled, visible fixture windows."""
from dataclasses import dataclass
from fractions import Fraction

from factory.re_factory.kernel.profiles import is_sha256, sha256_strict

Q = 1 << 16
MIN_Q, MAX_Q = -(1 << 31), (1 << 31) - 1
PARAMETERS = ("gravity", "run_speed", "jump_velocity", "friction")


def saturate(value):
    return min(MAX_Q, max(MIN_Q, value))


@dataclass(frozen=True)
class Sample:
    tick: int
    x: int | None
    y: int | None
    grounded: bool | None
    drive: str
    jump: bool
    status: str


@dataclass(frozen=True)
class Fit:
    parameters: dict
    support: dict
    censored: int

    @property
    def rank(self):
        return len(PARAMETERS) - sum(value is None for value in self.parameters.values())


def fit_dynamics(episodes):
    """Fit an exact discrete model, recording aliases when excitation is absent.

    Samples contain observed Q16.16 coordinates and explicitly witnessed
    controls for the interval ending at each sample. The four disjoint regimes
    are constant driven displacement, initial jump, free fall and coasting.
    Saturated, censored and noncontiguous samples supply no equations.
    """
    if not episodes:
        raise ValueError("fit episodes AUSENTE")
    observations = {name: [] for name in PARAMETERS}
    jump_steps = []
    censored = 0
    for samples in episodes:
        if not samples or any(type(row.tick) is not int or row.tick < 0
                              or row.status not in ("observed", "inferred", "occluded")
                              or row.drive not in ("left", "right", "coast")
                              or type(row.jump) is not bool for row in samples):
            raise ValueError("invalid fit sample")
        if any(a.tick >= b.tick for a, b in zip(samples, samples[1:])):
            raise ValueError("fit ticks must increase")
        speeds = {}
        for a, b in zip(samples, samples[1:]):
            if (b.tick != a.tick + 1 or any(row.status != "observed"
                    or type(row.grounded) is not bool
                    or any(type(v) is not int or not MIN_Q < v < MAX_Q for v in (row.x, row.y))
                    for row in (a, b))):
                censored += 1
                continue
            vx, vy = b.x - a.x, b.y - a.y
            speeds[b.tick] = vx, vy
            previous = speeds.get(a.tick)
            if b.drive != "coast":
                observations["run_speed"].append(vx if b.drive == "right" else -vx)
            elif previous and vx and previous[0] * vx > 0:
                observations["friction"].append(abs(previous[0]) - abs(vx))
            if a.grounded and b.jump and not b.grounded:
                jump_steps.append(vy)
            elif not a.grounded and not b.grounded and not b.jump and previous:
                observations["gravity"].append(vy - previous[1])

    gravity = observations["gravity"]
    if gravity:
        observations["jump_velocity"] = [step - gravity[0] for step in jump_steps]
    parameters = {}
    for name, values in observations.items():
        if len(set(values)) > 1 or any(not MIN_Q < value < MAX_Q for value in values):
            raise ValueError(f"contradicted fixed-step model: {name}")
        parameters[name] = values[0] if values else None
    for name, value in parameters.items():
        if value is not None and (value >= 0 if name == "jump_velocity" else value <= 0):
            raise ValueError(f"invalid fitted direction: {name}")
    return Fit(parameters, {key: len(rows) for key, rows in observations.items()}, censored)


def ruler_bounds(witness, expected_sha256, *, recording_sha256, geometry_epoch):
    """Read a released coplanar metric ruler in the same recording and epoch."""
    if witness is None and expected_sha256 is None:
        return None
    if (type(witness) is not dict or set(witness) != {
            "recording_sha256", "geometry_epoch", "coplanar", "world_um", "projected_q16"}
            or not is_sha256(recording_sha256) or not is_sha256(expected_sha256)
            or type(geometry_epoch) is not int or geometry_epoch < 0
            or sha256_strict(witness).sha256 != expected_sha256 or witness["coplanar"] is not True
            or witness["recording_sha256"] != recording_sha256
            or type(witness["geometry_epoch"]) is not int or witness["geometry_epoch"] != geometry_epoch):
        raise ValueError("unbound or fabricated scale witness")
    length, pixels = witness["world_um"], witness["projected_q16"]
    for interval in (length, pixels):
        if (type(interval) is not list or len(interval) != 2
                or any(type(v) is not int or v <= 0 for v in interval)
                or interval[0] > interval[1]):
            raise ValueError("invalid scale bounds")
    return Fraction(length[0] * Q, pixels[1] * 10**6), Fraction(length[1] * Q, pixels[0] * 10**6)


def score_parameters(estimate, truth, relative_limits, bounds, max_half_width):
    """Score independent planted parameters and intervals, including uncertainty."""
    if (not truth or set(estimate) != set(truth) or set(relative_limits) != set(truth)
            or set(bounds) != set(truth) or not 0 <= max_half_width <= 1):
        raise ValueError("complete parameter scoring policy required")
    failures = []
    for name, target in truth.items():
        lower, upper = bounds[name]
        actual, limit = estimate[name], relative_limits[name]
        if (actual is None or not target or not 0 <= limit <= 1
                or abs(actual - target) > abs(target) * limit
                or not lower <= min(actual, target) <= max(actual, target) <= upper
                or upper - lower > 2 * abs(target) * max_half_width):
            failures.append(name)
    return failures
