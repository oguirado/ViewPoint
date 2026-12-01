# Report: wa1-jules-extract-pins (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`
- Evidence token: `PROMPT-ID wa1-jules-extract-pins a1 b83f6f7a9f59b289`

## Evidence answers
- E0 (request_index 0): `  if (!r) return null;`

## Changes
- Created `js/tests/extract_pins.test.js`:
  - Contains adversarial pin tests targeting the `js/inpage/extract.js` contract.
  - Implements test coverage for the full attack list:
    1. Shadow root inside an iframe inside a shadow root
    2. Iframe whose contentDocument getter throws
    3. Display contents handling
    4. Opacity as the string 0.0
    5. A rect touching the viewport edge
    6. Fractional rects rounding
    7. elementFromPoint returning null
    8. A covering ancestor or parent counted as exposed
    9. maxNodes exactly hit
    10. Output with no non-integer numbers
  - Each test explicitly documents the mutant it kills.
  - Implements module loading error handling with `process.env.WA1_PIN_ALLOW_SKIP === '1'` check.

## Test output observed
- Ran `node --test js/tests/*.test.js`:
  - Total tests: 19 passed, 0 failed, 0 skipped.
  - `js/tests/extract_pins.test.js` passed 10/10 subtests.
  - `js/tests/extract.test.js` passed 6/6 subtests.
  - `js/tests/viewport.test.js` passed 3/3 subtests.
- Ran `pytest`:
  - 56 passed, 1 skipped in 0.76s.

## Limitations
- None noted.

## ABSENT
- No items absent.
