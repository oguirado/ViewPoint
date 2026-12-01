# Work Report: jq2a-m2-j1-per-target-lock-registry / a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `36d3fe95936e4d867b363b527b9d880bfb9d3287`
- Mode: `vm_clone`
- Evidence binding: `PROMPT-ID jq2a-m2-j1-per-target-lock-registry a1 613a7515924fd8e6`

## Evidence answers
- E0 (request_index 0): `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`
- E1 (request_index 1): `# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}`

## Changes
- Created `tests/test_jq2a_m2_j1_per_target_lock_registry.py`:
  - Defined canonical frozen dataclasses and fallbacks for `Handle`, `ActorLease`, `FocusLease`, etc.
  - Implemented dynamic owner module probing (`TargetLockRegistry` in `wender.act.target_lock_registry`).
  - Added positive controls testing local harness per-target exclusion vs distinct target progress.
  - Added negative mutant test demonstrating that naive per-instance `ActorLock` instances fail target exclusion when capsule aliases reference the same canonical destination.
  - Added contract tests for Gate G M2 1, lease nonce/generation fencing, and quarantine reconciliation, wrapped with `@owner_expected_failure` while the owning implementation remains unmerged.

## Test output observed
Running `python3 -m unittest -v tests.test_jq2a_m2_j1_per_target_lock_registry`:
```text
test_harness_gate_g_m2_1_same_resource_excludes_different_proceeds (tests.test_jq2a_m2_j1_per_target_lock_registry.TestPerTargetLockRegistryHarnessControls.test_harness_gate_g_m2_1_same_resource_excludes_different_proceeds)
Harness verification of Gate G M2 1: Same canonical target excludes; distinct target proceeds. ... ok
test_negative_mutant_per_instance_locks_fail_target_level_exclusion (tests.test_jq2a_m2_j1_per_target_lock_registry.TestPerTargetLockRegistryHarnessControls.test_negative_mutant_per_instance_locks_fail_target_level_exclusion)
Negative mutant: Independent ActorLock instances fail target exclusion for capsule aliases. ... ok
test_positive_control_distinct_resources_acquire_and_progress (tests.test_jq2a_m2_j1_per_target_lock_registry.TestPerTargetLockRegistryHarnessControls.test_positive_control_distinct_resources_acquire_and_progress)
Positive control: Distinct resources acquire and progress concurrently without interference. ... ok
test_gate_g_m2_1_target_lock_registry_canonical_exclusion (tests.test_jq2a_m2_j1_per_target_lock_registry.TestTargetLockRegistryOwnerContract.test_gate_g_m2_1_target_lock_registry_canonical_exclusion)
Gate G M2 1: TargetLockRegistry excludes same target (capsule alias) and permits distinct target. ... expected failure
test_target_lock_registry_mark_inflight_and_quarantine_reconcile (tests.test_jq2a_m2_j1_per_target_lock_registry.TestTargetLockRegistryOwnerContract.test_target_lock_registry_mark_inflight_and_quarantine_reconcile)
INV-M2-1: In-flight action marking and quarantine reconciliation. ... expected failure
test_target_lock_registry_nonce_and_generation_fenced_release (tests.test_jq2a_m2_j1_per_target_lock_registry.TestTargetLockRegistryOwnerContract.test_target_lock_registry_nonce_and_generation_fenced_release)
INV-M2-1: Nonce and generation fence releases; forged or consumed leases fail. ... expected failure

----------------------------------------------------------------------
Ran 6 tests in 0.084s

OK (expected failures=3)
```

## Limitations
- Owning implementation task `jq2a-m2-c1-target-locks` (`wender.act.target_lock_registry`) is not yet landed on `bridge/integration`, so tests targeting `TargetLockRegistry` run as expected failures.

## ABSENT
- None established.
