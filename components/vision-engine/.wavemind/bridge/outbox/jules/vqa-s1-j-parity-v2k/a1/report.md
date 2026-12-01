# Report for task vqa-s1-j-parity-v2k / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9637587da02809d2600a8cef0dc99b596e36a046`
- PROMPT-ID evidence line: `PROMPT-ID vqa-s1-j-parity-v2k a1 8ff7e0dca77af273`

## Evidence answers
- E0 (request_index 0): `3d4adc0a822f41d1c0f50ecd1884c0e1de0d048bb09f8a245cd0549ada2f3d04`
- E1 (request_index 1): `                            v = vector(module.subtile_motion(prev, cur, grid.s,`
- E2 (request_index 2): `def subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d):`

## Changes
- `eval/native_parity_v2k.py`: Built host instrument `check()` and CLI runner for judging V2EVAL2 `st` and `gm` plugin modules against Python reference implementations under read-only array constraints and identity reuse phases.
- `tests/test_native_parity_v2k.py`: Implemented unit tests for self-parity checks (`eval.v2proto_subtile`, `eval.v2x.st_block4`, `eval.v2proto_global_motion`) and detection of mutant candidate modules.

## Test output observed
```
.......
----------------------------------------------------------------------
Ran 7 tests in 79.064s

OK
```

## Limitations
None.

## ABSENT
None.
