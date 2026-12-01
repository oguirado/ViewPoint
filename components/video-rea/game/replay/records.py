# SPDX-License-Identifier: AGPL-3.0-only
"""Project fixture replay products onto the pinned game contracts."""
from factory.re_factory.kernel.profiles import sha256_rea_pin


def rule_records(model, rules, catalog, observations):
    """Validate authored model and mined rules with their existing frame refs."""
    model_ref = {"schema": "rea.game.model/v1", "sha256": sha256_rea_pin(model).sha256}
    result = {"schema": "rea.game.rule_set/v1", "model": model_ref, "rules": rules}
    catalog.validate_closure(result["schema"], result, {**observations, model_ref["sha256"]: model})
    return result


def replay_record(trace, rules, *, scope, unresolved, catalog):
    """Emit an unqualified replay trace while the independent metrics are absent."""
    record = {"schema": "rea.game.replay_trace/v1",
              "rules": {"schema": "rea.game.rule_set/v1", "sha256": sha256_rea_pin(rules).sha256},
              "reset_sha256": trace["reset_sha256"], "actions_sha256": trace["actions_sha256"],
              "state_digests": trace["state_digests"], "status": "incomplete", "metrics": None,
              "coverage": {"status": "partial" if unresolved else "complete",
                           "scope": scope, "unresolved": unresolved}}
    catalog.validate(record["schema"], record)
    return record


def replay_metrics(*, held_out, trajectory, event_errors_ms, rule_outcomes, catalog, distribution=None):
    """Validate measured replay metrics for a single declared evaluation mode.

    Coverage failures and missing events stay in the score's side evidence.
    An incomplete or failed distribution never becomes an exact-mode result.
    """
    count = sum(row["matched"] for row in trajectory["roles"].values())
    path_error = (sum(row["mean_px"] * row["matched"] for row in trajectory["roles"].values()
                      if row["matched"]) / count if count else None)
    if any(type(outcome) is not bool for outcome in rule_outcomes):
        raise ValueError("one boolean outcome per attempted rule required")
    validated_distribution = None
    if distribution is not None:
        if (distribution["status"] != "PASS"
                or [item["arms"] for item in distribution["comparisons"]] != [["A", "B"], ["A", "candidate"]]
                or not all(item["passed"] and item["scores"] for item in distribution["comparisons"])
                or set(distribution["counts"]) != {
                    "A/first", "B/first", "candidate/first", "A/retry", "B/retry", "candidate/retry"}
                or any(not row["attempted"] for row in distribution["counts"].values())):
            raise ValueError("stochastic failure must remain in distribution evidence")
        validated_distribution = {
            "metric": "maximum DKW upper bound",
            "value": max(score["dkw_upper"] for item in distribution["comparisons"] for score in item["scores"]),
            "sample_count": sum(row["attempted"] for row in distribution["counts"].values()),
        }
    result = {"schema": "rea.game.replay_metrics/v1", "held_out": held_out,
              "path_position_error_px": path_error,
              "event_timing_error_ms": sum(event_errors_ms) / len(event_errors_ms) if event_errors_ms else None,
              "rule_agreement": sum(rule_outcomes) / len(rule_outcomes) if rule_outcomes else None,
              "distribution_match": validated_distribution is not None,
              "distribution": validated_distribution,
              "mode": "distribution" if validated_distribution is not None else "exact",
              "derived_from": sorted({row["frame_sha256"] for row in held_out}), "evidence": held_out}
    catalog.validate(result["schema"], result)
    return result
