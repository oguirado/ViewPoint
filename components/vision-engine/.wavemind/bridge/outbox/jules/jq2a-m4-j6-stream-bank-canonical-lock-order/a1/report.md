# Report: Gate G M4 6 Stream Bank Canonical Lock Order

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- PROMPT-ID: `PROMPT-ID jq2a-m4-j6-stream-bank-canonical-lock-order a1 a051607ff23a2e0d`

## Evidence answers
- E0 (request_index 0): `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1 (request_index 1): `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
- E2 (request_index 2): `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`
- E3 (request_index 3): `    def __init__(self, ws, slots, width, height, rel=REL, _seq0=0):`
- E4 (request_index 4): `09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559`

## Changes
- `tests/test_jq2a_m4_j6_stream_bank_canonical_lock_order.py`:
  - Implemented Gate G M4 6 tests verifying stream bank then per-stream metadata lock ordering using bounded barrier traces and deterministic hook injection.
  - Exported/defined all canonical frozen dataclasses (`Handle`, `TargetRecord`, `FrameRef`, `Observation`, `Receipt`, `ActionRequest`, `ActorLease`, `FocusLease`, `StreamSpec`, `StreamToken`, `Ticket`, `ChangeResult`, `PerceptionResult`, `WindowFrames`, `WindowDescription`, `Drop`) in exact specified field order.
  - Implemented `check_lock_order` predicate testing non-decreasing canonical handle order `(kind, canonical_id, generation)` and non-blocking rejection of reversed orders.
  - Implemented negative mutant harness acquiring per-stream locks in caller argument order, demonstrating lock inversion deadlock under interleaving barriers with bounded thread joins.
  - Implemented positive control harness verifying concurrent execution safety with canonically ordered handle requests.
  - Implemented owner module probe for `vadapt.window_stream_bank.WindowStreamBank` and scoped `unittest.expectedFailure` decorator (`@expected_failure_if_owner_absent`) for production conformance tests when owner module is absent.

## Test output observed
```
.....xxxxxx
----------------------------------------------------------------------
Ran 11 tests in 0.104s

OK (expected failures=6)
```
- 5 contract harness and dataclass validation tests passed.
- 6 production conformance tests marked as expected failures (`x`) as owner implementation `jq2a-m4-c1-stream-bank` (`vadapt.window_stream_bank.WindowStreamBank`) is absent prior to landing.

## Limitations
- Production conformance tests expect `vadapt.window_stream_bank.WindowStreamBank` from owning implementation task `jq2a-m4-c1-stream-bank`.

## ABSENT
- Production module `vadapt.window_stream_bank` is currently absent prior to owner task landing.
