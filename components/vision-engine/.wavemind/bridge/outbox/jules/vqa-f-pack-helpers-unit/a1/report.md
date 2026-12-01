# Report for Task vqa-f-pack-helpers-unit / Attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`
- Evidence binding: PROMPT-ID vqa-f-pack-helpers-unit a1 1c22ec4fd2b5bc57

## Evidence answers
- **E0**: `8512d337dab2c41725000add5f669c715c2bf23fabcaba7c3c979ffa544ac2c9`
- **E1**: `def _chunk(tag, data):`

## Changes
- `tests/test_pack_helpers_unit.py`: Added unit test suite covering all 10 private helpers in `visioncore/pack.py`:
  - `_chunk`: asserts length prefix, tag, payload, and CRC32 match with `zlib.crc32(tag + data)`; negative case tests invalid input types.
  - `_labels`: tests label and weight calculation across flags and class bits with tie-breaking; negative case tests invalid `cls_mask`.
  - `_track_items`: tests item extraction and deterministic output structure; negative case tests missing track identifiers.
  - `_frameall_items`: tests item extraction from cuts, events, and global rows in deterministic order; negative case tests missing GOP frame baseline.
  - `_quote`: tests exact quote generation for frameall and track items; negative case tests invalid ID syntax.
  - `_encode`: tests exact list representations for level 0 and level 1 item encodings; negative case tests missing region representation in regions dict.
  - `_counts`: tests exact class count dictionary aggregation; negative case tests invalid class mask type.
  - `_key`: tests sorting tuple key generation with starvation accumulator offset; negative case tests missing required keys in item dictionary.
  - `_size`: tests exact byte count relative to `canon.dumps`; negative case tests non-serializable objects.
  - `_frame_ids`: tests timeline retrieval for GOP rows with explicit `frame_ids` and legacy dense GOP rows; negative case tests missing GOP keys.

## Test output observed
- `python3 -m unittest tests.test_pack_helpers_unit`: VM return code 0 (Ran 20 tests in 0.002s, OK).
- `python3 -m unittest tests.test_pack tests.test_e2_pack_regressions`: VM return code 0 (Ran 40 tests in 7.405s, OK).

## Limitations
None.

## ABSENT
None.
