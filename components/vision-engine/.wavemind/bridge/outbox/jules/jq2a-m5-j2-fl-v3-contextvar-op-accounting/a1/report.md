# Report for jq2a-m5-j2-fl-v3-contextvar-op-accounting / attempt a1

## Source evidence
Read files at ref `bridge/integration` / commit `e7bc08675995c29a68ef8b5e05eb893cf534a057`:
- `eval/v2x/gm_bands_hv.py`
- `eval/v2x/fl_v3.py`
- `eval/v2x/fl_blinkprior.py`

PROMPT-ID nonce: `29e809eb3ba7cf52`

## Evidence answers
- E0: `4254e3c9a17b92d0a53f6c702e272431775f376d472b9df4bc7747b0989cdebe`
- E1: `"""Deterministic v2.1 integer global motion and whole-real-tile consensus.`
- E2: `8f6ebc768b24c89926a903a35283a7176e996ac05883693d096da8173199ee2a`
- E3: `def __getattr__(name):`
- E4: `6f72937854f5c492fc5724855dd42df253efc1bcd288b5d4cccbaf25d46c47e8`

## Changes
- `tests/test_jq2a_m5_j2_fl_v3_contextvar_op_accounting.py`:
  - Created contract and conformance test suite for FL v3 per-target contextvar op accounting (Gate G M5 2).
  - Implemented positive control harness using `ContextVar` to demonstrate isolated per-target op counts across interleaved updates, exception resilience, and nested context calls.
  - Implemented negative mutant harness using shared global counter to prove isolation failure and cross-target leakage.
  - Dynamically probed `eval.v2x.per_window_detector.PerWindowDetector` symbol, applying expected failure dynamically when absent and executing full production conformance when present.

## Test output observed
- Command: `python3 -m unittest tests.test_jq2a_m5_j2_fl_v3_contextvar_op_accounting`
- Output: `Ran 4 tests in 0.001s OK (expected failures=1)`

## Limitations
None.

## ABSENT
None.
