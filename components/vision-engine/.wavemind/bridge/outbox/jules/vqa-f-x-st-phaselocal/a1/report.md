# Report for task vqa-f-x-st-phaselocal (attempt a1)

## Source evidence
Read repository `oguirado/vision-engine` from branch `bridge/integration` at commit `ce5232659a8b4bc7330a4d7033553a97a8b17141`.
Nonce: `9c59756ce7b399c9`.

## Evidence answers
- **E0 (request_index 0)**: `7edbf6df2e3adb8a853b83d65f23503f235e5c6eb61e39fa0e26c06a6e43ee68`
- **E1 (request_index 1)**: `            if by + 8 > H or bx + 8 > W:`
- **E2 (request_index 2)**: `EDGE_RULE = 'whole destination tile must equal in-bounds translated previous pixels; exposed or moving-edge tiles are CHANGED'`

## Changes
- `eval/v2x/st_phaselocal.py`: Implemented sub-tile motion estimation function `subtile_motion(prev_luma, cur_luma, s, tile_xy, max_d)` using 2D FFT local phase correlation on mean-subtracted 3x3 neighbourhood windows. Added candidate deduplication across FFT integer peaks (up to top 4 distinct peaks evaluated with both signed interpretations inside `max_d`), strict hard rule (`EDGE_RULE`) verification forbidding source pixels outside frame boundaries or zero-shift equivalence, module-level `OPS` counter, and `reset_ops()` function.
- `tests/test_v2x_st_phaselocal.py`: Created unit tests covering caret motion, border crossing, text carrier motion, window drag, exposed scroll bottom tile, typing steps, flat/unchanged tiles, non-multiple-of-8 heights, max_d boundaries, ambiguous flat-background cases, and OPS counter functionality.

## Test output observed
1. `python3 -m unittest tests.test_v2x_st_phaselocal`:
```text
...........
----------------------------------------------------------------------
Ran 11 tests in 0.040s

OK
```

2. `python3 -m unittest tests.test_v2proto_subtile`:
```text
.....
----------------------------------------------------------------------
Ran 5 tests in 0.022s

OK
```

3. Harness execution: `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant st=eval.v2x.st_phaselocal --quick 24`:
- Variant: `st=eval.v2x.st_phaselocal` (VM)
- Status: `OK` (VM)
- Python ops: `12257` (VM)
- False relabels static jitter ppm: `0` (VM)
- Diagnostic seconds: `0.029889737999837962` (VM)
- Module sha256: `fb2012ec2ced2cef63ab555858e0464cc0b8af673986a3f78bfa70e6559a09ed` (VM)

## Limitations
- Local phase correlation uses 2D FFT on 3x3 tile neighbourhood windows; when small features (e.g. 2x16 caret) move on the extreme frame border where translation source requires out-of-bounds pixels (`x_prev < 0`), the hard rule (`EDGE_RULE`) strictly rejects claiming the motion to prevent false claims on uncovered background.
- Pure FFT phase correlation in sparse windows requires sufficient non-zero pixel variance to form a strong frequency-domain cross-power spectrum; flat or zero-variance windows return `None`.

## ABSENT
Nothing absent.
