# Constellation Voter Prototype Research Report

## Source evidence
- Requested ref: `bridge/integration`
- Observed clone commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Bound source files read: `eval/v2x/gm_bands_hv.py`, `eval/v2x/adv_gm.py`, `eval/v2x/sf_tiledesc.py`, `visioncore/desc.py`
- Prompt nonce: `dcc757be6e50a9af`

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `@_per_call`

## Changes
- `tests/test_jq1_a1_gm_constellation_voter_prototype.py`:
  - Implemented an isolated constellation patch voter research prototype entirely inside this module (`eval/v2x/gm_constellation.py` is absent).
  - Defined test-local `estimate_global_motion` and `consensus_tiles` with frozen signatures.
  - Defined prototype constants: `K_TOP_PATCHES = 64` (top-K high-gradient 16x16 luma patches selected per frame with integer tie-breaks) and `MIN_INFORMATIVE_SUPPORT = 4`.
  - Implemented displacement vector voting within `max_d`, rejection of exact top ties, requirement that primary support strictly exceeds 3 times non-adjacent runner-up support (distance >= 4), and whole-frame tile grid verification requiring at least 600-ppt (60.0%) changed-tile matches.
  - Used strictly scalar integer arithmetic and NumPy with zero float literals, true division (`/`), or `float()` calls in prototype functions.
  - Implemented tests for all `chrome_clock` and `two_motions` cases from `adv_gm.cases(seed=0x5EED, include_1080p=False)`.
  - Implemented synthetic test cases: `default_rng(912)` competing blocks requiring `None`, and `default_rng(101)` moving block sequence requiring exact score-zero vectors `(0, -24, 0)` and `(0, -4, 0)`.
  - Added compliance verification via `adv_gm.score` requiring 0 `wrong_vectors` and 0 `static_relabels`.
  - Added independent pixel oracle test for `consensus_tiles` and AST code scanning test verifying absence of floats and true division in prototype functions.

- `.wavemind/bridge/outbox/jules/jq1-a1-gm-constellation-voter-prototype/a1/result.json`: Deliverable result JSON containing task identifiers, evidence answers, and changed artifacts.
- `.wavemind/bridge/outbox/jules/jq1-a1-gm-constellation-voter-prototype/a1/report.md`: Deliverable research report.

## Test output observed
```
python3 -m unittest tests.test_jq1_a1_gm_constellation_voter_prototype
......
----------------------------------------------------------------------
Ran 6 tests in 1.603s

OK
```

All 6 unit tests passed cleanly in VM timing (VM: 1.603s).

## Limitations
- Prototype operates as an isolated research prototype test module and does not expose production wiring.
- Patches selected are non-overlapping 16x16 luma blocks; complex sub-tile or sub-pixel shifts without distinct 16x16 luma signatures are not evaluated by this prototype.

## ABSENT
- `eval/v2x/gm_constellation.py` is absent and was neither imported nor created.
