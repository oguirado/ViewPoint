# Report: jq1-a8-replay-store-version-roundtrip (Attempt a1)

## Source evidence
Read files at ref `bridge/integration` (commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`):
- `wender/learn/replay.py`
- `wender/remember/store.py`
- `wender/remember/skills.py`
- `tests/test_skill_replay.py`

## Evidence answers
- **E0 (request_index 0):** `971b388126a4f188c292e8173e7863abea17029b5839faf021b9cce9f57573e6`
- **E1 (request_index 1):** `    draft["evidence"] = {`

## Changes
Created `tests/test_jq1_a8_replay_store_version_roundtrip.py`:
- Added integration regression tests for R-A8-01 and D-A8-07 across `replay_and_admit` and `Store.append_skill`.
- `FakeDriver` transitions between valid `schema.build_state` states to a "Done" heading after an `ax` action.
- Added passing control test `test_fake_driver_reproducible_trace` proving fake driver transitions and resets.
- Added `@unittest.expectedFailure` test `test_replay_and_admit_initial_version_one` for defect R-A8-01 asserting `evidence.version == 1` (type int excluding bool) on initial admission and `Store` append.
- Added `@unittest.expectedFailure` test `test_replay_and_admit_increment_version_two_and_store_update` for defect D-A8-07 asserting `evidence.version` increments to 2 on skill update re-admission and `Store.append_skill` successfully loads updated skill.

## Test output observed
Executed `python3 -m unittest tests.test_jq1_a8_replay_store_version_roundtrip`:
```
.xx
----------------------------------------------------------------------
Ran 3 tests in 0.007s

OK (expected failures=2)
```

Executed `python3 -m unittest discover -s tests -t .`:
```
Ran 186 tests in 4.145s

OK (skipped=10, expected failures=6)
```

VM timing: VM

## Limitations
None.

## ABSENT
Nothing absent.
