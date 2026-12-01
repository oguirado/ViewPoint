# SPDX-License-Identifier: AGPL-3.0-only
"""Bind the frozen V2 public replay quality report to a fixture trial."""

from hashlib import sha256

from game.qualify.measure import CELLS, _counts, readback_v1
from game.qualify.replay_coverage import PUBLIC_SCHEDULE_SHA256, V1_RECEIPT_SHA256, case_key

from ..kernel import MAX_JSON_BYTES, decode_json, sha256_strict
from ..kernel.profiles import is_sha256
from ..measure_contract.contract import ContractError
from ..measure_pilot2.cells import COMPONENT


VIDEO_CELLS = {
    "M-V-Q4": ("align", "Q-REA-4"),
    "M-V-Q6": ("segment", "Q-REA-6"),
    "M-V-Q7": ("track", "Q-REA-7"),
}
# Projection of the accepted V2 public schedule onto case coordinates and
# occurrence counts, the schedule fields present in the frozen report.
PUBLIC_CASES_SHA256 = "830338b5fa13a15aa868e11904485f5a492f5472b09102d0430a9b0b0aaeff52"
PUBLIC_SOURCE_PINS_SHA256 = "e4bf117088e8642009b94b2336a68dcc414b0a4e3b38b2e3ccee8101b28224ac"
OBSERVATION_COUNTS = {"occurrences", "events", "trajectory_samples", "unresolved"}
ROLE_COUNTS = {"detected", "associated"}


def requires_video_guard(record):
    return (record["cell"] in VIDEO_CELLS
            or (record["stage_id"], record["question_id"]) in VIDEO_CELLS.values())


def require_contract_binding(record, pilot):
    """Retain the public pilot's comparison, strata, work and quality policy."""
    fixed = ("cell", "stage_id", "function_id", "question_id", "medicion_path", "primary_endpoint",
             "reference_profile", "candidate_profile", "baseline_id", "strata", "stop_policy_sha256",
             "workload_sha256")
    candidate = pilot["baseline_id" if record["mode"] == "aa" else "candidate_id"]
    guard = {**pilot["quality_guard"], "oracle_sha256": record["oracle_sha256"]}
    if (any(record[key] != pilot[key] for key in fixed)
            or record["candidate_id"] != candidate or record["quality_guard"] != guard
            or {tuple(block["offsets_ns"]) for block in record["offered_schedule"]} != {(0,)}):
        raise ContractError("video pilot contract binding mismatch")


def video_oracle_sha256(record, report_sha256, pilot):
    """Preregister the V2 report bytes for this decision contract.

    Place the returned pin in both oracle fields of the decision contract and
    its matched A/A before registering their timing evidence. The two oracle
    fields are omitted from the hash so the decision contract can carry it.
    """
    if not is_sha256(report_sha256):
        raise ContractError("V2 replay report SHA-256 required")
    fields = {key: value for key, value in record.items() if key != "oracle_sha256"}
    fields["quality_guard"] = {
        key: value for key, value in record["quality_guard"].items() if key != "oracle_sha256"
    }
    return sha256_strict({
        "pilot_oracle_sha256": pilot["oracle_sha256"],
        "public_schedule_sha256": PUBLIC_SCHEDULE_SHA256,
        "video_report_sha256": report_sha256,
        "decision_contract": fields,
    }).sha256


def _count_is(value, expected):
    return type(value) is int and value == expected


def _check_observation_counts(counts):
    if (type(counts) is not dict or counts.keys() != OBSERVATION_COUNTS | {"roles"}
            or any(type(counts[field]) is not int or counts[field] < 0 for field in OBSERVATION_COUNTS)
            or type(counts["roles"]) is not dict
            or any(type(role) is not dict or role.keys() != ROLE_COUNTS
                   or any(type(value) is not int or value < 0 for value in role.values())
                   for role in counts["roles"].values())):
        raise ContractError("invalid V2 observation counts")


def _case_counts(case):
    scheduled, verified = case["scheduled_occurrences"], case["verified_prefix_occurrences"]
    reference, candidate = case["reference"], case["candidate"]
    _check_observation_counts(reference)
    if candidate is not None:
        _check_observation_counts(candidate)
    if (type(scheduled) is not int or scheduled <= 0 or type(verified) is not int
            or not 0 <= verified <= scheduled or type(case["oracle_verified"]) is not bool
            or type(case["failed_guards"]) is not list or type(case["replay_failures"]) is not dict
            or not _count_is(reference["occurrences"], scheduled)):
        raise ContractError("invalid V2 case coverage counts")
    event_issue = case["first_event_witness_divergence"]
    if (event_issue is not None) != ("event_witness" in case["failed_guards"]):
        raise ContractError("inconsistent V2 event witness guard")
    if event_issue is not None:
        tick = event_issue.get("tick") if type(event_issue) is dict else None
        # Earlier observation or replay failures may have already shortened the prefix.
        # The producer uses the end of the schedule for an unwitnessed extra event.
        if (type(tick) is not int or not verified <= tick <= scheduled
                or event_issue.get("field") != "event_witness" or "occurrence" not in event_issue
                or (event_issue["occurrence"] is None) != (tick == scheduled)):
            raise ContractError("invalid V2 event witness divergence or verified prefix")
    clear = (not case["failed_guards"] and not case["replay_failures"]
             and case["first_replay_divergence"] is None and case["first_observation_divergence"] is None
             and event_issue is None
             and candidate == reference
             and verified == scheduled)
    if case["oracle_verified"] != clear:
        raise ContractError("inconsistent V2 case quality guards")
    return scheduled, verified


