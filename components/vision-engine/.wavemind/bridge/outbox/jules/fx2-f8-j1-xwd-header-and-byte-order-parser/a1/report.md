# Report: fx2-f8-j1-xwd-header-and-byte-order-parser / attempt a1

## Source evidence
- Read `vadapt/xfb.py`, `tests/test_xfb.py`, and `docs/spec/d11_xfb_vectors.json` at ref `bridge/integration` (observed commit `f4cf3965493a052afbb7b704f94e531c98b84d30`).
- PROMPT-ID line: `PROMPT-ID fx2-f8-j1-xwd-header-and-byte-order-parser a1 c13d128cfa276cdf`

## Evidence answers
- E0 (request_index 0): `0dad5d366e748ce02dc9cc33f19702f4476fba4f6647e0cd75ed28708fdacbb0`
- E1 (request_index 1): `def read_screen(path, tries=TORN_TRIES):`
- E2 (request_index 2): `a737817b280623ee5ba53ba950155ca92ca51abb558cbd638af75e685e81f7c3`

## Changes
- Created `tests/test_fx2_f8_j1_xwd_header_and_byte_order_parser.py`:
  - Added contract tests targeting D11-BOUNDS for fix task `fx2-f8-d11-x11-framebuffer-ram-capture`.
  - Decorated contract tests with `@unittest.expectedFailure` and included `# fx2-f8-d11-x11-framebuffer-ram-capture` comments above each test.
  - Exercised byte_order outside 0 and 1, header_size and ncolors arithmetic overflow, max_bytes preallocation budget, read_screen pre-mmap fstat budget checks, and retry count validation.
- Created outbox deliverables `result.json` and `report.md`.

## Test output observed
- Ran VM test gate: `python3 -m unittest tests.test_fx2_f8_j1_xwd_header_and_byte_order_parser tests.test_xfb.TestXfb.test_vectors_file_matches`
- Output:
  ```text
  xxxxx.
  ----------------------------------------------------------------------
  Ran 6 tests in 0.995s

  OK (expected failures=5)
  ```
- VM timing label: VM timing 0.995s.

## Limitations
- None.

## ABSENT
- None.
