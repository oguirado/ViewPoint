"""The night's explicit fixture pilot bindings for contract validation."""

from hashlib import sha256
import json

from .contract import SCHEMA, contract_bytes

# Timing budgets come from the corresponding architecture component where one
# exists. The loading smoke fixture uses the plan compiler's budgets [TARGET].
_KERNEL_TIMING = (250_000_000, 5_000_000, 1_000_000, 5_000_000)
_SLOT_TIMING = (2_000_000_000, 20_000_000, 10_000_000, 30_000_000)
_FIXTURE_WORKLOADS = {
    # slot_host/measure/fixtures/manifest.json and slot_host/adapters/rea/fixtures.json.
    "seed.load": "3cf4019a74cb78f386238118e44fd03704ea7a4c1e9570de927f6280ef27817f",
    "seam.q1": "803b0a89dc2c54a13c40878364ab5a1f3500e4d3e8050330f19206eb55eda48a",
}
_PILOTS = (
    ("re_kernel.digests", "M-K-CANON", "other", "corpus", _KERNEL_TIMING,
     "Profile S, R and M digest vectors", "exact byte and digest parity"),
    ("re_kernel.validation", "M-K-VALID", "other", "corpus", _KERNEL_TIMING,
     "positive and negative schema vectors", "identical gate verdicts"),
    ("re_kernel.worst_rc", "M-K-VALID", "other", "corpus", _KERNEL_TIMING,
     "result code precedence vectors", "identical aggregate return code"),
    ("re_kernel.publish", "M-K-VALID", "other", "corpus", _KERNEL_TIMING,
     "complete and interrupted publication vectors", "atomic publication and receipt parity"),
    ("plan.compile", "M-K-VALID", "other", "corpus", _KERNEL_TIMING,
     "acyclic, cyclic and unmeasured stage vectors", "identical gate verdicts"),
    ("claim.ledger", "M-K-VALID", "other", "corpus",
     (1_000_000_000, 20_000_000, 5_000_000, 20_000_000),
     "claim envelopes with independent oracles and falsifiers", "identical claim verdicts"),
    ("spine.join", "M-K-VALID", "other", "corpus", _SLOT_TIMING,
     "spine envelopes with converted and original references", "identical spine bindings"),
    ("measure.contract", "M-K-VALID", "other", "corpus", _KERNEL_TIMING,
     "valid and rejected Medicion bindings", "identical constructor verdicts"),
    ("seed.load", "M-SEED-LOAD", "other", "fixture-family", _KERNEL_TIMING,
     "public fixture manifest load", "identical case IDs and dispositions"),
    ("seam.q1", "M-SEAM-Q1", "agent_loop", "transport", _SLOT_TIMING,
     "pinned Q1 projection cases and polarities", "exact verdict and byte audit"),
)


def _digest(record):
    data = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            + "\n").encode("utf-8")
    return sha256(data).hexdigest()


def night_pilot_contracts():
    """Return stage-bound Profile S records by digest for the W0 fixture plan."""
    environment = {"scope": "offline-constructor-fixture", "capture": "boundary"}
    stop_policy = {"on": ["timeout", "oracle-failure"], "action": "retain-denominator"}
    contracts = {}
    for stage, cell, path, stratum, timing, workload, guard in _PILOTS:
        horizon, tolerance, worthwhile, harm = timing
        oracle = _digest({"stage_id": stage, "requires": guard})
        workload_digest = _FIXTURE_WORKLOADS.get(stage) or _digest(
            {"stage_id": stage, "workload": workload},
        )
        baseline = f"{stage}.reference-fixture"
        candidate = f"{stage}.candidate-fixture"
        record = {
            "schema": SCHEMA,
            "stage_id": stage,
            "function_id": stage,
            "cell": cell,
            # The other cells use fixture-local question IDs pending owner registration.
            "question_id": "Q-REA-1" if stage == "seam.q1" else cell,
            "medicion_path": path,
            "primary_endpoint": "verified_outer_p95_ns",
            "secondary": ["peak_rss_bytes"] if stage == "re_kernel.digests" else [],
            "workload_sha256": workload_digest,
            "build_sha256": _digest({"fixture_reference": baseline, "fixture_candidate": candidate}),
            "environment_sha256": _digest(environment),
            "oracle_sha256": oracle,
            "stop_policy_sha256": _digest(stop_policy),
            "witness_id": "fixture-work-witness",
            "collector_id": "fixture-boundary-collector",
            "horizon_ns": horizon,
            "arrival_tolerance_ns": tolerance,
            "min_worthwhile_ns": worthwhile,
            "max_tail_harm_ns": harm,
            "min_coverage_ppm": 1_000_000,
            "max_overhead_ppm": 30_000,
            "max_relative_ci_width_ppm": 50_000,
            "mode": "pilot",
            "seed": 0,
            "min_blocks": 3,
            "resamples": 200,
            "baseline_id": baseline,
            "candidate_id": candidate,
            "reference_profile": "boundary",
            "candidate_profile": "boundary",
            "evidence_origin": "fixture",
            "strata": [stratum],
            "offered_schedule": [
                {"block_id": f"{stage}.block-{i}", "session_id": f"{stage}.session-{i}",
                 "stratum": stratum, "offsets_ns": [0]}
                for i in range(3)
            ],
            "quality_guard": {"metric": guard, "non_inferiority_margin_ppm": 0,
                              "oracle_sha256": oracle},
            "language_nomination": {"current": "Python", "candidate": None,
                                    "reopen_trigger": "measured pilot and A/A floor",
                                    "image_pin_receipt": None},
        }
        contracts[sha256(contract_bytes(record)).hexdigest()] = record
    return contracts
