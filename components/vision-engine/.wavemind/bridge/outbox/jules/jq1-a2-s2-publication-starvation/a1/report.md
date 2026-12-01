# Report for jq1-a2-s2-publication-starvation / a1

## Source evidence
- `visioncore/change.py` at commit 84a4be285127646232f3711c1a64b4cedb848865 (ref `bridge/integration`). SHA-256: `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`.
- `visioncore/desc.py`
- `visioncore/grid.py`
- `visioncore/params.py`
- `docs/spec/FLICKER_MOTION_DISCRIMINANT.md`

## Evidence answers
- E0: `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- E1: `        cand_base = active & ~flicker`

## Changes
- `tests/test_jq1_a2_s2_publication_starvation.py`: Constructed synthetic adversarial tests for DEF-A2-02 (S2 global-motion publication starvation and repeated-offer trap) on a 64x64 grid with tile size 16. Includes precondition checks ($r_1 > 35$ for 16 active tiles, $r_2 \le 28$ for 9 flicker tiles), boundary eligible count checks (left border tiles partially exposed, interior tiles full-window eligible), current publication starvation confirmation, and `@unittest.expectedFailure` desired-behavior regression test commenting DEF-A2-02.

## Test output observed
```
python3 -m unittest tests.test_jq1_a2_s2_publication_starvation
..x.
----------------------------------------------------------------------
Ran 4 tests in 0.020s

OK (expected failures=1)
```

VM timing label: VM.

## Limitations
- None.

## ABSENT
- None.
