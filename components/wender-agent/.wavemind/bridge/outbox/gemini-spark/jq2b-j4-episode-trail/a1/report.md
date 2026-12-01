# Report: Episode Trail Implementation (jq2b-j4-episode-trail a1)

## Source evidence
- Read repository `oguirado/wender-agent` at ref `bridge/integration`.
- Observed commit: `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944`.
- Read bound files: `wender/learn/replay.py`, `wender/learn/multiwin_scorecard.py`, `tests/test_skill_replay.py`, `tests/test_jq2a_m7_c1_replay_scorecard_implementation.py`.

## Evidence answers
- E0 (request_index 0): `8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac`
- E1 (request_index 1): `def _match_node(node, predicate):`

## Changes
- `wender/learn/episode_trail.py`:
  - Implemented the complete production kernel for `jq2b-j4-episode-trail`.
  - Implemented data records: `EpisodeSpec`, `CheckpointMetadata`, `ExecutedStamp`, `EpisodeTrail`, `DivergenceRecord`, `TrailComparisonResult`.
  - Implemented `CheckedCalendar` for converting committed progress into authored game days.
  - Implemented `WriteSpy` to enforce volatile memory bounds and prevent frame pixel or hook receipt leaks.
  - Implemented `run_episode` following invariants INV J4 1 through INV J4 4:
    - INV J4 1: Spec validation and strict reset verification checking all 8 core components (`core`, `RNG`, `calendar`, `content`, `schema`, `build`, `allocator`, `initial_digest`). Mismatches fail loudly as AUSENTE.
    - INV J4 2: Authored calendar horizon conversion; checkpoint metadata tracking all 9 required fields (`next_input_position`, `next_stream_sequences`, `next_order_seq_id`, `ticket_roster`, `allocator_policy`, `consumed_proposals_digest`, `trusted_session_ref`, `core_rng_ref`, nullable `presentation_ref`). Opaque simulation checkpoint bytes remain in trusted injected storage.
    - INV J4 3: Resume indexing by `next_input_position`; idempotent intent re-check preventing duplicate application of regenerated proposals.
    - INV J4 4: Deterministic trail seal computation excluding volatile diagnostic metrics (PID, host timing, RAM samples).
  - Implemented `compare_trails` locating first missing, divergent, reordered, or duplicate executed stamps, supporting injected canonical-state verification and rejected/unchanged boundaries.
  - Implemented `evaluate_gate_g_j4_4` verifying survival of rejected and unchanged ticks, negative contrast (RNG mutation on reject, omitted unchanged stamps), and positive controls.
- `tests/test_jq2b_j4_episode_trail_implementation.py`:
  - Implemented substantive public-path unit tests exercising `episode_trail.py` without stubs or test-local replacements.
  - Tested spec validation, INV J4 1 reset integrity, INV J4 2 calendar & checkpoint metadata, INV J4 3 resume indexing & idempotence, INV J4 4 determinism & seal immutability.
  - Tested `compare_trails` divergence detection for missing, divergent, reordered, duplicate stamps, and canonical-state verifier.
  - Tested Gate G-J4-4 positive controls and negative contrasts.
  - Tested both source policies (`PolicyAlpha` and `PolicyBeta`) without relabeling.
  - Tested `WriteSpy` leakage prevention and incomplete evidence handling on drift/exhaustion/limits.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j4-episode-trail/a1/result.json`:
  - Structured bridge result record.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j4-episode-trail/a1/report.md`:
  - Structured builder execution report.

## Test output observed
```text
test_both_source_policies_exercised (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_both_source_policies_exercised)
Exercise both source policies (PolicyAlpha and PolicyBeta) through fixtures without relabeling. ... ok
test_compare_trails_first_divergence_detection (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_compare_trails_first_divergence_detection)
compare_trails detects first missing, divergent, reordered, and duplicate stamps. ... ok
test_gate_g_j4_4_rejected_and_unchanged_survival (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_gate_g_j4_4_rejected_and_unchanged_survival)
Acceptance Gate G-J4-4: Rejected/unchanged ticks survive. Negative contrast and positive control. ... ok
test_incomplete_evidence_on_drift_and_exhaustion (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_incomplete_evidence_on_drift_and_exhaustion)
Drift and exhausted policy sequence yield explicit incomplete evidence. ... ok
test_injected_canonical_state_verifier (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_injected_canonical_state_verifier)
compare_trails invokes injected canonical-state verification and detects hash divergence. ... ok
test_inv_j4_1_reset_integrity_and_ausente (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_inv_j4_1_reset_integrity_and_ausente)
INV J4 1: Reset checks 8 components and fails loudly as AUSENTE if mismatched. ... ok
test_inv_j4_2_authored_calendar_horizon_and_checkpoint_metadata (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_inv_j4_2_authored_calendar_horizon_and_checkpoint_metadata)
INV J4 2: Checked calendar converts committed progress to game days; checkpoint metadata names all 9 fields. ... ok
test_inv_j4_3_resume_indexing_and_intent_idempotence (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_inv_j4_3_resume_indexing_and_intent_idempotence)
INV J4 3: Resume is before-input-position indexed; regenerated intents compared and never applied twice. ... ok
test_inv_j4_4_determinism_and_seal_immutability (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_inv_j4_4_determinism_and_seal_immutability)
INV J4 4: Simulation seal is strictly deterministic; volatile PID/RAM samples do not alter seal. ... ok
test_spec_validation (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_spec_validation)
Test strict validation of EpisodeSpec fields, modes, and limits. ... ok
test_write_spy_rejects_leakage (tests.test_jq2b_j4_episode_trail_implementation.TestEpisodeTrailImplementation.test_write_spy_rejects_leakage)
WriteSpy rejects pixel frame leakage or raw receipt leakage. ... ok

----------------------------------------------------------------------
Ran 11 tests in 0.151s

OK
```

Regression tests:
- `tests.test_skill_replay` & `tests.test_jq2a_m7_c1_replay_scorecard_implementation`: Ran 31 tests, OK (0 failures, 0 errors).

## Limitations
- Wave 1 implementation relies purely on injected structural callables, mappings, and memory storage. It does not import sibling JQ2-B modules, Godot binaries, or live CDP implementations.

## ABSENT
- Conductor admission binding is AUSENTE (pending orchestrator dispatch proof).
