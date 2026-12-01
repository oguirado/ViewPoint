# Report for jq2a-m4-j1-window-stream-bank-lifecycle (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- Read directly from local clone at ref `bridge/integration`

## Evidence answers
- E0 (request_index 0): `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1 (request_index 1): `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
- E2 (request_index 2): `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`
- E3 (request_index 3): `    def __init__(self, ws, slots, width, height, rel=REL, _seq0=0):`

## Changes
- `tests/test_jq2a_m4_j1_window_stream_bank_lifecycle.py`: Created contract test suite for WindowStreamBank lifecycle, ring separation, quota admission, epoch advancement, and Gate G M4 1.
- `.wavemind/bridge/outbox/jules/jq2a-m4-j1-window-stream-bank-lifecycle/a1/result.json`: Bridge outbox result JSON.
- `.wavemind/bridge/outbox/jules/jq2a-m4-j1-window-stream-bank-lifecycle/a1/report.md`: Bridge outbox report markdown.

## Test output observed
```
xxxxxx
----------------------------------------------------------------------
Ran 6 tests in 0.002s

OK (expected failures=6)
```

## Limitations
- Owning implementation module `vadapt.window_stream_bank` is not yet present in the target codebase (`jq2a-m4-c1-stream-bank`). Tests are dynamically decorated as expected failure (`@unittest.expectedFailure`) until the owning implementation lands.

## ABSENT
- `vadapt.window_stream_bank` implementation module is ABSENT.
