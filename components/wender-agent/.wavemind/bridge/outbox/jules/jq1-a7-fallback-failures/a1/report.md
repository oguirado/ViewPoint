# Task Report: jq1-a7-fallback-failures (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Nonce: `198151c8e1b29a70`
- Cloned in VM environment at ref `bridge/integration`.

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `        receipt = {`

## Changes
- `tests/test_jq1_a7_fallback_failures.py`: Created new test suite to pin coordinate fallback failure receipts when AX operations fail (`Runtime.callFunctionOn` raises `RuntimeError("blocked")`) with `retries=1` and `allow_coordinates=True`. The tests cover:
  1. `test_fallback_failure_empty_box`: Target element box is missing (`DOM.getBoxModel` returns `{}`). Asserts fallback failure receipt with `ok=0`, `verified=0`, `path="coordinates"`, `attempts=2`, and non-empty `error`.
  2. `test_fallback_failure_mousePressed_exception`: CDP raises an exception during `mousePressed`. Asserts that no `mouseReleased` event was dispatched (noting cleanup risk), and validates the receipt.
  3. `test_fallback_failure_complete_pointer_triple_unchanged_state`: Mouse events (`mouseMoved`, `mousePressed`, `mouseReleased`) dispatch completely, but post-action state verification fails due to unchanged `pressed: "false"`.
  All receipts were validated to match pre/post snapshot hashes, contain exact keys without floats, and serialize via `wender.state.schema.dumps`.

## Test output observed
```
...
----------------------------------------------------------------------
Ran 3 tests in 0.001s

OK
```

Full repository test suite output:
```
----------------------------------------------------------------------
Ran 186 tests in 4.219s

OK (skipped=10, expected failures=4)
```

## Limitations
None.

## ABSENT
Nothing is absent; all required evidence and test conditions were established.
