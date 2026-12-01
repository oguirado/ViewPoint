# Report: vqa-f-regions-props / attempt a1

## Source evidence
- Observed commit `39e5427d60e86aa86a58fcb3f373e7e027f72ccb` at requested ref `bridge/integration`.
- Read bound files:
  - `visioncore/regions.py`
  - `visioncore/layout.py`
  - `visioncore/grid.py`
  - `tests/test_regions.py`

## Evidence answers
- E0 (request_index 0): `2f1822397a147c1c80b5e7f2ef119edc00457dbfe396ff9ce791df94257e4f9a`
- E1 (request_index 1): `def _compact_v(a):`

## Changes
- `tests/test_regions_props.py`: Created fixed-seed property and negative tests covering `_compact_v`, `_group`, `_kind_of`, `_runs`, `_islands`, and `_aligned` functions in `visioncore/regions.py` using seeds 0 to 9.
- `.wavemind/bridge/outbox/jules/vqa-f-regions-props/a1/result.json`: Deliverable task result record.
- `.wavemind/bridge/outbox/jules/vqa-f-regions-props/a1/report.md`: Deliverable task report document.

## Test output observed
- `python3 -m unittest tests.test_regions_props`
  VM execution return code: 0
  Timing (VM): 0.060s
  Output: 12 tests passed (OK).

- `python3 -m unittest tests.test_regions`
  VM execution return code: 0
  Timing (VM): 0.098s
  Output: 33 tests passed (OK).

## Limitations
- None. All property test assertions and negative cases completed and passed.

## ABSENT
- None.
