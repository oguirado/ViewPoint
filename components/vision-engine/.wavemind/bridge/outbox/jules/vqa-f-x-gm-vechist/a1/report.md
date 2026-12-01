# Report: Global Motion Estimation Variant (`gm_vechist`)

## Source Evidence
- Cloned repository commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141` on ref `bridge/integration`
- Prompt evidence line: `PROMPT-ID vqa-f-x-gm-vechist a1 df2d7f059f52986e`
- Bound source files read:
  - `eval/v2proto_global_motion.py`
  - `tests/test_v2proto_global_motion.py`
  - `eval/v2eval/postpass.py`
  - `eval/v2eval/run.py`
  - `visioncore/change.py`
  - `visioncore/layout.py`
  - `eval/gui_synth/scenes.py`

## Evidence Answers
- E0 (request_index 0): `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- E1 (request_index 1): ``
- E2 (request_index 2): `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_vechist.py`: Implemented global motion estimation using local 32x32 block vector histogramming on a 64-pixel lattice grid. Candidate set formed by 1D projection shifts (top 6 per axis) and local search window radius 8. Includes mode validation (>= 25% of accepted blocks and >= 2x runner-up), integer SAD verification, vectorized `consensus_tiles`, and `OPS` work counter.
- `tests/test_v2x_gm_vechist.py`: Comprehensive unit tests covering random textured vertical/horizontal scrolls, 1080p frame scroll, static header/footer, diagonal moves, flat frames, periodic stripe disambiguation, consensus tile masks, `OPS` accounting, and `max_d` constraints.
- `.wavemind/bridge/outbox/jules/vqa-f-x-gm-vechist/a1/report.md`: Deliverable report.
- `.wavemind/bridge/outbox/jules/vqa-f-x-gm-vechist/a1/result.json`: Deliverable result JSON payload.

## Test Output Observed
- `python3 -m unittest tests.test_v2x_gm_vechist`
  ```text
  .........
  ----------------------------------------------------------------------
  Ran 9 tests in 1.865s

  OK
  ```
- `python3 -m unittest tests.test_v2proto_global_motion`
  ```text
  ..........
  ----------------------------------------------------------------------
  Ran 10 tests in 19.091s

  OK
  ```
- `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant gm=eval.v2x.gm_vechist --quick 4`
  ```text
  VM: Variant: gm=eval.v2x.gm_vechist
  VM: Status: OK
  VM: MOVED recall / precision: 0/1 / AUSENTE
  VM: FLICKER recall / precision: 0/1 / 0/1
  VM: mv_exact: 0/1
  VM: false_relabels_static_jitter_ppm: 0
  VM: silent_miss_ppm: 434725
  VM: python_opcodes: 128398198
  ```

## Limitations
- Sub-pixel motion and non-integer displacements are not supported as the algorithm strictly computes integer pixel shifts.
- Non-translating complex warp or zoom motions will yield `None`.

## ABSENT
- None.
