# Task Report: LANG-X X2 browser seed, Python (py_w1)

## Source evidence

Read source at `bridge/integration` (commit `9637587da02809d2600a8cef0dc99b596e36a046`) via VM git clone.

Nonce evidence: `PROMPT-ID vqa-w1-x2-py-w1 a1 440110412f45e769`.

## Evidence answers

- **E0 (request_index 0):** `ec343d2bae6d70bf308d7c1009551b30bbf8e08e6c3bd98df1a3b2fb9692e949`
- **E1 (request_index 1):** `# LANG-X X1 host conformance + timing harness`

## Changes

- **`langx/x2/py_w1/x2.py`**:
  - Implemented single-file CLI browser interaction tool using standard library only.
  - Spawns Chrome process (`CHROME_BIN`) with FDs 3 and 4 mapped over pipes using `--headless=new --remote-debugging-pipe ...` and temporary user profile directory.
  - Implemented NUL-byte framing reader/writer with torn tail detection at EOF (exit code 6) and protocol validation (exit code 7).
  - Implemented CDP workflow: target attachment, page navigation, load event waiting, 2x rAF settle evaluation (`Runtime.evaluate`), `DOMSnapshot.captureSnapshot` + `Accessibility.getFullAXTree` joining, closed integer box computations (Rule R10), and actionable element evaluation.
  - Implemented step execution (`click`, `type`, `wait`) with bounded backoff sequence (Rule R8).
  - Implemented overall deadline tracking with exit code 5 on overall timeout.
  - Output canonical JSON state representation and timing metrics file.

- **`langx/x2/py_w1/test_x2.py`**:
  - Added pure unit tests: canonical serializer, closed box rules, bounded backoff sequence, actionable rule decision table, NUL framing reader (three messages in one write, byte-by-byte split), torn tail exit code 6, unknown response ID exit code 7.
  - Added browser integration tests with temporary HTML fixture and multi-step execution (`type`, `click`, `wait`), asserting schema, state values, element changes, and byte-level output determinism. Calls `skipTest("SKIP CHROME_BIN unset")` when `CHROME_BIN` is unset.

- **`langx/x2/py_w1/README.md`**:
  - Added documentation covering usage, CLI arguments, IPC architecture, exit codes, and test runner instructions.

- **`.wavemind/bridge/outbox/jules/vqa-w1-x2-py-w1/a1/result.json`**:
  - Task result JSON output carrying metadata, evidence answers, and artifact listing.

- **`.wavemind/bridge/outbox/jules/vqa-w1-x2-py-w1/a1/report.md`**:
  - Task summary report file.

## Test output observed

```
CHROME_BIN=/usr/bin/google-chrome python3 -m unittest discover -s langx/x2/py_w1 -p test_x2.py
.........
----------------------------------------------------------------------
Ran 9 tests in 4.519s

OK
```

When `CHROME_BIN` is unset:
```
python3 -m unittest discover -s langx/x2/py_w1 -p test_x2.py
s........
----------------------------------------------------------------------
Ran 9 tests in 0.001s

OK (skipped=1)
```

## Limitations

None observed.

## ABSENT

None.
