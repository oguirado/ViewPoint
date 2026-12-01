# Source evidence
Cloned ref `bridge/integration` at commit `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`.
Nonce binding: `PROMPT-ID vqa-v2-st-sea a1 8a338c368467c354`.

# Evidence answers
- E0 (request_index 0): `e9da98cfae0a4f8b9b5d2d15a346dd68a4f169f96bd57182578482f43e34ad04`
- E1 (request_index 1): `"""Sub-tile motion search variant using 4x4 block search for V2 claim-only post-pass.`

# Changes
- `eval/v2x/st_sea.py`: Implemented Successive Elimination Algorithm (SEA) sub-tile motion variant for problem P2. Uses a precomputed int64 2D integral image of edge-padded previous luma frame to check candidate block sums, rejecting non-matching candidate blocks prior to pixel comparisons and early terminating candidate scans on non-zero block SAD. Maintains full compatibility with `st_block4` candidate ordering and hard edge rules. Exposes module-level `OPS` and `reset_ops()`.
- `tests/test_v2x_st_sea.py`: Added comprehensive unit test suite covering OPS resets and 300 seeded random cases (including frame borders, max_d 1 to 15, flat regions, repeated textures) asserting byte-equal outputs with `st_block4` and `OPS(st_sea) <= OPS(st_block4)` on every test case.

# Test output observed
```
.............
----------------------------------------------------------------------
Ran 13 tests in 5.456s

OK
```

# Limitations
None.

# ABSENT
None.
