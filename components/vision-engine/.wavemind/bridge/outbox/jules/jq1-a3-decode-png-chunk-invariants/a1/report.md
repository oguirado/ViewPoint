# Task Report: jq1-a3-decode-png-chunk-invariants / a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Evidence binding: `PROMPT-ID jq1-a3-decode-png-chunk-invariants a1 ab6e1a83ad5be786; VM git clone commit 9ad5c5181fdd1d013eac069631d5db0e1557aedc at ref bridge/integration`

## Evidence answers
- E0: `e111c12d9cd300758e578b217030c9d532e2b1393bbec703110e64e578d679d5`
- E1: `        elif typ == b"IHDR":`

## Changes
- Created `tests/test_jq1_a3_decode_png_chunk_invariants.py`: Added 5 unit tests for `visioncore.decode.png` chunk invariants using in-memory byte streams built with `struct` and `zlib.crc32`:
  1. `test_b3_initial_invalid_ihdr_followed_by_valid_ihdr` (`@expectedFailure`): Asserts `E_VC_PNG` for initial 9999x9999 IHDR followed by valid 4x4 IHDR.
  2. `test_b3_valid_ihdr_duplicated_after_idat` (`@expectedFailure`): Asserts `E_VC_PNG` for valid IHDR duplicated after IDAT but before IEND.
  3. `test_b3b_appended_bytes_after_iend` (`@expectedFailure`): Asserts `E_VC_PNG` when 16 non-PNG bytes are appended after IEND.
  4. `test_passing_control_split_idat_chunks` (passing control): Asserts decoded pixels match original buffer when IDAT body is split into 1-byte IDAT chunks with recomputed CRCs.
  5. `test_b3_classifier_gap_simple_png_post_idat_duplicate_ihdr` (`@expectedFailure`): Asserts `_simple_png` returns `False` for post-IDAT duplicate IHDR header.
- Created `.wavemind/bridge/outbox/jules/jq1-a3-decode-png-chunk-invariants/a1/result.json`: Bridge result deliverable.
- Created `.wavemind/bridge/outbox/jules/jq1-a3-decode-png-chunk-invariants/a1/report.md`: Task report deliverable.

## Test output observed
```
$ python3 -m unittest tests.test_jq1_a3_decode_png_chunk_invariants
xxxx.
----------------------------------------------------------------------
Ran 5 tests in 0.002s

OK (expected failures=4)
```

VM timing: execution completed in 0.002s (VM).

## Limitations
None.

## ABSENT
None.
