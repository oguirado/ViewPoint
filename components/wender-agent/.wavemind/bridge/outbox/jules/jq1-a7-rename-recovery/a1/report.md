## Source evidence
Source read at ref `bridge/integration` (commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`).
Bound source files examined:
- `wender/act/cdp_executor.py`
- `wender/perceive/ax.py`
- `tests/test_cdp_executor.py`

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `    if post_node is None and expect and isinstance(expect.get("target_name"), str):`

## Changes
- `tests/test_jq1_a7_rename_recovery.py`: Added unit tests for `_verify_expect` rename recovery and `backend_id` fallback in `wender.act.cdp_executor`. Tested renamed node via recomputed `stable_id`, backend fallback with changed ancestors, negative controls on changed backend/role/name, and semantic check asserting matching backend/role/name with wrong state returns `False`.
- `.wavemind/bridge/outbox/jules/jq1-a7-rename-recovery/a1/result.json`: Deliverable result file.
- `.wavemind/bridge/outbox/jules/jq1-a7-rename-recovery/a1/report.md`: Deliverable report file.

## Test output observed
```
python3 -m unittest tests.test_jq1_a7_rename_recovery
..
----------------------------------------------------------------------
Ran 2 tests in 0.001s

OK
```

Full suite run:
```
python3 -m unittest discover -s tests -t .
..............................................s.....xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 185 tests in 3.968s

OK (skipped=10, expected failures=4)
```

## Limitations
None.

## ABSENT
None.
