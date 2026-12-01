# Report for Task vqa-f-x-gm-corners / Attempt a1

## Source evidence
Source read at commit `ce5232659a8b4bc7330a4d7033553a97a8b17141` on ref `bridge/integration`.
Prompt ID line:
`PROMPT-ID vqa-f-x-gm-corners a1 3cf189c7789d84bc`

## Evidence answers
- E0: `83d5a7b5deb88283db53caab519ad1c6e758db7c77896d7d89cfe4a9552ce845`
- E1: ``
- E2: `    prev_sub = prev[py0:py1, px0:px1].astype(np.int64)`

## Changes
- `eval/v2x/gm_corners.py`: Implemented global motion estimation variant `estimate_global_motion` using integer Harris-like corner detection, patch hashing, voting, and SAD overlap verification. Implemented vectorized `consensus_tiles` and `OPS` operation counter and `reset_ops`.
- `tests/test_v2x_gm_corners.py`: Implemented unit tests using `np.random.default_rng` with fixed seeds for textured random scrolls, 1080p 300px scroll, static header/footer, diagonal moves, flat frames, periodic stripes, tile consensus masks, OPS counter reset, and max_d limitation checks.
- `.wavemind/bridge/outbox/jules/vqa-f-x-gm-corners/a1/result.json`: Bridge orchestrator result JSON artifact.
- `.wavemind/bridge/outbox/jules/vqa-f-x-gm-corners/a1/report.md`: Task report deliverable.

## Test output observed
- `python3 -m unittest tests.test_v2x_gm_corners`: Ran 9 tests in 3.211s - OK (returncode 0).
- `python3 -m unittest tests.test_v2proto_global_motion`: Ran 10 tests in 18.946s - OK (returncode 0).
- Harness evaluation: `python3 -m eval.v2eval.run postpasses --help` lists `--variant` and `--quick`. Quick evaluation execution timed out on the VM environment during quick postpass run across 24 scenes, so no benchmark timing or metrics numbers are recorded.

## Limitations
None.

## ABSENT
None.
