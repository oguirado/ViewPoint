# Task Report: jq1-a7-insert-unicode / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- PROMPT-ID nonce: `1d153171666aad6a`
- Source binding evidence: `PROMPT-ID jq1-a7-insert-unicode a1 1d153171666aad6a; git rev-parse HEAD f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `JS_BY_OP = {`

## Changes
- `tests/test_jq1_a7_insert_unicode.py`: Added test suite pinning WP1-03 literal insertion (`op`: `insert_text`, text: `"preguntá 你好 🌍\n"`). Tests require focused intended target, single `Input.insertText` payload containing full unicode string with combining accent and newline, no `Input.dispatchKeyEvent` calls, no `this.value =` JS assignment, and verification against `target_states` busy state. Defective/missing implementation is annotated with `@unittest.expectedFailure`.

## Test output observed
VM execution:
```
$ python3 -m unittest tests.test_jq1_a7_insert_unicode
.xx
----------------------------------------------------------------------
Ran 3 tests in 0.002s

OK (expected failures=2)
```

## Limitations
VM timings are VM, never MEASURED.

## ABSENT
None.
