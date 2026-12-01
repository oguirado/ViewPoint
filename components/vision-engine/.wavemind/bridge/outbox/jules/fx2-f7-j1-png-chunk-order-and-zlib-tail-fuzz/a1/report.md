# Task Report: fx2-f7-j1-png-chunk-order-and-zlib-tail-fuzz

## Source evidence
Read source files at ref `bridge/integration` (commit `f4cf3965493a052afbb7b704f94e531c98b84d30`):
- `visioncore/decode.py`
- `tests/test_adv_png_chunk_families.py`
- `tests/test_decode_malformed_fuzz.py`
- `tests/test_jq1_a3_decode_png_chunk_invariants.py`
- `tests/test_decode.py`
- `tests/test_decode_fast.py`
- `docs/spec/DECODE_SPEC.md`

PROMPT-ID: PROMPT-ID fx2-f7-j1-png-chunk-order-and-zlib-tail-fuzz a1 70712c7fb04d0200

## Evidence answers
- E0 (request_index 0): `e111c12d9cd300758e578b217030c9d532e2b1393bbec703110e64e578d679d5`
- E1 (request_index 1): `# @module {"id":"vc.decode","layer":1,"stage":"L1","owner":"ARCH","deps":["vc.errors"],"book":"HB-VC-a0-arch"}`

## Changes
- `tests/test_fx2_f7_j1_png_chunk_order_and_zlib_tail_fuzz.py`: Created test suite containing nonduplicate B3 contract unit tests for deferred fix `fx2-f7-visioncore-decode-and-parallel-invariants`. The suite includes:
  - `test_adjacent_idat_split_matrix_passing_controls`: Tests valid deterministic multi-way adjacent IDAT splits and verifies fast-path eligibility and negative CRC rejection.
  - `test_ancillary_text_before_and_after_idat_run_passing_controls`: Tests ancillary `tEXt` chunk before, after, and both before and after an IDAT run, verifying `_simple_png` evaluates to `False`, while `png` and `png_fast` decode correctly.
  - `test_fast_path_eligibility_agreement`: Tests alignment of canonical fast-path eligibility between `png` and `_simple_png`.
  - `@unittest.expectedFailure` tests:
    - `test_resumed_idat_run_after_ancillary_text_expected_failure`: Resumed IDAT run after `tEXt` termination.
    - `test_second_zlib_stream_tail_hidden_in_single_idat_expected_failure`: Second complete zlib stream hidden at the tail of a single IDAT chunk.
    - `test_second_zlib_stream_at_adjacent_idat_split_boundaries_expected_failure`: Second complete zlib stream appended across adjacent IDAT split boundaries.
    - `test_second_zlib_stream_in_separate_idat_chunk_expected_failure`: Second complete zlib stream in a separate IDAT chunk.
    - `test_second_zlib_stream_interleaved_with_ancillary_text_expected_failure`: Second complete zlib stream interleaved with an ancillary `tEXt` chunk.

## Test output observed
All timing labels marked as [VM]:
- `python3 -m unittest tests.test_fx2_f7_j1_png_chunk_order_and_zlib_tail_fuzz`:
  Ran 8 tests in 0.038s [VM], OK (expected failures=5).
- Combined decoder test suite (`tests.test_fx2_f7_j1_png_chunk_order_and_zlib_tail_fuzz tests.test_adv_png_chunk_families tests.test_decode_malformed_fuzz tests.test_jq1_a3_decode_png_chunk_invariants tests.test_decode`):
  Ran 47 tests in 0.089s [VM], OK (expected failures=16).

## Limitations
None. All tests execute purely in-memory using standard library and numpy dependencies without writing files to disk.

## ABSENT
None.
