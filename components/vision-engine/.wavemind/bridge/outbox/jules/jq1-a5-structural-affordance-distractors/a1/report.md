# Report for jq1-a5-structural-affordance-distractors / attempt a1

## Source evidence
Read files at ref `bridge/integration` (commit `93d669c7a77457b8c3f990f295da6cc5ef2272a4`):
- `visioncore/desc.py`
- `visioncore/grid.py`
- `visioncore/regions.py`
- `eval/v2x/sf_tiledesc.py`

PROMPT-ID: `PROMPT-ID jq1-a5-structural-affordance-distractors a1 0605a99cd15fee5e`

## Evidence answers
- E0 (request_index 0): `ab9d88f420e302aa2996842a2919a098b5e55a02b06bb3944742318734428a88`
- E1 (request_index 1): `    gs = np.zeros((M, s, s), dtype=np.int16)`
- E2 (request_index 2): `    flags |= np.where((2 * e >= s) & (e < 4 * s), F_EDGE, 0).astype(np.uint8)`

## Changes
- Created `tests/test_jq1_a5_structural_affordance_distractors.py`:
  - Rasterizes 256x192 uint8 RGB RAM scenes containing structural affordances (closed button with centered glyph bar, bordered card with 3 text bars, bordered checkbox, unbordered checkmark, and two X glyphs).
  - Computes real `describe` and `Grid` outputs, asserting output repeatability and verifying input pixel buffer shape, strides, and writeability remain unchanged.
  - Evaluates test-local reference probes using integer Sobel derivatives, side support >= 75%, and side-local gradient support >= 65% with integer cross products (`num * 100 >= denom * target`).
  - Includes a 1-pixel border-gap negative control to distinguish continuous outlines from broken lines.
  - Pins gradient normals on horizontal and vertical straight-edge fixtures.
  - Adds an exact pixel-twin enabled button vs inert decoration counterexample requiring equal descriptors, proving pooled descriptors alone do not prove actionability.
  - Documents detector semantics as `AUSENTE` while retaining executable reference probes.

## Test output observed
```
python3 -m unittest tests.test_jq1_a5_structural_affordance_distractors
......
----------------------------------------------------------------------
Ran 6 tests in 0.070s

OK
```

## Limitations
- VM timing labeled as VM, never MEASURED.
- Entirely offline test suite using stdlib and NumPy only.

## ABSENT
None.