def _review_strata(report):
    strata, cases, references = {}, {}, {}
    try:
        for row in report["strata"]:
            family, width, height, _, _ = case_key({**row, "case_id": "stratum", "arm": "stratum"})
            stratum = f"{family}.{width}x{height}"
            if stratum in strata or not row["cases"]:
                raise ContractError("duplicate or empty V2 report stratum")
            strata[stratum] = row
            scheduled = verified = verified_cases = 0
            for case in row["cases"]:
                key = case_key({**case, "family": family, "resolution_px": [width, height]})
                if key in cases:
                    raise ContractError("duplicate V2 case coordinate")
                count, prefix = _case_counts(case)
                cases[key] = count
                references[key] = case["reference"]
                scheduled += count
                verified += prefix
                verified_cases += case["oracle_verified"]
            if any(not _count_is(row[field], count) for field, count in (
                ("scheduled", len(row["cases"])), ("oracle_verified", verified_cases),
                ("scheduled_occurrences", scheduled), ("verified_prefix_occurrences", verified),
            )):
                raise ContractError("V2 stratum coverage disagrees with its cases")
    except (KeyError, TypeError) as exc:
        raise ContractError("invalid V2 replay coverage") from exc
    if sha256_strict([list(key) + [cases[key]] for key in sorted(cases)]).sha256 != PUBLIC_CASES_SHA256:
        raise ContractError("video case schedule mismatch")
    predictions = readback_v1(COMPONENT / "game/scene/fixture_candidate", V1_RECEIPT_SHA256, origin="fixture")
    if references != {case_key(row): _counts(row) for row in predictions}:
        raise ContractError("V2 reference counts mismatch")
    complete = all(row["oracle_verified"] == row["scheduled"] for row in strata.values())
    if report.get("fixture_status") != ("PASS" if complete else "FAIL"):
        raise ContractError("inconsistent V2 replay disposition")
    return strata


def review_video_report(record, raw, pilot):
    """Read a frozen V2 measurement body or the CLI envelope carrying it."""
    if type(raw) is not bytes or len(raw) > MAX_JSON_BYTES:
        raise ContractError("bounded V2 report bytes required")
    report_sha256 = sha256(raw).hexdigest()
    oracle = video_oracle_sha256(record, report_sha256, pilot)
    if oracle != record["oracle_sha256"] or oracle != record["quality_guard"]["oracle_sha256"]:
        raise ContractError("video quality oracle binding mismatch")
    if VIDEO_CELLS.get(record["cell"]) != (record["stage_id"], record["question_id"]):
        raise ContractError("video quality trial scope mismatch")

    report = decode_json(raw, profile="S")
    if isinstance(report, dict) and report.keys() == {"gates", "measurement"}:
        report = report["measurement"]
    if not isinstance(report, dict):
        raise ContractError("pinned V2 replay report required")
    schedule = report.get("public_schedule")
    if (report.get("origin") != "fixture" or report.get("promotion") is not False
            or report.get("replay_required") is not True or report.get("cells") != list(CELLS)
            or report.get("measure_contract") != "AUSENTE" or report.get("calibrated_floor") != "AUSENTE"
            or report.get("performance_disposition") != "OPEN"
            or not isinstance(schedule, dict) or schedule.get("sha256") != PUBLIC_SCHEDULE_SHA256
            or schedule.get("v1_receipt_sha256") != V1_RECEIPT_SHA256
            or sha256_strict(schedule.get("source_pins")).sha256 != PUBLIC_SOURCE_PINS_SHA256):
        raise ContractError("pinned V2 replay report required")
    strata = _review_strata(report)
    if not set(record["strata"]) <= strata.keys():
        raise ContractError("video quality stratum mismatch")
    return {
        "report_sha256": report_sha256,
        "public_schedule_sha256": PUBLIC_SCHEDULE_SHA256,
        "baseline_id": record["baseline_id"],
        "oracle_sha256": oracle,
        "quality_guard": dict(record["quality_guard"]),
        "fixture_status": report["fixture_status"],
        "calibrated_floor": report["calibrated_floor"],
        "strata": [strata[stratum] for stratum in record["strata"]],
    }
