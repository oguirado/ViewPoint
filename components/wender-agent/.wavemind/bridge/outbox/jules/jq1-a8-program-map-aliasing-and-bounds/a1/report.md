# Task Report: jq1-a8-program-map-aliasing-and-bounds (a1)

## Source evidence
Read bound source files at ref `bridge/integration` (observed commit `55d637faf3dbc2a14968b770d14c0f27bc5dd956`):
- `wender/remember/program_map.py`
- `docs/spec/WA_S3_REMEMBER_CONTRACTS.md`

## Evidence answers
- **E0 (request_index 0)**: `50afaa71076ce3999cc80ea61701b0cb08fd92b55cc37dff7ac5183ddd75802e`
- **E1 (request_index 1)**: `    def add_edge(self, pre, action, post, changed=None):`

## Changes
- `tests/test_jq1_a8_program_map_aliasing_and_bounds.py`: Created new test module verifying endpoint boundaries, unknown key successors, duplicate return contract, outer successors list mutation controls, and expected failures for D-A8-05 ownership defects (mutating caller action, caller changed payload, returned original edge, and successors list elements).
- `.wavemind/bridge/outbox/jules/jq1-a8-program-map-aliasing-and-bounds/a1/result.json`: Generated result metadata deliverable.
- `.wavemind/bridge/outbox/jules/jq1-a8-program-map-aliasing-and-bounds/a1/report.md`: Generated report deliverable.

## Test output observed
- `python3 -m unittest tests.test_jq1_a8_program_map_aliasing_and_bounds`:
  ```
  ...xxxx
  ----------------------------------------------------------------------
  Ran 7 tests in 0.005s (VM)

  OK (expected failures=4)
  ```
- `python3 -m unittest discover -s tests -t .`:
  ```
  Ran 190 tests in 4.095s (VM)

  OK (skipped=10, expected failures=8)
  ```

## Limitations
- `ProgramMap` currently retains caller action and changed dictionaries by reference without defensive copies, allowing external callers or `successors()` consumers to mutate internal map state and alter `to_json()` output. These known defects are pinned as `@unittest.expectedFailure`.

## ABSENT
- Persistence storage location and merge policy for `ProgramMap` remain ABSENT in v0. All frame and state data remained strictly in RAM.
