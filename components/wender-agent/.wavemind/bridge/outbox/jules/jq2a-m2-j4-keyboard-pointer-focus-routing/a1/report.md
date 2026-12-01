# Task jq2a-m2-j4-keyboard-pointer-focus-routing Report

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`
- Evidence string: `PROMPT-ID jq2a-m2-j4-keyboard-pointer-focus-routing a1 39f5fadb67886ad7; read ref bridge/integration at commit 21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`

## Evidence answers
- E0 (request_index 0): `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e`
- E1 (request_index 1): `# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}`
- E2 (request_index 2): `1853ee7e5e56693fcbeace13de9f2df5bad87e516a75fd2a987c45f1a97c0ccd`
- E3 (request_index 3): `cbe70dd2a7ab9028b5de525b6587a973c5fd74a6faaa9a022386f573c8e29e33`

## Changes
- `tests/test_jq2a_m2_j4_keyboard_pointer_focus_routing.py`:
  Created contract tests for Gate G M2 4 ("Keyboard/pointer require matching geometry and focus") and invariants INV-M2-1, INV-M2-2, and INV-M2-3. Validates focus routing across distinct windows with equal node IDs, different DPR, viewport geometry, and input domains. Confirms that sibling viewport substitution refuses before send, matching focus lease and current epoch succeed, and includes dynamic probing wrappers for owning implementation `jq2a-m2-c2-focus-executor`.

## Test output observed
- Command: `python3 -m unittest tests.test_jq2a_m2_j4_keyboard_pointer_focus_routing`
- Result:
```
...........xxx..
----------------------------------------------------------------------
Ran 16 tests in 0.014s

OK (expected failures=3)
```
- Passed contract harness tests:
  - `test_positive_control_same_target_routed_input_succeeds`: ok
  - `test_negative_mutant_sibling_viewport_substitution_refuses_before_send`: ok
  - `test_mismatched_geometry_refuses_before_send`: ok
  - `test_stale_epoch_refuses_before_send`: ok
  - `test_capsule_and_child_screen_share_canonical_actuation_resource`: ok
  - `test_expired_actor_lease_refuses_focus_grant`: ok
  - `test_foreign_domain_focus_routing_refuses`: ok
  - `test_inv_m2_1_single_target_inflight_action`: ok
  - `test_inv_m2_1_nonce_fenced_release`: ok
  - `test_inv_m2_2_focus_required_operations_default_to_refusal_without_focus`: ok
  - `test_inv_m2_2_background_safe_api_operations_do_not_require_focus`: ok
  - `test_inv_m2_2_modal_blocked_focus_grant_refuses`: ok
  - `test_inv_m2_3_bare_string_path_set_raises_typeerror`: ok
- Expected failures (probing unmerged owner `jq2a-m2-c2-focus-executor`):
  - `test_owner_focus_policy_module_exports`: expected failure
  - `test_owner_target_lock_registry_acquire_and_release`: expected failure
  - `test_owner_run_ax_action_extended_keywords`: expected failure

## Limitations
- Contract tests run in offline VM environment without actual X server, Godot binary, network, or process launch.
- VM timings are VM execution timings only.

## ABSENT
- Unmerged production owner modules `wender.act.focus_policy` and `wender.act.target_lock_registry` are absent until owner task `jq2a-m2-c2-focus-executor` lands.
