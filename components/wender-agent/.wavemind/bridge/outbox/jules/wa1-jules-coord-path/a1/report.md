# Report for Task wa1-jules-coord-path (attempt a1)

## Source evidence
Read bound source files from ref `bridge/integration` (observed commit `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`).
PROMPT-ID line: `PROMPT-ID wa1-jules-coord-path a1 bbb77020b0de7bac`

## Evidence answers
- **E0 (request_index 0)**: `PATHS = ("api", "ax", "coordinates")  # order = preference`
- **E1 (request_index 1)**: `| \`box\` | [x,y,w,h]/null | integer CSS px border box (DOM.getBoxModel); never hashed |`

## Changes
- `wender/act/coordinates.py`: Implemented last-resort coordinates action planner module (`wa.act.coordinates`, Layer 1) with `CoordRefused` exception and pure functions `box_center`, `css_to_device`, `plan_click`, and `plan_type`.
- `tests/test_coordinates.py`: Added unit tests verifying box center floor division, device pixel coordinate conversion, viewport boundary checking (edges and scrolled viewports), refusal cases (null box, zero box, irreversible=True, missing node), and canonical STATE dumps compatibility.

## Test output observed
```
python3 -m unittest tests.test_coordinates tests.test_layers tests.test_repo_conventions
. . . . . . . . . . . . . . . . . . . . . . .
----------------------------------------------------------------------
Ran 23 tests in 0.204s

OK
```

```
python3 -m unittest discover -s tests -t .
. . . . . . . . . . . . . . . . . . . . . . . . . . . s . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . . .
----------------------------------------------------------------------
Ran 64 tests in 0.576s

OK (skipped=1)
```

## Limitations
None.

## ABSENT
None.
