# Unit gate disposition: B5 direct-QEMU round 4

Scope: the failing test identities of the gate `unit` leg on branch `vp-main-1/scaler-B5`. Each identity is either fixed in this branch or listed here with its area and the parent evidence.

## Measured baseline

| Tree | Commit | Result | Failing records | Distinct identities |
|---|---|---|---|---|
| Pinned parent | `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd` | `FAILED (failures=53, errors=1)` | 54 | 48 |
| Candidate, round 3 HEAD | `8c9874a2d2d35bb5197196433d3c2259ec7cee8f` | `FAILED (failures=52, errors=1)` | 53 | 47 |

Both rows come from one full `tools/gate.sh --leg unit` run per tree (parent spool `unit_parent.full`, candidate spool `unit_fin.full`, 2026-11-30 17:04 to 17:18). The only identity that differs is `test_b5_direct_qemu_f1.B5DirectQemuF1RegressionTests.test_h3_zero_runtime_docker_and_mandatory_ext4_qcow2_creation`, which failed on the parent and passed on the candidate in those runs; it is timing-sensitive and intermittent on both trees.

## Disposition

Of the 53 candidate records: 51 listed as outside B5/desk scope, 2 in B5/desk scope and not fixed in this round, 0 fixed. No identity is exclusive to the candidate.

| Records | Module | Area | Disposition |
|---|---|---|---|
| 1 | `test_arm64_multi_launch` | ARM64 multi-launch lifecycle | listed |
| 1 | `test_b5_direct_qemu_f2` | B5 direct-QEMU F2 regression | in scope, not fixed this round |
| 1 | `test_hygiene` | repository privacy sweep | in scope, not fixed this round |
| 7 | `test_meta_site` | memoryweb hosted fixture replay | listed |
| 17 | `test_mw_browser_goal` | memoryweb browser-goal suite | listed |
| 9 | `test_mw_rebind_caret` | memoryweb caret rebind suite | listed |
| 10 | `test_mw_stale_race` | memoryweb stale-race suite | listed |
| 6 | `test_v027_mw_triage` | memoryweb v0.27 triage suite | listed |
| 1 | `test_vp_gate_plan` | gate plan workspace socket path | listed |
| **53** | | | **51 listed, 2 in scope and open, 0 fixed** |

## Cause and parent evidence per module

### `test_arm64_multi_launch` (1 candidate records each, 1 parent records)

- Area: ARM64 multi-launch lifecycle. outside B5/desk scope.
- Cause: `TypeError: MultiLifecycleTests.test_concurrent_m7_lifecycle_binds_each_real_ledger_and_reconciliation.<locals>.allocate_root() missing 1 required posi`.
- Parent evidence: 1 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- The local `allocate_root` mock lacks the `rewind` parameter the production signature now requires.
- Identities:
  - ERROR `test_concurrent_m7_lifecycle_binds_each_real_ledger_and_reconciliation`

### `test_b5_direct_qemu_f2` (1 candidate records each, 1 parent records)

- Area: B5 direct-QEMU F2 regression. in B5/desk scope.
- Cause: `False is not true`.
- Parent evidence: 1 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- `test_c1_closed_desk_rejects_unauthenticated_never_started_and_retains_charge` refuses before `launch-intent.json` only inside the full gate process. Run alone from `tests/` and from the tree root it passes (1 of 1 each, 2026-11-30). State left by an earlier module in the one discovery process: AUSENTE — no inventar; the polluting module was not bisected.
- Identities:
  - FAIL `test_c1_closed_desk_rejects_unauthenticated_never_started_and_retains_charge`

### `test_hygiene` (1 candidate records each, 1 parent records)

