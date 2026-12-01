"""Fixture workload and oracle bindings for OVERNIGHT_STRATEGY_REA.md §4.2."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from engine.trials import pairs

from ..kernel import sha256_strict
from ..measure_contract.contract import SCHEMA
from .revision import revision_file_sha256


FACTORY = Path(__file__).resolve().parent.parent
MCAP_REA_REVISION = "5730aa005cd88be3682e857bb07a679f9d243a95"
MEDICION_REVISION = "1692fd598624245ca0c239b67c4e23ba7cee5f26"
CAPSULE_DESIGN = (
    "/home/OPERATOR/Documentos/construct-rescate/build/rea/out/refactory-1124/"
    "w68-fable-capsule-high/REA_CAPSULE_DESIGN.md"
)
CAPSULE_FIXTURES = "capsule/fixtures/"
UNMEASURED = "AUSENTE — no inventar"
BOUND_METADATA = ("workload", "build", "environment", "oracle", "stop_policy")


CELLS = {
    "M-CAP-60FPS": {
        "stage": "capture",
        "path": "capsule",
        "stratum": "fixture-playbox.capsule",
        "target": "fixture-playbox",
        "rung": "capsule",
        "reference": "capture.720p-fixture",
        "candidate": "capture.1080p-fixture",
        "timing": (1_000_000_000, 20_000_000, 5_000_000, 20_000_000),
        "fixtures": (CAPSULE_FIXTURES + "valid/frame.json",
                     CAPSULE_FIXTURES + "valid/frame_after_gap.json",
                     CAPSULE_FIXTURES + "invalid/frame_undeclared_gap.json"),
        "sources": ("capsule/validate.py", "capsule/schemas/re.frame_index_v1.schema.json"),
        "work": "One fixed capture window with complete frame and gap accounting",
        "floor_match": "Same resolution, target activity and index hashing policy in both arms",
        "secondary": ["delivered_fps", "inter_frame_p95_ns", "undeclared_gaps", "frame_bytes_on_disk"],
        "oracle": {
            "metric": "gap accounting and RAM-only frame index",
            "schema": "re.frame_index/v1",
            "fields": ["width", "height", "pix_fmt", "seq", "gap", "t_pixel_ns",
                       "ram_ref", "frame_sha256", "prev_row_sha256"],
            "requires": "Rehash frame bytes from ram_ref and verify the index and every gap",
            "acceptance": {"min_delivered_fps": 60, "width": 1920, "height": 1080,
                           "pix_fmt": "rgb24", "max_undeclared_gaps": 0, "max_frame_bytes_on_disk": 0,
                           "provenance": "[TARGET]"},
        },
    },
    "M-CAP-STOP": {
        "stage": "playbox start/stop",
        "path": "capsule",
        "stratum": "fixture-playbox.capsule",
        "target": "fixture-playbox",
        "rung": "capsule",
        "reference": "stop.managed-fixture",
        "candidate": "stop.direct-fixture",
        "timing": (500_000_000, 10_000_000, 5_000_000, 10_000_000),
        "fixtures": (CAPSULE_FIXTURES + "valid/session_actor.json",),
        "sources": ("capsule/validate.py", "capsule/schemas/re.capsule_session_v1.schema.json"),
        "work": "One capsule lifecycle fixture with complete terminal drain",
        "floor_match": "Managed versus managed, same target and backend",
        "secondary": ["request_to_stop_ns", "request_to_retire_p50_ns"],
        "oracle": {
            "metric": "retirement with reap witness and reservation release",
            "session_schema": "re.capsule_session/v1",
            "session_fields": ["capsule_session", "generation", "epoch", "grant_ref"],
            "requires": "Stop request to retire stamp. Check pids.json and the Tools ledger",
            "acceptance": {"max_p95_ns": 500_000_000, "reap_witness_every_run": True,
                           "provenance": "[TARGET]"},
        },
        "cited_baseline": {"path": "managed", "metric": "managed_stop_p50_ms",
                           "value_ms": 1_887, "p95_ms": None, "p95_status": UNMEASURED,
                           "provenance": "[CITED]", "source": f"{CAPSULE_DESIGN}:273"},
    },
    "M-CAP-RJOURNAL": {
        "stage": "rewind",
        "path": "capsule",
        "stratum": "fixture-playbox.microvm-to-journal",
        "target": "fixture-playbox",
        "rung": "microvm-to-journal",
        "reference": "rewind.microvm-fixture",
        "candidate": "rewind.journal-fixture",
        "timing": (2_000_000_000, 20_000_000, 10_000_000, 30_000_000),
        "fixtures": (CAPSULE_FIXTURES + "valid/checkpoint_journal.json",
                     CAPSULE_FIXTURES + "valid/checkpoint_microvm.json",
                     CAPSULE_FIXTURES + "valid/restore.json",
                     CAPSULE_FIXTURES + "invalid/restore_mismatched_state.json"),
        "sources": ("capsule/validate.py", "capsule/schemas/re.checkpoint_v1.schema.json",
                    "capsule/schemas/re.checkpoint_restore_v1.schema.json"),
        "work": "Restore to the same target tick with independent digest and tick accounting",
        "floor_match": "Same reference backend, checkpoint and target tick in both arms",
        "secondary": ["resimulated_ticks", "state_digest_match"],
        "oracle": {
            "metric": "checkpoint state_digest equals independent state_digest_observed",
            "checkpoint_schema": "re.checkpoint/v1",
            "restore_schema": "re.checkpoint_restore/v1",
            "fields": ["checkpoint_id", "backend", "tick", "journal_sha256", "state_digest",
                       "state_digest_observed", "resimulated_ticks", "match"],
            "requires": "Measure restore request to matching readback. Digest mismatch is STALE",
            "acceptance": {"max_p95_ns": 2_000_000_000, "at_resimulated_ticks": "K-1",
                           "all_state_digests_match": True, "provenance": "[TARGET]"},
        },
    },
    "M-K-VALID": {
        "stage": "plan.compile",
        "path": "other",
        "stratum": "rf-k-validation-corpus",
        "corpus": "rf-k-validation-corpus",
        "reference": "validate-compile.reference-fixture",
        "candidate": "validate-compile.candidate-fixture",
        "timing": (250_000_000, 5_000_000, 1_000_000, 5_000_000),
        "fixtures": ("measure_contract/tests/test_measure_contract.py", "kernel/tests/test_records.py",
                     "gates/test_gates.py"),
        "sources": ("measure_contract/contract.py", "kernel/records.py", "gates/checks.py"),
        "work": "Validate and compile the same accepted and refused vectors",
        "floor_match": "Same reference validator, compiler and frozen corpus in both arms",
        "secondary": [],
        "oracle": {"metric": "identical gate verdicts", "schema": "re.plan/v1",
                   "fields": ["measure_contract_ref", "plan_id"],
                   "requires": "Compare reference and candidate gate verdicts for each vector"},
    },
}


def _file_pins(paths):
    return {path: revision_file_sha256(FACTORY, MCAP_REA_REVISION, path) for path in paths}


def cell_contract(cell):
    """Return the K2 record and the factory annotations for a single queued cell."""
    spec = deepcopy(CELLS[cell])
    stratum = spec["stratum"]
    profile = "boundary"
    stage = spec["stage"]
    horizon, tolerance, worthwhile, harm = spec["timing"]
    workload = {"stratum": stratum, "offered_work": spec["work"],
                "fixture_file_sha256": _file_pins(spec["fixtures"]),
                **{key: spec[key] for key in ("target", "rung", "corpus") if key in spec}}
    metadata = {
        "origin": "fixture",
        "promotion": False,
        "run_status": "queued",
        "timing_budgets_provenance": "[TARGET]",
        "workload": workload,
        "build": {"rea_revision": MCAP_REA_REVISION, "medicion_revision": MEDICION_REVISION,
                  "fixture_source_file_sha256": _file_pins(spec["sources"]),
                  "medicion_pairs_file_sha256": sha256(Path(pairs.__file__).read_bytes()).hexdigest()},
        "environment": {"core_class": "A725", "core_ranges": [[0, 4], [10, 14]],
                        "planned_allowed_cpus": "0-15", "provenance": "[CITED]"},
        "oracle": spec["oracle"],
        "stop_policy": {"owner_stop": "PARADA", "keep_all_scheduled_work_in_denominator": True,
                        "promotion": False, "capture_overhead_upper_bound_lt_ppm": 30_000,
                        "capture_overhead_provenance": "[TARGET]"},
        "aa_floor": {"stratum": stratum, "mode": "aa", "comparison_id": spec["reference"],
                     "profile": profile, "match": spec["floor_match"], "min_blocks": 10,
                     "resamples": 200, "confidence_ppm": 950_000, "protocol_provenance": "[CITED]",
                     "requires": ["disjoint sessions", "identical offered work",
                                  "complete windows and drains", "all budget intervals non-null"],
                     "status": UNMEASURED, "interval": None},
    }
    if "cited_baseline" in spec:
        metadata["cited_baseline"] = spec["cited_baseline"]
    digests = {f"{key}_sha256": sha256_strict(metadata[key]).sha256 for key in BOUND_METADATA}
    record = {
        "schema": SCHEMA, "mode": "pilot", "evidence_origin": metadata["origin"],
        "cell": cell, "stage_id": stage, "function_id": stage,
        "question_id": cell, "medicion_path": spec["path"],
        "primary_endpoint": "verified_outer_p95_ns", "secondary": spec["secondary"],
        "baseline_id": spec["reference"], "candidate_id": spec["candidate"],
        "reference_profile": profile, "candidate_profile": profile,
        "witness_id": "fixture-work-witness", "collector_id": "fixture-boundary-collector",
        "horizon_ns": horizon, "arrival_tolerance_ns": tolerance,
        "min_worthwhile_ns": worthwhile, "max_tail_harm_ns": harm,
        "min_coverage_ppm": 1_000_000, "max_overhead_ppm": 30_000,
        "max_relative_ci_width_ppm": 50_000, "seed": 0, "min_blocks": 3, "resamples": 200,
        "strata": [stratum],
        "offered_schedule": [
            {"block_id": f"{cell}.block-{i}", "session_id": f"{cell}.session-{i}",
             "stratum": stratum, "offsets_ns": [0]} for i in range(4)
        ],
        "quality_guard": {"metric": spec["oracle"]["metric"], "non_inferiority_margin_ppm": 0,
                          "oracle_sha256": digests["oracle_sha256"]},
        "language_nomination": {"current": "Python", "candidate": None,
                                "reopen_trigger": "measured pilot and A/A floor",
                                "image_pin_receipt": None},
        **digests,
    }
    return record, metadata
