"""Read-only RF-M replay of accepted REA fixture measurements."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from engine.trials import pairs

from .. import measure_pilot, measure_pilot2
from ..kernel import Digest
from ..measure_contract import contract
from ..measure_contract.seals import read_seal, verify_evidence_binding
from ..measure_pilot2.cells import EVIDENCE, Q1OPT_DISPOSITION
from ..playbox.replay import LIVE_GATES, MCAP_CELLS
from . import capsule_work, video_guard


ABSENT = "AUSENTE — no inventar"
MIN_SCALE_PLAYBOXES = 4  # [TARGET] RF-M
MCAP2_SHA256 = "18334cdb89f02757637d2fe42d9e513a5ed9b352218a775b7e8a82cf135470a8"
Q1OPT_VALUE_ID = "q1opt:sha256:f62662bed39eb3d75d4dbd6940096d1a581e9b6f3bce5d051abd2038767be592"
COMPONENT = Path(__file__).resolve().parents[3]


def _read_pinned(path, digest):
    if not path.is_file() or path.is_symlink():
        raise contract.ContractError(f"missing regular fixture file: {path}")
    return read_seal(path, digest).data


def _reopen_pilot(slot, directory, digest):
    receipt_path = directory / "receipt.json"
    receipt = json.loads(_read_pinned(receipt_path, digest))
    if (receipt["slot"] != slot or receipt["schema"] != "re.measure-pilot-seal/v1"
            or receipt["status"] != "OK" or receipt["rc"] != 0):
        raise contract.ContractError(f"invalid pilot receipt: {slot}")
    refs = {entry["path"]: entry for entry in receipt["receipts"]}
    expected = {f"{cell}.{name}.json" for cell in receipt["cells"]
                for name in ("contract", "preregistration", "assignments")}
    if (directory.is_symlink() or refs.keys() != expected or len(refs) != len(receipt["receipts"])
            or {child.name for child in directory.iterdir()} != expected | {"receipt.json"}):
        raise contract.ContractError(f"seal_inventory_mismatch: {slot}")

    cells, records = {}, {}
    for cell, metadata in sorted(receipt["cells"].items()):
        if (metadata["origin"] != "fixture" or metadata["run_status"] != "queued"
                or metadata["promotion"] is not False):
            raise contract.ContractError(f"queued fixture required: {cell}")
        contract_name = f"{cell}.contract.json"
        pin = metadata["measure_contract_ref"]
        data = _read_pinned(directory / contract_name, pin)
        record = json.loads(data)
        if (record["cell"] != cell or record["evidence_origin"] != "fixture"
                or record["mode"] != "pilot" or contract.contract_bytes(record) != data):
            raise contract.ContractError(f"contract binding mismatch: {cell}")
        records[cell] = record
        registration, assignments = contract.register(record)
        for name, schema, expected_bytes, expected_digest in (
            (contract_name, contract.SCHEMA, data, Digest("S", "sha256_strict", pin)),
            (f"{cell}.preregistration.json", pairs.PREREGISTRATION, registration.data,
             Digest("M", "sha256_file", registration.digest)),
            (f"{cell}.assignments.json", pairs.ASSIGNMENTS, assignments.data,
             Digest("M", "sha256_file", assignments.digest)),
        ):
            if (refs[name] != {"path": name, "schema": schema, **expected_digest.as_record()}
                    or _read_pinned(directory / name, expected_digest.sha256) != expected_bytes):
                raise contract.ContractError(f"seal binding mismatch: {name}")
        cells[cell] = {
            "stage_id": record["stage_id"],
            "disposition": "OPEN",
            "origin": "fixture",
            "mode": "pilot",
            "run_status": "queued",
            "value_id": None,
            "promotion": False,
            "reasons": ["fixture_trial_queued", "missing_matched_aa"],
            "pilot": slot,
            "contract_sha256": pin,
            "preregistration_sha256": registration.digest,
            "assignments_sha256": assignments.digest,
        }
    return receipt, cells, records


def _reopen_canon(prior, disposition_path, owner_directory):
    source = json.loads(_read_pinned(disposition_path, prior["sha256"]))
    if (source["question_id"] != "M-K-CANON" or source["origin"] != "fixture"
            or source["promotion"] is not False or source["result"] != "open"
            or source["floor_interval"] is not None or source["eligible_floor"] != ABSENT):
        raise contract.ContractError("M-K-CANON disposition binding mismatch")
    phases = {}
    for phase in ("aa", "pilot"):
        source_phase = source[phase]
        digests = source_phase["receipt_digests"]
        seals = [pairs.Seal(_read_pinned(owner_directory / "raw" / phase / f"{name}.json",
                                         digests[name]))
                 for name in ("summary", "registration", "assignments", "evidence")]
        summary = pairs.replay(*seals)
        if (summary["origin"] != "fixture" or summary["design"]["mode"] != phase
                or summary["design"]["reference_profile"] != source_phase["capture_profile"]
                or summary["resolution"] != source_phase["engine_resolution"]):
            raise contract.ContractError(f"M-K-CANON {phase} summary binding mismatch")
        phases[phase] = {"resolution": summary["resolution"], "receipt_digests": digests}
    return {
        "disposition_sha256": prior["sha256"],
        "fixture_aa": phases["aa"],
        "fixture_pilot": phases["pilot"],
        "capture_profile": source["aa"]["capture_profile"],
        "eligible_floor": ABSENT,
        "native_disposition": prior["status"],
        "native_collector": source["reason"],
    }


def _reopen_q1opt(prior, directory):
    source = json.loads(_read_pinned(directory / "DISPOSITION.json", prior["sha256"]))
    value_id = source.pop("value_id")
    if (value_id != Q1OPT_VALUE_ID or value_id != prior["value_id"]
            or source["disposition"] != prior["fixture_status"]
            or source["native_disposition"] != prior["status"]):
        raise contract.ContractError("M-SEAM-Q1OPT disposition binding mismatch")
    evidence = json.loads((directory / "raw" / "analysis.json").read_bytes())
    # Recompute the historical producer's ID without executing its scripts.
    encoded = json.dumps({"decision": source, "evidence": evidence}, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode()
    if value_id != f"q1opt:sha256:{sha256(encoded).hexdigest()}":
        raise contract.ContractError("M-SEAM-Q1OPT value_id mismatch")
    for name, digest in evidence["file_sha256"].items():
        member = directory / name
        if member.resolve() != member or not member.is_relative_to(directory / "raw"):
            raise contract.ContractError(f"M-SEAM-Q1OPT member escapes evidence: {name}")
        _read_pinned(member, digest)
    return {
        "value_id": value_id,
        "disposition_sha256": prior["sha256"],
        "fixture_disposition": source["disposition"],
        "native_disposition": source["native_disposition"],
        "native_collector": source["native_collector"],
    }


def refusal(request):
    """Return the scoped refusal before consulting any evidence or admission service."""
    live_gates = {
        "physical_readiness": ABSENT,
        "signed_live_baseline": ABSENT,
        "accepted_live_stage": ABSENT,
        "live_integrate_decision": ABSENT,
    }
    result = {"request": request, "disposition": "OPEN", "promotion": False,
              "live_gates": live_gates}
    if request == "live":
        result["reasons"] = ["fixture_only", "LIVE_EXECUTION_PARKED"]
        result["live_gates"].update({gate: ABSENT for gate in LIVE_GATES})
        result["firecracker_n1_product"] = "HOLD"
    elif request == "scale":
        result.update(reasons=["insufficient_concurrent_admitted_playboxes"],
                      minimum_concurrent_admitted_playboxes=MIN_SCALE_PLAYBOXES,
                      threshold_provenance="[TARGET]", concurrent_admitted_playboxes=ABSENT)
    else:
        raise ValueError(f"unsupported request: {request}")
    return result


def replay(*, evidence_root=Path(EVIDENCE), medicion_results=Path(Q1OPT_DISPOSITION).parents[1]):
    """Reopen each accepted fixture cell from its pinned contract and evidence."""
    from . import canon_work, seam_work

    mcap_pin = measure_pilot2.MCAP_RECEIPT_SHA256
    mcap, cells, records = _reopen_pilot("MCAP", measure_pilot.SEALED, mcap_pin)
    mcap2, additional, additional_records = _reopen_pilot("MCAP2", measure_pilot2.SEALED, MCAP2_SHA256)
    if (cells.keys() & additional.keys()
            or mcap2["accepted_mcap_receipt"] != {
                "path": str(measure_pilot.SEALED.relative_to(COMPONENT) / "receipt.json"),
                "sha256": mcap_pin,
            }):
        raise contract.ContractError("MCAP2 parent binding mismatch")
    cells.update(additional)
    public_video, video_cells, _ = _reopen_public_video_pilots()
    cells.update(video_cells)

    canon, q1opt = cells["M-K-CANON"], cells["M-SEAM-Q1OPT"]
    canon["historical"] = _reopen_canon(
        mcap2["cells"]["M-K-CANON"]["prior_evidence"],
        evidence_root / "measure/canon/DISPOSITION.json", medicion_results / "canon",
    )
    q1opt["historical"] = _reopen_q1opt(
        mcap2["cells"]["M-SEAM-Q1OPT"]["prior_evidence"], (medicion_results / "q1opt").resolve(),
    )
    for cell in (canon, q1opt):
        cell["reasons"].append(cell["historical"]["native_collector"])
    try:
        canon["canon_work"] = _bind_canon_work(additional_records[canon_work.CELL], canon, evidence_root)[0]
    except FileNotFoundError:
        canon["canon_work"] = None
        canon["reasons"].append("missing_canon_reference_work")
    canon["reasons"].extend(("missing_canon_attempt_observations", "signed_live_baseline_absent"))
    for name in ("Q-TORO-1", "Q-TORO-3", "Q-TORO-6"):
        cells[name]["reasons"].append("D-TORO-STANDBY-NO-CONNECTION")

    bank = seam_work.reopen_bank(evidence_root / "seam")
    for cell in sorted(seam_work.CELLS):
        cells[cell]["seam_work"] = _bind_seam_work(additional_records[cell], cells[cell], bank)
        cells[cell]["reasons"].extend(("missing_seam_attempt_observations", "signed_live_baseline_absent"))

    targets = {target: capsule_work.reopen_target(target) for target in capsule_work.RECEIPTS}
    for cell in MCAP_CELLS:
        cells[cell]["capsule_work"] = {
            target: capsule_work.bind_work(mcap, records[cell], *source)
            for target, source in targets.items()
        }
        cells[cell]["reasons"].append("missing_capsule_timing_seal")

    return {
        "origin": "fixture",
        "promotion": False,
        "pilot_receipts": {
            "MCAP": {"schema": mcap["schema"], "sha256": mcap_pin,
                     "path": str(measure_pilot.SEALED.relative_to(COMPONENT) / "receipt.json")},
            "MCAP2": {"schema": mcap2["schema"], "sha256": MCAP2_SHA256,
                      "path": str(measure_pilot2.SEALED.relative_to(COMPONENT) / "receipt.json")},
            measure_pilot2.PUBLIC_VIDEO_SLOT: {
                "schema": public_video["schema"], "sha256": measure_pilot2.PUBLIC_VIDEO_RECEIPT_SHA256,
                "path": str(measure_pilot2.PUBLIC_VIDEO_SEALED.relative_to(COMPONENT) / "receipt.json"),
            },
        },
        "cells": cells,
        "live": refusal("live"),
        "scale": refusal("scale"),
    }


def _capsule_comparison(cell, target):
    if cell not in MCAP_CELLS:
        raise contract.ContractError(f"unknown capsule measurement cell: {cell}")
    mcap, _, records = _reopen_pilot("MCAP", measure_pilot.SEALED, measure_pilot2.MCAP_RECEIPT_SHA256)
    pilot = records[cell]
    return pilot, capsule_work.bind_work(mcap, pilot, *capsule_work.reopen_target(target))


def reopen_capsule_work(cell, target):
    """Return the independently replayed workload and oracle pins for preregistration."""
    _, work = _capsule_comparison(cell, target)
    return work


def _bind_canon_work(pilot, metadata, evidence_root):
    from . import canon_work

    path = measure_pilot2.SEALED / f"{canon_work.CELL}.assignments.json"
    assignments = pairs.Seal(_read_pinned(path, metadata["assignments_sha256"]))
    cases = canon_work.reopen_cases(Path(evidence_root))
    return canon_work.bind_work(pilot, assignments, cases), cases


def _canon_comparison(evidence_root):
    from . import canon_work

    _, cells, records = _reopen_pilot("MCAP2", measure_pilot2.SEALED, MCAP2_SHA256)
    pilot = records[canon_work.CELL]
    work, cases = _bind_canon_work(pilot, cells[canon_work.CELL], evidence_root)
    return pilot, work, cases


def reopen_canon_work(*, evidence_root=Path(EVIDENCE)):
    """Return the frozen M-K-CANON workload and oracle for fixture registration."""
    return _canon_comparison(evidence_root)[1]


def _bind_seam_work(pilot, metadata, bank):
    from . import seam_work

    path = measure_pilot2.SEALED / f"{pilot['cell']}.assignments.json"
    assignments = pairs.Seal(_read_pinned(path, metadata["assignments_sha256"]))
    return seam_work.bind_work(pilot, assignments, bank)


def _seam_comparison(cell, evidence_root):
    from . import seam_work

    if cell not in seam_work.CELLS:
        raise contract.ContractError(f"unknown seam measurement cell: {cell}")
    _, cells, records = _reopen_pilot("MCAP2", measure_pilot2.SEALED, MCAP2_SHA256)
    pilot = records[cell]
    return pilot, _bind_seam_work(pilot, cells[cell], seam_work.reopen_bank(evidence_root / "seam"))


def reopen_seam_work(cell, *, evidence_root=Path(EVIDENCE)):
    """Return the independently enumerated fixture work and preregistration pins."""
    return _seam_comparison(cell, evidence_root)[1]


def _reopen_public_video_pilots():
    _read_pinned(measure_pilot2.SEALED / "receipt.json", MCAP2_SHA256)
    return _reopen_pilot(measure_pilot2.PUBLIC_VIDEO_SLOT, measure_pilot2.PUBLIC_VIDEO_SEALED,
                         measure_pilot2.PUBLIC_VIDEO_RECEIPT_SHA256)


def reopen_video_pilot(cell):
    """Reopen the fixture pilot that registers the public replay schedule."""
    if cell not in measure_pilot2.PUBLIC_VIDEO_CELLS:
        raise contract.ContractError(f"unknown public video pilot cell: {cell}")
    _, _, records = _reopen_public_video_pilots()
    return records[cell]


def video_oracle_sha256(record, report_sha256):
    """Preregister the exact V2 report against the public fixture pilot."""
    return video_guard.video_oracle_sha256(record, report_sha256, reopen_video_pilot(record["cell"]))


def _require_matched_offered_work(decision, aa):
    def offered(registration):
        return Counter((block["stratum"], tuple(block["offsets_ns"]))
                       for block in registration.record(pairs.PREREGISTRATION)["blocks"])

    if offered(decision) != offered(aa):
        raise contract.ContractError("A/A offered schedule mismatch")


def review_fixture_trial(record, evidence, *, aa=None, cleanup_states, video_report=None,
                         capsule_target=None, seam_observations=None, aa_seam_observations=None,
                          canon_observations=None, aa_canon_observations=None,
                         evidence_root=Path(EVIDENCE)):
    """Review a sealed candidate fixture trial against an optional disjoint A/A trial.

    Timing seals are the pinned FactoryEvidence returned by contract.seal_evidence
    or reopened from independently retained pins. A/A is a (contract, evidence)
    pair. Cleanup states are the per-arm fixture lease readback for both trials,
    keyed by (session_id, arm). For video cells,
    video_report carries the frozen V2 bytes preregistered by video_oracle_sha256.
    Capsule cells require capsule_target and the pins from reopen_capsule_work.
    One capsule timing slot offers the entire reopened target fixture workload.
    A verified completion commits that workload's digest as output_sha256.
    Pass evidence=None to report an absent capsule timing seal.
    Seam cells use reopen_seam_work pins and independent per-attempt case
    observations keyed by assignment attempt ID. Each timing slot offers the
    complete bank on its assigned face, including expected refusals. Its
    Finish commits the observed cases via seam_work.output_sha256.
    Pass evidence=None to report an absent seam timing seal.
    M-K-CANON accepts fixture pilot and decision seals. Each slot offers the
    reopened RF-K corpus. Supply independent observations keyed by attempt ID
    and commit each ordered case sequence via canon_work.output_sha256.
    """
    if record["evidence_origin"] == "live" or (aa is not None and aa[0]["evidence_origin"] == "live"):
        return refusal("live")

    registration, assignments = contract.register(record)
    evidence_fields = None
    if evidence is not None:
        evidence, evidence_fields = verify_evidence_binding(record, assignments, evidence)
        if evidence_fields["origin"] == "live":
            return refusal("live")
    aa_evidence = aa_fields = aa_trial = None
    if aa is not None:
        aa_record, aa_seal = aa
        if aa_seal is not None:
            aa_registration, aa_assignments = contract.register(aa_record)
            aa_evidence, aa_fields = verify_evidence_binding(aa_record, aa_assignments, aa_seal)
            if aa_fields["origin"] == "live":
                return refusal("live")
            aa_trial = (aa_registration, aa_assignments, aa_evidence)

    from . import canon_work, seam_work

    if canon_work.requires_work(record):
        if any(item is not None for item in
               (video_report, capsule_target, seam_observations, aa_seam_observations)):
            raise contract.ContractError("canonicalization trial requires canonicalization observations")
        if aa is not None and aa_trial is None:
            aa_trial = (*contract.register(aa_record), None)
        try:
            primary = _canon_comparison(evidence_root)
        except FileNotFoundError:
            primary = None
        return canon_work.review(
            record, (registration, assignments, evidence), primary=primary,
            aa=None if aa is None else (aa_record, aa_trial),
            observations=canon_observations,
            aa_observations=aa_canon_observations, cleanup_states=cleanup_states,
        )
    if canon_observations is not None or aa_canon_observations is not None:
        raise contract.ContractError("canonicalization observations require M-K-CANON")
    if record["evidence_origin"] != "fixture" or record["mode"] != "decision":
        raise contract.ContractError("fixture decision trial required")

    capsule_required = record["cell"] in MCAP_CELLS
    seam_required = seam_work.requires_seam_work(record)
    if not seam_required and (seam_observations is not None or aa_seam_observations is not None):
        raise contract.ContractError("seam observations require a seam measurement cell")
    if aa is None and aa_seam_observations is not None:
        raise contract.ContractError("A/A seam observations require a registered A/A trial")
    if record["question_id"] in MCAP_CELLS and record["question_id"] != record["cell"]:
        raise contract.ContractError("capsule measurement question and cell mismatch")
    if capsule_target is not None and not capsule_required:
        raise contract.ContractError("capsule target requires a capsule measurement cell")
    if evidence is None and not (capsule_required or seam_required):
        raise contract.ContractError("fixture timing evidence required")
    capsule = None
    if capsule_target is not None:
        pilot, capsule = _capsule_comparison(record["cell"], capsule_target)
        capsule_work.require_contract_binding(record, pilot, capsule)
        if evidence_fields is not None:
            capsule_work.require_timing_binding(evidence_fields, capsule)

    reasons = []
    seam = None
    seam_unbound = False
    if seam_required:
        pilot, work = _seam_comparison(record["cell"], evidence_root)
        seam_work.require_contract_binding(record, pilot, work)
        bank = work["workload"]["cases_by_transport"]
        decision, evidence = seam_work.audit_attempts(
            assignments, evidence_fields, seam_observations, bank, record["oracle_sha256"],
        )
        seam = {"workload_sha256": work["workload_sha256"], "decision": decision, "aa": None}
        seam_unbound = decision["first_difference"] is not None
        if seam_unbound:
            reasons.append("missing_seam_attempt_observations" if seam_observations is None
                           else "seam_work_mismatch")

    aa_arms = set()
    aa_powered = False
    if aa_trial is not None:
        if (aa_record["evidence_origin"] != "fixture" or aa_record["mode"] != "aa"
                or any(aa_record[key] != record[key]
                       for key in ("stage_id", "function_id", "cell", "question_id", "baseline_id",
                                   "oracle_sha256", "quality_guard"))):
            raise contract.ContractError("A/A contract binding mismatch")
        aa_blocks = aa_trial[1].record(pairs.ASSIGNMENTS)["blocks"]
        aa_arms = {(block["session_id"], arm) for block in aa_blocks for arm in pairs.ARMS}
        strata = Counter(block["stratum"] for block in aa_blocks)
        aa_powered = all(strata[stratum] >= aa_record["min_blocks"] for stratum in record["strata"])

    if record["quality_guard"]["oracle_sha256"] != record["oracle_sha256"]:
        raise contract.ContractError("quality guard oracle binding mismatch")
    video_required = video_guard.requires_video_guard(record)
    video_quality = None
    if video_required:
        pilot = reopen_video_pilot(record["cell"])
        video_guard.require_contract_binding(record, pilot)
        if aa_trial is not None:
            video_guard.require_contract_binding(aa_record, pilot)
        if video_report is not None:
            video_quality = video_guard.review_video_report(record, video_report, pilot)
    elif video_report is not None:
        raise contract.ContractError("video quality trial scope mismatch")
    aa_stopped = False
    reused = {}
    if aa_trial is not None:
        if set(record["strata"]) != set(aa_record["strata"]):
            raise contract.ContractError("A/A offered schedule mismatch")
        _require_matched_offered_work(registration, aa_trial[0])
        if capsule is not None:
            capsule_work.require_contract_binding(aa_record, pilot, capsule)
            capsule_work.require_timing_binding(aa_fields, capsule)
        if seam_required:
            seam_work.require_contract_binding(aa_record, pilot, work)
            aa_audit, aa_evidence = seam_work.audit_attempts(
                aa_assignments, aa_fields, aa_seam_observations, bank, aa_record["oracle_sha256"],
            )
            seam["aa"] = aa_audit
            aa_trial = (aa_registration, aa_assignments, aa_evidence)
        reused = seam_work.timing_overlap(
            evidence_fields, assignments.record(pairs.ASSIGNMENTS)["blocks"], aa_fields, aa_blocks,
        )
        if capsule is not None and reused:
            raise contract.ContractError("capsule A/A timing arm reused")
        # A terminal stop survives ineligibility for the independent noise floor.
        aa_summary = pairs.summarize(*aa_trial)
        aa_stopped = aa_summary.record(pairs.SUMMARY)["resolution"] == "SAFETY_STOP"

    if seam_required and aa_trial is not None:
        if reused:
            aa_audit["reused_timing"] = reused
            if "session_id" in reused:
                reasons.append("reused_seam_aa_sessions")
                aa_audit["reused_sessions"] = reused["session_id"]
            else:
                reasons.append("reused_seam_aa_timing")
            aa_trial = None
        if aa_audit["first_difference"] is not None:
            reasons.append("missing_seam_aa_observations" if aa_seam_observations is None
                           else "seam_aa_work_mismatch")
            aa_trial = None
        elif any(row["matched"] != row["scheduled"] for row in aa_audit["denominators"].values()):
            reasons.append("unverified_seam_aa_work")
            aa_trial = None
    elif reused:
        reasons.append("reused_aa_timing")
        aa_trial = None

    capsule_unbound = capsule_required and capsule is None
    if capsule_unbound:
        reasons.append("missing_capsule_work_binding")
    if aa_stopped or capsule_unbound:
        aa_trial = None
    if evidence is None:
        scheduled = sum(len(block["offsets_ns"]) for block in record["offered_schedule"])
        cell_kind = "capsule" if capsule_required else "seam"
        return {
            "stage_id": record["stage_id"], "cell": record["cell"], "origin": "fixture",
            "disposition": "SAFETY_STOP" if aa_stopped else "OPEN", "promotion": False, "value_id": None,
            "engine_resolution": None, "summary_sha256": None, "aa_summary_sha256": None,
            "denominators": {arm: {"scheduled": scheduled, "verified": 0, "paired": 0}
                             for arm in pairs.ARMS},
            f"{cell_kind}_work": capsule if capsule_required else seam,
            "reasons": [*reasons, f"missing_{cell_kind}_timing_seal", "missing_matched_aa",
                        "signed_live_baseline_absent"],
        }

    summary = pairs.summarize(registration, assignments, evidence, aa_trial=aa_trial)
    result = summary.record(pairs.SUMMARY)
    floor = result["noise_floor"]
    if video_required and video_quality is None:
        reasons.append("missing_video_quality_report")
    if (floor is None or not aa_powered or floor["by_stratum"].keys() != set(record["strata"])
            or any(intervals[metric]["interval"] is None
                   for intervals in (floor["bounds"], *floor["by_stratum"].values())
                   for metric in (*pairs.BUDGET_METRICS, "tail_delta_ns"))):
        reasons.append("missing_matched_aa")

    counts = result["arms"]
    if capsule_unbound or seam_unbound or any(arm["verified"] != arm["scheduled"] for arm in counts.values()):
        reasons.append("unverified_scheduled_attempts")
    arms = [(block["session_id"], arm) for block in result["blocks"] for arm in block["arms"]]
    candidate_attempts = {attempt["attempt_id"] for _, arm in arms if arm["arm"] == "B"
                          for attempt in arm["attempts"]}
    failed_quality = any(
        finish["attempt_id"] in candidate_attempts and finish["disposition"] == "completed"
        and (not finish["oracle_verified"] or finish["oracle_sha256"] != record["oracle_sha256"]
             or finish["output_sha256"] is None)
        for finish in evidence_fields["finishes"]
    )
    output_mismatch = not seam_unbound and result["discordant_pairs"].get("output_mismatch")
    if not capsule_unbound and (failed_quality or output_mismatch
                               or (video_quality is not None and video_quality["fixture_status"] == "FAIL")):
        reasons.append("QUALITY_REGRESSION")
    expected_leases = {(session, arm["arm"]) for session, arm in arms} | aa_arms
    if (cleanup_states.keys() != expected_leases
            or any(state != "confirmed_retired" for state in cleanup_states.values())):
        reasons.append("undrained_lease")
    if any(arm["drain_issue"] is not None for _, arm in arms):
        reasons.append("incomplete_recorder_drain")

    decision_stopped = result["resolution"] == "SAFETY_STOP"
    disposition = "OPEN"
    if aa_stopped or decision_stopped:
        disposition = "SAFETY_STOP"
    elif "QUALITY_REGRESSION" in reasons:
        disposition = "QUALITY_REGRESSION"
    # A stopped decision can publish the audit-filtered summary for terminal review.
    withhold_timing = capsule_unbound or (seam_unbound and not decision_stopped)
    denominators = {
        arm: {"scheduled": row["scheduled"],
              "verified": 0 if withhold_timing else row["verified"],
              "paired": 0 if withhold_timing else row["paired"]}
        for arm, row in counts.items()
    }
    review = {
        "stage_id": record["stage_id"],
        "cell": record["cell"],
        "origin": "fixture",
        "disposition": disposition,
        "promotion": False,
        "value_id": None,
        "engine_resolution": None if withhold_timing else result["resolution"],
        "summary_sha256": None if withhold_timing else summary.digest,
        "aa_summary_sha256": None if "missing_matched_aa" in reasons else floor["summary"],
        "denominators": denominators,
        "reasons": [*reasons, "signed_live_baseline_absent"],
    }
    if video_required:
        review["video_quality"] = video_quality
    if capsule_required:
        review["capsule_work"] = capsule
    if seam_required:
        review["seam_work"] = seam
    return review
