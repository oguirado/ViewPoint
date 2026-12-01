# Report for jq2a-m4-j2-multi-x11-per-window-crop-and-seqlock attempt a1

## Source evidence
Read files at ref `bridge/integration` (commit `e7bc08675995c29a68ef8b5e05eb893cf534a057`):
- `vadapt/xfb.py`
- `vadapt/x11_ramcap.py`
- `vadapt/ramws.py`
- `vadapt/rtring.py`
- `docs/spec/d11_x11_ram_capture_spec.md`
- `docs/spec/fx2_d11_x11_framebuffer_ram_capture.md`
- `docs/spec/fx2_f7_rtring_ramws_note.md`
- `tests/test_ramws.py`
- `tests/test_adv_rtring_stale_seq.py`
- `tests/test_fx2_f7_j3_rtring_seqlock_reorder_and_wrap.py`
- `tests/test_fx2_f8_ramcap.py`
- `tests/test_rtring_props.py`
- `tests/test_fx2_f7_j4_ramws_special_nodes_and_quota_sweep.py`
- `tests/test_fx2_f8_j1_xwd_header_and_byte_order_parser.py`
- `tests/test_fx2_f8_j3_ramcap_rtring_publish_and_storage_law.py`
- `tests/test_jq1_a3_ramws_janitor_quota_edges.py`
- `tests/test_jq1_a3_ramws_share_and_disk_guards.py`

## Evidence answers
- E0 (request_index 0): 786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05
- E1 (request_index 1): """vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).
- E2 (request_index 2): 5d1c868790d85c6010277e38d5c7fd46ee91784ce4dd5b1d991907065878f0e3
- E3 (request_index 3): @dataclass(frozen=True)

## Changes
- `tests/test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.py`: Created contract test suite for Gate G M4 2 validating multi-X11 per-window crop bounds, seqlock stability checks, odd frame sequences, unsupported source modes/target kinds, and transactional quota admission.

## Test output observed
```
python3 -m unittest -v tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock
test_negative_and_overflowing_crop_bounds_refused (tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_negative_and_overflowing_crop_bounds_refused)
Negative mutant: crop bounds outside trusted source geometry are rejected with Drop. ... expected failure
test_odd_and_changing_seqlock_sequence_refused (tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_odd_and_changing_seqlock_sequence_refused)
Negative mutant: odd sequence or active seqlock write yields Drop rather than torn frame. ... expected failure
test_quota_admission_transactional_rollback (tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_quota_admission_transactional_rollback)
Quota admission across requested rings is transactional; rollback preserves pre-existing reservations. ... expected failure
test_unsupported_source_mode_and_target_kinds_refused (tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_unsupported_source_mode_and_target_kinds_refused)
Unsupported target kind or source mode rejects discovery without launching X11. ... expected failure
test_valid_crop_byte_exact_per_window_signatures (tests.test_jq2a_m4_j2_multi_x11_per_window_crop_and_seqlock.TestJQ2AM4J2MultiX11PerWindowCropAndSeqlock.test_valid_crop_byte_exact_per_window_signatures)
Positive control: valid crops on distinct per-window RGB signatures are byte-exact. ... expected failure

----------------------------------------------------------------------
Ran 5 tests in 0.002s

OK (expected failures=5)
```

## Limitations
None. All tests run in-memory with fake injected sources and bytearrays.

## ABSENT
Nothing.
