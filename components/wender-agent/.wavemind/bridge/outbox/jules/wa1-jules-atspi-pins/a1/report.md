# Task Report: wa1-jules-atspi-pins (a1)

## Source evidence
Read source from ref `bridge/integration` at commit `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`.

PROMPT-ID: PROMPT-ID wa1-jules-atspi-pins a1 f71bed750ac189a4

## Evidence answers
- E0 (request_index 0): `def parse_children(raw):`

## Changes
- `tests/test_wa1_atspi_pins.py`: Implemented adversarial pin tests for `wender.perceive.atspi_tree`.
  - Conditional skip if `WA1_PIN_ALLOW_SKIP == "1"` and import fails.
  - Test cases for malformed gdbus output, self-referential child/parent cycles, depth max_depth + 1 truncation, 200-byte names with pipes and backslashes, unmapped role depth counting, insensitive widget state mapping, bus independent IDs, state hash vs stable state hash check, and STATE schema canonical JSON float validation.
- `.wavemind/bridge/outbox/jules/wa1-jules-atspi-pins/a1/result.json`: Deliverable result JSON.
- `.wavemind/bridge/outbox/jules/wa1-jules-atspi-pins/a1/report.md`: Deliverable report Markdown file.

## Test output observed
```
python3 -m unittest tests.test_wa1_atspi_pins tests.test_atspi_tree
................
----------------------------------------------------------------------
Ran 16 tests in 0.009s

OK
```

```
python3 -m unittest discover tests
....................s.............................................
----------------------------------------------------------------------
Ran 66 tests in 0.666s

OK (skipped=1)
```

## Limitations
None.

## ABSENT
None.
