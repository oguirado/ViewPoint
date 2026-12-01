# Builder Report for Task vqa-v1-kref-st-proto8 (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `e17229746fee536408a92a8d04af1c94dd3fe5a0`
- Evidence string: `PROMPT-ID vqa-v1-kref-st-proto8 a1 cf3e4d9b5ae1ad7c; read oguirado/vision-engine at ref bridge/integration (commit e17229746fee536408a92a8d04af1c94dd3fe5a0)`
- Bound files read:
  - `eval/v2proto_subtile.py`
  - `eval/v2x/st_block4.py`
  - `eval/v2x/README.md`
  - `tests/test_v2proto_subtile.py`

## Evidence answers
- E0 (request_index 0): `def subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d):`
- E1 (request_index 1): `e9da98cfae0a4f8b9b5d2d15a346dd68a4f169f96bd57182578482f43e34ad04`

## Changes
- Created `tests/test_kref_st_proto8.py`:
  - Implemented `oracle_proto8`: independent brute-force reference oracle for `eval.v2proto_subtile.subtile_motion`.
  - Implemented `oracle_st_block4`: independent brute-force reference oracle for `eval.v2x.st_block4.subtile_motion`.
  - Added unit test cases covering glyph translations within `max_d`, tie-breaking decisions, exposed background, 1000x563 non-standard frame edge tiles, thin structures under 8 changed pixels, and identical frames.
  - Added reference SHA-256 digest constants for 6 fixed seeds (`1001` through `1006`) and unit tests asserting that reference outputs match these pinned digests.
  - Added bug test `test_bug_grid_bounds_mismatch_when_s_overridden` with `@unittest.expectedFailure` documenting `grid_bounds_mismatch_when_s_overridden`.
  - Added native differential test methods `test_native_differential_proto8` and `test_native_differential_st_block4` conditioned on `VQA_K_ST_PROTO8_BIN` and `VQA_K_ST_BLOCK4_BIN` environment variables.

## Test output observed
```
python3 -m unittest tests.test_kref_st_proto8 tests.test_v2proto_subtile tests.test_v2x_st_block4
x....ss........................
----------------------------------------------------------------------
Ran 31 tests in 1.073s

OK (skipped=2, expected failures=1)
```

## Limitations
- Native differential tests are skipped when environment variables `VQA_K_ST_PROTO8_BIN` or `VQA_K_ST_BLOCK4_BIN` are not set.

## ABSENT
- No missing dependencies or unresolvable files.
