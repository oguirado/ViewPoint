# Report: Gate G M4 3 - Multi-Ring Quota Accounting

Task: `jq2a-m4-j3-ramws-multi-ring-quota-accounting`
Attempt: `a1`

## Source evidence

Read bound source files at ref `bridge/integration` (commit `e7bc08675995c29a68ef8b5e05eb893cf534a057`).

## Evidence answers

- E0: `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1: `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
- E2: `09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559`
- E3: `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`
- E4: `    def __init__(self, ws, slots, width, height, rel=REL, _seq0=0):`

## Changes

- Created `tests/test_jq2a_m4_j3_ramws_multi_ring_quota_accounting.py` implementing test suite for Gate G M4 3 (Quota rollback conserves live reservations). Probes `vadapt.window_stream_bank` and symbol `WindowStreamBank`. Applies conditional `unittest.expectedFailure` wrapper when the owner module is absent.

## Test output observed

```
xxxxx
----------------------------------------------------------------------
Ran 5 tests in 0.002s

OK (expected failures=5)
```

## Limitations

Owner module `vadapt.window_stream_bank` is not yet merged; tests pass as expected failures.

## ABSENT

No external services, X servers, or hardware zero-copy guarantees were used.
