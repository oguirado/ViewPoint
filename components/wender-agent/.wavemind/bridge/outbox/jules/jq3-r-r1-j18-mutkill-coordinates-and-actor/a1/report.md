# Report jq3-r-r1-j18-mutkill-coordinates-and-actor / attempt a1

## Source evidence
- Bound ref: `bridge/integration`
- Observed commit: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`
- Nonce / PROMPT-ID: `PROMPT-ID jq3-r-r1-j18-mutkill-coordinates-and-actor a1 8e807782997e00fb`

## Evidence answers
- E0 (request_index 0): `1853ee7e5e56693fcbeace13de9f2df5bad87e516a75fd2a987c45f1a97c0ccd`
- E1 (request_index 1): `            if not (sx <= px < sx + vw and sy <= py < sy + vh):`

## Changes
- Created `tests/test_jq3_r_r1_j18_mutkill_coordinates_and_actor.py`:
  - Added unit tests for pure coordinate conversions (`box_center`, `css_to_device`) testing asymmetric boxes, floor division, negative coordinates, and scalar DPR values.
  - Added unit tests for action planners (`plan_click`, `plan_hover`, `plan_lpath_click`, `plan_type`) testing half-open viewport bounds, scroll offsets, and waypoint policies.
  - Added property-based random loops (64 valid cases) with shrinking (up to 32 steps).
  - Added multi-threaded concurrency tests for `ActorLock` (32 schedules with barriers and bounded joins).
  - Embedded in-memory AST mutation prove harness covering all 12 catalogue mutations (`M-wender-act-coordinates-1..8` and `M-wender-act-actor-1..4`), verifying baseline positive controls on real code and semantic kills via `AssertionError` on mutated modules.

## Test output observed
VM Gate Command: `python3 -m unittest tests.test_jq3_r_r1_j18_mutkill_coordinates_and_actor`
Output: `Ran 12 tests in 0.168s OK`

## Limitations
None.

## ABSENT
None.
