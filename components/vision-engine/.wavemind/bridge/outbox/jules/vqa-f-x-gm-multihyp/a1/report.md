# Task Report: Global Motion Multi-Hypothesis Estimator (vqa-f-x-gm-multihyp)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- Mode: `vm_clone`
- Evidence: `PROMPT-ID vqa-f-x-gm-multihyp a1 d9c539238df85d52`

## Evidence answers
- E0 (request_index 0): `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- E1 (request_index 1): ``
- E2 (request_index 2): `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_multihyp.py`: Implemented global motion estimation via multi-hypothesis SAD with alias rejection and vectorized `consensus_tiles` calculation.
- `tests/test_v2x_gm_multihyp.py`: Added unit tests covering vertical/horizontal scrolls, 1080p, header/footer bands, diagonal drag, flat frames, periodic patterns, tile consensus, OPS counting, and max_d limits.

## Test output observed
- `python3 -m unittest tests.test_v2x_gm_multihyp` -> return code 0 (10 tests passed).
- `python3 -m unittest tests.test_v2proto_global_motion` -> return code 0 (10 tests passed).
- `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant gm=eval.v2x.gm_multihyp --quick 4` -> executed cleanly across scenes.

## Limitations
- None.

## ABSENT
- None.
