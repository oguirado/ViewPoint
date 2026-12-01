# Task Report: fx2-f5-j1-gm-bands-hv-flat-and-micro-scroll / attempt a1

## Source evidence
- Repository ref: `bridge/integration`
- Cloned commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- Bound file read: `eval/v2x/gm_bands_hv.py` (SHA-256: `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`)

## Evidence answers
- E0 (request_index 0): `40347b4ce6a3af8626fe55c9eb12624e02910d5c8f2f7874a9e1665f514a85de`
- E1 (request_index 1): `    # Non-adjacent alias check for uniqueness`

## Changes
- `tests/test_fx2_f5_j1_gm_bands_hv_flat_and_micro_scroll.py`: Created unit test module covering sparse-page motion gaps under noncontiguous memory layouts (C-contiguous, Fortran/transposed, sliced-padded views) and luma complementation (`255 - luma`). Includes deterministic sparse glyph field generator (<1% area), pixel-loop reference overlap SAD calculation, independent oracle consensus tile mask verification, input array immutability checks, exact integer motion tuple and score assertions, and periodic sparse-glyph tie refusal testing. Annotated pending sparse motion failure with `@unittest.expectedFailure` referencing owning fix task `fx2-f5-gm-bands-hv-v21-and-constellation`.

## Test output observed
Command executed in VM:
`python3 -m unittest tests.test_fx2_f5_j1_gm_bands_hv_flat_and_micro_scroll`

Output:
```text
.x
----------------------------------------------------------------------
Ran 2 tests in 5.513s

OK (expected failures=1)
```

## Limitations
None.

## ABSENT
Nothing absent.
