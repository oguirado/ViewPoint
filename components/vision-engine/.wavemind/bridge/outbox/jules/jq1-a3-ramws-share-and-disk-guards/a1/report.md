# Task Report: jq1-a3-ramws-share-and-disk-guards / attempt a1

## Source evidence
- Cloned commit: `9ad5c5181fdd1d013eac069631d5db0e1557aedc` at ref `bridge/integration`
- Prompt ID line: `PROMPT-ID jq1-a3-ramws-share-and-disk-guards a1 eb90a48167de9983`

## Evidence answers
- E0 (request_index 0): `46d8e3060b0414f31aad06ce39d922c64f3f7f0f19d9a4b651b2d8fe5db59a17`
- E1 (request_index 1): `def _apply_share(run, root, uid, gid, created=()):`

## Changes
- `tests/test_jq1_a3_ramws_share_and_disk_guards.py`: Added 5 passing unit tests for `_apply_share` fail-closed rollback (run dir mode 01770, lock file mode 0640, stat inspection error), `sweep_kept` symlink safety (preserving symlinks and outside sentinels while deleting expired normal sibling directories), and `check_disk` (mocking traversal, metadata, names across all `FRAME_EXT` and `FRAME_NAMES`, mixed cases, exemption directories, and `since` filtering).
- `.wavemind/bridge/outbox/jules/jq1-a3-ramws-share-and-disk-guards/a1/result.json`: Deliverable result JSON file.
- `.wavemind/bridge/outbox/jules/jq1-a3-ramws-share-and-disk-guards/a1/report.md`: Deliverable task report.

## Test output observed
VM Timing: 0.021s for 5 unit tests.

Command: `python3 -m unittest tests.test_jq1_a3_ramws_share_and_disk_guards`
Output:
```
.....
----------------------------------------------------------------------
Ran 5 tests in 0.021s

OK
```

## Limitations
None. All 5 test cases pass without relying on persistent disk or real setfacl system binaries.

## ABSENT
Nothing absent.