- Area: repository privacy sweep. mixed: 4 files outside B5, 7 B5/desk files.
- Cause: `Lists differ: ['$HOME/Documentos/publish/vp-main-1[790 chars].py'] != []`.
- Parent evidence: 1 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- `PrivacySweepTests.test_tracked_tree_has_no_operator_home` finds 11 tracked files with the operator home literal. Outside B5: `agents/tests/test_mvctl_v02.py`, `components/video-rea/segment/ocr.py`, two `components/video-rea/contracts/ext/generations/…` records. In B5/desk scope and still carrying the literal: `daemon-adapter/tools/b5_desk_driver.py` (3), `daemon-adapter/internal/headless/qemu_desk_launch.py` (7), `daemon-adapter/internal/headless/b5_desk_driver_integration.py` (3), `daemon-adapter/internal/headless/test_qemu_desk_launch.py` (16), `tests/test_b5_direct_qemu_f1.py` (1), `tests/test_b5_direct_qemu_f2.py` (7), `tests/test_kill_guard.py` (3). The same 11 files fail on the parent. Removing them changes the launcher and driver digests and the desk profile pin; it is not done in this round.
- Identities:
  - FAIL `test_tracked_tree_has_no_operator_home`

### `test_meta_site` (7 candidate records each, 7 parent records)

- Area: memoryweb hosted fixture replay. outside B5/desk scope.
- Cause: `MV_MW_WENDER_ROOT or MV_WENDER_ROOT must identify the locked checkout`.
- Parent evidence: 7 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- The suite needs `MV_MW_WENDER_ROOT` or `MV_WENDER_ROOT` to name the locked Wender checkout. That checkout: ABSENT — do not invent. The identity cannot pass in this seat on either tree.
- Identities:
  - FAIL `test_hosted_fixture_replay_and_negative_controls`
  - FAIL `test_hosted_fixture_replay_and_negative_controls`
  - FAIL `test_hosted_fixture_replay_and_negative_controls`
  - FAIL `test_hosted_fixture_replay_and_negative_controls`
  - FAIL `test_hosted_fixture_replay_and_negative_controls`
  - FAIL `test_hosted_fixture_replay_and_negative_controls`
  - FAIL `test_hosted_fixture_replay_and_negative_controls`

### `test_mw_browser_goal` (17 candidate records each, 17 parent records)

- Area: memoryweb browser-goal suite. outside B5/desk scope.
- Cause: `None is not true`.
- Parent evidence: 17 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- The suite needs `MV_MW_WENDER_ROOT` or `MV_WENDER_ROOT` to name the locked Wender checkout. That checkout: ABSENT — do not invent. The identity cannot pass in this seat on either tree.
- Identities:
  - FAIL `test_changed_ax_target_refuses_before_input`
  - FAIL `test_cli_goal_and_text_budget`
  - FAIL `test_editor_replacement_refuses`
  - FAIL `test_enter_terminal_failure_is_unverified_effect_not_pending_input`
  - FAIL `test_enter_timeout_remains_pending_and_never_retries`
  - FAIL `test_explicit_stale_refusals_are_not_uncertain_input`
  - FAIL `test_focus_type_exact_readback_then_enter`
  - FAIL `test_goal_rebind_acquires_ax_before_pixels_without_extra_native_read`
  - FAIL `test_model_wait_keepalive_observes_without_ax`
  - FAIL `test_muse_uses_bound_ax_marks_and_rejects_invented_target`
  - FAIL `test_real_planner_click_and_journals`
  - FAIL `test_report_deadline_after_uncertain_move_keeps_rc5`
  - FAIL `test_unmatched_or_ambiguous_goal_never_dispatches`
  - FAIL `test_v027_browser_errors_have_typed_remedies_without_losing_uncertainty`
  - FAIL `test_wall_entry_returns_four`
  - FAIL `test_wall_fixtures_absorb_without_input`
  - FAIL `test_wrong_text_prevents_enter_and_preserves_delivered_receipt`

### `test_mw_rebind_caret` (9 candidate records each, 9 parent records)

