# Source evidence
- Read source ref `bridge/integration` at commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` (fresh clone branch commit).
- Verified `wender/act/cdp_executor.py` and `tests/test_cdp_executor.py`.

# Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `        elif "object" in resolved and obj is None:`

# Changes
- Created `tests/test_jq1_a7_resolve_shapes.py` to pin `_dispatch_ax_op` resolution shape responses and error cases against malformed and successful CDP replies.

# Test output observed
```
........
----------------------------------------------------------------------
Ran 8 tests in 0.001s

OK
```

# Limitations
- None.

# ABSENT
- None.
