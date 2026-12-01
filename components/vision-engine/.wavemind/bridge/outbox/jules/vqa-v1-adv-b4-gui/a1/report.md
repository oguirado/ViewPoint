# Report for vqa-v1-adv-b4-gui (attempt a1)

## Source evidence
- Read source files at commit `e17229746fee536408a92a8d04af1c94dd3fe5a0` (ref `bridge/integration`).
- PROMPT-ID line: `PROMPT-ID vqa-v1-adv-b4-gui a1 9f1c675b1a441930`

## Evidence answers
- E0 (request_index 0): `    if not isinstance(names, list) or not names or not all(isinstance(f, str) and f and not Path(f).is_absolute()`
- E1 (request_index 1): `4043f37bcfe4986a1a1205e431bf297941cf2056a8e0490f1e3c446f808f7cac`

## Changes
- `tests/test_adv_b4_gui_raw.py`:
  Added adversarial tests for B4 path traversal family in `vadapt/gui/from_screens.py`.
  Tested 8 attack scenarios:
  1. Symlink to file outside run (`@unittest.expectedFailure`)
  2. Symlink subdirectory pointing outside run (`@unittest.expectedFailure`)
  3. NUL byte in raw filename (plain passing test)
  4. Backslash dot dot path traversal (plain passing test)
  5. Unicode lookalike dots (plain passing test)
  6. Name equal to a directory (plain passing test)
  7. FIFO named pipe (`@unittest.expectedFailure`)
  8. PNG glob entry symlinked to outside PNG (`@unittest.expectedFailure`)
  All tests place sentinel bytes outside the run directory and verify that sentinel bytes/shas are never leaked.

## Test output observed
```
.x..xxx..............................................
----------------------------------------------------------------------
Ran 53 tests in 5.099s

OK (expected failures=4)
```

## Limitations
- Timings taken in VM are labeled as VM performance.
- Tests rely on Python standard library and `numpy`.

## ABSENT
- No items could not be established; all evidence requests and requirements were satisfied.
