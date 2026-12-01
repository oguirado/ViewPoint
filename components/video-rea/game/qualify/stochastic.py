# SPDX-License-Identifier: AGPL-3.0-only
"""Conservative held-out distribution scoring for independent fixture episodes."""
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, fields
from hashlib import sha256
from itertools import chain, product
from math import exp, isfinite, lgamma, log, log1p, sqrt
from pathlib import Path

from factory.re_factory.kernel.profiles import MAX_JSON_BYTES, decode_json, is_sha256

from .custody import LIVE

ARMS = ("A", "B", "candidate")
CONTEXTS = ("first", "retry")
ENDPOINTS = ("pickup", "win", "walker_x", "firefly_x", "reaction_time", "path_error")
BINARY = {"pickup", "win"}
ASSIGNMENT_SCHEMA = "rea.rf-v.stochastic_assignment/v1"
IDENTITIES = ("session_sha256", "seed_sha256", "reset_sha256")
ASSIGNMENT_COORDINATES = ("arm", "context", "revision", *IDENTITIES)
ASSIGNMENT_FIELDS = (*ASSIGNMENT_COORDINATES, "retry_history_sha256")


@dataclass(frozen=True)
class Design:
    n_per_arm_context: int
    dkw_alpha_each: float
    cp_alpha_family: float
    binary_margin: float
    continuous_margin: float
    cp_margin: float
    joint_power: float
    wall_limit_ns: int


def _valid_design(design):
    return (type(design.n_per_arm_context) is int and design.n_per_arm_context > 0
            and 0 < design.dkw_alpha_each and 0 < design.cp_alpha_family
            and 2 * design.dkw_alpha_each + design.cp_alpha_family <= .05
            and 0 < design.binary_margin <= .15 and 0 < design.continuous_margin <= .25
            and 0 < design.cp_margin <= design.binary_margin
            and .80 <= design.joint_power <= 1
            and type(design.wall_limit_ns) is int and design.wall_limit_ns > 0)


class _MissingAssignment(ValueError):
    pass


def _read_public_json(path, pin=None):
    path = Path(path).absolute()
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("public stochastic input must be a canonical regular file")
    with path.open("rb") as source:
        data = source.read(MAX_JSON_BYTES + 1)
    if pin is not None and sha256(data).hexdigest() != pin:
        raise ValueError("assignment manifest digest mismatch")
    return decode_json(data, profile="R")


def _check_assignment(row, reference_revision, candidate_revision, used):
    arm, context = row["arm"], row["context"]
    revision = candidate_revision if arm == "candidate" else reference_revision
    if arm not in ARMS or context not in CONTEXTS or row["revision"] != revision:
        raise ValueError("wrong stochastic cell or reference substitution")
    history = row["retry_history_sha256"]
    if (context == "retry" and not is_sha256(history)) or (context == "first" and history is not None):
        raise ValueError("retry support differs from the frozen context")
    for name, seen in used.items():
        identity = row[name]
        if not is_sha256(identity) or identity in seen:
            raise ValueError(f"unproven independence or shared {name}")
        seen.add(identity)
    return arm, context


def _require_assignment_fields(row):
    if type(row) is not dict:
        raise ValueError("invalid stochastic episode record")
    if (any(row.get(field) is None for field in ASSIGNMENT_COORDINATES)
            or "retry_history_sha256" not in row
            or (row["context"] == "retry" and row["retry_history_sha256"] is None)):
        raise _MissingAssignment("episode assignment witness AUSENTE")


