# SPDX-License-Identifier: AGPL-3.0-only
"""Bind the frozen V2 public replay quality report to a fixture trial."""

from hashlib import sha256

from game.qualify.measure import CELLS, _counts, readback_v1
from game.qualify.replay_coverage import OCCURRENCE_FIELDS, PUBLIC_SCHEDULE_SHA256, V1_RECEIPT_SHA256, case_key

from ..kernel import MAX_JSON_BYTES, canonical_s, decode_json, sha256_strict
from ..kernel.profiles import is_sha256
from ..measure_contract.contract import ContractError
from ..measure_pilot2.cells import COMPONENT


VIDEO_CELLS = {
    "M-V-Q4": ("align", "Q-REA-4"),
    "M-V-Q6": ("segment", "Q-REA-6"),
    "M-V-Q7": ("track", "Q-REA-7"),
}
# Projection of the accepted V2 public schedule onto case coordinates and occurrence counts.
PUBLIC_CASES_SHA256 = "830338b5fa13a15aa868e11904485f5a492f5472b09102d0430a9b0b0aaeff52"
PUBLIC_SOURCE_PINS_SHA256 = "e4bf117088e8642009b94b2336a68dcc414b0a4e3b38b2e3ccee8101b28224ac"
OBSERVATION_COUNTS = {"occurrences", "events", "trajectory_samples", "unresolved"}
ROLE_COUNTS = {"detected", "associated"}
REPLAY_ARMS = ("reference", "candidate")
REPLAY_GUARDS = {"missing_replay", "replay"}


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


def _divergence_position(issue, positions, append_fields):
    if (type(issue) is not dict or not {"tick", "field", "occurrence"} <= issue.keys()
            or type(issue["tick"]) is not int or issue["tick"] < 0
            or type(issue["field"]) is not str or not issue["field"]):
        raise ContractError("invalid V2 divergence")
    field, occurrence = issue["field"], issue["occurrence"]
    position = None
    if occurrence is None and field in append_fields:
        position = len(positions)
    elif occurrence is not None and field != "unexpected_occurrence":
        position = positions.get(canonical_s(occurrence))
    # The tick indexes the schedule. The full occurrence identifies repeats and carries PTS.
    if position != issue["tick"]:
        raise ContractError("V2 divergence does not bind the pinned occurrence schedule")
    if field in {"missing_replay", "invalid_replay"} and position != 0:
        raise ContractError("V2 missing or invalid replay must bind the first occurrence")
    if field == "missing_occurrence":
        observed = issue.get("observed_occurrence")
        if "observed_occurrence" not in issue or (observed is not None and (
            type(observed) is not dict or type(observed.get("frame_index")) is not int
            or observed["frame_index"] <= occurrence["frame_index"]
        )):
            raise ContractError("inconsistent V2 missing occurrence")
    return position


def _replay_prefix(case, positions, guards):
    failures = case["replay_failures"]
    if type(failures) is not dict or failures.keys() - set(REPLAY_ARMS):
        raise ContractError("invalid V2 replay failures")
    # The producer breaks equal-position ties in reference/candidate order.
    boundaries = {
        arm: _divergence_position(failures[arm], positions, {"unexpected_occurrence", "event_order"})
        for arm in REPLAY_ARMS if arm in failures
    }
    first, expected_guards, prefix = None, set(), len(positions)
    if boundaries:
        arm = min(boundaries, key=boundaries.get)
        first = {**failures[arm], "side": arm}
        prefix = boundaries[arm]
        missing = any(issue["field"] == "missing_replay" for issue in failures.values())
        expected_guards.add("missing_replay" if missing else "replay")
    if guards & REPLAY_GUARDS != expected_guards:
        raise ContractError("inconsistent V2 replay guards")
    if canonical_s(case["first_replay_divergence"]) != canonical_s(first):
        raise ContractError("inconsistent V2 first replay divergence")
    return prefix


