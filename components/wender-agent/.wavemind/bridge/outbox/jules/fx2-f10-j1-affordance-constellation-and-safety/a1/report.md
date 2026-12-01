# Report for Task fx2-f10-j1-affordance-constellation-and-safety (attempt a1)

## Source evidence
- Observed ref: `bridge/integration`
- Observed commit SHA: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Source read via VM clone at commit `97a66e90c7b7886fefb9a969189363274b8f1213`.
- Evidence nonce string: `PROMPT-ID fx2-f10-j1-affordance-constellation-and-safety a1 b88044c5469cba95`

## Evidence answers
- E0: `3d22998d09824673c55e4916abae3646432b267eb94ffa4f50d98e267dc866db`
- E1: `# JQ1 A5: pixel affordance constellation reference contract`

## Changes
- `tests/test_fx2_f10_j1_affordance_constellation_and_safety.py`: Created test module exercising `reference_detect` and `to_state` through schema validation, canonical serialization (`schema.dumps`), irreversible admission controls (`irreversible_allowed`), pixel-identical controls under differing hidden enabled labels, repeated-glyph independent-group counting, forced unequal-payload pair-hash collisions, distinct landmark recovery, and anchor-order invariance. Missing production affordance module/methods are decorated with `@unittest.expectedFailure`.

## Test output observed
- Gate execution: `python3 -m unittest tests.test_fx2_f10_j1_affordance_constellation_and_safety tests.test_jq1_a5_affordance_constellation_spec tests.test_jq1_a5_state_schema_vision_kind`
- Result: Ran 41 tests in 1.108s, OK (expected failures=9).
- VM timings: 1.108s total runtime in VM sandbox environment.

## Limitations
- Production PERCEIVE-V module `wender.perceive.affordance` is not yet present in `bridge/integration` (its owning fix `fx2-f10-perceive-v-affordance-bridge-and-schema` is in this batch). Production integration tests are decorated with `@unittest.expectedFailure` until promoted by the integrator.

## ABSENT
- None. All requested evidence and source files were accessible.
