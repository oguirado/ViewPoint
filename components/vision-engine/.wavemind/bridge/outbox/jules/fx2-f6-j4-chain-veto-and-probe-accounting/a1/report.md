# Report for fx2-f6-j4-chain-veto-and-probe-accounting / a1

## Source evidence
- Git commit observed: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- PROMPT-ID: PROMPT-ID fx2-f6-j4-chain-veto-and-probe-accounting a1 78615ff2fe759386
- Files read at ref `bridge/integration`:
  - `eval/v2eval/chain.py` (SHA-256: `d836d52c117b7700bfe0e10a2f3259e5a5c093815df25d494a511174941c891c`)
  - `eval/v2eval/false_flicker_probe.py` (Line 78: `            flicker_indices = np.flatnonzero(cls_array == C_FLICKER)`)
  - `eval/v2eval/postpass.py`
  - `tests/test_v2eval_chain.py`
  - `tests/test_false_flicker_probe.py`
  - `tests/test_jq1_a2_chain_claim_only_veto_gap.py`
  - `tests/test_jq1_a2_false_flicker_probe_buckets.py`

## Evidence answers
- E0 (request_index 0): `d836d52c117b7700bfe0e10a2f3259e5a5c093815df25d494a511174941c891c`
- E1 (request_index 1): `            flicker_indices = np.flatnonzero(cls_array == C_FLICKER)`

## Changes
- Created `tests/test_fx2_f6_j4_chain_veto_and_probe_accounting.py`:
  - **Chain Veto Contracts:** Exercises the real `run_chain` entry point with in-RAM synthetic scene fixtures containing 4 distinct tile roles (`rejected baseline FLICKER`, `genuine tracker FLICKER`, `GM and FL overlap`, `untouched non-FLICKER tile`). Asserts baseline and claim array non-mutation. Tests current behavior in an ordinary test and pins future veto demotion (`cls=2`) contract under `@unittest.expectedFailure # task_id: fx2-f6-s2-flicker-veto-and-fl-v3`.
  - **Probe Accounting Contracts:** Exercises `analyze_false_flicker` across multi-kind scenes (including an all-TP kind `static_clean`), verifying per-kind/summary totals, scene reordering determinism, structured array vs dictionary format equivalence, and pinning future true-positive exclusion contracts under `@unittest.expectedFailure # task_id: fx2-f6-s2-flicker-veto-and-fl-v3`.

## Test output observed
```
python3 -m unittest tests.test_fx2_f6_j4_chain_veto_and_probe_accounting
 .x..xxx
----------------------------------------------------------------------
Ran 7 tests in 0.065s

OK (expected failures=4)
```

Combined suite run:
```
python3 -m unittest tests.test_v2eval_chain tests.test_false_flicker_probe tests.test_jq1_a2_chain_claim_only_veto_gap tests.test_jq1_a2_false_flicker_probe_buckets tests.test_fx2_f6_j4_chain_veto_and_probe_accounting
 .......x..x..x..xxx
----------------------------------------------------------------------
Ran 19 tests in 5.856s

OK (expected failures=6)
```

## Limitations
- Production fix for chain veto demotion and probe TP exclusion is pending in `fx2-f6-s2-flicker-veto-and-fl-v3`.
- Timings labeled VM per guidelines.

## ABSENT
- None.
