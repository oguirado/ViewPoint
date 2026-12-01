# Report for Task fx2-f6-j2-s2-motion-publication-under-flicker attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- PROMPT-ID line: `PROMPT-ID fx2-f6-j2-s2-motion-publication-under-flicker a1 9856e16006b404e9`
- Read files:
  - `visioncore/change.py`
  - `visioncore/desc.py`
  - `tests/test_jq1_a2_s2_publication_starvation.py`
  - `tests/test_jq1_a2_s2_flicker_veto.py`
  - `tests/test_change_fix.py`

## Evidence answers
- **E0 (request_index 0)**: `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- **E1 (request_index 1)**: `        cand_base = active & ~flicker`

## Changes
- `tests/test_fx2_f6_j2_s2_motion_publication_under_flicker.py`: Created new unit test module for `classify_tiles` under provisional flicker.
  - Implemented multi-directional synthetic fixture generator (`create_motion_flicker_fixture`) covering all 4 displacements (+dx, -dx, +dy, -dy).
  - Calculated exact integer support ratios across full in-bounds translated windows ($count = 256$), validating support levels relative to `GLOBAL_SHARE_PPM` (500,000 ppm).
  - Assigned valid content hashes ($xh64$) on synthetic descriptors via `desc.xh64_of` to enforce true content provenance.
  - Added ordinary test methods proving preconditions ($r1 > 35, r2 \le 28$, non-zero translation, overlap, SAD=0), negative controls (`words_equal`, missing history), and publication starvation below threshold across all 4 orientations.
  - Added 7 future-contract test methods decorated with `@unittest.expectedFailure` and tagged with comment `# task_id: fx2-f6-s2-flicker-veto-and-fl-v3`.

## Test output observed
- Command executed in VM: `python3 -m unittest tests.test_fx2_f6_j2_s2_motion_publication_under_flicker`
- Output observed:
  ```text
   xxxxxxx.....
  ----------------------------------------------------------------------
  Ran 12 tests in 0.054s

  OK (expected failures=7)
  ```
- Command executed in VM: `python3 -m unittest tests.test_jq1_a2_s2_publication_starvation tests.test_jq1_a2_s2_flicker_veto tests.test_change_fix tests.test_fx2_f6_j2_s2_motion_publication_under_flicker`
- Output observed:
  ```text
   ..x.........................................xxxxxxx.....
  ----------------------------------------------------------------------
  Ran 56 tests in 1.184s

  OK (expected failures=8)
  ```
- VM timing label: VM (never MEASURED).

## Limitations
- Production implementation is pending for task `fx2-f6-s2-flicker-veto-and-fl-v3`. Future-behavior contracts remain marked with `@unittest.expectedFailure` until the production fix lands.

## ABSENT
- No missing evidence or unestablished preconditions.
