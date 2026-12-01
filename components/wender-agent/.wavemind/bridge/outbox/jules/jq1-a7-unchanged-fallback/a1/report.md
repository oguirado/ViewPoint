# Report: jq1-a7-unchanged-fallback / attempt a1

## Source evidence
- Read `wender/act/cdp_executor.py`, `docs/spec/KNOWN_ISSUES_P1_WEB.md`, and `tests/test_cdp_executor.py` at ref `bridge/integration` (commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`).
- PROMPT-ID nonce: `PROMPT-ID jq1-a7-unchanged-fallback a1 b0ed6ccb53b69424`

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `        return False`

## Changes
- `tests/test_jq1_a7_unchanged_fallback.py`:
  - Created test module reproducing WP1-03 pointer-menu vacuous success.
  - Implemented `test_unchanged_snapshot_triggers_coordinates_fallback_when_no_expect` under `@unittest.expectedFailure` to assert that when a JS click leaves AX unchanged on a menuitem `Potencia`, coordinate fallback is attempted at (60, 40) after retries.
  - Implemented `test_unchanged_snapshot_fails_verification_when_no_coordinates_and_no_expect` under `@unittest.expectedFailure` to assert that without coordinate fallback, verification fails on unchanged snapshot despite no `expect`.
- `.wavemind/bridge/outbox/jules/jq1-a7-unchanged-fallback/a1/result.json`: Bridge result descriptor.
- `.wavemind/bridge/outbox/jules/jq1-a7-unchanged-fallback/a1/report.md`: Task execution report.

## Test output observed
```
python3 -m unittest tests.test_jq1_a7_unchanged_fallback
 xx
----------------------------------------------------------------------
Ran 2 tests in 0.002s

OK (expected failures=2)
```

## Limitations
- VM timings are labeled as VM, never MEASURED.
- Tests use stdlib `unittest` and `unittest.mock` offline with `FakeCdp` test double.
- The tests are marked `@unittest.expectedFailure` because the production behavior in `wender/act/cdp_executor.py` currently vacuously succeeds when `expect` is falsy without verifying snapshot changes.

## ABSENT
- None.
