# Task jq1-a7-path-shape Report (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Evidence binding: PROMPT-ID nonce `27eeea09a6063d12`

## Evidence answers
- E0 (request_index 0): `02f32224d78f97bb0c770b7052a28bdf287ccf856a0fb38a3c89533e230f09a3`
- E1 (request_index 1): `    av = set(available)`

## Changes
- Created `tests/test_jq1_a7_path_shape.py`:
  - Added test cases under `@unittest.expectedFailure` for proposed F-ACT-06 rejection contract when passing bare strings `"api"` or `"ax"` to `actor.choose_path`.
  - Added nominal control tests for one-element label list, empty generator, generator with duplicate coordinates then ax then api, `None` input, and unhashable nested list `[[1]]`.
  - Tested path preference ordering independent of iterable order (`api` > `ax` > `coordinates`).
  - Verified using `unittest.mock.patch` that path selection does not invoke any path executor (`actor.execute`).
- Created deliverable files:
  - `.wavemind/bridge/outbox/jules/jq1-a7-path-shape/a1/result.json`
  - `.wavemind/bridge/outbox/jules/jq1-a7-path-shape/a1/report.md`

## Test output observed
VM test run:
```
$ python3 -m unittest tests.test_jq1_a7_path_shape
xx....
----------------------------------------------------------------------
Ran 6 tests in 0.002s

OK (expected failures=2)
```

Repository test suite run:
```
$ python3 -m unittest discover -s tests -t .
..............................................sxx.......xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 189 tests in 3.962s

OK (skipped=10, expected failures=6)
```

## Limitations
None.

## ABSENT
Nothing.
