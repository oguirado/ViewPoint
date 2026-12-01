# Task jq3-r-r1-j21-mutkill-multi-describe-and-fl-v3 Attempt a1 Report

## Source evidence
- PROMPT-ID nonce: d3118a52ae6f924c
- Read ref: `bridge/integration` at commit `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b` (bound commit fe9f110acfe7227af999d51b1c0d1cb8573bd833)

## Evidence answers
- E0 (request_index 0): `9737d4b5404fa9a819332a56e14a116abaaa37eaa992e1776e27f30f24066219`
- E1 (request_index 1): `            "channels": 3, "pixel_format": "rgb24", "storage": "rgb24_raw",`

## Changes
- Created `tests/test_jq3_r_r1_j21_mutkill_multi_describe_and_fl_v3.py`:
  - Contains mutation test harness executing original passing assertions (INV-R1-1) and mutant kills (failing with `AssertionError`) across all 11 catalogued source mutations for `multi_describe` and `fl_v3`.
  - Configures `sys.dont_write_bytecode = True` and cleans up private modules in `finally` blocks (INV-R1-3).
  - Preserves the gap at mutant five.

## Test output observed
```
Ran 11 tests in 0.152s

OK
```

## Limitations
None.

## ABSENT
Nothing absent.
