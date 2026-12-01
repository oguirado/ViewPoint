# Report for vqa-w1-x2-py-w3 a1

## Source evidence

- Requested ref: `bridge/integration`
- Observed commit: `9637587da02809d2600a8cef0dc99b596e36a046`
- Evidence binding: `PROMPT-ID vqa-w1-x2-py-w3 a1 fa7378c64d0e2b47`

## Evidence answers

- Request index 0: `ec343d2bae6d70bf308d7c1009551b30bbf8e08e6c3bd98df1a3b2fb9692e949`
- Request index 1: `# LANG-X X1 host conformance + timing harness`

## Changes

- `langx/x2/py_w3/x2.py`: Implemented single-file Python standard library browser interaction CLI tool using Chrome DevTools Protocol over pipes (fds 3 and 4).
- `langx/x2/py_w3/test_x2.py`: Added pure unit tests for framing, canonical JSON serializer, closed box calculations, backoff sequence, actionable logic, and browser interaction tests.
- `langx/x2/py_w3/README.md`: Created documentation covering CLI usage, options, exit codes, and test execution.

## Test output observed

```
CHROME_BIN=/usr/bin/google-chrome python3 -m unittest discover -s langx/x2/py_w3 -p test_x2.py
........
----------------------------------------------------------------------
Ran 8 tests in 4.438s

OK

python3 -m unittest discover -s langx/x2/py_w3 -p test_x2.py
s.......
----------------------------------------------------------------------
Ran 8 tests in 0.125s

OK (skipped=1)
```

## Limitations

None.

## ABSENT

None.