def _reopen_assignment(path, pin):
    if path is None or pin is None:
        raise _MissingAssignment("independently pinned assignment manifest AUSENTE")
    if not is_sha256(pin):
        raise ValueError("invalid assignment manifest SHA-256 pin")
    manifest = _read_public_json(path, pin)
    if (type(manifest) is not dict or manifest.get("schema") != ASSIGNMENT_SCHEMA
            or manifest.get("origin") != "fixture" or manifest.get("scope") != "public"):
        raise ValueError("public stochastic assignment manifest required")
    if manifest.get("episodes") is None:
        raise _MissingAssignment("scheduled episode assignment witnesses AUSENTE")
    if manifest.keys() != {"schema", "origin", "scope", "episodes", "design",
                           "reference_revision", "candidate_revision"} or type(manifest["episodes"]) is not list:
        raise ValueError("invalid public stochastic assignment manifest")

    raw_design = manifest["design"]
    if (type(raw_design) is not dict or raw_design.keys() != {field.name for field in fields(Design)}
            or any(type(value) not in (int, float) for value in raw_design.values())):
        raise ValueError("invalid stochastic assignment design")
    design = Design(**raw_design)
    reference, candidate = manifest["reference_revision"], manifest["candidate_revision"]
    if not _valid_design(design) or not is_sha256(reference) or not is_sha256(candidate) or reference == candidate:
        raise ValueError("invalid stochastic assignment design or revisions")

    assignments = {}
    counts = Counter()
    used = {name: set() for name in IDENTITIES}
    for row in manifest["episodes"]:
        _require_assignment_fields(row)
        if row.keys() != set(ASSIGNMENT_FIELDS):
            raise ValueError("unexpected field in scheduled assignment")
        counts[_check_assignment(row, reference, candidate, used)] += 1
        assignments[row["session_sha256"]] = row
    if any(count > design.n_per_arm_context for count in counts.values()):
        raise ValueError("excess episodes in assignment manifest")
    if any(counts[cell] < design.n_per_arm_context for cell in product(ARMS, CONTEXTS)):
        raise _MissingAssignment("scheduled episode assignment witnesses AUSENTE")
    return assignments, design, reference, candidate


def _bind_episodes(episodes, assignments):
    if type(episodes) is not list:
        raise ValueError("public stochastic episodes must be an array")
    seen = set()
    for row in episodes:
        _require_assignment_fields(row)
        session = row["session_sha256"]
        if not is_sha256(session) or session not in assignments:
            raise ValueError("unscheduled stochastic episode")
        if session in seen:
            raise ValueError("duplicate stochastic episode")
        expected = assignments[session]
        for field in ASSIGNMENT_FIELDS:
            if row[field] != expected[field]:
                raise ValueError(f"stochastic episode assignment mismatch: {field}")
        if type(row.get("outcomes")) is not dict:
            raise ValueError("stochastic episode outcomes required")
        seen.add(session)
    if len(seen) != len(assignments):
        raise _MissingAssignment("scheduled episode evidence AUSENTE")


def qualify_public_distribution(episodes_path, *, origin, assignment_path, assignment_sha256, elapsed_ns):
    """Score public fixture outcomes against the runner's precommitted raw SHA-256 pin.

    The runner supplies the assignment file and pin independently of the
    episode producer. Each scheduled row binds its coordinates and identities;
    endpoint observations live in the episode file and use null for missingness.
    """
    report = {"origin": origin, "promotion": False, "status": "INCOMPLETE", "comparisons": []}
    if origin != "fixture":
        return {**report, "reason": LIVE}
    try:
        assignments, design, reference, candidate = _reopen_assignment(assignment_path, assignment_sha256)
        report["assignment_manifest_sha256"] = assignment_sha256
        if episodes_path is None or elapsed_ns is None:
            raise _MissingAssignment("public stochastic episodes or elapsed time AUSENTE")
        episodes = _read_public_json(episodes_path)
        _bind_episodes(episodes, assignments)
        score = score_distribution(episodes, design, elapsed_ns=elapsed_ns,
                                   reference_revision=reference, candidate_revision=candidate)
    except FileNotFoundError:
        return {**report, "reason": "public stochastic input AUSENTE"}
    except _MissingAssignment as error:
        return {**report, "reason": str(error)}
    except (OSError, ValueError, OverflowError) as error:
        return {**report, "status": "FAIL", "reason": str(error)}
    return {**report, **score}


def _binomial_cdf(k, n, p):
    if p == 0 or k == n:
        return 1.0
    if p == 1:
        return 0.0
    logs = (lgamma(n + 1) - lgamma(i + 1) - lgamma(n - i + 1)
            + i * log(p) + (n - i) * log1p(-p) for i in range(k + 1))
    return min(1.0, sum(exp(term) for term in logs))


def _upper(k, n, tail):
    if k == n:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(45):
        mid = (lo + hi) / 2
        if _binomial_cdf(k, n, mid) >= tail:
            lo = mid
        else:
            hi = mid
    return hi


