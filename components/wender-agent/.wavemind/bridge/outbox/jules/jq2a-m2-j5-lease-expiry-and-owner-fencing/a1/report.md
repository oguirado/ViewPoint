# Report: jq2a-m2-j5-lease-expiry-and-owner-fencing (Attempt a1)

## Source evidence
- Repository: `oguirado/wender-agent`
- Ref: `bridge/integration`
- Cloned Commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Evidence line / PROMPT-ID: `PROMPT-ID jq2a-m2-j5-lease-expiry-and-owner-fencing a1 b12469329313bef2`

## Evidence answers
- **E0 (request_index 0)**: `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`
- **E1 (request_index 1)**: `# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}`

## Changes
- `tests/test_jq2a_m2_j5_lease_expiry_and_owner_fencing.py`: Created contract test file verifying Gate G M2 5 (expiry / replayed release never unlocks active command) and lease ownership fencing, quarantine persistence, and quiescent owner release positive controls. Fallback dataclass definitions provided for missing `wender.perceive.session_registry` canonical records. Tests for absent `wender.act.target_lock_registry.TargetLockRegistry` owner module are decorated with `@unittest.expectedFailure` with comment referencing target build task `jq2a-m2-c1-target-locks`.

## Test output observed
```
python3 -m unittest tests.test_jq2a_m2_j5_lease_expiry_and_owner_fencing
xxxx...
----------------------------------------------------------------------
Ran 7 tests in 0.002s

OK (expected failures=4)
```
- Ordinary passes: 3 (positive controls testing value contracts for Handle, ActorLease, and Receipt records).
- Expected failures: 4 (contract tests for Gate G M2 5 lease expiry, owner fencing, quarantine persistence, and quiescent owner release, awaiting target build task `jq2a-m2-c1-target-locks`).
- Unexpected successes: 0.

## Limitations
- Target lock registry implementation module `wender.act.target_lock_registry` is currently unmerged; contract tests use `@unittest.expectedFailure` until `jq2a-m2-c1-target-locks` lands.

## ABSENT
- `wender.act.target_lock_registry` and `wender.perceive.session_registry` are absent from the repository at ref `bridge/integration`.
