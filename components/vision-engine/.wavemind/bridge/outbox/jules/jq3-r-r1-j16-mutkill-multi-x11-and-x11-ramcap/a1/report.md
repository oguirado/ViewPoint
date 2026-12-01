# Task Report: jq3-r-r1-j16-mutkill-multi-x11-and-x11-ramcap (a1)

## Source evidence
Read files at ref `bridge/integration` (commit `88abd3d70f9dd10dc2468a5d62af7c42a2e9722a`).
Nonce copied into `source_binding.evidence`: `PROMPT-ID jq3-r-r1-j16-mutkill-multi-x11-and-x11-ramcap a1 f8e46c459eb651c0`.

## Evidence answers
- **E0 (request_index 0)**: `bc21e93cd7164ee4db89fb832efb12dbbe6291a76fb8a5181266451f5f16aef5`
- **E1 (request_index 1)**: `            pixel_offset = rtring.data_off(self.slots) + slot * spec.width * spec.height * 3`

## Changes
- Created `tests/test_jq3_r_r1_j16_mutkill_multi_x11_and_x11_ramcap.py`:
  - Exercised asymmetric frames and crop coordinates so coordinate swaps fail.
  - Tested sequence-exhaustion arithmetic, quota-admission boundaries, invalid retry counts, noncontiguous ring layouts, unsupported source kinds, missing screens, token field ordering, source descriptor identities, safe names, and workspace root guards.
  - Added individual mutation-killing test cases for all 15 named catalogue mutations across `vadapt/multi_x11_ramcap.py` and `vadapt/x11_ramcap.py`.

## Test output observed
- Command: `python3 -m unittest tests.test_jq3_r_r1_j16_mutkill_multi_x11_and_x11_ramcap`
- Output: `Ran 19 tests in 0.245s - OK`

## Limitations
None.

## ABSENT
None.
