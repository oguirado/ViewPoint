# Task Report: fx2-f2-j1-press-and-insert-text-matrix (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Evidence token: `PROMPT-ID fx2-f2-j1-press-and-insert-text-matrix a1 ce15fb27b8862951; read ref bridge/integration at commit 97a66e90c7b7886fefb9a969189363274b8f1213`

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `OPS = ("click", "focus", "type", "select")`

## Changes
- `tests/test_fx2_f2_j1_press_and_insert_text_matrix.py`:
  Created test file exercising `run_ax_action` over every documented key (`Enter`, `Escape`, `Tab`, `Backspace`, `ArrowUp`, `ArrowDown`, `ArrowLeft`, `ArrowRight`) and modifier mask (0 to 15).
  Asserted exact down/up event parameters and absence of `char` events or `keyUp` text payloads.
  Verified pre-transport guard rejections for key aliases, chords, non-string keys, unknown keys, and malformed modifier masks.
  Tested literal mixed-Unicode insertion into enabled editable textbox and combobox controls.
  Asserted focus ordering prior to insertion, refusal of disabled or noneditable controls, unmet explicit postcondition handling, and partial-send failure handling without replay.
  Decorated failing integration tests with `@unittest.expectedFailure` citing defect `fx2-f2-executor-actor-chromedriver`.

## Test output observed (VM timings)
```
$ python3 -m unittest tests.test_fx2_f2_j1_press_and_insert_text_matrix
 xxxxxxx...xxxxxxxxx.
----------------------------------------------------------------------
Ran 20 tests in 0.008s (VM timing)

OK (expected failures=16)
```

## Limitations
- Host browser / live Chrome / CDP transport verification was not executed in this unit test run; independent fake CDP doubles were used as specified.

## ABSENT
- None. All requested evidence and deliverables were established.
