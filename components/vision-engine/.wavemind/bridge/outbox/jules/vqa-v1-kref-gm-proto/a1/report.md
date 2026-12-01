# Task Report: vqa-v1-kref-gm-proto / a1

## Source evidence
- Read git commit `2817d0bf3147a54da94c605b4753b8badb179ed8` at ref `bridge/integration`.
- Bound source files inspected at ref `bridge/integration`:
  - `eval/v2proto_global_motion.py`
  - `eval/v2x/README.md`
  - `tests/test_v2proto_global_motion.py`
  - `eval/v2eval/native.py`
- Copy of PROMPT-ID: `PROMPT-ID vqa-v1-kref-gm-proto a1 51e16591a9fa3630`

## Evidence answers
- **E0 (request_index 0):** `def estimate_global_motion(prev_luma, cur_luma, max_d, k_top=16):`
- **E1 (request_index 1):** `7406db7363e2e06aa6558c7173e22c9af61dfa63634eb9691cfd96364bfed7c0`

## Changes
- `tests/test_kref_gm_proto.py`: Implemented independent oracle (`compute_exhaustive_sad` and `exhaustive_sad_grid`), verified prototype claims (vector score equality to exhaustive SAD minimum, pure translation exact recovery, 1D periodic stripe alias rejection, and tile consensus boolean mask generation), recorded known bug family (2D periodic pattern alias rejection failure) with `@unittest.expectedFailure`, pinned SHA-256 digests for 6 reference seeds, implemented differential test for `VQA_K_GM_PROTO_BIN`, and enforced RAM-only storage law.
- `.wavemind/bridge/outbox/jules/vqa-v1-kref-gm-proto/a1/result.json`: Bridge task outcome deliverable.
- `.wavemind/bridge/outbox/jules/vqa-v1-kref-gm-proto/a1/report.md`: Bridge task summary report.

## Test output observed
Executed `python3 -m unittest -v tests.test_kref_gm_proto tests.test_v2proto_global_motion`:
```
test_checkerboard_alias_rejection (tests.test_kref_gm_proto.TestKrefGMProto.test_checkerboard_alias_rejection)
Bug family: 2D periodic pattern alias rejection failure in 1D projections. ... expected failure
test_consensus_tiles_marks_exact_overlap_matches (tests.test_kref_gm_proto.TestKrefGMProto.test_consensus_tiles_marks_exact_overlap_matches)
Assert consensus_tiles marks exactly the tiles whose overlap matches under vector in row-major (gh, gw) shape. ... ok
test_native_differential (tests.test_kref_gm_proto.TestKrefGMProto.test_native_differential)
Native differential test when VQA_K_GM_PROTO_BIN is set. ... skipped 'VQA_K_GM_PROTO_BIN unset or binary not found'
test_periodic_stripes_trigger_alias_rejection (tests.test_kref_gm_proto.TestKrefGMProto.test_periodic_stripes_trigger_alias_rejection)
Assert 1D periodic stripes trigger alias rejection and return None. ... ok
test_pinned_fixed_seeds_digests (tests.test_kref_gm_proto.TestKrefGMProto.test_pinned_fixed_seeds_digests)
Assert reference outputs for 6 fixed seeds match pinned sha256 digests. ... ok
test_pure_translation_found_exactly (tests.test_kref_gm_proto.TestKrefGMProto.test_pure_translation_found_exactly)
Assert pure translations on small frames are found exactly with score 0. ... ok
test_returned_vector_score_equals_exhaustive_sad (tests.test_kref_gm_proto.TestKrefGMProto.test_returned_vector_score_equals_exhaustive_sad)
Assert prototype returned vector score equals exhaustive SAD at that vector and matches minimum. ... ok
test_storage_law_ram_only_fixtures (tests.test_kref_gm_proto.TestKrefGMProto.test_storage_law_ram_only_fixtures)
Assert fixtures live strictly in RAM under temporary directory without disk persistence. ... ok
test_consensus_tiles (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_consensus_tiles)
Test consensus_tiles mask calculation. ... ok
test_cost_regression_sad_eval_count (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_cost_regression_sad_eval_count)
Cost regression test counting SAD evaluations on a 1080p frame for a large scroll. ... ok
test_flat_frame (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_flat_frame)
Flat frame should return None. ... ok
test_horizontal_scroll (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_horizontal_scroll)
Test horizontal scroll of 150 px. ... ok
test_large_vertical_and_horizontal_scrolls (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_large_vertical_and_horizontal_scrolls)
Test large vertical and horizontal scrolls up to half frame (e.g. 1920x1080 frame). ... ok
test_periodic_stripes (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_periodic_stripes)
Periodic stripes should return None due to non-uniqueness. ... ok
test_repeated_text_periodic_content (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_repeated_text_periodic_content)
Repeated text periodic content must return None or the true vector, never an alias. ... ok
test_scroll_with_fixed_header (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_scroll_with_fixed_header)
Test vertical scroll of 100 px with a fixed header band of 80 px. ... ok
test_scroll_with_fixed_header_and_footer (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_scroll_with_fixed_header_and_footer)
Test vertical scroll with both fixed header (80px) and footer (60px). ... ok
test_vertical_scrolls (tests.test_v2proto_global_motion.TestV2ProtoGlobalMotion.test_vertical_scrolls)
Test vertical scrolls of 8, 64, 200, and 500 px at 1280x800. ... ok

----------------------------------------------------------------------
Ran 18 tests in 19.782s

OK (skipped=1, expected failures=1)
```

## Limitations
- Differential native test skips when `VQA_K_GM_PROTO_BIN` environment variable is not set.
- Timing measurements are VM relative only.

## ABSENT
- None.
