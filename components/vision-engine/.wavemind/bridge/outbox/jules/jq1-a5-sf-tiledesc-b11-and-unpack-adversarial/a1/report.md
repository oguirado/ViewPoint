# Task Report: jq1-a5-sf-tiledesc-b11-and-unpack-adversarial (a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Bound source files read:
  - `eval/v2x/sf_tiledesc.py`
  - `tests/test_v2x_sf_tiledesc.py`
  - `tests/test_v2x_sf_claims.py`

## Evidence answers
- **E0** (request_index 0): `f1242128682919fa02869928993c1793ebbfaa101beb3b842600d7979d5bff01`
- **E1** (request_index 1): `    rel_y_q4 = y_q4 - frame_mean_y_q4`
- **E2** (request_index 2): `def _unpack(fingerprint):`

## Changes
- Created `tests/test_jq1_a5_sf_tiledesc_b11_and_unpack_adversarial.py`:
  - Dynamically derives header size and layout offset from `_HEADER` and `_LAYOUT_BYTES`.
  - Added positive control for valid fingerprint unpacking and distance computation.
  - Added negative control ensuring non-bytes inputs (`None`, `int`, `bytearray`, `list`, `str`) raise `TypeError`.
  - Added exhaustive loop testing every header/layout truncation offset `0` through `header_size + layout_bytes - 1`, asserting `ValueError`.
  - Added exhaustive loop testing every hash payload truncation offset up to `len(fp) - 1`, asserting `ValueError`.
  - Added negative controls for bad magic tags, zero dimensions (`width`, `height`, `tile_size`), count mismatches, and trailing bytes.
  - Verified and documented zero-count rejection behavior under the nonempty bag wire contract (`count >= 1`).
  - Included equal corrupt pair negative controls for all adversarial cases to verify `fingerprint_distance` does not bypass validation via the equality shortcut.

## Test output observed
- Command: `python3 -m unittest tests.test_jq1_a5_sf_tiledesc_b11_and_unpack_adversarial`
- VM Execution time: 0.079s (VM timing)
- Result: 9 tests passed cleanly (OK).
- Command: `python3 -m unittest tests.test_v2x_sf_tiledesc tests.test_v2x_sf_claims tests.test_jq1_a5_sf_tiledesc_b11_and_unpack_adversarial`
- VM Execution time: 54.957s (VM timing)
- Result: 27 tests passed cleanly (OK).

## Limitations
- None.

## ABSENT
- None.
