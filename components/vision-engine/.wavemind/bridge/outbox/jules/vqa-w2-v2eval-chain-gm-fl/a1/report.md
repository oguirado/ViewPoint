# Source evidence
Source read from `bridge/integration` at commit `05f98d8426c99470ee7af941ae3020c0f0d74d95`.
Prompt nonce: `da0a7400e99b0386`.

# Evidence answers
- E0 (request_index 0): `803119b807d0c0c91e73dd70b5d1bd348301b342b7f04710e326e198b8022331`
- E1 (request_index 1): `def run_variants(scenes, specs, budget_ms):`
- E2 (request_index 2): `def apply_claims(baseline, claims):`

# Changes
- `eval/v2eval/chain.py`: Implemented combined post-pass evaluation function `run_chain` and CLI runner evaluating GM pass then FL tracker in chain sequence with claim precedence and per-kind FLICKER FP metrics.
- `tests/test_v2eval_chain.py`: Unit tests covering claim precedence rules for `gm_then_fl` and `fl_then_gm` orders, JSON determinism, FAILED status reporting, and DEV-only scene guard.

# Test output observed
All tests passed successfully:
```
python3 -m unittest tests.test_v2eval_chain tests.test_v2eval.test_plugins
-------------
Ran 13 tests in 4.074s
OK
```

# Limitations
None.

# ABSENT
None.