def _observation_prefix(case, positions, guards):
    observation = case["first_observation_divergence"]
    event_issue = case["first_event_witness_divergence"]
    if (event_issue is not None) != ("event_witness" in guards):
        raise ContractError("inconsistent V2 event witness guard")
    candidate = case["candidate"]
    if ((observation is not None) != bool(guards)
            or (candidate is None) != ("missing_case" in guards)
            or (not guards and candidate != case["reference"])):
        raise ContractError("inconsistent V2 observation guards")
    if observation is None:
        return len(positions)

    append_fields = {"unexpected_occurrence"}
    if "camera_inventory" in guards:
        append_fields.update(("camera_inventory", "camera_occurrence"))
    if event_issue is not None:
        append_fields.add("event_witness")
    prefix = _divergence_position(observation, positions, append_fields)
    if candidate is None:
        if prefix != 0 or observation["field"] != "missing_case" or event_issue is not None:
            raise ContractError("inconsistent V2 missing observation")
        return prefix
    candidate_count = candidate["occurrences"]
    if prefix > candidate_count:
        raise ContractError("observation prefix exceeds the V2 candidate occurrence count")
    if observation["field"] == "unexpected_occurrence" and candidate_count <= len(positions):
        raise ContractError("V2 appended observation requires additional candidate occurrences")
    if event_issue is not None:
        position = _divergence_position(event_issue, positions, {"event_witness"})
        index = event_issue.get("event_index")
        if (event_issue["field"] != "event_witness" or event_issue["tick"] != position
                or type(index) is not int or not 0 <= index < candidate["events"]
                or (position == len(positions) and index < case["reference"]["events"])
                or case["verified_prefix_occurrences"] > position):
            raise ContractError("invalid V2 event witness divergence or verified prefix")
    if (observation["field"] == "event_witness" or (event_issue is not None and prefix >= position)):
        if canonical_s(observation) != canonical_s(event_issue):
            raise ContractError("inconsistent V2 event witness divergence")
    return prefix


def _case_counts(case, prediction):
    scheduled, verified = case["scheduled_occurrences"], case["verified_prefix_occurrences"]
    reference, candidate = case["reference"], case["candidate"]
    if not _count_is(scheduled, len(prediction["occurrences"])):
        raise ContractError("video case schedule mismatch")
    _check_observation_counts(reference)
    if candidate is not None:
        _check_observation_counts(candidate)
    guards = case["failed_guards"]
    if (scheduled <= 0 or type(verified) is not int or not 0 <= verified <= scheduled
            or type(case["oracle_verified"]) is not bool or type(guards) is not list
            or any(type(guard) is not str or not guard for guard in guards)
            or not _count_is(reference["occurrences"], scheduled)):
        raise ContractError("invalid V2 case coverage counts")
    if reference != _counts(prediction):
        raise ContractError("V2 reference counts mismatch")

    positions = {
        canonical_s({**{field: occurrence[field] for field in OCCURRENCE_FIELDS},
                     "time_base": prediction["time_base"]}): position
        for position, occurrence in enumerate(prediction["occurrences"])
    }
    if len(positions) != scheduled:
        raise ContractError("video case schedule mismatch")
    guards = set(guards)
    prefix = min(_replay_prefix(case, positions, guards),
                 _observation_prefix(case, positions, guards - REPLAY_GUARDS))
    if verified != prefix:
        raise ContractError("V2 verified prefix disagrees with its first divergence")
    if case["oracle_verified"] != (not guards):
        raise ContractError("inconsistent V2 case quality guards")
    return scheduled, prefix


def _review_strata(report):
    predictions = readback_v1(COMPONENT / "game/scene/fixture_candidate", V1_RECEIPT_SHA256, origin="fixture")
    pinned_cases = {case_key(row): row for row in predictions}
    strata, cases = {}, {}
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
                if key not in pinned_cases:
                    raise ContractError("video case schedule mismatch")
                count, prefix = _case_counts(case, pinned_cases[key])
                cases[key] = count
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
