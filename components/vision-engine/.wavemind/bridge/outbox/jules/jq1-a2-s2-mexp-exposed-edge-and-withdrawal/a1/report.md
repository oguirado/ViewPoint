# Report: S2 Exposed-Window Mexp and Withdrawal Contract Tests

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc`
- Mode: `vm_clone`
- Evidence string: `PROMPT-ID jq1-a2-s2-mexp-exposed-edge-and-withdrawal a1 a4e902f8bf74c71a; read via local git clone at 9ad5c5181fdd1d013eac069631d5db0e1557aedc`

Bound source files read:
- `visioncore/change.py`
- `visioncore/desc.py`
- `visioncore/grid.py`
- `visioncore/params.py`
- `docs/spec/FLICKER_MOTION_DISCRIMINANT.md`

## Evidence answers
- **E0** (request_index 0): `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- **E1** (request_index 1): `                sgc, nvc = sad_for(gv)`

## Changes
- `tests/test_jq1_a2_s2_mexp_and_withdrawal.py`:
  - Created unit tests pinning S2 published exposed-window `mexp` branch and failed-publication rollback contracts on a 64x16 grid with tile size 16.
  - Test 1 (`test_published_exposed_window_mexp`): Verified published vector (8,0) with 3 full interior tiles MOVED (and FLAG_GLOBAL_MV set) and 1 left-edge provisional-flicker tile with 128 available pixels, zero clipped shifted SAD, and positive unshifted SAD classified CHANGED with zero motion vector, no FLAG_GLOBAL_MV, and low motion-history bit set in `st.mvh16`.
  - Test 2 (`test_mexp_control_under_half_overlap`): Control case verifying mexp fails when overlap count is less than half (`2 * nvc < nn`), leaving tile as FLICKER.
  - Test 3 (`test_mexp_control_strict_improvement_boundary`): Control case verifying mexp fails when strict normalized improvement is an equality (`den * sgc * nn == s0c * nvc`), leaving tile as FLICKER.
  - Test 4 (`test_failed_publication_rollback_and_withdrawal`): Fixture where only 1 full tile supports candidate global vector (below `GLOBAL_SHARE_PPM` 500,000 threshold) with island rescue explicitly prevented via mocking `island_vector` to return `(0, 0)`. Verified global MV is None, no MOVED classifications, zero vectors, and no FLAG_GLOBAL_MV set after withdrawal.

## Test output observed
All 4 unit tests executed successfully in VM:
```
python3 -m unittest tests.test_jq1_a2_s2_mexp_and_withdrawal
....
----------------------------------------------------------------------
Ran 4 tests in 0.020s

OK
```

Timing: VM.

## Limitations
- None.

## ABSENT
- None.