def _cp(values, alpha):
    successes = sum(value == 1 for value in values)
    unknowns = values.count(None)
    total = len(values)
    return (max(0.0, 1 - _upper(total - successes, total, alpha / 2)),
            _upper(successes + unknowns, total, alpha / 2))


def _worst_cdf_gap(a, b):
    sorted_a, sorted_b = (sorted(value for value in pool if value is not None) for pool in (a, b))
    na, nb = len(a), len(b)
    ma, mb = na - len(sorted_a), nb - len(sorted_b)
    gap = max(ma / na, mb / nb)
    for cut in sorted(set(chain(sorted_a, sorted_b))):
        xa, xb = bisect_right(sorted_a, cut), bisect_right(sorted_b, cut)
        gap = max(gap, (xa + ma) / na - xb / nb, (xb + mb) / nb - xa / na)
    return gap


def score_distribution(episodes, design, *, elapsed_ns, reference_revision, candidate_revision):
    """Compare A/B before A/candidate, retaining missingness and every cell.

    The independent custodian supplies the frozen design and actual wall
    interval. Public qualification uses qualify_public_distribution to bind
    assignment evidence before this calculation.
    """
    if not _valid_design(design):
        raise ValueError("unqualified stochastic power, margins or resource design")
    if (not is_sha256(reference_revision) or not is_sha256(candidate_revision)
            or reference_revision == candidate_revision
            or type(elapsed_ns) is not int or elapsed_ns <= 0):
        raise ValueError("reference/candidate identities and elapsed time required")
    pools = {(arm, context): [] for arm in ARMS for context in CONTEXTS}
    used = {name: set() for name in IDENTITIES}
    for row in episodes:
        key = _check_assignment(row, reference_revision, candidate_revision, used)
        outcomes = row["outcomes"]
        if set(outcomes) != set(ENDPOINTS):
            raise ValueError("missing frozen endpoint")
        for endpoint, value in outcomes.items():
            if value is not None and (type(value) not in (int, float) or not isfinite(value)
                                       or (endpoint in BINARY and value not in (0, 1))):
                raise ValueError(f"invalid endpoint: {endpoint}")
        pools[key].append(outcomes)

    counts = {f"{arm}/{context}": {"attempted": len(pool), "observed": {
        endpoint: sum(row[endpoint] is not None for row in pool) for endpoint in ENDPOINTS}}
        for (arm, context), pool in pools.items()}
    result = {"origin": "fixture", "promotion": False, "counts": counts,
              "comparisons": [], "status": "INCOMPLETE"}
    n = design.n_per_arm_context
    # Both sample CDFs at every endpoint/context are guarded simultaneously.
    radius = 2 * sqrt(log(4 * len(ENDPOINTS) * len(CONTEXTS) / design.dkw_alpha_each) / (2 * n))
    if (any(len(pool) != n for pool in pools.values()) or elapsed_ns > design.wall_limit_ns
            or radius >= min(design.binary_margin, design.continuous_margin)):
        return result

    cp_alpha = design.cp_alpha_family / (len(BINARY) * len(ARMS) * len(CONTEXTS))
    for arm in ("B", "candidate"):
        comparison = {"arms": ["A", arm], "scores": [], "passed": True}
        for context in CONTEXTS:
            for endpoint in ENDPOINTS:
                a, b = ([row[endpoint] for row in pools[key]] for key in (("A", context), (arm, context)))
                upper = min(1.0, _worst_cdf_gap(a, b) + radius)
                margin = design.binary_margin if endpoint in BINARY else design.continuous_margin
                cp_distance = None
                if endpoint in BINARY:
                    alo, ahi = _cp(a, cp_alpha)
                    blo, bhi = _cp(b, cp_alpha)
                    cp_distance = max(ahi - blo, bhi - alo)
                passed = (any(v is not None for v in a) and any(v is not None for v in b)
                          and upper <= margin and (cp_distance is None or cp_distance <= design.cp_margin))
                comparison["passed"] &= passed
                comparison["scores"].append({"context": context, "endpoint": endpoint,
                                              "dkw_upper": upper, "cp_upper": cp_distance,
                                              "passed": passed})
        result["comparisons"].append(comparison)
        if not comparison["passed"]:
            result["status"] = "FAIL"
            return result
    result["status"] = "PASS"
    return result
