# Task report: fx2-f2-j4-fresh-snapshot-and-tie-refusal / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Mode: `vm_clone`
- Nonce / Prompt ID: `PROMPT-ID fx2-f2-j4-fresh-snapshot-and-tie-refusal a1 a9c33205c0126095`
- Cloned working tree state verified clean on branch `bridge/integration` at `97a66e90c7b7886fefb9a969189363274b8f1213`.

## Evidence answers
- E0 (request_index 0): `da35773105aab35dae390b91ab09a835b33099e544b55dc183ce9997f4fdd802`
- E1 (request_index 1): `def run_ax_action(cdp, session_id, nodes, action, read_nodes,`

## Changes
- Created `tests/test_fx2_f2_j4_fresh_snapshot_and_tie_refusal.py`:
  - Contains unit test suite `TestFreshSnapshotAndTieRefusal` using real `ax.match` on pruned fixtures to test irreversible authorization before initial dispatch and before retries.
  - Tests initial-gate refusals requiring zero transport calls when reader raises an exception, snapshot is malformed, ties exist, or recorded exact fingerprint is missing (`describe.fp_exact` is None).
  - Tests pre-retry authorization gate refusals after a recorded first-attempt failure when fresh snapshots introduce ties, identity downgrade (below L1), disappeared backend identity (`backend_id=None`), empty/malformed snapshots, or reader exceptions. Verifies no additional transport is issued after refusal.
  - Includes nominal passing controls for fresh-backend substitution at initial gate, documented post-dispatch rename recovery, and reversible action controls.
  - Decorates only demonstrated failing contract cases with `@unittest.expectedFailure` and leaves passing controls ordinary.
- Created `.wavemind/bridge/outbox/jules/fx2-f2-j4-fresh-snapshot-and-tie-refusal/a1/result.json` and `.wavemind/bridge/outbox/jules/fx2-f2-j4-fresh-snapshot-and-tie-refusal/a1/report.md`.

## Test output observed
- Command executed: `python3 -m unittest tests.test_fx2_f2_j4_fresh_snapshot_and_tie_refusal`
- Timing: **VM** 0.006s
- Outcome:
  ```
  .xx.x..xxxxx.
  ----------------------------------------------------------------------
  Ran 13 tests in 0.006s

  OK (expected failures=8)
  ```

- Combined test run command executed: `python3 -m unittest tests.test_fx2_f2_j4_fresh_snapshot_and_tie_refusal tests.test_jq1_a7_fingerprint_gate tests.test_jq1_a7_rename_recovery`
- Timing: **VM** 0.009s
- Outcome:
  ```
  .xx.x..xxxxx.xx...
  ----------------------------------------------------------------------
  Ran 18 tests in 0.009s

  OK (expected failures=10)
  ```

## Limitations
- Test suite uses offline fake CDP and RAM node fixtures; live browser/CDP network services and disk frame files were not used.
- Production fix for the pre-retry gate and initial reader exception defects in `wender/act/cdp_executor.py` is part of owning fix task `fx2-f2-executor-actor-chromedriver` included in this batch.

## ABSENT
- No external network or live Chrome CDP browser connection was established or required.
- No frame files or disk persistence was written or used for node snapshots.
