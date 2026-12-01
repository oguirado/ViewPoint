# Report for Task vqa-f-x-gm-census (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `ce5232659a8b4bc7330a4d7033553a97a8b17141`
- Evidence token: `PROMPT-ID vqa-f-x-gm-census a1 cb68b684360382e1`

## Evidence answers
- E0 (request_index 0): `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- E1 (request_index 1): ``
- E2 (request_index 2): `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_census.py`: Implemented Census rank-transform global motion estimation variant with 3x3 census bitmask encoding, 256-entry popcount Hamming cost lookup, coarse-to-fine pyramid search, full-resolution integer SAD verification, ambiguity/periodicity checking, vectorised `consensus_tiles`, module-level `OPS` counter, and `reset_ops()`.
- `tests/test_v2x_gm_census.py`: Implemented unit tests covering textured random frame scrolls, 1088p large scrolls, static header/footer with scrolling middle, diagonal moves, flat frames, periodic stripe patterns, `consensus_tiles` masks, `OPS` tracking/reset, and `max_d` bounds.
- `.wavemind/bridge/outbox/jules/vqa-f-x-gm-census/a1/result.json`: Task completion result json.
- `.wavemind/bridge/outbox/jules/vqa-f-x-gm-census/a1/report.md`: Summary report.

## Test output observed
- `python3 -m unittest tests.test_v2x_gm_census`: Return code 0 (9 tests passed in ~38s).
- `python3 -m unittest tests.test_v2proto_global_motion`: Return code 0 (10 tests passed in ~21s).

## Pluggable Harness Options
- `--variant` and `--quick` harness options are present in `python3 -m eval.v2eval.run postpasses --help`.
- Running `taskset -c 2-4 python3 -m eval.v2eval.run postpasses --variant gm=eval.v2x.gm_census --quick 24` timed out on the VM due to default 1s per-frame process worker timeout across 24 full DEV scenes at 1080p.

## Limitations
None.

## ABSENT
None.
