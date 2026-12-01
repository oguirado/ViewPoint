# Report: vqa-f-decode-malformed-fuzz / a1

## Source evidence
Read source at ref `bridge/integration`, observed commit `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`.
PROMPT-ID: PROMPT-ID vqa-f-decode-malformed-fuzz a1 5468d8a7d37525ed

## Evidence answers
- E0 (request_index 0): `e111c12d9cd300758e578b217030c9d532e2b1393bbec703110e64e578d679d5`
- E1 (request_index 1): `def _bad(reason):`

## Changes
- `tests/test_decode_malformed_fuzz.py`: Created new test suite containing fixed-seed fuzz and negative-path tests for S0 PNG decoder functions in `visioncore/decode.py` (`_bad`, `_chunks`, `_wavefront`, `unfilter`, `png`). Includes expected failure test for duplicate IHDR bug in `png()`.
- `.wavemind/bridge/outbox/jules/vqa-f-decode-malformed-fuzz/a1/report.md`: Deliverable report.
- `.wavemind/bridge/outbox/jules/vqa-f-decode-malformed-fuzz/a1/result.json`: Deliverable result metadata.

## Test output observed
- Command: `python3 -m unittest tests.test_decode_malformed_fuzz`
  Return code: 0 (VM)
  Output:
  ```
  ..x...
  ----------------------------------------------------------------------
  Ran 6 tests in 0.045s

  OK (expected failures=1)
  ```
- Command: `python3 -m unittest tests.test_decode tests.test_decode_fast`
  Return code: 0 (VM)
  Output:
  ```
  ...........s...sss...
  ----------------------------------------------------------------------
  Ran 21 tests in 0.069s

  OK (skipped=4)
  ```

## Real Bug Discovered
During fuzzing of `png()`, duplicate IHDR chunks (`dup_ihdr`) mutation revealed that `png()` accepts PNG data with duplicate IHDR chunks without raising a `VqaError` (because `_chunks` yields every chunk and `png()` overwrites `ihdr` with the last IHDR seen, then proceeds to decode). Per the PNG specification, duplicate IHDR chunks are invalid. This test is kept and marked with `@unittest.expectedFailure` as `test_png_fuzz_duplicate_ihdr_bug`.

## Limitations
None.

## ABSENT
None.
