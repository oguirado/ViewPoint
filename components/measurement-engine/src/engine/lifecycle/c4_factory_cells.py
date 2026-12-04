"""Offline Blender delivery and service-lifetime replay over capsule boundaries."""

from hashlib import sha256
import re
from types import MappingProxyType

from engine.lifecycle.stages import Cohort, reconcile


FACTORY_STRATA = MappingProxyType({
    "router-cold-1": "cold",
    "mcp-cold-1": "cold",
    "mcp-warm-1": "reuse",
    "mcp-warm-2": "reuse",
})
FACTORY_CELLS = ("blender_asset_delivery", "blender_worker_lifetime")


def _same_assets(expected, observed):
    for key in ("source_sha256", "geometry_sha256"):
        value = expected.get(key)
        if type(value) is not str or re.fullmatch(r"[a-f0-9]{64}", value) is None or observed.get(key) != value:
            return f"wrong_{key}"
    for key in ("render_profile", "locator", "orientation"):
        if type(expected.get(key)) is not str or not expected[key].strip():
            return {"locator": "stale_publication_locator",
                    "orientation": "inverted_normal_mesh"}.get(key, f"wrong_{key}")
    if observed.get("render_profile") != expected["render_profile"]:
        return "wrong_render_profile"
    if observed.get("locator") != expected["locator"]:
        return "stale_publication_locator"
    asset = observed.get("reopened_bytes")
    if type(asset) is not bytes or sha256(asset).hexdigest() != expected.get("published_sha256"):
        return "stale_publication_locator"
    if observed.get("clean_reimport") is not True:
        return "missing_clean_reimport"
    if observed.get("orientation") != expected["orientation"]:
        return "inverted_normal_mesh"
    for field in ("materials", "textures", "views"):
        names = expected.get(field)
        if (type(names) is not list or any(type(name) is not str or not name.strip() for name in names)
                or observed.get(field) != names or (field == "views" and not names)):
            return "omitted_required_view" if field == "views" else f"wrong_{field}"
    return None


def replay_factory(cell, stratum, assignment, boundaries, *, expected, observed):
    """Use the existing capsule lifecycle and independently read fixture evidence."""
    if cell not in FACTORY_CELLS or stratum not in FACTORY_STRATA:
        raise ValueError("unregistered_factory_cell_or_stratum")
    if assignment.cohort != Cohort("capsule", FACTORY_STRATA[stratum]):
        raise ValueError("wrong_factory_cohort")
    replay = reconcile((assignment,), boundaries)
    attempt = replay.attempts[assignment.attempt_id]
    issues = list(attempt.issues)
    bound = (
        observed.get("attempt_id") == assignment.attempt_id
        and observed.get("producer") == assignment.oracle
        and observed.get("stratum") == stratum
        and observed.get("service_id") == assignment.service_id
        and observed.get("allocation") == assignment.allocation
    )
    if not bound:
        issues.append("unbound_factory_reader")
    elif cell == "blender_asset_delivery":
        issue = _same_assets(expected, observed)
        if issue:
            issues.append(issue)
    elif observed.get("census_complete") is not True or type(observed.get("remaining")) is not list:
        issues.append("missing_worker_census")
    elif observed["remaining"] != []:
        issues.append("held_worker")
    if replay.unassigned:
        issues.append("unassigned_factory_boundary")
    if not attempt.verified_success:
        issues.append("factory_lifecycle_unverified")
    return {"assigned": 1, "verified": int(not issues), "issues": tuple(issues),
            "attempt": attempt, "origin": "fixture"}
