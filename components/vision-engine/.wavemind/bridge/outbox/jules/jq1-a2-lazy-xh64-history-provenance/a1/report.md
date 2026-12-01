# Task Report: jq1-a2-lazy-xh64-history-provenance (attempt a1)

## Source evidence
- **Requested ref:** `bridge/integration`
- **Observed commit:** `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- **Bound source files read:**
  - `visioncore/pipeline.py`
  - `visioncore/desc.py`
  - `visioncore/change.py`
  - `visioncore/grid.py`
  - `docs/spec/CANVAS_ANIM_FALSE_FLICKER.md`
- **PROMPT-ID evidence:** `PROMPT-ID jq1-a2-lazy-xh64-history-provenance a1 cc4a4ad588145629`

## Evidence answers
- **E0 (request_index 0):** `dc111f07338bfd901c7750d8d9945a53f0f9cd463fb71b0a89c50f55c90deea1` (SHA-256 hex digest of `visioncore/pipeline.py`)
- **E1 (request_index 1):** `            tiles, words_eq = desc.describe_padded(padded, grid, prev_padded, prev_xh, table,` (Line 211 of `visioncore/pipeline.py`)

## Changes
- **`tests/test_jq1_a2_lazy_xh64_history_provenance.py`**: Created test suite documenting DEF-A2-04 lazy hash history provenance.
  - `test_eager_vs_lazy_and_history_characterization`: Asserts eager hashing matches `xh64_of`, lazy descriptors initially carry zero hashes, and post-S2 `fill_xh64` on an output copy leaves previously rotated `ClassState` history arrays (`state.prev1`, `state.prev2`) holding zero hashes across 3 frames.
  - `test_jitter_fill_xh64_copies_prior_hash`: Builds a 2-frame 1-LSB pixel change case, verifies the resulting tile is classified as `C_JITTER`, and pins that `fill_xh64` copies `prev_xh` for JITTER despite `xh64_of(f1)` being different from `xh64_of(f0)`.
  - `test_def_a2_04_lazy_xh64_history_provenance_contract`: Marked `@unittest.expectedFailure` with comment `DEF-A2-04`, asserting the desired contract where `state.prev1` and `state.prev2` hold true frame-specific digests (`xh64_of(f_i)`) after every rotation.

## Test output observed
```
python3 -m unittest tests.test_jq1_a2_lazy_xh64_history_provenance
x..
----------------------------------------------------------------------
Ran 3 tests in 0.012s

OK (expected failures=1)
```

Timing label: VM (0.012s in repository VM).

## Limitations
- This task documents and exposes the missing hash provenance prerequisite in test cases without modifying the sealed pipeline or descriptor modules (`visioncore/pipeline.py`, `visioncore/desc.py`, `visioncore/change.py`).

## ABSENT
- Unestablished campaign parameters, baseline commit execution environment, or actual hardware timing (VM timing reported).
