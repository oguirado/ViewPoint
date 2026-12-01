# Report: Task jq1-a4-oracle-digest-and-card-vectors / attempt a1

## Source evidence
- Read files at ref `bridge/integration` / observed commit `a07bcaf3b38afbf1518ad21d3bbf6cdcca91447b`:
  - `eval/v2x/gm_v2_oracle.py`
  - `eval/v2x/gm_bands_hv.py`
  - `tests/test_v2x_gm_v2_oracle.py`
  - `.wavemind/bridge/inbox/jules/jq1-a4-oracle-digest-and-card-vectors/a1/task.md`
  - `.wavemind/bridge/inbox/jules/jq1-a4-oracle-digest-and-card-vectors/a1/task.json`

## Evidence answers
- E0 (request_index 0): `417c858c8ea5af0668cf0433c90b33c3b0297013f728fc8d95c5e8cfbd0a0b22`
- E1 (request_index 1): `def expected(module_name, case: dict) -> tuple:`

## Changes
- Created `tests/test_jq1_a4_oracle_digest_and_card_vectors.py`:
  - `test_card_cases_claim_pinning`: Generated 71 conformance cases using seed `0x5EED`. Pinned card cases (`identical_frames`, `large_dy_1088_1920`, `two_motions`, `static_chrome_clock`, `bare_caret`, `flat_window_drag`, `periodic_text`) against expected reference tuples and 2D consensus masks derived from source logic.
  - `test_custom_uint8_fixtures`: Constructed two custom 120x160 uint8 fixtures with `default_rng(403)`, `s=16`, `max_d=32`. Verified Fixture 1 (columns shifted by -4) produces `(1, -4, 0, 0, 8, 10)` and Fixture 2 (rows shifted by -4) produces `(1, 0, -4, 0, 8, 10)`, with independently computed in-bounds changed-tile masks.
  - `test_independent_digest_and_mutants`: Independently serialized 71 digest records using `gm_v2_oracle.digest` record schema, sorted keys, and compact separators. Asserted equality against `oracle.digest("eval.v2x.gm_bands_hv")`. Created score-mutant and mask-mutant delegating stubs that mutate `identical_frames` outputs and verified that both mutant stubs alter the resulting SHA-256 digest.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a4_oracle_digest_and_card_vectors`
- Output:
```text
...
----------------------------------------------------------------------
Ran 3 tests in 7.948s

OK
```

## Limitations
- None.

## ABSENT
- None.
