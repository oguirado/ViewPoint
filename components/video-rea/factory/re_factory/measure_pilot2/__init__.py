"""Build and verify the MCAP2 contract, preregistration and assignment seals."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from engine.trials import pairs
from game.qualify.replay_coverage import PUBLIC_SCHEDULE_SHA256

from .. import measure_pilot
from ..kernel import Digest, sha256_strict
from ..measure_contract import contract
from ..measure_pilot import (
    _check_build_revisions, _check_file_pin, _check_file_pin_group, _check_receipt_pin,
    _verify_sealed,
)
from ..measure_pilot.cells import BOUND_METADATA
from ..measure_pilot.revision import revision_file_sha256
from .cells import (
    CELLS, COMPONENT, FACES, MCAP2_REA_REVISION, MEDICION_REVISION, PRIMARY, Q1OPT_CELL,
    UNMEASURED,
)


SEALED = Path(__file__).resolve().with_name("sealed")
RECEIPT_SHA256 = "18334cdb89f02757637d2fe42d9e513a5ed9b352218a775b7e8a82cf135470a8"
PUBLIC_VIDEO_SEALED = SEALED.with_name("sealed-public-video")
PUBLIC_VIDEO_SLOT = "MCAP2-PUBLIC-VIDEO"
PUBLIC_VIDEO_RECEIPT_SHA256 = "7d9a1a6ce86499a9066f26936bc2c45d383c8f35863e5a5bf688c597a1061809"
PUBLIC_VIDEO_CELLS = ("M-V-Q4", "M-V-Q6", "M-V-Q7")
PUBLIC_VIDEO_STRATA = {
    "WIDE.192x112": {"fixture": "WIDE", "resolution_px": [192, 112]},
    "synth_game.192x112": {"fixture": "synth_game", "resolution_px": [192, 112]},
    "synth_gui.640x360": {"fixture": "synth_gui", "resolution_px": [640, 360]},
}
MCAP_RECEIPT = measure_pilot.SEALED / "receipt.json"
MCAP_RECEIPT_SHA256 = measure_pilot.RECEIPT_SHA256
PROFILE = "boundary"
CORE_RANGES = ((0, 4), (10, 14))
ALLOWED_CPUS = "0-4,10-14"


def _sha(path):
    return sha256(path.read_bytes()).hexdigest()


def _rea_pins(paths):
    return {path: revision_file_sha256(COMPONENT, MCAP2_REA_REVISION, path) for path in paths}


def cell_contract(cell, *, public_video=False):
    """Return a K2 record and the factory bindings for a queued fixture pilot."""
    spec = CELLS[cell]
    if public_video and cell not in PUBLIC_VIDEO_CELLS:
        raise contract.ContractError(f"unknown public video pilot cell: {cell}")
    strata = PUBLIC_VIDEO_STRATA if public_video else spec.strata
    horizon, tolerance, worthwhile, harm = spec.timing
    baseline_id, candidate_id = spec.comparisons
    confirmation = cell == Q1OPT_CELL
    min_blocks, resamples, seed = (10, 4000, 1125) if confirmation else (3, 200, 0)
    floor = {
        "mode": "aa",
        "comparison_id": baseline_id,
        "profile": PROFILE,
        "strata": {key: {"interval": None, "status": UNMEASURED} for key in strata},
        "min_blocks_per_stratum": 10,
        "resamples": resamples,
        "confidence_ppm": 950_000,
        "provenance": "[CITED]",
        "match": ["disjoint sessions", "equal reference IDs and profiles", "identical offered work",
                  "same stratum and core class", "complete window and drain rows"],
        "budget_metrics": list(pairs.BUDGET_METRICS),
        "complete_resolution": "NOISE_FLOOR",
        "missing_interval_resolution": "UNDEFINED_EFFECT",
    }
    oracle = {"metric": spec.metric, "requires": spec.guard}
    if confirmation:
        oracle["confirmation"] = {
            "faces": list(FACES),
            "face_endpoint": "per_face_p95_ns",
            "require_independent_face_timings": True,
            "require_complete_face_coverage": True,
            "face_guard_statistic": "upper confidence bound of relative p95 change (B minus A)",
            "max_face_p95_harm_ppm": 30_000,
            "max_case_polarity_p95_harm_ppm": 30_000,
            "min_pooled_p95_gain_ppm": 100_000,
            "max_pooled_p50_harm_ppm": 4_000,
            "max_aa_half_width_ppm": 10_000,
            "confidence_ppm": 950_000,
            "floor": "Require matched A/A by face and pooled. Pooled gain must exceed the maximum "
                     "absolute endpoint of the pooled p95 A/A interval.",
            "provenance": "[TARGET]",
        }
    if cell == "M-A-OBS":
        oracle["service_target"] = {"p95_ns_lt": 500_000_000, "provenance": "[TARGET]"}

    metadata = {
        "origin": "fixture",
        "mode": "pilot",
        "promotion": False,
        "run_status": "queued",
        "reason": spec.reason,
        "question_ids": list(spec.questions),
        "timing_budgets_provenance": "[TARGET]",
        "workload": {
            "strata": deepcopy(strata),
            "offered_work": spec.work,
            "fixture_file_sha256": _rea_pins(spec.fixtures),
            "external_input_sha256": dict(spec.external_pins or {}),
        },
        "build": {
            "rea_revision": MCAP2_REA_REVISION,
            "medicion_revision": MEDICION_REVISION,
            "fixture_source_file_sha256": _rea_pins(spec.sources),
            "medicion_pairs_file_sha256": _sha(Path(pairs.__file__)),
        },
        "environment": {
            "core_class": "A725", "core_ranges": [list(bounds) for bounds in CORE_RANGES],
            "planned_allowed_cpus": ALLOWED_CPUS, "provenance": "[CITED]",
        },
        "oracle": oracle,
        "stop_policy": {
            "owner_stop": "PARADA", "promotion": False,
            "keep_all_scheduled_work_in_denominator": True,
            "capture_overhead_upper_bound_lt_ppm": 30_000, "provenance": "[TARGET]",
            "owner_gates": list(spec.gates),
        },
        "aa_floor": floor,
    }
    if spec.prior is not None:
        metadata["prior_evidence"] = dict(spec.prior)
    if spec.stage == "toro_bridge":
        metadata["stop_policy"]["physical_connection_permitted"] = False
    if public_video:
        metadata["workload"].update(public_schedule_sha256=PUBLIC_SCHEDULE_SHA256,
                                    mcap2_receipt_sha256=RECEIPT_SHA256)
    digests = {f"{key}_sha256": sha256_strict(metadata[key]).sha256 for key in BOUND_METADATA}
    # Use an even number of blocks at or above the per-stratum minimum.
    blocks_per_stratum = min_blocks + min_blocks % 2
    record = {
        "schema": contract.SCHEMA, "mode": "pilot", "evidence_origin": "fixture",
        "cell": cell, "stage_id": spec.stage, "function_id": spec.stage,
        "question_id": spec.questions[0], "medicion_path": spec.path,
        "primary_endpoint": PRIMARY, "secondary": list(spec.secondary),
        "baseline_id": baseline_id, "candidate_id": candidate_id,
        "reference_profile": PROFILE, "candidate_profile": PROFILE,
        "witness_id": "mcap2-independent-fixture-witness", "collector_id": "mcap2-planned-boundary-collector",
        "horizon_ns": horizon, "arrival_tolerance_ns": tolerance,
        "min_worthwhile_ns": worthwhile, "max_tail_harm_ns": harm,
        "min_coverage_ppm": 1_000_000, "max_overhead_ppm": 30_000,
        "max_relative_ci_width_ppm": 50_000, "seed": seed, "min_blocks": min_blocks, "resamples": resamples,
        "strata": list(strata),
        "offered_schedule": [
            {"block_id": f"{cell}.{stratum}.block-{index:02d}",
             "session_id": f"{cell}.{stratum}.session-{index:02d}",
             "stratum": stratum, "offsets_ns": [0]}
            for stratum in strata for index in range(blocks_per_stratum)
        ],
        "quality_guard": {
            "metric": spec.metric, "non_inferiority_margin_ppm": 0,
            "oracle_sha256": digests["oracle_sha256"],
        },
        "language_nomination": {
            "current": "Python", "candidate": None,
            "reopen_trigger": "measured pilot and matched A/A floor", "image_pin_receipt": None,
        },
        **digests,
    }
    return record, metadata


def _check_aa_floor(record, metadata):
    floor = metadata.get("aa_floor")
    strata = record.get("strata")
    workload_strata = metadata["workload"].get("strata")
    offered = Counter(block["stratum"] for block in record.get("offered_schedule", ()))
    if (not isinstance(strata, list) or not strata or
            not isinstance(workload_strata, dict) or set(workload_strata) != set(strata) or
            not isinstance(floor, dict) or not isinstance(floor.get("strata"), dict) or
            set(floor["strata"]) != set(strata) or
            set(offered) != set(strata)):
        raise contract.ContractError("missing_aa_floor_stratum")
    if any(count < record["min_blocks"] or count % 2 for count in offered.values()):
        raise contract.ContractError("unbalanced_stratum_schedule")
    if (floor.get("mode") != "aa" or floor.get("comparison_id") != record["baseline_id"] or
            floor.get("profile") != PROFILE or floor.get("min_blocks_per_stratum") != 10 or
            floor.get("resamples") != record["resamples"] or floor.get("confidence_ppm") != 950_000 or
            floor.get("budget_metrics") != list(pairs.BUDGET_METRICS) or
            any(entry != {"interval": None, "status": UNMEASURED} for entry in floor["strata"].values())):
        raise contract.ContractError("invalid_queued_aa_floor")


def _check_file_pins(cell, metadata):
    spec = CELLS.get(cell)
    if spec is None:
        raise contract.ContractError(f"unknown_mcap2_cell: {cell}")
    _check_build_revisions(metadata, MCAP2_REA_REVISION, MEDICION_REVISION)
    for group, field, paths in (
        ("workload", "fixture_file_sha256", spec.fixtures),
        ("build", "fixture_source_file_sha256", spec.sources),
    ):
        _check_file_pin_group(metadata, group, field, paths, COMPONENT, revision=MCAP2_REA_REVISION)
    _check_file_pin_group(metadata, "workload", "external_input_sha256", spec.external_pins or (),
                          COMPONENT)

    prior = metadata.get("prior_evidence", {})
    expected = spec.prior or {}
    expected_pins = {field for field in expected if field.endswith("sha256")}
    if not isinstance(prior, dict) or {field for field in prior if field.endswith("sha256")} != expected_pins:
        raise contract.ContractError("file_pin_inventory_mismatch: prior_evidence")
    for field in sorted(expected_pins):
        path_field = "disposition" if field == "sha256" else field.removesuffix("_sha256")
        path = expected[path_field]
        if prior.get(path_field) != path:
            raise contract.ContractError(f"file_pin_inventory_mismatch: prior_evidence.{path_field}")
        _check_file_pin(Path(path), prior[field])


def _accepted_mcap_cells():
    try:
        _check_file_pin(MCAP_RECEIPT, MCAP_RECEIPT_SHA256)
    except contract.ContractError as exc:
        raise contract.ContractError("mcap_receipt_pin_mismatch") from exc
    return measure_pilot.verify_sealed(MCAP_RECEIPT.parent)["cells"]


def seal_cell(record, metadata):
    """Reject out-of-policy records before calling the real K2 registration."""
    return _seal_cell(record, metadata)


def _seal_cell(record, metadata, accepted_cells=None):
    stop = metadata.get("stop_policy", {})
    if (metadata.get("promotion") is not False or stop.get("promotion") is not False or
            ("promotion" in record and record["promotion"] is not False)):
        raise contract.ContractError("promotion_forbidden")
    if accepted_cells is None:
        accepted_cells = _accepted_mcap_cells()
    if record.get("cell") in accepted_cells:
        raise contract.ContractError("duplicate_mcap_cell")
    if (record.get("mode") != "pilot" or record.get("evidence_origin") != "fixture" or
            metadata.get("origin") != "fixture" or metadata.get("run_status") != "queued"):
        raise contract.ContractError("fixture_pilot_required")
    if record.get("reference_profile") != PROFILE or record.get("candidate_profile") != PROFILE:
        raise contract.ContractError("boundary_capture_required")

    data = contract.contract_bytes(record)
    _check_aa_floor(record, metadata)
    for field in BOUND_METADATA:
        if record[f"{field}_sha256"] != sha256_strict(metadata[field]).sha256:
            raise contract.ContractError(f"{field}_digest_mismatch")
    _check_file_pins(record["cell"], metadata)
    if (record["primary_endpoint"] != PRIMARY or
            record["quality_guard"]["oracle_sha256"] != record["oracle_sha256"] or
            record["quality_guard"]["metric"] != metadata["oracle"]["metric"]):
        raise contract.ContractError("quality_guard_mismatch")

    registration, assignments = contract.register(record)
    return data, registration, assignments


def batch():
    """Build an inventory of Profile S contracts and opaque Profile M seals."""
    files, receipt = _batch(CELLS)
    _check_receipt_pin(receipt, RECEIPT_SHA256)
    return files, receipt


def _batch(selected_cells, *, public_video=False):
    files, cells, refs = {}, {}, []
    accepted_cells = _accepted_mcap_cells()
    for cell in selected_cells:
        record, metadata = (cell_contract(cell, public_video=True) if public_video else cell_contract(cell))
        data, registration, assignments = _seal_cell(record, metadata, accepted_cells)
        digest = sha256(data).hexdigest()
        cells[cell] = {**metadata, "measure_contract_ref": digest}
        for label, schema, payload, pin in (
            ("contract", contract.SCHEMA, data, Digest("S", "sha256_strict", digest)),
            ("preregistration", pairs.PREREGISTRATION, registration.data,
             Digest("M", "sha256_file", registration.digest)),
            ("assignments", pairs.ASSIGNMENTS, assignments.data,
             Digest("M", "sha256_file", assignments.digest)),
        ):
            name = f"{cell}.{label}.json"
            files[name] = payload
            refs.append({"path": name, "schema": schema, **pin.as_record()})
    slot = PUBLIC_VIDEO_SLOT if public_video else "MCAP2"
    receipt = {
        "schema": "re.measure-pilot-seal/v1", "kind": "result", "slot": slot,
        "request_id": slot, "provider_revision": MCAP2_REA_REVISION, "rc": 0, "status": "OK",
        "origin": "fixture", "mode": "pilot", "promotion": False, "run_status": "queued",
        "accepted_mcap_receipt": {"path": str(MCAP_RECEIPT.relative_to(COMPONENT)), "sha256": MCAP_RECEIPT_SHA256},
        "cells": cells, "receipts": refs, "metrics": {},
    }
    return files, receipt


def verify_sealed(directory=SEALED):
    """Verify the frozen receipt, revision pins and complete K2 artifact set."""
    return _verify_sealed(directory, CELLS, _check_file_pins, batch, RECEIPT_SHA256, MCAP2_REA_REVISION)


def public_video_batch():
    """Preregister the pinned public replay workload under a distinct fixture seal."""
    _check_file_pin(SEALED / "receipt.json", RECEIPT_SHA256)
    files, receipt = _batch(PUBLIC_VIDEO_CELLS, public_video=True)
    _check_receipt_pin(receipt, PUBLIC_VIDEO_RECEIPT_SHA256)
    return files, receipt


def verify_public_video(directory=PUBLIC_VIDEO_SEALED):
    return _verify_sealed(directory, PUBLIC_VIDEO_CELLS, _check_file_pins, public_video_batch,
                          PUBLIC_VIDEO_RECEIPT_SHA256, MCAP2_REA_REVISION)
