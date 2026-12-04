"""Shared capture policy for a replayed, custody-checked trial summary."""

from engine.trials.pairs import BUDGET_METRICS


OVERHEAD_BUDGET_PCT = 3  # [TARGET]
MAIN_SCOPE_NS = 41  # [TARGET]
MAIN_INTERVAL_PCT = 1  # [TARGET]
MAIN_GOODPUT_LOSS_PCT = 2  # [TARGET]


def capture_budget_issues(summary):
    design = summary["design"]
    physical = summary["physical_overhead"]
    metrics = physical["metrics"]
    if (design["reference_profile"] != "off" or design["candidate_profile"] == "off"
            or physical["status"] != "MEASURED" or metrics is None):
        return ("overhead_budget_unresolved_or_exceeded",)

    issues = []
    if physical["budget_resolution"] != "UNDER_TARGET" or any(
        metrics[name]["interval"] is None or metrics[name]["interval"][1] >= OVERHEAD_BUDGET_PCT
        for name in BUDGET_METRICS
    ):
        issues.append("overhead_budget_unresolved_or_exceeded")
    if design["path"] != "observation":
        return tuple(issues)

    for name in ("work_goodput_loss_pct", "full_goodput_loss_pct"):
        interval = metrics[name]["interval"]
        if interval is None or interval[1] > MAIN_GOODPUT_LOSS_PCT:
            issues.append(f"main_goodput_budget_unqualified:{name}")
    interval = metrics["work_wall_pct"]["interval"]
    if interval is None or interval[1] > MAIN_INTERVAL_PCT:
        issues.append("main_interval_share_unqualified")

    for block in summary["blocks"]:
        candidate = next(row for row in block["arms"] if row["arm"] == "B")
        window, drain, work_ns = (candidate[key] for key in ("window", "drain", "work_ns"))
        cpu = window["collector_cpu_ns"] if window else None
        attempts = candidate["attempts"]
        # The canonical audit reconciles preregistered MAIN milestones with
        # the independent scope schedule. A disabled collector offers nothing,
        # so its denominator is the schedule verified by the work witness.
        scope_count = len(attempts)
        if design["candidate_profile"] == "disabled":
            denominator_verified = (
                not summary["custody_issues"] and drain and drain["profile"] == "disabled"
                and drain["disposition"] == "NO_SAMPLED_RECORDS" and drain["offered"] == 0
            )
        elif design.get("main_milestones"):
            denominator_verified = not summary["custody_issues"] and drain and drain["profile"] == "sampled"
        else:
            denominator_verified = drain and drain["offered"] == scope_count
        if (block["order_issue"] or candidate["window_issue"] or candidate["drain_issue"]
                or not denominator_verified or not scope_count
                or any(row["disposition"] != "verified" for row in attempts)):
            issues.append("main_scope_denominator_unverified")
        elif cpu is not None and cpu > MAIN_SCOPE_NS * scope_count:
            issues.append("main_scope_budget_exceeded")
        if cpu is None:
            issues.append("main_scope_cost_missing")
        if cpu is None or work_ns is None or cpu * 100 > MAIN_INTERVAL_PCT * work_ns:
            issues.append("main_interval_share_unqualified")
    return tuple(dict.fromkeys(issues))
