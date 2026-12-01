# Report jq1-a5-constellation-collision-grid-b / attempt a1

## Source evidence
- `eval/v2x/sf_tiledesc.py` at commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc` (ref `bridge/integration`).
- `visioncore/desc.py` at commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc` (ref `bridge/integration`).
- PROMPT-ID nonce fe67c4dde4429ea9.

## Evidence answers
- E0 (request_index 0): `f1242128682919fa02869928993c1793ebbfaa101beb3b842600d7979d5bff01`
- E1 (request_index 1): `    hashes = np.unique(np.concatenate(bags)).astype("<u8", copy=False)`
- E2 (request_index 2): `    sig64 = np.packbits(bits, axis=1, bitorder="little").view("<u8")[:, 0].astype(np.uint64)`

## Changes
- Created `tests/test_jq1_a5_constellation_collision_grid_b.py`:
  - Built repeated 16x16 L-junction glyph fixture across 8x8 grid (128x128 uint8 RGB).
  - Derived and asserted Grid geometry (`s=16, gw=8, gh=8, N=64`).
  - Asserted unshifted `xh64` and `sig64` descriptors are constant across all 64 tiles and input array is unmodified.
  - Asserted `screen_fingerprint` and `_unpack` hash bag deduplication.
  - Implemented independent phase-covered hash set oracle excluding edge-crossing tiles and verified exact match with unpacked fingerprint hashes.
  - Created test-local `ConstellationVoteWitness` verifying unbounded raw pairs (2016 for 64 anchors), partner capping at 8, grouping by `(template_id, template_anchor_id)` to prevent anchor repetition confidence accumulation, distinct-template-anchor control, and order permutation determinism.

## Test output observed
```
python3 -m unittest tests.test_jq1_a5_constellation_collision_grid_b
....
----------------------------------------------------------------------
Ran 4 tests in 0.164s

OK
```

## Limitations
- VM timing reported as VM, never MEASURED.
- Entirely offline execution with stdlib and NumPy only.

## ABSENT
- None.
