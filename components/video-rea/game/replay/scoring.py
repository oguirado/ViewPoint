# SPDX-License-Identifier: AGPL-3.0-only
"""Score held-out observable trajectories without filling coverage gaps."""
from collections import defaultdict
from fractions import Fraction
from math import ceil, hypot
from statistics import mean, median

from game.fit.physics import Q


def _samples(samples):
    keys = {}
    for row in samples:
        key = row["frame_index"], row["track_id"]
        if key in keys or not isinstance(row["pts"], Fraction):
            raise ValueError("duplicate or inexact trajectory occurrence")
        xy = row["position_q16"]
        if (xy is not None and (len(xy) != 2 or any(type(value) is not int for value in xy))):
            raise ValueError("trajectory must contain Q16.16 coordinates")
        keys[key] = row
    return keys


def score_trajectories(reference, candidate):
    """Measure coverage and errors per role and keep every scheduled pair."""
    refs, offers = _samples(reference), _samples(candidate)
    if not refs:
        raise ValueError("nonempty held-out trajectory required")
    unexpected = sorted(offers.keys() - refs.keys())
    roles = defaultdict(lambda: {"attempted": 0, "eligible": 0, "matched": 0,
                                  "missing": [], "binding_failures": [], "errors": []})
    for key, wanted in refs.items():
        role = roles[wanted["role"]]
        role["attempted"] += 1
        supplied = offers.get(key)
        expected_position = wanted["position_q16"]
        if supplied is not None and any(supplied[field] != wanted[field]
                                        for field in ("role", "pts", "camera_sha256")):
            role["binding_failures"].append(key)
            supplied = None
        if expected_position is None:
            if supplied is not None and supplied["position_q16"] is not None:
                role["binding_failures"].append(key)
            continue
        role["eligible"] += 1
        if supplied is None or supplied["position_q16"] is None:
            role["missing"].append(key)
            continue
        distance = hypot(*(a - b for a, b in zip(expected_position, supplied["position_q16"], strict=True))) / Q
        role["errors"].append(distance)
        role["matched"] += 1
    for role in roles.values():
        errors = sorted(role.pop("errors"))
        role["coverage"] = role["matched"] / role["eligible"] if role["eligible"] else None
        role["mean_px"] = mean(errors) if errors else None
        role["median_px"] = median(errors) if errors else None
        role["p95_px"] = errors[ceil(.95 * len(errors)) - 1] if errors else None
    return {"roles": dict(roles), "unexpected": unexpected}


def score_exact_trajectory_report(report, *, expected_roles, minimum_coverage, median_limit, p95_limit):
    """Apply owner-supplied quality floors to the independently scored output."""
    if (not expected_roles or not 0 < minimum_coverage <= 1
            or not 0 <= median_limit <= p95_limit):
        raise ValueError("explicit nonempty trajectory quality policy required")
    roles = report["roles"]
    if report["unexpected"] or set(expected_roles) != roles.keys():
        return False
    return all(row["coverage"] is not None and row["coverage"] >= minimum_coverage
               and not row["binding_failures"] and row["median_px"] is not None
               and row["median_px"] <= median_limit and row["p95_px"] <= p95_limit
               for row in roles.values())
