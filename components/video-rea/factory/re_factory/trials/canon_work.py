# SPDX-License-Identifier: AGPL-3.0-only
"""Read back the canonicalization cases offered in each M-K-CANON attempt."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path

from engine.trials import pairs

from ..kernel.profiles import check_digest_method
from ..measure_contract import contract
from ..measure_contract.seals import read_seal
from ..measure_pilot2.cells import CANON_INPUTS, CELLS, COMPONENT
from . import _require_matched_offered_work
from .seam_work import timing_overlap

CELL = "M-K-CANON"
STAGE = CELLS[CELL].stage
_WORK_SCOPE = ("cell", "question_id", "stage_id", "function_id", "medicion_path", "primary_endpoint",
               "reference_profile", "candidate_profile", "baseline_id", "strata", "stop_policy_sha256")
REFERENCE_PINS = {Path(path).name: digest for path, digest in CANON_INPUTS.items()
                  if Path(path).suffix == ".json"}
SLOT_MANIFEST = "slot_host/adapters/rea/rea.slot.json"
RAW_PIN_CASE = "K1-R-V02"
DUPLICATE_CASE = "K1-S-I01"
STRICT_CONTROLS = {
    DUPLICATE_CASE: (b'{"a":1,"a":2}', b'{"b":{"a":1,"a":2}}'),
    "K1-S-I02": (b"0.5", b"1.0", b"1e2"),
}


def _encoded(value, *, ensure_ascii=False):
    return json.dumps(value, ensure_ascii=ensure_ascii, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()


def _sha(data):
    return sha256(data).hexdigest()


@dataclass(frozen=True)
class CaseIdentity:
    case_id: str
    profile: str
    method: str
    input_bytes: bytes
    claimed_sha256: str | None = None

    def record(self):
        return {"case_id": self.case_id, "profile": self.profile, "method": self.method,
                "input_sha256": _sha(self.input_bytes), "claimed_sha256": self.claimed_sha256}


@dataclass(frozen=True)
class ReferenceCase:
    identity: CaseIdentity
    output_sha256: str | None
    rejection: tuple[str, int] | None = None

    def record(self):
        return {**self.identity.record(), "output_sha256": self.output_sha256,
                "rejection": None if self.rejection is None else list(self.rejection)}


@dataclass(frozen=True)
class CaseObservation:
    """Input bytes seen at the operation and output bytes read back by the witness."""
    identity: CaseIdentity
    output_bytes: bytes | None = None
    output_sha256: str | None = None
    rejection: tuple[str, int] | None = None

    def record(self):
        rejection = self.rejection
        if (self.identity.case_id.startswith(DUPLICATE_CASE + ":")
                and rejection == ("duplicate_json_key", 2)):
            rejection = ("schema_mismatch", 2)
        return {**self.identity.record(),
                "output_sha256": None if self.output_bytes is None else _sha(self.output_bytes),
                "rejection": None if rejection is None else list(rejection)}


@dataclass(frozen=True)
class AttemptObservation:
    """Ordered observations for one registered session and arm."""
    session_id: str
    arm: str
    cases: tuple[CaseObservation, ...]


def output_sha256(observation):
    """Commit a complete observed case sequence to the existing Medicion Finish."""
    return _sha(_encoded([case.record() for case in observation.cases]))


def _read(path, pin):
    if path.is_symlink():
        raise contract.ContractError(f"{path.name}: linked canonicalization input")
    return read_seal(path, pin).data


def reopen_cases(evidence_root):
    """Issue cases from the frozen oracle and input files without calling either arm."""
    directory = evidence_root / "context/RF-K"
    vectors, oracle = (json.loads(_read(directory / name, REFERENCE_PINS[name]))
                       for name in ("VECTORS.json", "REFERENCE_EXPECTED.json"))
    results = {item["id"]: item for item in oracle["vectors"]}
    manifest = CELLS[CELL].fixtures[0]
    anchor, = (Path(name).parents[1] for name in oracle["pin_checks"]
               if name.endswith("/" + manifest))

    @cache
    def read_input(name):
        relative = Path(name).relative_to(anchor)
        path = COMPONENT / relative
        if path.resolve() != path:
            raise contract.ContractError(f"{relative}: noncanonical fixture path")
        return _read(path, oracle["input_sha256"][str(name)])

    def case(name, payload, proof, *, claim=None, rejection=None):
        return ReferenceCase(CaseIdentity(name, proof["profile"], proof["digest_method"],
                                          payload, claim), proof["sha256"], rejection)

    def rea_case(name, payload, digest, method="sha256_rea_pin", **kwargs):
        # The RF-K reference names the byte hash operation, not its REA domain.
        if method == "sha256_file":
            method = "sha256_rea_raw_pin"
        return case(name, payload, {"profile": "R", "digest_method": method, "sha256": digest},
                    **kwargs)

    cases = []
    shared = {item["id"]: item for item in vectors["shared_integer_only_corpus"]}
    for expected in oracle["shared_integer_only_corpus"]:
        key = expected["id"]
        payload = _encoded(shared.pop(key)["value"]) + b"\n"
        for profile in ("s", "r"):
            cases.append(case(f"{profile.upper()}:{key}", payload, expected[profile]))
    if shared:
        raise contract.ContractError("unmatched RF-K shared vectors")

    for name, expected in sorted(oracle["pin_checks"].items()):
        payload = read_input(name)
        label = str(Path(name).relative_to(anchor))
        cases.append(rea_case(label, payload, expected["canonical_sha256"]))
        cases.append(rea_case(label + ":raw", payload, expected["raw_sha256"], "sha256_file"))
        for member, proof in sorted(expected["files"].items()):
            cases.append(rea_case(f"{label}:{member}", read_input(proof["file"]),
                                  proof["expected"], proof["method"]))

    jcs = results["K1-R-V03"]
    cases.append(case(jcs["id"], read_input(anchor / SLOT_MANIFEST), jcs["digest_or_reason"]))
    strict_vectors = {item["id"] for item in vectors["k1_profile_S"]["vectors"]}
    for key, payloads in STRICT_CONTROLS.items():
        expected = results[key]
        if key not in strict_vectors or expected["accepted"] is not False or len(
                expected["observed"]) != len(payloads):
            raise contract.ContractError(f"{key}: strict controls disagree with RF-K")
        for index, (payload, observed) in enumerate(zip(payloads, expected["observed"], strict=True)):
            outcome = (observed["result"]["reason"], observed["result"]["rc"])
            cases.append(case(f"{key}:{index}", payload,
                              {"profile": "S", "digest_method": "sha256_strict", "sha256": None},
                              rejection=outcome))

    contrast = results[RAW_PIN_CASE]
    proof = contrast["observed"]
    extension = str(anchor / CELLS[CELL].fixtures[1])
    source = oracle["pin_checks"][extension]["files"]["provider_slot_manifest.json"]
    payload = read_input(source["file"])
    cases.append(rea_case(f"{RAW_PIN_CASE}:canonical", payload, proof["canonical_sha256"]))
    cases.append(rea_case(RAW_PIN_CASE, payload, None, claim=proof["recorded_pin"],
                          rejection=(contrast["digest_or_reason"], contrast["rc"])))
    if len({row.identity.case_id for row in cases}) != len(cases):
        raise contract.ContractError("duplicate RF-K canonicalization case")
    return tuple(cases)


def bind_work(pilot, assignment, cases):
    """Bind every registered pilot slot to the full ordered case inventory."""
    for case in cases:
        check_digest_method(case.identity.profile, case.identity.method)
    blocks = assignment.record(pairs.ASSIGNMENTS)["blocks"]
    workload = {
        "cell": CELL, "reference_inputs_sha256": REFERENCE_PINS,
        "pilot_assignments_sha256": assignment.digest,
        "cases": [case.identity.record() for case in cases],
    }
    workload_digest = _sha(_encoded(workload))
    oracle = [case.record() for case in cases]
    schedules = Counter(row["arm"] for block in blocks for row in block["attempts"])
    return {
        "workload": workload, "workload_sha256": workload_digest,
        "oracle": oracle, "oracle_sha256": _sha(_encoded({
            "pilot_oracle_sha256": pilot["oracle_sha256"], "workload_sha256": workload_digest,
            "outcomes": oracle,
        })),
        "pilot_scheduled_cases_per_arm": {arm: count * len(cases) for arm, count in schedules.items()},
    }


def requires_work(record):
    identity = ("cell", "question_id", "stage_id", "function_id")
    labels = tuple(record.get(key) for key in identity)
    if {CELL, STAGE}.isdisjoint(labels):
        return False
    if labels != (CELL, CELL, STAGE, STAGE):
        raise contract.ContractError("canonicalization measurement identity mismatch")
    return True


def require_binding(record, pilot, work):
    if record == pilot:
        return
    quality = {**pilot["quality_guard"], "oracle_sha256": work["oracle_sha256"]}
    if (any(record[key] != pilot[key] for key in _WORK_SCOPE)
            or any(record[key] != work[key] for key in ("workload_sha256", "oracle_sha256"))
            or record["quality_guard"] != quality or record["candidate_id"] != pilot["candidate_id"]
            or {tuple(block["offsets_ns"]) for block in record["offered_schedule"]} != {(0,)}
            or (record["mode"] == "pilot" and record["offered_schedule"] != pilot["offered_schedule"])):
        raise contract.ContractError("canonicalization comparison workload binding mismatch")


def _require_aa_binding(record, aa_record):
    if aa_record["mode"] != "aa" or aa_record["evidence_origin"] != "fixture":
        raise contract.ContractError("canonicalization A/A contract required")
    matched = (*_WORK_SCOPE, "workload_sha256", "oracle_sha256", "quality_guard", "environment_sha256",
               "witness_id", "collector_id", "horizon_ns", "arrival_tolerance_ns", "min_coverage_ppm")
    if (any(aa_record[key] != record[key] for key in matched)
            or aa_record["candidate_id"] != record["baseline_id"]
            or {tuple(block["offsets_ns"]) for block in aa_record["offered_schedule"]} != {(0,)}):
        raise contract.ContractError("canonicalization comparison workload binding mismatch")


def _matches(expected, seen):
    if (not isinstance(seen, CaseObservation) or seen.identity != expected.identity
            or type(seen.identity.input_bytes) is not bytes):
        return False
    if expected.rejection is None:
        return (seen.rejection is None and type(seen.output_bytes) is bytes
                and _sha(seen.output_bytes) == seen.output_sha256 == expected.output_sha256)
    return (seen.output_bytes is None and seen.output_sha256 is None
            and isinstance(seen.rejection, tuple) and len(seen.rejection) == 2
            and type(seen.rejection[1]) is int
            and seen.record()["rejection"] == list(expected.rejection))


def audit_attempts(assignments, evidence, observations, cases, oracle_sha256):
    """Verify each attempt before any timing row enters the reducer."""
    blocks = assignments.record(pairs.ASSIGNMENTS)["blocks"]
    schedule = {row["attempt_id"]: (block["session_id"], row["arm"])
                for block in blocks for row in block["attempts"]}
    if evidence is not None and evidence["assignments"] != assignments.digest:
        raise contract.ContractError("canonicalization evidence assignments mismatch")
    observations = {} if observations is None else observations
    if not isinstance(observations, Mapping) or observations.keys() - schedule.keys():
        raise contract.ContractError("canonicalization observations require scheduled attempt IDs")

    finishes = {} if evidence is None else {row["attempt_id"]: row for row in evidence["finishes"]}
    denominators = {arm: {"scheduled": 0, "matched": 0} for arm in pairs.ARMS}
    differences, verified = [], set()
    for attempt_id, (session_id, arm) in schedule.items():
        denominators[arm]["scheduled"] += len(cases)
        event = observations.get(attempt_id)
        finish = finishes.get(attempt_id)
        where = {"attempt_id": attempt_id, "session_id": session_id, "arm": arm}
        if event is None:
            differences.append({**where, "reason": "missing_attempt_observation"})
            continue
        if (not isinstance(event, AttemptObservation) or (event.session_id, event.arm) != (session_id, arm)
                or not isinstance(event.cases, tuple)):
            differences.append({**where, "reason": "attempt_identity_mismatch"})
            continue
        mismatch = next((
            (index, want, seen)
            for index, (want, seen) in enumerate(zip_longest(cases, event.cases))
            if want is None or not _matches(want, seen)
        ), None)
        if mismatch is not None:
            index, want, seen = mismatch
            differences.append({
                **where, "reason": "case_work_mismatch", "case_index": index,
                "expected_case": want.identity.case_id if want else None,
                "observed_case": seen.identity.case_id if isinstance(seen, CaseObservation)
                and isinstance(seen.identity, CaseIdentity) else None,
            })
        elif finish is None or finish["disposition"] != "completed":
            differences.append({**where, "reason": "missing_completed_timing"})
        elif (not finish["oracle_verified"] or finish["oracle_sha256"] != oracle_sha256
              or finish["output_sha256"] != output_sha256(event)):
            differences.append({**where, "reason": "timing_output_binding_mismatch"})
        else:
            denominators[arm]["matched"] += len(cases)
            verified.add(attempt_id)

    audit = {"denominators": denominators, "first_difference": differences[0] if differences else None}
    if evidence is None:
        return audit, None, differences
    # Retain every lifecycle row. A completed attempt without verified work earns no latency.
    checked_finishes = sorted(
        ({**row, "oracle_verified": False}
         if row["disposition"] == "completed" and row["attempt_id"] not in verified else row
         for row in evidence["finishes"]),
        key=lambda row: _encoded(row, ensure_ascii=True),
    )
    checked = pairs.Seal(_encoded({**evidence, "finishes": checked_finishes}, ensure_ascii=True))
    return audit, checked, differences


def _terminal_stop(registration, assignments, evidence):
    if evidence is None:
        return False
    summary = pairs.summarize(registration, assignments, evidence)
    return summary.record(pairs.SUMMARY)["resolution"] == "SAFETY_STOP"


def review(record, trial, *, primary, aa, observations, aa_observations, cleanup_states):
    """Review trial tuples whose evidence bindings were verified by the caller."""
    if record["mode"] not in ("pilot", "decision") or record["evidence_origin"] != "fixture":
        raise contract.ContractError("fixture canonicalization pilot or decision required")
    if aa is None and aa_observations is not None:
        raise contract.ContractError("A/A canonicalization observations require a registered A/A trial")
    registration, assignments, evidence_seal = trial
    if aa is not None:
        aa_record, aa_comparison = aa
        _require_aa_binding(record, aa_record)
        aa_registration, aa_assignments, aa_seal = aa_comparison
        if record["mode"] == "decision":
            _require_matched_offered_work(registration, aa_registration)

    scheduled = sum(len(block["offsets_ns"]) for block in record["offered_schedule"])
    result = {
        "stage_id": STAGE, "cell": CELL, "origin": "fixture", "disposition": "OPEN",
        "promotion": False, "value_id": None, "engine_resolution": None, "summary_sha256": None,
        "aa_summary_sha256": None, "eligible_floor": "AUSENTE — no inventar",
        "denominators": {arm: {"scheduled": scheduled, "verified": 0, "paired": 0} for arm in pairs.ARMS},
        "canon_work": None,
    }
    reasons = []
    if primary is None:
        primary_stopped = _terminal_stop(*trial)
        aa_stopped = aa is not None and _terminal_stop(*aa_comparison)
        if primary_stopped or aa_stopped:
            result["disposition"] = "SAFETY_STOP"
        result["reasons"] = ["missing_canon_reference_work", "missing_matched_aa",
                             "signed_live_baseline_absent"]
        return result

    pilot, work, cases = primary
    require_binding(record, pilot, work)
    evidence = None if evidence_seal is None else evidence_seal.record(pairs.EVIDENCE)
    audit, checked, differences = audit_attempts(
        assignments, evidence, observations, cases, record["oracle_sha256"],
    )
    result["canon_work"] = {"workload_sha256": work["workload_sha256"],
                            "oracle_sha256": work["oracle_sha256"], "trial": audit, "aa": None}
    if evidence is None:
        reasons.append("missing_canon_timing_seal")
    if any(row["reason"] == "missing_attempt_observation" for row in differences):
        reasons.append("missing_canon_attempt_observations")
    quality_loss = any(row["reason"] in ("case_work_mismatch", "attempt_identity_mismatch",
                                        "timing_output_binding_mismatch") for row in differences)
    if quality_loss:
        reasons.append("QUALITY_REGRESSION")

    aa_trial = None
    aa_summary = None
    aa_stopped = False
    leases = _leases(assignments)
    if aa is not None:
        leases |= _leases(aa_assignments)
        aa_evidence = None if aa_seal is None else aa_seal.record(pairs.EVIDENCE)
        overlap = timing_overlap(
            evidence, assignments.record(pairs.ASSIGNMENTS)["blocks"],
            aa_evidence, aa_assignments.record(pairs.ASSIGNMENTS)["blocks"],
        )
        aa_audit, aa_checked, aa_differences = audit_attempts(
            aa_assignments, aa_evidence, aa_observations, cases, aa_record["oracle_sha256"],
        )
        result["canon_work"]["aa"] = aa_audit
        if overlap:
            aa_audit["reused_timing"] = overlap
            reasons.append("reused_canon_aa_timing")
        if aa_differences:
            reasons.append("unverified_canon_aa_work")
        if aa_checked is not None:
            checked_trial = (aa_registration, aa_assignments, aa_checked)
            aa_summary = pairs.summarize(*checked_trial)
            aa_resolution = aa_summary.record(pairs.SUMMARY)["resolution"]
            aa_audit["engine_resolution"] = aa_resolution
            aa_stopped = aa_resolution == "SAFETY_STOP"
            if aa_resolution == "NOISE_FLOOR" and not aa_differences and not overlap:
                aa_trial = checked_trial

    if checked is not None:
        comparison = aa_trial if record["mode"] == "decision" else None
        summary = pairs.summarize(registration, assignments, checked, aa_trial=comparison)
        row = summary.record(pairs.SUMMARY)
        result.update(engine_resolution=row["resolution"], summary_sha256=summary.digest,
                      denominators={arm: {key: counts[key] for key in ("scheduled", "verified", "paired")}
                                    for arm, counts in row["arms"].items()})
        if quality_loss:
            result["disposition"] = "QUALITY_REGRESSION"
        if any(arm["drain_issue"] is not None for block in row["blocks"] for arm in block["arms"]):
            reasons.append("incomplete_recorder_drain")
        if record["mode"] == "decision" and row["noise_floor"] is None:
            aa_trial = None
    if aa_stopped or result["engine_resolution"] == "SAFETY_STOP":
        result["disposition"] = "SAFETY_STOP"
    if aa_trial is None:
        reasons.append("missing_matched_aa")
    else:
        result["aa_summary_sha256"] = aa_summary.digest
    if any(row["verified"] != row["scheduled"] for row in result["denominators"].values()):
        reasons.append("unverified_scheduled_attempts")
    if cleanup_states.keys() != leases or any(state != "confirmed_retired" for state in cleanup_states.values()):
        reasons.append("undrained_lease")
    result["reasons"] = [*reasons, "signed_live_baseline_absent"]
    return result


def _leases(assignments):
    return {(block["session_id"], arm) for block in assignments.record(pairs.ASSIGNMENTS)["blocks"]
            for arm in pairs.ARMS}
