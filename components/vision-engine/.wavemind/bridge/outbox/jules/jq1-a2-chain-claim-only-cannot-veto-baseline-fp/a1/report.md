# Report for jq1-a2-chain-claim-only-cannot-veto-baseline-fp / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Evidence: PROMPT-ID jq1-a2-chain-claim-only-cannot-veto-baseline-fp a1 7651ab7a5633f020

## Evidence answers
- E0 (request_index 0): `d836d52c117b7700bfe0e10a2f3259e5a5c093815df25d494a511174941c891c`
- E1 (request_index 1): `                gm_mask = out_gm["cls"] != b_frame["cls"]`

## Changes
- `tests/test_jq1_a2_chain_claim_only_veto_gap.py`: Added adversarial regression unit test suite for DEF-A2-01.
  - Built a 4-tile setup with baseline classes `[4, 4, 2, 0]`, GM output `[4, 4, 3, 0]`, and `FlickerTracker` fed distinct hashes emitting no class-4 claims.
  - Pinned current positive-claim-only chain behavior under `gm_then_fl` precedence yielding `[4, 4, 3, 0]` where FL fails to veto baseline false FLICKER tiles.
  - Tested `annotate_flicker_fp` at aggregate and per-kind levels, asserting exact column 4 total minus diagonal in both `flicker_false_positives` and `flicker_fp` aliases.
  - Added a `@unittest.expectedFailure` test referencing `DEF-A2-01` that asserts the desired veto contract demotes rejected baseline FLICKER tiles to CHANGED (`2`), expecting `[2, 2, 3, 0]`.

## Test output observed
```
python3 -m unittest tests.test_jq1_a2_chain_claim_only_veto_gap
.x.
----------------------------------------------------------------------
Ran 3 tests in 0.033s

OK (expected failures=1)
```

## Limitations
- None.

## ABSENT
- None.
