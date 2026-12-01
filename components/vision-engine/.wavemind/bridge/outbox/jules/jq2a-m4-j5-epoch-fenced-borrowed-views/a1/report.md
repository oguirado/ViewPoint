# Report for jq2a-m4-j5-epoch-fenced-borrowed-views (attempt a1)

## Source evidence
- Clone source ref: `bridge/integration`
- Observed commit: `e7bc08675995c29a68ef8b5e05eb893cf534a057`
- PROMPT-ID: `PROMPT-ID jq2a-m4-j5-epoch-fenced-borrowed-views a1 3fc0ce55ec6b999b`

## Evidence answers
- E0 (request_index 0): `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1 (request_index 1): `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`
- E2 (request_index 2): `dca82b38f295cf010a9401d8a5edfc55ae348ef0956de607c59834e3539fb162`
- E3 (request_index 3): `Limit [H]: Python cannot emit ARM acquire/release fences (stlr/ldar, dmb ish); mmap stores/loads are program-ordered`

## Changes
- `tests/test_jq2a_m4_j5_epoch_fenced_borrowed_views.py`: Created unit test suite implementing contract harness for Gate G M4 5 (retained frame exactness after wraparound, pixel mutation, and stream resize), validating canonical dataclass field orders, killing unguarded-view negative mutant vs positive control, and probing `vadapt.window_stream_bank` with conditional `unittest.expectedFailure` wrappers.

## Test output observed
```
test_negative_mutant_unguarded_view_killed (tests.test_jq2a_m4_j5_epoch_fenced_borrowed_views.TestEpochFencedBorrowedViewsContract.test_negative_mutant_unguarded_view_killed) ... ok
test_positive_control_owned_copy_survives_wrap_and_resize (tests.test_jq2a_m4_j5_epoch_fenced_borrowed_views.TestEpochFencedBorrowedViewsContract.test_positive_control_owned_copy_survives_wrap_and_resize) ... ok
test_target_dataclasses_field_order (tests.test_jq2a_m4_j5_epoch_fenced_borrowed_views.TestEpochFencedBorrowedViewsContract.test_target_dataclasses_field_order) ... ok
test_unknown_foreign_borrow_quota_and_reuse_fencing (tests.test_jq2a_m4_j5_epoch_fenced_borrowed_views.TestEpochFencedBorrowedViewsContract.test_unknown_foreign_borrow_quota_and_reuse_fencing) ... ok
test_owner_exports_required_symbols (tests.test_jq2a_m4_j5_epoch_fenced_borrowed_views.TestWindowStreamBankOwnerConformance.test_owner_exports_required_symbols) ... expected failure
test_owner_retained_frame_remains_exact_after_wrap_and_resize (tests.test_jq2a_m4_j5_epoch_fenced_borrowed_views.TestWindowStreamBankOwnerConformance.test_owner_retained_frame_remains_exact_after_wrap_and_resize) ... expected failure
test_owner_unknown_foreign_borrows_retain_quota_and_block_reuse (tests.test_jq2a_m4_j5_epoch_fenced_borrowed_views.TestWindowStreamBankOwnerConformance.test_owner_unknown_foreign_borrows_retain_quota_and_block_reuse) ... expected failure

----------------------------------------------------------------------
Ran 7 tests in 0.002s

OK (expected failures=3)
```

## Limitations
- Owning module `vadapt.window_stream_bank` is not yet merged; owner probing tests are marked as `expectedFailure` until the implementation lands.

## ABSENT
- None.