- Area: memoryweb caret rebind suite. outside B5/desk scope.
- Cause: `None is not true`.
- Parent evidence: 9 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- The suite needs `MV_MW_WENDER_ROOT` or `MV_WENDER_ROOT` to name the locked Wender checkout. That checkout: ABSENT — do not invent. The identity cannot pass in this seat on either tree.
- Identities:
  - FAIL `test_caret_beside_a_glyph_is_classified_by_its_measured_pixels`
  - FAIL `test_caret_classification_cannot_extend_remaining_deadline`
  - FAIL `test_click_does_not_gain_final_caret_tolerance`
  - FAIL `test_content_change_in_final_frame_refuses_without_enter`
  - FAIL `test_flip_at_both_pixel_checks_binds_exact_retained_on_phase`
  - FAIL `test_native_identity_value_geometry_or_focus_change_refuses`
  - FAIL `test_old_gate_exhausts_same_caret_only_order_without_repeating_text`
  - FAIL `test_real_order_caret_flip_at_final_read_sends_enter_once`
  - FAIL `test_third_pixel_state_after_classification_still_refuses`

### `test_mw_stale_race` (10 candidate records each, 10 parent records)

- Area: memoryweb stale-race suite. outside B5/desk scope.
- Cause: `None is not true`.
- Parent evidence: 10 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- The suite needs `MV_MW_WENDER_ROOT` or `MV_WENDER_ROOT` to name the locked Wender checkout. That checkout: ABSENT — do not invent. The identity cannot pass in this seat on either tree.
- Identities:
  - FAIL `test_actual_stale_admission_still_exhausts_without_dispatch`
  - FAIL `test_budget_exhaustion_during_round_retry_never_delivers_text`
  - FAIL `test_focus_loss_during_round_retry_never_delivers_text`
  - FAIL `test_journal_failure_never_submits`
  - FAIL `test_journal_time_is_charged_before_rebind`
  - FAIL `test_publication_during_journal_rebinds_before_submit_once_per_action`
  - FAIL `test_rebind_pixels_round_never_retries`
  - FAIL `test_stale_round_then_admitted_delivers_text_once`
  - FAIL `test_stale_type_retries_only_refused_input_and_sends_text_once`
  - FAIL `test_transport_failure_after_text_delivery_never_retries`

### `test_v027_mw_triage` (6 candidate records each, 6 parent records)

- Area: memoryweb v0.27 triage suite. outside B5/desk scope.
- Cause: `None is not true`.
- Parent evidence: 6 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- The suite needs `MV_MW_WENDER_ROOT` or `MV_WENDER_ROOT` to name the locked Wender checkout. That checkout: ABSENT — do not invent. The identity cannot pass in this seat on either tree.
- Identities:
  - FAIL `test_br01_retry_refuses_replaced_editor_without_more_input`
  - FAIL `test_br01_stale_then_exact_text_retries_readback_not_input`
  - FAIL `test_br02_click_does_not_read_unrelated_focused_text`
  - FAIL `test_br02_selected_text_still_requires_untruncated_readback`
  - FAIL `test_br03_total_evidence_write_failure_keeps_handoff_verdict`
  - FAIL `test_br03_wall_persistence_failure_remains_handoff`

### `test_vp_gate_plan` (1 candidate records each, 1 parent records)

- Area: gate plan workspace socket path. outside B5/desk scope.
- Cause: `114 not less than 108`.
- Parent evidence: 1 failing record(s) with the same cause on `2df1ca2b4ee193e65f1ae4033104c9c71e0060cd`.
- `114 not less than 108`: the physical workspace path of this tree exceeds the platform socket path bound the test computes from it.
- Identities:
  - FAIL `test_physical_workspace_keeps_repository_socket_within_platform_limit`

## Not established

- A green `unit` leg on the candidate: ABSENT — do not invent. The two in-scope identities stay open and the 51 listed ones need their owning fronts.
- A repeated parent baseline in this round: ABSENT — do not invent. The parent figures are the single round-3 run named above.
