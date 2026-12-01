# SPDX-License-Identifier: AGPL-3.0-only
"""Bind RF-M capsule comparisons to the pinned RF-A fixture workload."""

from hashlib import sha256
from pathlib import Path

from .. import actuation
from ..kernel import sha256_strict
from ..measure_contract.contract import ContractError
from ..playbox.replay import MCAP_CELLS, MCAP_SEAL_SHA256


RECEIPTS = {
    "web_app": ("D0", "51df336b0b83aded94cfad4159018e5a04f3741bdb5bb6d1127f11251bafa553"),
    "desktop_program": ("D1", "2262c4cf54fce0da8774bb37e442531bc162606fcedfa5b90394d83735f793c6"),
    "small_game": ("D2", "ca1951ea8e9297563f8b8bac08acf615d92b6849296c982f1cda2bbf3d4033fe"),
}
RECEIPT_ROOT = Path(actuation.__file__).resolve().with_name("receipts")


def reopen_target(target):
    """Reopen the retained A2 receipt, including the A1 guest stream of each sample."""
    # A2's accepted synthetic vectors are published as its fixture builder.
    from ..actuation.test_actuation import fixture

    if target not in RECEIPTS:
        raise ContractError(f"unknown capsule fixture target: {target}")
    rung, pin = RECEIPTS[target]
    path = RECEIPT_ROOT / f"{target}.json"
    if path.is_symlink() or not path.is_file():
        raise ContractError(f"missing regular capsule receipt: {path}")
    inputs = fixture(target, rung)
    receipt = actuation.verify_retained_receipt(path.read_bytes(), pin, *inputs)
    if receipt["target_kind"] != target:
        raise ContractError(f"capsule target binding mismatch: {target}")
    return pin, receipt


def _sample_work(cell, sample, journal):
    playbox = sample["playbox"]
    common = {key: sample[key] for key in ("id", "cohort", "guest_sha256", "readback_sha256")}
    if cell == "M-CAP-60FPS":
        return {**common, "frames": playbox["frames"], "queue": playbox["queue"]}
    if cell == "M-CAP-STOP":
        # A successful A1 reopen requires the final stopped packet. The packet
        # is evidence of a fixture stop, with no physical retirement witness.
        return {**common, "terminal_packet_sha256": playbox["terminal_packet_sha256"],
                "physical_retirement": playbox["coverage_limits"]["physical_retirement"]}
    return {
        **common, "eligible_journal_steps": journal["eligible_actions"],
        "steps": [{key: row[key] for key in ("step", "tick", "frame_seq", "post_state_sha256")}
                  for row in sample["post_states"]],
    }


def _denominator(cell, samples):
    if cell == "M-CAP-60FPS":
        return {
            "eligible_frames": sum(row["frames"]["eligible"] for row in samples),
            "reopened_frames": sum(row["frames"]["payloads_reopened"] for row in samples),
            "declared_drops": sum(row["frames"]["declared_dropped"] for row in samples),
        }
    if cell == "M-CAP-STOP":
        return {"eligible_attempts": len(samples),
                "stopped_attempts": sum(row["terminal_packet_sha256"] is not None for row in samples)}
    return {"eligible_journal_steps": sum(row["eligible_journal_steps"] for row in samples),
            "replayed_journal_steps": sum(len(row["steps"]) for row in samples)}


def bind_work(pilot, pilot_record, pin, receipt):
    """Project the applicable denominator for one execution of the target corpus."""
    cell = pilot_record["cell"]
    metadata = pilot["cells"][cell]
    contract_pin = metadata["measure_contract_ref"]
    expected = {"seal_sha256": MCAP_SEAL_SHA256,
                "run_status": "queued",
                "contract_refs": {name: pilot["cells"][name]["measure_contract_ref"]
                                  for name in MCAP_CELLS}}
    if (receipt["mcap"] != expected
            or any(sample["playbox"]["mcap"] != expected for sample in receipt["samples"])
            or metadata["aa_floor"]["comparison_id"] != pilot_record["baseline_id"]):
        raise ContractError(f"capsule MCAP comparison binding mismatch: {cell}")

    playbox = receipt["samples"][0]["playbox"]
    journal = receipt["journal"]
    samples = [_sample_work(cell, sample, journal) for sample in receipt["samples"]]
    workload = {
        "cell": cell,
        "pilot_contract_sha256": contract_pin,
        "target_kind": receipt["target_kind"],
        "target_sha256": receipt["target_sha256"],
        "actuation_receipt_sha256": pin,
        "actuation_case_sha256": receipt["case_sha256"],
        "playbox_case_sha256": playbox["case_sha256"],
        "generation_before": playbox["generation_before"],
        "generation": playbox["generation"],
        "capsule_session": playbox["capsule_session"],
        "checkpoint_id": playbox["checkpoint_id"],
        "checkpoint_tick": playbox["checkpoint_tick"],
        "state_digest_observed": playbox["state_digest_observed"],
        "capsule_backend": receipt["capsule_backend"],
        "checkpoint_backend": receipt["rewind_backend"],
        "journal": journal,
        "denominator": _denominator(cell, samples),
        "samples": samples,
    }
    workload_sha256 = sha256_strict(workload).sha256
    oracle_sha256 = sha256_strict({
        "pilot_oracle_sha256": pilot_record["oracle_sha256"],
        "workload_sha256": workload_sha256,
    }).sha256
    return {
        "workload": workload,
        "workload_sha256": workload_sha256,
        "oracle_sha256": oracle_sha256,
        "comparison": {
            "baseline_id": pilot_record["baseline_id"],
            "candidate_id": pilot_record["candidate_id"],
            "aa_id": metadata["aa_floor"]["comparison_id"],
        },
    }


def require_contract_binding(record, pilot, work):
    """Keep the frozen cell identity and bind the new preregistration to the reopened work."""
    fixed = (
        "cell", "stage_id", "function_id", "question_id", "medicion_path", "primary_endpoint",
        "reference_profile", "candidate_profile", "baseline_id", "strata", "stop_policy_sha256",
        "horizon_ns", "arrival_tolerance_ns", "min_coverage_ppm",
    )
    candidate = pilot["baseline_id" if record["mode"] == "aa" else "candidate_id"]
    quality_guard = {**pilot["quality_guard"], "oracle_sha256": work["oracle_sha256"]}
    if (any(record[key] != pilot[key] for key in fixed)
            or record["candidate_id"] != candidate
            or record["quality_guard"] != quality_guard
            or any(record[key] != work[key] for key in ("workload_sha256", "oracle_sha256"))):
        raise ContractError("capsule comparison workload binding mismatch")


def require_timing_binding(evidence, work):
    # Equal-work pairs carry the same output digest. Attempts that terminate
    # without verified output still occupy their preregistered slots.
    if any(finish["disposition"] == "completed" and finish["oracle_verified"]
           and finish["output_sha256"] != work["workload_sha256"]
           for finish in evidence["finishes"]):
        raise ContractError("capsule timing output binding mismatch")
