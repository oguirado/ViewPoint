# Task Report: jq2a-m4-j4-zero-torn-concurrent-window-reads

## Source evidence
- Observed commit: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- Requested ref: `bridge/integration`
- Read evidence: `PROMPT-ID nonce b7b03f4ca6007877; how you read the source: git rev-parse HEAD e7bc08675995c29a68ef8b5e05eb893cf534a057`

## Evidence answers
- E0 (request_index 0): `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1 (request_index 1): `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
- E2 (request_index 2): `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`
- E3 (request_index 3): `        if self._closed:`

## Changes
- `tests/test_jq2a_m4_j4_zero_torn_concurrent_window_reads.py`:
  - Created test module probing `vadapt.window_stream_bank` and symbols (`WindowStreamBank`, `Handle`, `StreamSpec`, `StreamToken`, `FrameRef`, `Drop`).
  - Added fallback canonical frozen dataclasses for structural reference.
  - Implemented unit test cases covering positive control delivery, Gate G M4 4 / step hook sequence/CRC corruption detection, INV-M4-1 single-writer rings and supported target kinds, INV-M4-2 transactional quota admission and rollback, INV-M4-3 bounded-retry drops without sleeps, and canonical handle ordering.
  - Applied conditional `unittest.expectedFailure` wrapper when owner module/symbols are absent, which will automatically unwrap and enforce pass criteria when owner module lands.

## Test output observed
```
test_canonical_handle_order_and_lock_order_checks (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_canonical_handle_order_and_lock_order_checks)
Multi-stream operations validate canonical handle order before taking metadata locks. ... expected failure
test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_gate_g_m4_4_step_hook_torn_frame_detected_and_dropped)
Gate G M4 4: Step hook alters ring/sequence during read, causing torn frame revalidation failure to return Drop. ... expected failure
test_inv_m4_1_generation_change_advances_epoch (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_1_generation_change_advances_epoch)
INV-M4-1: Changing handle generation or geometry via resize advances epoch and invalidates old tokens. ... expected failure
test_inv_m4_1_separate_single_writer_rings_and_supported_kinds (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_1_separate_single_writer_rings_and_supported_kinds)
INV-M4-1: Separate single-writer rings, increasing frame_seq, epoch geometry, handle generation identity. ... expected failure
test_inv_m4_2_transactional_quota_admission_exact_accounting (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_2_transactional_quota_admission_exact_accounting)
INV-M4-2: Quota admission is transactional across requested rings and accounts reservations exactly once. ... expected failure
test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_inv_m4_3_bounded_retries_yield_explicit_drops_no_sleep)
INV-M4-3: Repeated sequence validation and CRC verification precede delivery; bounded retries yield Drop. ... expected failure
test_positive_control_stable_ram_slots_delivered (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_positive_control_stable_ram_slots_delivered)
Positive control: Stable RAM slots published and read without corruption yield valid FrameRef. ... expected failure
test_record_classes_field_order_and_immutability (tests.test_jq2a_m4_j4_zero_torn_concurrent_window_reads.TestZeroTornConcurrentWindowReads.test_record_classes_field_order_and_immutability)
Validate canonical frozen dataclass record field contracts and immutability. ... expected failure

----------------------------------------------------------------------
Ran 8 tests in 0.003s

OK (expected failures=8)
```

## Limitations
- Owning production module `vadapt.window_stream_bank` has not landed yet in `bridge/integration`; tests currently report expected failures as expected until the owner module lands.

## ABSENT
- None.
