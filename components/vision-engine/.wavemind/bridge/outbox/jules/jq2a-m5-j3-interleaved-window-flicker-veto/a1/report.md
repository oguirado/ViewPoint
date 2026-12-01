# Task Report: jq2a-m5-j3-interleaved-window-flicker-veto (attempt a1)

## Source evidence
- `requested_ref`: `bridge/integration`
- `observed_commit`: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- `PROMPT-ID`: `PROMPT-ID jq2a-m5-j3-interleaved-window-flicker-veto a1 ef29cca4d2693331`

## Evidence answers
- E0 (request_index 0): `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe`
- E1 (request_index 1): `"""Deterministic v2.1 integer global motion and whole-real-tile consensus.`
- E2 (request_index 2): `89b21523d756deefc3619e4ba5665a95d2a4d31b3dfc72ef96fb8e39b63df805`
- E3 (request_index 3): `class BaselineFlickerVeto:`

## Changes
- `tests/test_jq2a_m5_j3_interleaved_window_flicker_veto.py`:
  - Created test module implementing Gate G M5 3 contract harness, positive control, negative mutant, per-target window isolation, local sequence gaps, and navigation epoch resets.
  - Applied scoped `_expected_failure_if_owner_absent` decorators to production detector and multi-window chain tests so that unittest discovery remains healthy when owner implementation `jq2a-m5-c1-detector-contexts` has not landed yet.

## Test output observed
- Ran `python3 -m unittest tests.test_jq2a_m5_j3_interleaved_window_flicker_veto -v`:
  - Ran 9 tests in 0.002s.
  - Results: 4 ordinary passes, 1 skipped, 4 expected failures, 0 unexpected successes, 0 failures.

## Limitations
- Production modules `eval.v2x.per_window_detector` and `eval.v2eval.multiwin_chain` are unmerged in this branch; their conformance tests are marked `expectedFailure` until `jq2a-m5-c1-detector-contexts` lands.

## ABSENT
- None.
