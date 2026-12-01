# Collection report — jq3-r-r7-c2-unpin-wender-fx2-xpass-batch2 / a1

## Documentation follow-up: remaining ERROR, FAIL and XFAIL

The user requested an English explanation of the remaining failures and a concrete path to complete their repair, published on the same branch. This follow-up updates the existing design note, this report and the result's source-evidence text. It makes no production, test, decorator or assertion change and opens no second PR.

The GitHub connector verified branch head `b2907dcdd46dc084ad961deb84885cb1d75470e3` and integration head `5a2644e752ebf5551705ab8205bef4f6eecd2a11` at the start of diagnosis, and read all three prior deliverables back at the explicit task branch. A byte-level Git-blob comparison of all 127 locally materialized published files found no differences before writing the documentation. The complete immutable pre-edit inventory is preserved byte-for-byte.

The full diagnosis is in the [design note and repair plan](https://github.com/oguirado/wender-agent/blob/bridge/jq3-r-r7-c2-unpin-wender-fx2-xpass-batch2/a1/docs/spec/jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.md#remaining-failures-diagnosis-and-repair-plan). It includes every exact original method ID, current outcome, first failing operation, source coordinates, downstream blockers, self-contained offline probes with positive controls, explicit contract decisions, owner boundaries and positive/negative acceptance criteria. A future closure recipe enumerates all 336 original owned IDs plus eight reserved IDs and rejects expected failures or skips rather than relying only on unittest's process exit code.

### Principal findings

- The seven owned ERRORs comprise two missing WriterFence collaborators, two missing TabManager imports and three correctly rejected infeasible deadline fixtures (100 ns available versus a 1,000 ns service cap). Those first exceptions mask further integration or contract questions described in groups J01 onward.
- The four FAILs comprise the layer graph, module headers, `closed` versus `ok` registry receipts, and constructor-time versus reservation-time missing-configuration rejection. The complete metadata scan identifies four current layer violations and five header-defect files, not only the first failing assertion. All 48 header-scan inputs and 42 layer-scan inputs are present and match their fetched source blobs.
- The 30 XFAILs comprise 17 Godot cases, seven broker availability guards, two missing TabManager cases, two unsupported CdpPipe constructor cases and two terminal exploration step-count cases. Existing decorators preserve unresolved evidence; they do not certify correctness.
- Canonical Godot probes demonstrate working confirmation/main-save behavior across the current irreversible commands. The original policy calls instead stop on `SCHEMA`. Valid raw Unicode separator probes independently show admission and emission contrary to the retained rejection requirement. Mailbox exception handling, UI vocabulary, status/reason fields, proposal identity, sequence accounting and stale-hash ownership need explicit contract reconciliation.
- Broker registration calls the canonical registry with the wrong signature and swallows the resulting TypeError. The published diagnosis separately qualifies the isolated unconsulted-fence and explicit close-after-STOP observations: it does not claim that `stop()` writes, that caller-owned targets were closed, or that a real guarded adapter was bypassed.
- CDP's late-reply cache is explicitly bounded FIFO behavior. Its disagreement with the proposed TTL-discard contract is documented without claiming stale delivery, an unbounded leak, or actual active-waiter delivery from a storage-only control.
- Exploration dispatches the terminal action but returns before appending its step. STOP itself is detected and no callback follows the terminal observation; the owner must define truthful terminal-action accounting.
- All seven reserved Godot errors still reach `Observation` with no frame and raise `AttributeError` on `None.handle`. A real RAM-frame positive control and further masked-fixture observations are recorded separately; no missing frame is replaced with fabricated pixels.

Annotation accounting is explicit: the original repair removed 95 already-passing XPASS annotations and 24 additional annotations after their fixture repairs, for 119 removals overall. Thirty expected-failure annotations still correspond to unresolved outcomes.

### Fresh original-method reproduction

Observed VM output from an exact-ID diagnostic that retained every original decorator:

```text
Documentation-only reproduction; retained original expected-failure decorators.
owned 41 {'XFAIL': 30, 'ERROR': 7, 'FAIL': 4}
reserved 8 {'ERROR': 7, 'PASS': 1}
VM elapsed seconds: 0.263742
Owned status drift: []
```

The diagnostic runner's exit code was 0 because no status drift occurred. It explicitly recorded the unsuccessful test outcomes above; that exit code is not a green conformance result. The complete fresh method tracebacks follow. Supplemental probe sources and observed controls are embedded in the design note, so reproduction does not depend on temporary analysis files.

<details>
<summary>owned / XFAIL / tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_during_route_replay</summary>

Primary group: **E01**. Source: [tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_during_route_replay](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py#L268). Original tests run: 1. Timing: 0.005016 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py", line 278, in test_stopstate_first_appears_during_route_replay
    self.assertEqual(len(res["steps"]), 4)
AssertionError: 3 != 4
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_post_action_observation</summary>

Primary group: **E01**. Source: [tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_post_action_observation](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py#L254). Original tests run: 1. Timing: 0.000893 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py", line 264, in test_stopstate_first_appears_post_action_observation
    self.assertEqual(len(res["steps"]), 1)
AssertionError: 0 != 1
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_raw_unicode_line_separator_in_string</summary>

Primary group: **G03**. Source: [tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_raw_unicode_line_separator_in_string](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py#L500). Original tests run: 1. Timing: 0.001063 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 502, in test_reject_raw_unicode_line_separator_in_string
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 387, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_batch_reject_later_record_preserves_earlier_valid_commands</summary>

Primary group: **G05**. Source: [tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_batch_reject_later_record_preserves_earlier_valid_commands](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py#L715). Original tests run: 1. Timing: 0.000254 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 717, in test_batch_reject_later_record_preserves_earlier_valid_commands
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 551, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_unresolved_schema_rejects_schema</summary>

Primary group: **G04**. Source: [tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_unresolved_schema_rejects_schema](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py#L568). Original tests run: 1. Timing: 0.000296 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 570, in test_unresolved_schema_rejects_schema
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 551, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotMailboxFramingContract.test_read_outbox_batches_malformed_batch_rejects_whole</summary>

Primary group: **G02**. Source: [tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotMailboxFramingContract.test_read_outbox_batches_malformed_batch_rejects_whole](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py#L238). Original tests run: 1. Timing: 0.001963 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 36, in decode_batches
    parsed = json.loads(head.decode("utf-8"))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/decoder.py", line 338, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/decoder.py", line 356, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 22 (char 21)

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 900, in read_outbox_batches
    decoded = decode_batches(raw_bytes)
              ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 41, in decode_batches
    raise ValueError("Malformed batch payload: %s" % e) from e
ValueError: Malformed batch payload: Expecting value: line 1 column 22 (char 21)

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 244, in test_read_outbox_batches_malformed_batch_rejects_whole
    batches, pending = read_outbox_batches(bad_payload, codec.decode_batches)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 902, in read_outbox_batches
    raise ValueError(f"outbox batch decoding failed: {exc}") from exc
ValueError: outbox batch decoding failed: Malformed batch payload: Expecting value: line 1 column 22 (char 21)
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotPerceiveContract.test_parse_ui_state_positive</summary>

Primary group: **G01**. Source: [tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotPerceiveContract.test_parse_ui_state_positive](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py#L127). Original tests run: 1. Timing: 0.000665 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 132, in test_parse_ui_state_positive
    family, suffix = parse_ui_state("menu.main_menu:v1", registries)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 266, in parse_ui_state
    raise ValueError(f"unknown UI state family: {family!r}")
ValueError: unknown UI state family: 'menu.main_menu'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_adapter_functions_contracts</summary>

Primary group: **G06**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_adapter_functions_contracts](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L63). Original tests run: 1. Timing: 0.003962 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 70, in test_adapter_functions_contracts
    self.assertEqual(godot_executor.node_id_for_control_path(path), expected_node_id)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: module 'wender.act.godot_executor' has no attribute 'node_id_for_control_path'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_loan_no_guessed_size_threshold</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_loan_no_guessed_size_threshold](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L244). Original tests run: 1. Timing: 0.000853 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 270, in test_loan_no_guessed_size_threshold
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_mandate_policy_owner_vs_ceo</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_mandate_policy_owner_vs_ceo](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L442). Original tests run: 1. Timing: 0.000519 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 491, in test_mandate_policy_owner_vs_ceo
    self.assertEqual(res_owner.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_negative_overblocking_control_permitted_nonirreversible_action</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_negative_overblocking_control_permitted_nonirreversible_action](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L494). Original tests run: 1. Timing: 0.000325 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 515, in test_negative_overblocking_control_permitted_nonirreversible_action
    self.assertEqual(res.get("status"), "OK")
AssertionError: 'rejected' != 'OK'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_proposal_mismatch_mutants_independent</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_proposal_mismatch_mutants_independent](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L274). Original tests run: 1. Timing: 0.000251 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 315, in test_proposal_mismatch_mutants_independent
    self.assertEqual(res_missing.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_fixture_slot</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_fixture_slot](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L167). Original tests run: 1. Timing: 0.000605 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 191, in test_table_driven_irreversible_commands_fixture_slot
    self.assertEqual(res.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_refuse_main_save</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_refuse_main_save](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L206). Original tests run: 1. Timing: 0.000294 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 239, in test_table_driven_irreversible_commands_refuse_main_save
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_sandbox_proposal_and_confirm</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_sandbox_proposal_and_confirm](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L110). Original tests run: 1. Timing: 0.000466 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 142, in test_table_driven_irreversible_commands_sandbox_proposal_and_confirm
    self.assertEqual(res.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_trusted_context_ignores_payload_forgeries</summary>

Primary group: **G07**. Source: [tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_trusted_context_ignores_payload_forgeries](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py#L406). Original tests run: 1. Timing: 0.000402 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 438, in test_trusted_context_ignores_payload_forgeries
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_e2e_8_step_simulation_and_replay_battery</summary>

Primary group: **G08**. Source: [tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_e2e_8_step_simulation_and_replay_battery](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py#L363). Original tests run: 1. Timing: 0.001195 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 369, in test_e2e_8_step_simulation_and_replay_battery
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_stale_hash</summary>

Primary group: **G09**. Source: [tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_stale_hash](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py#L434). Original tests run: 1. Timing: 0.000522 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 437, in test_negative_control_stale_hash
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

</details>

<details>
<summary>owned / XFAIL / tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_parse_ui_state_contract</summary>

Primary group: **G01**. Source: [tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_parse_ui_state_contract](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py#L284). Original tests run: 1. Timing: 0.000549 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 288, in test_parse_ui_state_contract
    family, suffix = parse_ui_state("button.primary", regs)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 266, in parse_ui_state
    raise ValueError(f"unknown UI state family: {family!r}")
ValueError: unknown UI state family: 'button.primary'
```

</details>

<details>
<summary>owned / ERROR / tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestActiveWaiterRetentionAndConnectionWideUniqueness.test_lane_local_fencing_on_overflow_or_crash</summary>

Primary group: **J03**. Source: [tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestActiveWaiterRetentionAndConnectionWideUniqueness.test_lane_local_fencing_on_overflow_or_crash](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py#L412). Original tests run: 1. Timing: 0.009999 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 414, in test_lane_local_fencing_on_overflow_or_crash
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

</details>

<details>
<summary>owned / ERROR / tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestInterleavedRepliesAndTransportCrash.test_interleaved_late_replies_active_replies_and_transport_crash</summary>

Primary group: **J03**. Source: [tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestInterleavedRepliesAndTransportCrash.test_interleaved_late_replies_active_replies_and_transport_crash](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py#L378). Original tests run: 1. Timing: 0.000264 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 380, in test_interleaved_late_replies_active_replies_and_transport_crash
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

</details>

<details>
<summary>owned / FAIL / tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_session_registry_register_resolve_close</summary>

Primary group: **J05**. Source: [tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_session_registry_register_resolve_close](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py#L435). Original tests run: 1. Timing: 0.001829 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 451, in test_session_registry_register_resolve_close
    self.assertEqual(rcpt.status, "ok")
AssertionError: 'closed' != 'ok'
- closed
+ ok
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_tab_manager_ensure_tab_and_close</summary>

Primary group: **J03**. Source: [tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_tab_manager_ensure_tab_and_close](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py#L454). Original tests run: 1. Timing: 0.000361 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 456, in test_tab_manager_ensure_tab_and_close
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_active_reply_delivered_while_late_reply_discarded</summary>

Primary group: **J04**. Source: [tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_active_reply_delivered_while_late_reply_discarded](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py#L323). Original tests run: 1. Timing: 0.000296 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 332, in test_active_reply_delivered_while_late_reply_discarded
    client = CdpPipe(chrome_bin="/bin/true", clock=fake_clock, writer_fence=mock_fence)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_expired_request_ttl_tombstones_id_and_discards_late_reply</summary>

Primary group: **J04**. Source: [tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_expired_request_ttl_tombstones_id_and_discards_late_reply](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py#L281). Original tests run: 1. Timing: 0.000379 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 290, in test_expired_request_ttl_tombstones_id_and_discards_late_reply
    client = CdpPipe(chrome_bin="/bin/true", clock=fake_clock, writer_fence=mock_fence)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestTargetRespawnAndNumericIDReuse.test_target_respawn_reuses_numeric_target_id_with_generation_fencing</summary>

Primary group: **J03**. Source: [tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestTargetRespawnAndNumericIDReuse.test_target_respawn_reuses_numeric_target_id_with_generation_fencing](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py#L344). Original tests run: 1. Timing: 0.000320 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 346, in test_target_respawn_reuses_numeric_target_id_with_generation_fencing
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_1_generation_and_epoch_non_repetition</summary>

Primary group: **J08**. Source: [tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_1_generation_and_epoch_non_repetition](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py#L430). Original tests run: 1. Timing: 0.000889 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 433, in test_inv_m1_1_generation_and_epoch_non_repetition
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_2_reply_matching_and_tombstones</summary>

Primary group: **J08**. Source: [tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_2_reply_matching_and_tombstones](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py#L450). Original tests run: 1. Timing: 0.000273 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 453, in test_inv_m1_2_reply_matching_and_tombstones
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence</summary>

Primary group: **J08**. Source: [tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py#L471). Original tests run: 1. Timing: 0.000214 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 474, in test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_negative_mutant_close_caller_tab_or_send_after_stop_raises</summary>

Primary group: **J08**. Source: [tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_negative_mutant_close_caller_tab_or_send_after_stop_raises](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py#L341). Original tests run: 1. Timing: 0.000386 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 344, in test_negative_mutant_close_caller_tab_or_send_after_stop_raises
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_ownership_matrix_caller_and_broker_combinations</summary>

Primary group: **J08**. Source: [tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_ownership_matrix_caller_and_broker_combinations](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py#L399). Original tests run: 1. Timing: 0.000220 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 402, in test_ownership_matrix_caller_and_broker_combinations
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues</summary>

Primary group: **J08**. Source: [tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py#L367). Original tests run: 1. Timing: 0.000177 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 370, in test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>owned / XFAIL / tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_stop_between_ownership_registration_and_cleanup_retains_tombstones</summary>

Primary group: **J08**. Source: [tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_stop_between_ownership_registration_and_cleanup_retains_tombstones](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py#L313). Original tests run: 1. Timing: 0.000159 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 316, in test_stop_between_ownership_registration_and_cleanup_retains_tombstones
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>owned / ERROR / tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestWindowSchedulerOwnerConformance.test_window_scheduler_submit_step_complete_stop_telemetry</summary>

Primary group: **J02**. Source: [tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestWindowSchedulerOwnerConformance.test_window_scheduler_submit_step_complete_stop_telemetry](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py#L368). Original tests run: 1. Timing: 0.006427 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 373, in test_window_scheduler_submit_step_complete_stop_telemetry
    scheduler = ws_cls(
                ^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

</details>

<details>
<summary>owned / ERROR / tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_2_fence_boundary_stop_after_boundary</summary>

Primary group: **J01**. Source: [tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_2_fence_boundary_stop_after_boundary](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py#L475). Original tests run: 1. Timing: 0.001024 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 479, in test_inv_m6_2_fence_boundary_stop_after_boundary
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

</details>

<details>
<summary>owned / ERROR / tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_atomic_budget_refusal</summary>

Primary group: **J06**. Source: [tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_atomic_budget_refusal](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py#L362). Original tests run: 1. Timing: 0.003686 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 371, in test_production_budget_governor_atomic_budget_refusal
    gov.reserve(h1, cost=5, deadline_ns=100, now_ns=0)
  File "/workspace/scratch/f120695b013c/repo/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

</details>

<details>
<summary>owned / FAIL / tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_config_required</summary>

Primary group: **J07**. Source: [tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_config_required](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py#L403). Original tests run: 1. Timing: 0.000226 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 406, in test_production_budget_governor_config_required
    with self.assertRaises(ValueError):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: ValueError not raised
```

</details>

<details>
<summary>owned / ERROR / tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_last_credit_admits</summary>

Primary group: **J06**. Source: [tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_last_credit_admits](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py#L345). Original tests run: 1. Timing: 0.000209 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 352, in test_production_budget_governor_last_credit_admits
    res1 = gov.reserve(h, cost=9, deadline_ns=100, now_ns=0)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

</details>

<details>
<summary>owned / ERROR / tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_replay_cancel_and_commit</summary>

Primary group: **J06**. Source: [tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_replay_cancel_and_commit](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py#L381). Original tests run: 1. Timing: 0.000232 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 388, in test_production_budget_governor_replay_cancel_and_commit
    res = gov.reserve(h, cost=5, deadline_ns=100, now_ns=0)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

</details>

<details>
<summary>reserved / ERROR / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_backpressure_complete_batches_and_oversize_protocol_error</summary>

Primary group: **R01**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_backpressure_complete_batches_and_oversize_protocol_error](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L115). Original tests run: 1. Timing: 0.003151 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py", line 118, in test_backpressure_complete_batches_and_oversize_protocol_error
    target.perceive(_fixture_encode_batch([base, sidecar] + [
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py", line 255, in perceive
    return Observation(self.handle, self.epoch, self._frame_seq, dpr,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py", line 167, in __post_init__
    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):
                                                     ^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'handle'
```

</details>

<details>
<summary>reserved / ERROR / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_dotted_control_healthy_slash_mutant_rejected_at_target_only</summary>

Primary group: **R01**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_dotted_control_healthy_slash_mutant_rejected_at_target_only](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L87). Original tests run: 1. Timing: 0.001234 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py", line 90, in test_dotted_control_healthy_slash_mutant_rejected_at_target_only
    obs = target.perceive(_fixture_encode_batch([base, sidecar]))
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py", line 255, in perceive
    return Observation(self.handle, self.epoch, self._frame_seq, dpr,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py", line 167, in __post_init__
    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):
                                                     ^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'handle'
```

</details>

<details>
<summary>reserved / ERROR / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_executor_public_admission_not_game_completion</summary>

Primary group: **R01**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_executor_public_admission_not_game_completion](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L164). Original tests run: 1. Timing: 0.003273 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py", line 167, in test_executor_public_admission_not_game_completion
    target.perceive(_fixture_encode_batch([base, sidecar]))
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py", line 255, in perceive
    return Observation(self.handle, self.epoch, self._frame_seq, dpr,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py", line 167, in __post_init__
    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):
                                                     ^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'handle'
```

</details>

<details>
<summary>reserved / ERROR / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_explicit_bytes_do_not_touch_filesystem</summary>

Primary group: **R01**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_explicit_bytes_do_not_touch_filesystem](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L204). Original tests run: 1. Timing: 0.003523 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py", line 209, in test_explicit_bytes_do_not_touch_filesystem
    obs = target.perceive(_fixture_encode_batch([base, sidecar]))
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py", line 255, in perceive
    return Observation(self.handle, self.epoch, self._frame_seq, dpr,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py", line 167, in __post_init__
    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):
                                                     ^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'handle'
```

</details>

<details>
<summary>reserved / ERROR / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_frame_identity_tick_and_basis_corroboration_healthy_and_mutants</summary>

Primary group: **R01**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_frame_identity_tick_and_basis_corroboration_healthy_and_mutants](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L137). Original tests run: 1. Timing: 0.003450 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py", line 151, in test_frame_identity_tick_and_basis_corroboration_healthy_and_mutants
    obs2 = target.perceive(_fixture_encode_batch([{"tick": 12}]), frame=sibling)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py", line 255, in perceive
    return Observation(self.handle, self.epoch, self._frame_seq, dpr,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py", line 167, in __post_init__
    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):
                                                     ^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'handle'
```

</details>

<details>
<summary>reserved / ERROR / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_missing_gates_and_duplicate_session_binding_fail_closed</summary>

Primary group: **R01**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_missing_gates_and_duplicate_session_binding_fail_closed](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L189). Original tests run: 1. Timing: 0.002707 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py", line 192, in test_missing_gates_and_duplicate_session_binding_fail_closed
    target.perceive(_fixture_encode_batch([base, sidecar]))
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py", line 255, in perceive
    return Observation(self.handle, self.epoch, self._frame_seq, dpr,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py", line 167, in __post_init__
    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):
                                                     ^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'handle'
```

</details>

<details>
<summary>reserved / PASS / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_public_compatibility_reexports_have_exact_identity</summary>

Primary group: **R00**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_public_compatibility_reexports_have_exact_identity](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L76). Original tests run: 1. Timing: 0.000211 seconds **VM**.

Observed: PASS; no failure/error traceback.

</details>

<details>
<summary>reserved / ERROR / tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_separate_base_sidecar_and_partial_bytes_are_not_accepted_early</summary>

Primary group: **R01**. Source: [tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_separate_base_sidecar_and_partial_bytes_are_not_accepted_early](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_jq2a_m8_c1_godot_target_implementation.py#L99). Original tests run: 1. Timing: 0.002137 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py", line 109, in test_separate_base_sidecar_and_partial_bytes_are_not_accepted_early
    obs = target.perceive(_fixture_encode_batch([sidecar]))
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py", line 255, in perceive
    return Observation(self.handle, self.epoch, self._frame_seq, dpr,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 9, in __init__
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py", line 167, in __post_init__
    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):
                                                     ^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'handle'
```

</details>

<details>
<summary>owned / FAIL / tests.test_layer_check.TestLayerCheck.test_real_repo_clean</summary>

Primary group: **M01**. Source: [tests.test_layer_check.TestLayerCheck.test_real_repo_clean](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_layer_check.py#L12). Original tests run: 1. Timing: 0.186454 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_layer_check.py", line 14, in test_real_repo_clean
    self.assertEqual(violations, [])
AssertionError: Lists differ: [{'file': 'wender/act/godot_window_driver.[1002 chars]y'"}] != []

First list contains 4 additional elements.
First extra element 0:
{'file': 'wender/act/godot_window_driver.py', 'line': 87, 'type': 'missing_header', 'importer': 'wa.act.godot_window_driver', 'imported': 'wender/perceive/godot_window_target.py', 'message': "imported module 'wender/perceive/godot_window_target.py' is missing @module header"}

Diff is 1218 characters long. Set self.maxDiff to None to see it.
```

</details>

<details>
<summary>owned / FAIL / tests.test_repo_conventions.TestConventions.test_module_headers</summary>

Primary group: **M02**. Source: [tests.test_repo_conventions.TestConventions.test_module_headers](https://github.com/oguirado/wender-agent/blob/b2907dcdd46dc084ad961deb84885cb1d75470e3/tests/test_repo_conventions.py#L25). Original tests run: 1. Timing: 0.009765 seconds **VM**.

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_repo_conventions.py", line 30, in test_module_headers
    self.assertIn(k, m, f)
AssertionError: 'book' not found in {'id': 'wa.act.budget_governor', 'layer': 1, 'owner': 'ACT', 'deps': ['wa.perceive.session_registry']} : wender/act/budget_governor.py
```

</details>

### Supplemental probe outputs retained in full

These are separately controlled diagnostic probes, not replacements for original-method outcomes. The exact runnable sources and positive-control interpretation are in the design note. In the JQ2 output, a late reply being retained means bounded storage, not proven delivery; an active-reply control means active-ID storage, not a waiting send completing; and a rejecting fence collaborator being unconsulted is not an executed denial being overridden. STOP and an explicit later cleanup call are separate operations.

<details>
<summary>Godot canonical fixtures, policy controls and record boundaries</summary>

```json
{
  "snapshot": "b2907dcdd46dc084ad961deb84885cb1d75470e3",
  "VM_seconds": 0.010558,
  "probes": {
    "P01_constructor_and_schema": {
      "VM_seconds": 0.000269,
      "observed": {
        "unknown_endpoint_keyword": {
          "exception": "TypeError",
          "message": "GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'"
        },
        "string_context_with_current_keywords": {
          "exception": "ValueError",
          "message": "trusted_context must be a dict"
        },
        "list_params": {
          "result": {
            "status": "rejected",
            "reason": "SCHEMA"
          },
          "sink_calls": 0
        },
        "empty_definition": {
          "result": {
            "status": "rejected",
            "reason": "SCHEMA"
          },
          "sink_calls": 0
        },
        "empty_closed_params": {
          "result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 1,
            "tick": 1,
            "economic_effect": true
          },
          "sink_calls": 1
        },
        "valid_typed_params": {
          "result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 1,
            "tick": 1,
            "economic_effect": true
          },
          "sink_calls": 1
        }
      }
    },
    "P02_raw_unicode": {
      "VM_seconds": 0.000414,
      "observed": {
        "raw_U2028_str": {
          "positive": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 1,
            "tick": 1,
            "economic_effect": true
          },
          "separator_result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 2,
            "tick": 2,
            "economic_effect": true
          },
          "sink_calls": 2,
          "next_seq": 3
        },
        "raw_U2028_bytes": {
          "positive": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 1,
            "tick": 1,
            "economic_effect": true
          },
          "separator_result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 2,
            "tick": 2,
            "economic_effect": true
          },
          "sink_calls": 2,
          "next_seq": 3
        },
        "raw_U2029_str": {
          "positive": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 1,
            "tick": 1,
            "economic_effect": true
          },
          "separator_result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "move",
            "seq": 2,
            "tick": 2,
            "economic_effect": true
          },
          "sink_calls": 2,
          "next_seq": 3
        }
      }
    },
    "P03_ui_vocabulary_and_malformed_outbox": {
      "VM_seconds": 0.000108,
      "observed": {
        "menu.main_menu:v1": {
          "exception": "ValueError",
          "message": "unknown UI state family: 'menu.main_menu'"
        },
        "button.primary": {
          "exception": "ValueError",
          "message": "unknown UI state family: 'button.primary'"
        },
        "dialog_confirm_v1": {
          "exception": "ValueError",
          "message": "unknown UI state family: 'dialog_confirm_v1'"
        },
        "paused": {
          "returned": [
            "paused",
            null
          ]
        },
        "modal:dialog_confirm_v1": {
          "returned": [
            "modal",
            "dialog_confirm_v1"
          ]
        },
        "valid_complete_batch": {
          "returned": {
            "batches": [
              [
                {
                  "kind": "event",
                  "tick": 1
                }
              ]
            ],
            "pending": {
              "bytes_hex": ""
            }
          }
        },
        "malformed_complete_batch": {
          "exception": "ValueError",
          "message": "outbox batch decoding failed: Malformed batch payload: Expecting value: line 1 column 22 (char 21)"
        }
      }
    },
    "P04_schema_reason_and_sequence": {
      "VM_seconds": 0.000233,
      "observed": {
        "missing_action": {
          "result": {
            "status": "rejected",
            "reason": "ACTION_UNAVAILABLE"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "unresolved_action": {
          "result": {
            "status": "rejected",
            "reason": "SCHEMA"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "unpublished_action": {
          "result": {
            "status": "rejected",
            "reason": "ACTION_UNAVAILABLE"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "nondict_action": {
          "result": {
            "status": "rejected",
            "reason": "SCHEMA"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "sequential_calls_in_original_order": {
          "results": [
            {
              "status": "admitted",
              "reason": "OK",
              "cmd": "econ_trade",
              "seq": 1,
              "tick": 1,
              "economic_effect": true
            },
            {
              "status": "rejected",
              "reason": "TICK_WINDOW"
            },
            {
              "status": "rejected",
              "reason": "SEQUENCE"
            }
          ],
          "next_seq_before_retry": 2,
          "retry_rejected_seq_with_valid_tick": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "econ_trade",
            "seq": 2,
            "tick": 2,
            "economic_effect": true
          },
          "next_seq_after_retry": 3,
          "decoded_sink_calls": [
            [
              {
                "args": {},
                "cmd": "econ_trade",
                "seq": 1,
                "tick": 1
              }
            ],
            [
              {
                "args": {},
                "cmd": "econ_trade",
                "seq": 2,
                "tick": 2
              }
            ]
          ]
        },
        "actual_dispatch_batch": {
          "results": [
            {
              "status": "admitted",
              "reason": "OK",
              "cmd": "econ_trade",
              "seq": 1,
              "tick": 1,
              "economic_effect": true
            },
            {
              "status": "rejected",
              "reason": "TICK_WINDOW"
            },
            {
              "status": "rejected",
              "reason": "SEQUENCE"
            }
          ],
          "next_seq": 2,
          "decoded_sink_calls": [
            [
              {
                "args": {},
                "cmd": "econ_trade",
                "seq": 1,
                "tick": 1
              }
            ]
          ]
        }
      }
    },
    "P05_original_policy_response_capture": {
      "VM_seconds": 0.003295,
      "observed": {
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_loan_no_guessed_size_threshold": {
          "calls": [
            {
              "record_keys": [
                "cmd",
                "exact_terms",
                "modal_id",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        },
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_mandate_policy_owner_vs_ceo": {
          "calls": [
            {
              "record_keys": [
                "cmd",
                "exact_terms",
                "modal_id",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            },
            {
              "record_keys": [
                "cmd",
                "exact_terms",
                "modal_id",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        },
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_negative_overblocking_control_permitted_nonirreversible_action": {
          "calls": [
            {
              "record_keys": [
                "cmd",
                "exact_terms",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        },
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_proposal_mismatch_mutants_independent": {
          "calls": [
            {
              "record_keys": [
                "cmd",
                "exact_terms",
                "modal_id",
                "proposal_id",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        },
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_fixture_slot": {
          "calls": [
            {
              "record_keys": [
                "cmd",
                "exact_terms",
                "modal_id",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        },
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_refuse_main_save": {
          "calls": [
            {
              "record_keys": [
                "cmd",
                "consent_verified",
                "exact_terms",
                "modal_id",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        },
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_sandbox_proposal_and_confirm": {
          "calls": [
            {
              "record_keys": [
                "cmd",
                "exact_terms",
                "modal_id",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        },
        "tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_trusted_context_ignores_payload_forgeries": {
          "calls": [
            {
              "record_keys": [
                "automation_active",
                "channel",
                "cmd",
                "consent_verified",
                "exact_terms",
                "modal_id",
                "principal",
                "slot_kind",
                "target_id"
              ],
              "result": {
                "status": "rejected",
                "reason": "SCHEMA"
              },
              "next_seq": 1
            }
          ],
          "expected_failures": 1,
          "failures": 0,
          "errors": 0
        }
      }
    },
    "P06_canonical_policy_positive_controls": {
      "VM_seconds": 0.004113,
      "observed": {
        "all_irreversible": {
          "buy_company": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_buy_company_1",
                "proposal": {
                  "modal_id": "modal_buy_company_1",
                  "cmd": "buy_company",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "buy_company",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_buy_company_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_buy_company_1",
                "proposal": {
                  "modal_id": "modal_buy_company_1",
                  "cmd": "buy_company",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "buy_company",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_buy_company_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "buy_property": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_buy_property_1",
                "proposal": {
                  "modal_id": "modal_buy_property_1",
                  "cmd": "buy_property",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "buy_property",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_buy_property_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_buy_property_1",
                "proposal": {
                  "modal_id": "modal_buy_property_1",
                  "cmd": "buy_property",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "buy_property",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_buy_property_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "ipo": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_ipo_1",
                "proposal": {
                  "modal_id": "modal_ipo_1",
                  "cmd": "ipo",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "ipo",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_ipo_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_ipo_1",
                "proposal": {
                  "modal_id": "modal_ipo_1",
                  "cmd": "ipo",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "ipo",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_ipo_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "owner_advance": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_owner_advance_1",
                "proposal": {
                  "modal_id": "modal_owner_advance_1",
                  "cmd": "owner_advance",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "owner_advance",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_owner_advance_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_owner_advance_1",
                "proposal": {
                  "modal_id": "modal_owner_advance_1",
                  "cmd": "owner_advance",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "owner_advance",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_owner_advance_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "pay_buyout": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_pay_buyout_1",
                "proposal": {
                  "modal_id": "modal_pay_buyout_1",
                  "cmd": "pay_buyout",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "pay_buyout",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_pay_buyout_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_pay_buyout_1",
                "proposal": {
                  "modal_id": "modal_pay_buyout_1",
                  "cmd": "pay_buyout",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "pay_buyout",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_pay_buyout_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "pay_dividend": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_pay_dividend_1",
                "proposal": {
                  "modal_id": "modal_pay_dividend_1",
                  "cmd": "pay_dividend",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "pay_dividend",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_pay_dividend_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_pay_dividend_1",
                "proposal": {
                  "modal_id": "modal_pay_dividend_1",
                  "cmd": "pay_dividend",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "pay_dividend",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_pay_dividend_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "raise_round": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_raise_round_1",
                "proposal": {
                  "modal_id": "modal_raise_round_1",
                  "cmd": "raise_round",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "raise_round",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_raise_round_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_raise_round_1",
                "proposal": {
                  "modal_id": "modal_raise_round_1",
                  "cmd": "raise_round",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "raise_round",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_raise_round_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "release_person": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_release_person_1",
                "proposal": {
                  "modal_id": "modal_release_person_1",
                  "cmd": "release_person",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "release_person",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_release_person_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_release_person_1",
                "proposal": {
                  "modal_id": "modal_release_person_1",
                  "cmd": "release_person",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "release_person",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_release_person_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "repay_advance": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_repay_advance_1",
                "proposal": {
                  "modal_id": "modal_repay_advance_1",
                  "cmd": "repay_advance",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "repay_advance",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_repay_advance_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_repay_advance_1",
                "proposal": {
                  "modal_id": "modal_repay_advance_1",
                  "cmd": "repay_advance",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "repay_advance",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_repay_advance_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "sell_company": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_sell_company_1",
                "proposal": {
                  "modal_id": "modal_sell_company_1",
                  "cmd": "sell_company",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "sell_company",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_sell_company_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_sell_company_1",
                "proposal": {
                  "modal_id": "modal_sell_company_1",
                  "cmd": "sell_company",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "sell_company",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_sell_company_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "sell_stake": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_sell_stake_1",
                "proposal": {
                  "modal_id": "modal_sell_stake_1",
                  "cmd": "sell_stake",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "sell_stake",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_sell_stake_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_sell_stake_1",
                "proposal": {
                  "modal_id": "modal_sell_stake_1",
                  "cmd": "sell_stake",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "sell_stake",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_sell_stake_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          },
          "take_loan": {
            "sandbox": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_take_loan_1",
                "proposal": {
                  "modal_id": "modal_take_loan_1",
                  "cmd": "take_loan",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "take_loan",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_take_loan_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "fixture": {
              "initial": {
                "status": "rejected",
                "reason": "NEEDS_CONFIRM",
                "modal_id": "modal_take_loan_1",
                "proposal": {
                  "modal_id": "modal_take_loan_1",
                  "cmd": "take_loan",
                  "target_id": "t1",
                  "terms": {
                    "amount": 5000
                  },
                  "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
                }
              },
              "sink_calls_after_initial": 0,
              "confirmation": {
                "status": "admitted",
                "reason": "OK",
                "cmd": "take_loan",
                "seq": 1,
                "tick": 11,
                "modal_id": "modal_take_loan_1",
                "economic_effect": true
              },
              "identical_seq_replay": {
                "status": "rejected",
                "reason": "DUPLICATE_SEQ"
              },
              "new_seq_used_confirmation": {
                "status": "rejected",
                "reason": "USED_CONFIRM"
              },
              "sink_calls": 1,
              "next_seq": 2
            },
            "main": {
              "initial": {
                "status": "rejected",
                "reason": "CONSENT_MAIN_SAVE"
              },
              "sink_calls_after_initial": 0
            }
          }
        },
        "loan_sizes_main": {
          "1": {
            "result": {
              "status": "rejected",
              "reason": "CONSENT_MAIN_SAVE"
            },
            "sink_calls": 0
          },
          "100000000": {
            "result": {
              "status": "rejected",
              "reason": "CONSENT_MAIN_SAVE"
            },
            "sink_calls": 0
          }
        },
        "owner_vs_ceo": {
          "owner": {
            "result": {
              "status": "rejected",
              "reason": "NEEDS_CONFIRM",
              "modal_id": "modal_ipo_1",
              "proposal": {
                "modal_id": "modal_ipo_1",
                "cmd": "ipo",
                "target_id": "c1",
                "terms": {},
                "basis_sha256": "1111111111111111111111111111111111111111111111111111111111111111"
              }
            },
            "sink_calls": 0
          },
          "ceo": {
            "result": {
              "status": "rejected",
              "reason": "MANDATE_REQUIRED"
            },
            "sink_calls": 0
          }
        },
        "nonirreversible_main_positive": {
          "result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "inspect_balance",
            "seq": 1,
            "tick": 1,
            "economic_effect": false
          },
          "sink_calls": 1
        },
        "authority_payload": {
          "clean_main": {
            "status": "rejected",
            "reason": "CONSENT_MAIN_SAVE"
          },
          "forged_main": {
            "status": "rejected",
            "reason": "SCHEMA"
          },
          "sink_calls": 0,
          "next_seq": 1
        }
      }
    },
    "P07_canonical_independent_confirmation_mutants": {
      "VM_seconds": 0.000463,
      "observed": {
        "valid": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "sell_company",
            "seq": 1,
            "tick": 11,
            "modal_id": "modal_sell_company_1",
            "economic_effect": true
          },
          "sink_calls": 1,
          "next_seq": 2
        },
        "unknown_modal": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "rejected",
            "reason": "NEEDS_CONFIRM"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "target": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "rejected",
            "reason": "TARGET_MISMATCH"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "terms": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "rejected",
            "reason": "TERMS_MISMATCH"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "command": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "rejected",
            "reason": "CMD_MISMATCH"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "binding_basis": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "rejected",
            "reason": "STALE_CONFIRM"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "caller_basis": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "rejected",
            "reason": "STALE_CONFIRM"
          },
          "sink_calls": 0,
          "next_seq": 1
        },
        "committed_tick": {
          "proposal_reason": "NEEDS_CONFIRM",
          "result": {
            "status": "rejected",
            "reason": "STALE_CONFIRM"
          },
          "sink_calls": 0,
          "next_seq": 1
        }
      }
    },
    "P08_adapter_e2e_and_basis": {
      "VM_seconds": 0.00163,
      "observed": {
        "act_exports": {
          "node_id_for_control_path": false,
          "parse_ui_state": false,
          "validate_uitree": false,
          "read_outbox_batches": false,
          "write_inbox_batch": true
        },
        "perception_exports": {
          "node_id_for_control_path": true,
          "parse_ui_state": true,
          "validate_uitree": true,
          "read_outbox_batches": true,
          "write_inbox_batch": true
        },
        "invalid_legacy_tree": [
          "top-level keys ['root'] != ['actionable', 'ax_sha256', 'ax_stable_sha256', 'counts', 'nodes', 'prune', 'schema', 'source', 'viewport']",
          "base source.kind must be 'godot'",
          "base prune must have exact keys ['name', 'version']",
          "base counts must have exact keys ['actionable', 'nodes', 'raw']",
          "sidecar top-level keys ['sidecar'] != ['base_sha256', 'nodes', 'schema']"
        ],
        "invalid_legacy_ping": {
          "exception": "ValueError",
          "message": "invalid command keys (unknown=[], missing=['args', 'seq', 'tick'])"
        },
        "invalid_legacy_ping_sink_calls": 0,
        "fake_eight_step_statuses": [
          "executed",
          "executed",
          "executed",
          "executed",
          "executed",
          "executed",
          "executed",
          "executed"
        ],
        "fake_export_tick": 31,
        "fake_export_tree_violations": [
          "sidecar top-level keys ['ax_sha256', 'b3_vocabulary', 'chart_series', 'committed_source_tick', 'public_action_registry', 'refresh_cadence'] != ['base_sha256', 'nodes', 'schema']"
        ],
        "fake_export_outbox": {
          "returned": {
            "batches": [
              [
                {
                  "action": "export_chart",
                  "b3_vocabulary": [
                    "node",
                    "control",
                    "family",
                    "states",
                    "actionable"
                  ],
                  "chart_series": [
                    100,
                    150,
                    200,
                    250
                  ],
                  "committed_sha256": "ebe02e8680af4d9c95f7348708a9f64053e6c0607524ef9a7a8f844953b73021",
                  "committed_tick": 31,
                  "refresh_cadence": 5,
                  "status": "executed"
                }
              ]
            ],
            "pending": {
              "bytes_hex": ""
            }
          }
        },
        "stale_basis_local_admission": {
          "engine_current_basis": "2eb20977ed7a97863db8e5500a95a39b9adaced11202c115a809579aa15d2846",
          "caller_basis": "0000000000000000000000000000000000000000000000000000000000000000",
          "result": {
            "status": "admitted",
            "reason": "OK",
            "cmd": "hire",
            "seq": 1,
            "tick": 1,
            "economic_effect": true
          },
          "sink_calls": 1
        },
        "stale_basis_fake_engine_control": {
          "status": "rejected",
          "reason": "stale_hash",
          "committed_tick": 0
        }
      }
    }
  }
}
```

</details>

<details>
<summary>JQ2 integration, deadline, reply-storage and unavailable-frame controls</summary>

```json
{
  "VM_seconds": 0.009980478000215953,
  "availability": {
    "CdpPipe_constructor": "(chrome_bin=None, headless=True, timeout=15, clock=None)",
    "CdpPipe_ingress_hook_present": false,
    "HarvestBroker_present": true,
    "TabManager_module_present": false,
    "broker_TabManager_is_Protocol_fallback": true,
    "broker_uses_canonical_Handle": true,
    "legacy_owner_guard": false
  },
  "broker_close_after_stop": {
    "result": "closed"
  },
  "broker_default_target_record": {
    "exception": "RegistryError",
    "is_ValueError": true,
    "message": "owned attachment requires an acknowledged session_id"
  },
  "broker_denied_fence_checks": 0,
  "broker_denied_fence_command": {
    "result": {
      "ok": true
    }
  },
  "broker_explicit_unowned_attachment_control": false,
  "broker_handle_in_canonical_registry": {
    "exception": "StaleHandleError",
    "is_ValueError": true,
    "message": "stale or closed handle: Handle(kind='cdp_tab', canonical_id='broker-probe', generation=1)"
  },
  "broker_post_stop_command_control": {
    "exception": "StoppedError",
    "is_ValueError": false,
    "message": "Target broker-probe has been STOP tombstoned."
  },
  "broker_registration_errors_swallowed": [
    [
      "TypeError",
      "SessionRegistry.register() missing 1 required positional argument: 'transport'"
    ]
  ],
  "broker_transport_calls": [
    [
      "Page.reload",
      {}
    ],
    [
      "Target.closeTarget",
      {
        "targetId": "broker-probe"
      }
    ]
  ],
  "budget_committed_charge_after_cancel_control": [
    5,
    5
  ],
  "budget_last_credit_control": [
    9,
    1
  ],
  "budget_no_cap_admission": {
    "exception": "ConfigurationRequired",
    "is_ValueError": false,
    "message": "CONFIG_REQUIRED: service_cap_ns is absent"
  },
  "budget_no_cap_constructor_succeeds": true,
  "budget_original_infeasible_deadline": {
    "exception": "DeadlineInfeasible",
    "is_ValueError": false,
    "message": "DEADLINE_INFEASIBLE: cannot fit service cap"
  },
  "budget_overflow_exception": {
    "exception": "BudgetExhausted",
    "is_ValueError": false,
    "message": "BUDGET_EXHAUSTED: global credits"
  },
  "budget_second_commit": {
    "exception": "ReservationInactive",
    "is_ValueError": false,
    "message": "RESERVATION_INACTIVE: not a pending issued token"
  },
  "budget_second_target_missing_configuration": {
    "exception": "ConfigurationRequired",
    "is_ValueError": false,
    "message": "CONFIG_REQUIRED: missing budget for ('cdp_tab', 'tab-2')"
  },
  "canonical_close_control": [
    "closed",
    "already_closed"
  ],
  "canonical_closed_resolve": {
    "exception": "StaleHandleError",
    "is_ValueError": true,
    "message": "stale or closed handle: Handle(kind='cdp_tab', canonical_id='direct', generation=1)"
  },
  "canonical_register_control": true,
  "canonical_tombstone_control": true,
  "cdp_active_reply_control": true,
  "cdp_actual_timeout": {
    "exception": "CdpError",
    "is_ValueError": false,
    "message": "timeout waiting for Page.reload"
  },
  "cdp_expired_id_no_longer_pending": true,
  "cdp_late_reply_retained": true,
  "godot_canonical_facade_identity_control": true,
  "godot_corroborated_ram_frame_control": [
    true,
    true
  ],
  "godot_masked_invalid_generation_fixture": {
    "exception": "RegistryError",
    "is_ValueError": true,
    "message": "generation must be an integer >= 1"
  },
  "godot_missing_frame": {
    "exception": "AttributeError",
    "is_ValueError": false,
    "message": "'NoneType' object has no attribute 'handle'"
  },
  "godot_missing_frame_visual_flag": false,
  "godot_wrong_kind_valid_generation_control": {
    "exception": "GodotProtocolError",
    "is_ValueError": true,
    "message": "wrong target kind"
  },
  "lock_order_control": true,
  "lock_order_inversion": {
    "exception": "LockOrderError",
    "is_ValueError": true,
    "message": "inverted metadata rank"
  },
  "scheduler_after_fence_fixture_only": {
    "step_receipts": [],
    "submit_status": "CONFIG_REQUIRED"
  },
  "scheduler_method_vs_module_lock_order": [
    false,
    true
  ],
  "scheduler_no_admitted_ticket": {
    "exception": "InvalidRequest",
    "is_ValueError": true,
    "message": "unknown ticket"
  },
  "scheduler_nonterminal_completion": {
    "exception": "InvalidRequest",
    "is_ValueError": true,
    "message": "completion must have an explicit terminal status"
  },
  "scheduler_provider_interfaces": {
    "BudgetGovernor": {
      "cancel": true,
      "commit": true,
      "reserve": true,
      "settle": false
    },
    "FocusPolicy": {
      "grant": true,
      "quarantine": false,
      "release": false,
      "try_acquire": false,
      "validate": true
    },
    "SessionRegistry": {
      "canonical_resource": false,
      "get": false,
      "resolve": true
    },
    "TargetLockRegistry": {
      "acquire": true,
      "quarantine": false,
      "release": true,
      "try_acquire": false
    }
  },
  "scheduler_receipt_missing_reason": {
    "exception": "TypeError",
    "is_ValueError": false,
    "message": "Receipt.__init__() missing 1 required positional argument: 'reason'"
  },
  "scheduler_stop_missing_registry": {
    "exception": "AttributeError",
    "is_ValueError": false,
    "message": "'NoneType' object has no attribute 'canonical_resource'"
  },
  "writer_fence_control": [
    true,
    false,
    true
  ]
}
```

</details>

<details>
<summary>Complete metadata and terminal exploration observations</summary>

```json
{
  "layer_violations": [
    {
      "file": "wender/act/godot_window_driver.py",
      "line": 87,
      "type": "missing_header",
      "importer": "wa.act.godot_window_driver",
      "imported": "wender/perceive/godot_window_target.py",
      "message": "imported module 'wender/perceive/godot_window_target.py' is missing @module header"
    },
    {
      "file": "wender/act/godot_window_driver.py",
      "line": 99,
      "type": "missing_header",
      "importer": "wa.act.godot_window_driver",
      "imported": "wender/act/window_scheduler.py",
      "message": "imported module 'wender/act/window_scheduler.py' is missing @module header"
    },
    {
      "file": "wender/perceive/godot_adapter.py",
      "line": 25,
      "type": "missing_header",
      "importer": "wa.perceive.godot_adapter",
      "imported": "wender/perceive/godot_window_target.py",
      "message": "imported module 'wender/perceive/godot_window_target.py' is missing @module header"
    },
    {
      "file": "wender/state/schema.py",
      "line": 45,
      "type": "layer_violation",
      "importer": "wa.state.schema",
      "imported": "wa.perceive.session_registry",
      "message": "layer 0 module imports layer 1 module 'wa.perceive.session_registry'"
    }
  ],
  "header_issues": [
    {
      "path": "wender/act/budget_governor.py",
      "line": 1,
      "issue": "missing_fields",
      "missing_fields": [
        "book"
      ],
      "observed_header": {
        "id": "wa.act.budget_governor",
        "layer": 1,
        "owner": "ACT",
        "deps": [
          "wa.perceive.session_registry"
        ]
      }
    },
    {
      "path": "wender/act/focus_policy.py",
      "line": 1,
      "issue": "missing_fields",
      "missing_fields": [
        "book"
      ],
      "observed_header": {
        "id": "wa.act.focus_policy",
        "layer": 2,
        "owner": "ACT",
        "deps": [
          "wa.perceive.session_registry",
          "wa.act.target_lock_registry"
        ]
      }
    },
    {
      "path": "wender/act/window_scheduler.py",
      "line": 1,
      "issue": "missing_header",
      "first_line": "\"\"\"Bounded, offline-testable scheduling over explicit ownership contracts."
    },
    {
      "path": "wender/perceive/godot_adapter.py",
      "line": 1,
      "issue": "missing_fields",
      "missing_fields": [
        "deps",
        "book"
      ],
      "observed_header": {
        "id": "wa.perceive.godot_adapter",
        "layer": 1,
        "owner": "PERCEIVE"
      }
    },
    {
      "path": "wender/perceive/godot_window_target.py",
      "line": 1,
      "issue": "missing_header",
      "first_line": "\"\"\"Handle-bound Godot T2 target, with fail-closed perception and admission."
    }
  ],
  "files_scanned": 48,
  "explore_probes": [
    {
      "driver": "PostActionStopDriver",
      "stopped": "stopstate",
      "stopstate": {
        "is_stop": true,
        "reason": "google_sorry",
        "confidence": 100,
        "evidence": [
          {
            "kind": "url",
            "value": "https://www.google.com/sorry/index"
          }
        ]
      },
      "steps_count": 0,
      "recorded_action_targets": [],
      "dispatched_actions": 1,
      "act_history": null,
      "map_screen_fps": [
        "1111111111111111"
      ],
      "events": [
        {
          "event": "observe",
          "state": "home",
          "is_stop": false
        },
        {
          "event": "candidates",
          "state": "home",
          "targets": [
            "go_sorry"
          ]
        },
        {
          "event": "act",
          "pre": "home",
          "target": "go_sorry",
          "post": "sorry"
        },
        {
          "event": "observe",
          "state": "sorry",
          "is_stop": true
        }
      ]
    },
    {
      "driver": "RouteReplayStopDriver",
      "stopped": "stopstate",
      "stopstate": {
        "is_stop": true,
        "reason": "google_sorry",
        "confidence": 100,
        "evidence": [
          {
            "kind": "url",
            "value": "https://www.google.com/sorry/index"
          }
        ]
      },
      "steps_count": 3,
      "recorded_action_targets": [
        "go_B",
        "go_C",
        "go_A"
      ],
      "dispatched_actions": 4,
      "act_history": [
        [
          "A",
          "go_B"
        ],
        [
          "B",
          "go_C"
        ],
        [
          "C",
          "go_A"
        ],
        [
          "A",
          "go_B"
        ]
      ],
      "map_screen_fps": [
        "aaaaaaaaaaaaaaaa",
        "bbbbbbbbbbbbbbbb",
        "cccccccccccccccc"
      ],
      "events": [
        {
          "event": "observe",
          "state": "A",
          "is_stop": false
        },
        {
          "event": "candidates",
          "state": "A",
          "targets": [
            "go_B"
          ]
        },
        {
          "event": "act",
          "pre": "A",
          "target": "go_B",
          "post": "B"
        },
        {
          "event": "observe",
          "state": "B",
          "is_stop": false
        },
        {
          "event": "candidates",
          "state": "B",
          "targets": [
            "go_C"
          ]
        },
        {
          "event": "act",
          "pre": "B",
          "target": "go_C",
          "post": "C"
        },
        {
          "event": "observe",
          "state": "C",
          "is_stop": false
        },
        {
          "event": "candidates",
          "state": "C",
          "targets": [
            "go_A",
            "C_untried"
          ]
        },
        {
          "event": "act",
          "pre": "C",
          "target": "go_A",
          "post": "A"
        },
        {
          "event": "observe",
          "state": "A",
          "is_stop": false
        },
        {
          "event": "candidates",
          "state": "A",
          "targets": [
            "go_B"
          ]
        },
        {
          "event": "act",
          "pre": "A",
          "target": "go_B",
          "post": "B_sorry"
        },
        {
          "event": "observe",
          "state": "B_sorry",
          "is_stop": true
        }
      ]
    }
  ],
  "observed_controls": {
    "command": "PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_layer_check.TestLayerCheck.test_synthetic_tree_violations tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_during_reset_recovery tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_healthy_near_miss_does_not_trigger_stopstate tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_bounded_healthy_route_adheres_to_max_steps",
    "tests_run": 4,
    "output": "Ran 4 tests in 0.004s\n\nOK",
    "timing_label": "VM"
  }
}
```

</details>


### Documentation validation

The required command was run after the diagnosis was assembled:

```sh
python3 -m unittest tests.test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2
```

Observed exit code: `0`; **24 tests in 0.650s (VM), OK**. Complete observed output:

```text
........................
----------------------------------------------------------------------
Ran 24 tests in 0.650s

OK
VM Godot evidence: frame_unavailable: external-owner blocker; fabricated_frames=0
VM property Godot command/authority: seed=204415021, valid_cases=64
VM property RAM frame/quota: seed=204415020, valid_cases=64
VM original methods: exact_ids=138; failures=0; errors=0; skips=0; expected_failures=0; unexpected_successes=0
VM shared-state lifecycle: seed=204415019, schedules=24, worker_threads=3, max_wait_seconds=2
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"dpr_ppm": 1, "epoch": 0, "frame_seq": 0, "handle": {"canonical_id": "t", "generation": 0, "kind": "cdp_tab"}, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-2", "phase": "shrink", "seed": 204415015, "shrink_attempts": 1}
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"field": "role", "index": 0, "invalid": 0, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-1", "phase": "shrink", "seed": 204415014, "shrink_attempts": 1}
VM property canonical_json: seed=204415018, valid_cases=64
VM property state: seed=204415016, valid_cases=64
VM property target: seed=204415017, valid_cases=64
```

The documentation audit also passed. All seven embedded Python reproduction snippets compile; all 161 distinct immutable source links resolve to existing local files and valid source line coordinates at the inspected commit. The exact original inventory is unchanged, all 48 non-passing original IDs are mapped across 21 cause groups, and the reserved passing control is included as the 49th ledger entry. The result's required shape, identifiers, evidence answers, artifact list, null SHA-256 fields and single-line/no-trailing-newline format are preserved.

```json
{
  "published_source_files_checked": 127,
  "only_changed_paths": [
    "docs/spec/jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.md",
    ".wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-unpin-wender-fx2-xpass-batch2/a1/report.md",
    ".wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-unpin-wender-fx2-xpass-batch2/a1/result.json"
  ],
  "original_inventory_preserved": true,
  "ledger_rows": 49,
  "mapped_nonpasses": 48,
  "cause_groups": 21,
  "python_reproduction_snippets_compiled": 7,
  "immutable_source_links_checked": 161,
  "result_shape_and_evidence_preserved": true
}
```

This validates the documentation and preserves the passing focused gate. The 41 owned and seven reserved non-passing original outcomes remain the documented repair workload.


## Source evidence

GitHub MCP connector; repository `oguirado/wender-agent`; explicit requested ref `bridge/integration`; observed commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`. Required capabilities were inspected in this session: explicit-ref reads, branch creation from a commit/ref, explicit-branch file creation/update, and pull-request creation. The ref was rechecked before pre-publication validation and still resolved to that commit. All bound file blob SHAs matched its tree. Source files and required merged dependencies were materialized in the VM through the connector, with blob hashes verified. No default-branch source was used.

After all 32 files were published and read back exactly, the final integration ref check observed `5a2644e752ebf5551705ab8205bef4f6eecd2a11`. A complete, non-truncated recursive Git-tree comparison found only three added files under `.wavemind/bridge/inbox/chatgpt/jq3-r-r7-c2-fix-godot-executor-and-actor-fencing/a2/` (`PROMPT.md`, `task.json`, `task.md`); every pre-existing blob, including all source and test dependencies, was unchanged. The exact gate was rerun in the VM against that unchanged source content plus this task's edits and passed (24 tests, 0.701s VM). The task branch remains rooted at the originally observed commit above. The added inbox files were neither modified nor needed by the gate.

PROMPT-ID jq3-r-r7-c2-unpin-wender-fx2-xpass-batch2 a1 8e4cac2473f6c14c

The task card/metadata were read first at the explicit ref. Their recorded source commit `a0fc37c398380ddc2f9ee625d34c2087c488b587` is older than the observed ref; the attachment's current-ref instruction takes precedence. Only authorized paths are changed, and production files are unchanged.

| Bound file at observed commit | SHA-256 of read bytes |
| --- | --- |
| [tests/test_fx2_f4_j1_program_map_injectivity_and_canonical_edges.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f4_j1_program_map_injectivity_and_canonical_edges.py) | c93c92744134fd73cff8b70ea0561f701a4727bf03c773b2862fefe007a3e6a3 |
| [tests/test_fx2_f4_j2_c11_skill_unit_promotion_and_markdown.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f4_j2_c11_skill_unit_promotion_and_markdown.py) | 3939e9f004123d9ff1fc65e62f6f5548a8781e0ede8ee95f286f325eafe8d0e5 |
| [tests/test_fx2_f4_j3_replay_version_lifecycle_and_store.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f4_j3_replay_version_lifecycle_and_store.py) | 88b5bd0b254e53f974c7bff81d2139c12a4dc8d6301f75a39970c88fabad5520 |
| [tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py) | f1b0cd1c5321e95e313c0ca7fb25b50b99b99f66bb38c99d1cae85b47f12c354 |
| [tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py) | 37e2cd6b700736e4b0a2d2a1398c73ccb649f55219f7b5ad5aa79fa87bb5a6a0 |
| [tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py) | 5e9ae207f309748b0ef07ae6bf72b23c731c57acfb5c2b2be678e0756494fcb2 |
| [tests/test_fx2_f10_j1_affordance_constellation_and_safety.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f10_j1_affordance_constellation_and_safety.py) | af274b9f26e40247fb951deea1805bf74c3346c0e807eb95b88644523c589888 |
| [tests/test_fx2_f10_j2_vision_adapter_dpi_and_iou_fusion.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f10_j2_vision_adapter_dpi_and_iou_fusion.py) | 07cfab8a1148f41a809d5e5350bedcd6f3e138ed5b506ee67e7b77020860a054 |
| [tests/test_fx2_f10_j3_state_schema_vision_selfparent_nofloat.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f10_j3_state_schema_vision_selfparent_nofloat.py) | 2aa1a844087d50b0c872862a6a0bcde5525a1cba0c9dfc33eec77b330cfb3777 |
| [tests/test_layer_check.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_layer_check.py) | 3ed6cce31548b7201a65cacf75cea8fd9b2e9e9c8ef693a6159f009c06947a79 |
| [tests/test_repo_conventions.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_repo_conventions.py) | f1fcd107ff7ed8f94a9e8c1022c7d1fa6a6fac25afe54bcf23832e57fe6a8426 |
| [wender/state/schema.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/state/schema.py) | 0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b |
| [tests/test_jq1_a9_google_ai_mode_combobox_enter.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a9_google_ai_mode_combobox_enter.py) | 0d0773556a064f1d98fb037e75b22375dfd9b6331f13f8fc55f3fe581dded942 |
| [tests/test_jq1_a9_offline_replicas_blueprint.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a9_offline_replicas_blueprint.py) | acba63f8a384b3d7547c5f52cade1738081806e4cef34edeafc0b1fd4caff8dd |
| [tests/test_known_issues_p1_web.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_known_issues_p1_web.py) | 22021e38796d4b03d3b87320dc88e2484cbc9e2cdcc25565820b176aa61dc407 |
| [tests/test_jq1_a7_fingerprint_gate.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a7_fingerprint_gate.py) | aafa1a3bc4cb3c6faf6a66b4b262a681ce1de01ab8b39ec4578267a9ad9bdd60 |
| [tests/test_fx2_f1_j2_text_extract_hierarchy.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f1_j2_text_extract_hierarchy.py) | 0bb23303d41ea80d005f4ac0c2d0f698cdf6c50e569f26fd7d27379a85a9cd33 |
| [tests/test_fx2_f2_j5_chromedriver_actionable_roles.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f2_j5_chromedriver_actionable_roles.py) | 9eb7edf0dd32a5128c860de05138fbfd6fc07ed8eba783fa6b0593c823b05717 |
| [tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py) | 13afcb8a1b3d945bffb94f4a3bc331e19babc08c20201e08611f3facaec838d4 |
| [tests/test_fx2_f4_j5_segmenter_and_demonstrations_handoff.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f4_j5_segmenter_and_demonstrations_handoff.py) | c55047261eccc00f778f8f787dbcd3628f617381ff9e22ed58ddd1845ea79e9d |
| [tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py) | c38f6e67933777bb74b80f1ff5da32032dbefda9c5fd31b1f66211ec3e05a186 |
| [tests/test_jq1_a5_affordance_constellation_spec.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a5_affordance_constellation_spec.py) | 45a2672c22c2a9ec752ba6069d967163c22f93b14f5a8d918aca60a6c5bc6939 |
| [tests/test_jq1_a6_stop_explore.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a6_stop_explore.py) | 4a3261bd931370d6b3240fd2760fe32ffcce4a9d8198861c7fd76f4a88ac3cd8 |
| [tests/test_jq1_a8_explore_drift_reset_and_stopstate.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a8_explore_drift_reset_and_stopstate.py) | ec62420c3ae79b05192d8b20a66dc570414ed2d60d9e3e3f8930b1ee6137963f |
| [tests/test_jq1_a9_chatgpt_candidate_actions_roles.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a9_chatgpt_candidate_actions_roles.py) | 632a97dd807bd5bca988924b2e305681cd5681e430dcc932eafabbec592f1d3f |
| [tests/test_jq1_a9_five_replicas_e2e_harness.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq1_a9_five_replicas_e2e_harness.py) | 543a1ae726fdeec7589d871430a6b30adaf38820390e1b9986101566e8e9cba8 |
| [tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py) | 8de4b0a0d4cf64451ceca7c572a5a83832593bfd0b428c2c8a4da75058fb7f44 |
| [tests/test_jq2a_m8_c1_godot_target_implementation.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m8_c1_godot_target_implementation.py) | 133788a605393b7a6da6730e6d29ee5a52ed367d453cf8a875011b9e3b335960 |
| [tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py) | 3c776f3dcbb9a30ec983060f0bc4918e0ba604c1d55cd05f581df6a51796e05c |
| [tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py) | 520fef077815702353be6ddd520aef5f585af30b4a4ef12e87144dace5711c4f |
| [tests/test_jq2a_m1_j1_session_registry_handles.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m1_j1_session_registry_handles.py) | 2e717d574aee5b03fb1e2a5e9197c9d37e6bfe8daab1f0b397b4b2542e277800 |
| [tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py) | 5da5f07a4cbfc95f382f058bd1f44145aee1a0c262bccd70d2a1d476fd9244ac |
| [tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py) | e954ca50b8f4a9d94d5b83acb0f7b0984dbaa179cb1dd8b9654f7378d0ee9ae0 |

## Evidence answers

E0 (request_index 0): `0e97b11b84df839e1a8fa812d0019cfacdb5b847ffb4f13ea6f7123f51f7256b`

E1 (request_index 1), verbatim without its line terminator:

```text
        if not isinstance(n["role"], str) or not isinstance(n["name"], str):
```

## Changes

The pre-edit inventory covers 336 original methods in 31 owned legacy files. **138 original methods** are now ordinary passing methods or verified affected callers: 103 FX2, 16 JQ1/known-issues, and 19 JQ2-A. Original assertion ASTs are unchanged. **95 stale expectedFailure pins** are removed; constructor, quota, canonical identity and seal fixtures account for the other repaired failures. All touched shared-helper callers are included in the exact-ID gate.

| Changed artifact | Reason |
| --- | --- |
| tests/test_fx2_f4_j1_program_map_injectivity_and_canonical_edges.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 4 affected original IDs verified. |
| tests/test_fx2_f4_j2_c11_skill_unit_promotion_and_markdown.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 15 affected original IDs verified. |
| tests/test_fx2_f4_j3_replay_version_lifecycle_and_store.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 6 affected original IDs verified. |
| tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 28 affected original IDs verified. |
| tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 23 affected original IDs verified. |
| tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 10 affected original IDs verified. |
| tests/test_fx2_f10_j1_affordance_constellation_and_safety.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 3 affected original IDs verified. |
| tests/test_fx2_f10_j2_vision_adapter_dpi_and_iou_fusion.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 2 affected original IDs verified. |
| tests/test_fx2_f10_j3_state_schema_vision_selfparent_nofloat.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 7 affected original IDs verified. |
| tests/test_jq1_a9_google_ai_mode_combobox_enter.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 3 original IDs verified. |
| tests/test_jq1_a9_offline_replicas_blueprint.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 3 original IDs verified. |
| tests/test_known_issues_p1_web.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 3 original IDs verified. |
| tests/test_jq1_a7_fingerprint_gate.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 2 original IDs verified. |
| tests/test_fx2_f1_j2_text_extract_hierarchy.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 1 affected original IDs verified. |
| tests/test_fx2_f2_j5_chromedriver_actionable_roles.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 1 affected original IDs verified. |
| tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 1 affected original IDs verified. |
| tests/test_fx2_f4_j5_segmenter_and_demonstrations_handoff.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 1 affected original IDs verified. |
| tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py | Preserve original assertions; remove proven stale failure decorators and correct demonstrated local identity/constructor/seal fixtures. 1 affected original IDs verified. |
| tests/test_jq1_a5_affordance_constellation_spec.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 1 original IDs verified. |
| tests/test_jq1_a6_stop_explore.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 1 original IDs verified. |
| tests/test_jq1_a8_explore_drift_reset_and_stopstate.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 1 original IDs verified. |
| tests/test_jq1_a9_chatgpt_candidate_actions_roles.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 1 original IDs verified. |
| tests/test_jq1_a9_five_replicas_e2e_harness.py | Remove proven stale expectedFailure decorators; original method bodies unchanged. 1 original IDs verified. |
| tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py | Move invalid WindowFrames construction under original assertRaises contexts; supply existing WriterFence for six configuration/constructor/interface smoke methods. Missing check_lock_order remains unchanged. |
| tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py | Valid RGB digests and exact slot quota; resolve registered handles to TargetRecord before original .handle identity assertions. |
| tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py | Add required reason=None only to reference Receipt fixtures; initialize sole constructor smoke method with merged WriterFence. Three helper-dependent reference methods all rerun. |
| tests/test_jq2a_m1_j1_session_registry_handles.py | Valid SHA-256 RGB seal and exact RGB slot quota; same capsule/screen ownership; target-scoped close collaborator for healthy cleanup and respawn. |
| tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py | Quota sized to four 1280x720 RGB slots; unavailable tab-manager dependent contracts remain unchanged. |
| tests/test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.py | Self-contained AST prove harness, exact-ID original-method gate, seeded properties, bounded registry schedules, and explicit missing-frame diagnostic. |
| docs/spec/jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.md | Source-bound design note and complete pre-edit inventory: every original method, source digest, decorator, helper, and outcome. |
| .wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-unpin-wender-fx2-xpass-batch2/a1/report.md | Source evidence, changes, observed output, preserved failures, and unresolved owner limitations. |
| .wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-unpin-wender-fx2-xpass-batch2/a1/result.json | Exact bridge-result-v1 identifiers, nonce, E0/E1 answers, and artifact paths; every sha256 field null. |

## Test output observed

### Post-publication current-ref revalidation

Current integration: `5a2644e752ebf5551705ab8205bef4f6eecd2a11`; the source comparison above confirms the same runtime and original-method inputs. Exact command:

```sh
python3 -m unittest tests.test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2
```

Exit code: `0`; elapsed test timing is **VM**. Complete observed output:

```text
........................
----------------------------------------------------------------------
Ran 24 tests in 0.701s

OK
VM Godot evidence: frame_unavailable: external-owner blocker; fabricated_frames=0
VM property Godot command/authority: seed=204415021, valid_cases=64
VM property RAM frame/quota: seed=204415020, valid_cases=64
VM original methods: exact_ids=138; failures=0; errors=0; skips=0; expected_failures=0; unexpected_successes=0
VM shared-state lifecycle: seed=204415019, schedules=24, worker_threads=3, max_wait_seconds=2
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"dpr_ppm": 1, "epoch": 0, "frame_seq": 0, "handle": {"canonical_id": "t", "generation": 0, "kind": "cdp_tab"}, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-2", "phase": "shrink", "seed": 204415015, "shrink_attempts": 1}
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"field": "role", "index": 0, "invalid": 0, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-1", "phase": "shrink", "seed": 204415014, "shrink_attempts": 1}
VM property canonical_json: seed=204415018, valid_cases=64
VM property state: seed=204415016, valid_cases=64
VM property target: seed=204415017, valid_cases=64
```

### Pre-publication validation and retained diagnostic output

Final required command, executed in the VM against the materialized current integration source with the owned changes:

```text
python3 -m unittest tests.test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2
```

All timings below are **VM**, not deployment/application measurements.

```text
........................
----------------------------------------------------------------------
Ran 24 tests in 0.867s

VM Godot evidence: frame_unavailable: external-owner blocker; fabricated_frames=0
VM property Godot command/authority: seed=204415021, valid_cases=64
VM property RAM frame/quota: seed=204415020, valid_cases=64
VM original methods: exact_ids=138; failures=0; errors=0; skips=0; expected_failures=0; unexpected_successes=0
VM shared-state lifecycle: seed=204415019, schedules=24, worker_threads=3, max_wait_seconds=2
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"dpr_ppm": 1, "epoch": 0, "frame_seq": 0, "handle": {"canonical_id": "t", "generation": 0, "kind": "cdp_tab"}, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-2", "phase": "shrink", "seed": 204415015, "shrink_attempts": 1}
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"field": "role", "index": 0, "invalid": 0, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-1", "phase": "shrink", "seed": 204415014, "shrink_attempts": 1}
VM property canonical_json: seed=204415018, valid_cases=64
VM property state: seed=204415016, valid_cases=64
VM property target: seed=204415017, valid_cases=64
OK
```

The 24 outer tests include an inner exact-ID run of 138 original methods. The outer gate and every affected inner method have zero skips, expected failures, unexpected successes, failures, or errors. Two live catalogue mutations are killed after 64 real controls each; self-check mutants are not counted as extra production kills. Five deterministic property domains each measure 64 valid cases. The registry check measures 24 controlled schedules with three workers, a barrier, Events, two-second waits/joins and zero leaked threads. No live application or network test is used; no frames or mutants are saved.

Full legacy triage, separate from the focused gate:

| Disposition | Pre-repair VM | Post-repair VM |
| --- | --- | --- |
| PASS | 157 | 295 |
| XPASS | 95 | 0 |
| XFAIL | 54 | 30 |
| FAIL | 5 | 4 |
| ERROR | 25 | 7 |
| SKIP | 0 | 0 |

Unchanged reserved Godot original suite: 8 methods, 1 PASS and 7 ERROR (0.021 seconds VM). The exact original IDs and errors are preserved below. No dependent green Godot conformance is claimed.

### Superseded observations, retained

- Initial A5 documentation hydration FileNotFoundError was resolved by fetching the actual dependency at the explicit ref; its unchanged original method then passed.
- An initial Godot fixture trial was vacuous because an invalid list-valued params schema rejected every command. After a closed-schema positive control exposed raw-U+2028 admission, that result was discarded; the unresolved original method/helper were restored. Final passing evidence uses valid command fixtures.
- A harness self-check initially expected boundary mutation B(<→<=) to reverse a strict inequality; the intended reversal self-check was corrected to O(<→>), and the complete harness passed.
- The first integrated property run rejected case 0 because the new fixture used tick 114 with committed tick zero. The fixture now sets committed tick to command tick minus one; the valid-domain loop passes all 64 cases.

<details>
<summary>Initial integrated gate failure output</summary>

```text
.F......................
======================================================================
FAIL: test_seeded_godot_commands_have_positive_controls_and_reject_authority (tests.test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.TestCanonicalFixtureControls.test_seeded_godot_commands_have_positive_controls_and_reject_authority)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.py", line 341, in check_property
    assertion(copy.deepcopy(fixture))
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.py", line 1019, in assertion
    self.assertEqual(admitted['status'], 'admitted')
AssertionError: 'rejected' != 'admitted'

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.py", line 1042, in test_seeded_godot_commands_have_positive_controls_and_reject_authority
    check_property(assertion, fixture, seed=seed, case=case,
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq3_r_r7_c2_unpin_wender_fx2_xpass_batch2.py", line 371, in check_property
    raise AssertionError(json.dumps(evidence, sort_keys=True)) from original_error
AssertionError: {"case": 0, "disposition": "property_failure", "minimal_fixture": {"authority": "actor", "dir": "\u00e1\u03a9", "tick": 114}, "seed": 204415021, "shrink_attempts": 1}

----------------------------------------------------------------------
Ran 24 tests in 0.873s

FAILED (failures=1)
VM Godot evidence: frame_unavailable: external-owner blocker; fabricated_frames=0
VM property RAM frame/quota: seed=204415020, valid_cases=64
VM original methods: exact_ids=138; failures=0; errors=0; skips=0; expected_failures=0; unexpected_successes=0
VM shared-state lifecycle: seed=204415019, schedules=24, worker_threads=3, max_wait_seconds=2
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"dpr_ppm": 1, "epoch": 0, "frame_seq": 0, "handle": {"canonical_id": "t", "generation": 0, "kind": "cdp_tab"}, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-2", "phase": "shrink", "seed": 204415015, "shrink_attempts": 1}
VM mutation proof {"case": 0, "cases": 64, "controls": 64, "detail": "AssertionError: []", "disposition": "kill", "minimal_fixture": {"field": "role", "index": 0, "invalid": 0, "state": {"actionable": [], "ax_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "ax_stable_sha256": "0000000000000000000000000000000000000000000000000000000000000000", "counts": {"actionable": 0, "nodes": 1, "raw": 1}, "nodes": [{"actionable": false, "box": null, "depth": 0, "id": "0000000000000000", "name": "", "ordinal": 0, "parent": null, "role": "", "states": {}}], "prune": {}, "schema": "wender.state/v1", "source": {"kind": "cdp", "title": "", "url": ""}, "viewport": null}}, "mutation": "M-wender-state-schema-1", "phase": "shrink", "seed": 204415014, "shrink_attempts": 1}
VM property canonical_json: seed=204415018, valid_cases=64
VM property state: seed=204415016, valid_cases=64
VM property target: seed=204415017, valid_cases=64
```

</details>

## Limitations

The focused gate is ready for collection, not acceptance. The full legacy inventory remains 30 XFAIL, 4 FAIL and 7 ERROR. All those originals and assertions are preserved; no new failure decorator or skip was introduced. The missing-frame diagnostic records an unavailable observation and the exact known exception, while asserting no FrameRef is manufactured. It is test-local evidence, not a production repair. The external w8u-wa-godot / w8u-wa-fence owner must merge the repair before dependent green checks. Further production edits require a regenerated manifest and fresh factory dry-run after the reservation is released.

The unchanged convention checks continue to expose protected header and layer defects. The scheduler fixtures that only assert construction/attribute presence remain smoke evidence; neither their names nor this PR certifies scheduling, fence, timeout or deadline semantics. The original broad Godot end-to-end assertions remain externally blocked. Raw U+2028 and stale caller-basis probes demonstrate protected live gaps without weakening the corresponding rejection expectations.

Unresolved exact method IDs and observed terminal details:

| Original method ID | Disposition | Observed terminal detail |
| --- | --- | --- |
| tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_raw_unicode_line_separator_in_string | XFAIL | TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint' |
| tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_batch_reject_later_record_preserves_earlier_valid_commands | XFAIL | TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint' |
| tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_unresolved_schema_rejects_schema | XFAIL | TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint' |
| tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotMailboxFramingContract.test_read_outbox_batches_malformed_batch_rejects_whole | XFAIL | ValueError: outbox batch decoding failed: Malformed batch payload: Expecting value: line 1 column 22 (char 21) |
| tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotPerceiveContract.test_parse_ui_state_positive | XFAIL | ValueError: unknown UI state family: 'menu.main_menu' |
| tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_e2e_8_step_simulation_and_replay_battery | XFAIL | ValueError: trusted_context must be a dict |
| tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_stale_hash | XFAIL | ValueError: trusted_context must be a dict |
| tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_parse_ui_state_contract | XFAIL | ValueError: unknown UI state family: 'button.primary' |
| tests.test_layer_check.TestLayerCheck.test_real_repo_clean | FAIL | Diff is 1218 characters long. Set self.maxDiff to None to see it. |
| tests.test_repo_conventions.TestConventions.test_module_headers | FAIL | AssertionError: 'book' not found in {'id': 'wa.act.budget_governor', 'layer': 1, 'owner': 'ACT', 'deps': ['wa.perceive.session_registry']} : wender/act/budget_governor.py |
| tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_during_route_replay | XFAIL | AssertionError: 3 != 4 |
| tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_post_action_observation | XFAIL | AssertionError: 0 != 1 |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_adapter_functions_contracts | XFAIL | AttributeError: module 'wender.act.godot_executor' has no attribute 'node_id_for_control_path' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_loan_no_guessed_size_threshold | XFAIL | AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_mandate_policy_owner_vs_ceo | XFAIL | AssertionError: 'rejected' != 'NEEDS_CONFIRM' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_negative_overblocking_control_permitted_nonirreversible_action | XFAIL | AssertionError: 'rejected' != 'OK' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_proposal_mismatch_mutants_independent | XFAIL | AssertionError: 'rejected' != 'NEEDS_CONFIRM' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_fixture_slot | XFAIL | AssertionError: 'rejected' != 'NEEDS_CONFIRM' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_refuse_main_save | XFAIL | AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_sandbox_proposal_and_confirm | XFAIL | AssertionError: 'rejected' != 'NEEDS_CONFIRM' |
| tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_trusted_context_ignores_payload_forgeries | XFAIL | AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE' |
| tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_2_fence_boundary_stop_after_boundary | ERROR | AttributeError: 'NoneType' object has no attribute 'metadata_lock' |
| tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestActiveWaiterRetentionAndConnectionWideUniqueness.test_lane_local_fencing_on_overflow_or_crash | ERROR | ModuleNotFoundError: No module named 'wender.perceive.tab_manager' |
| tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestInterleavedRepliesAndTransportCrash.test_interleaved_late_replies_active_replies_and_transport_crash | ERROR | ModuleNotFoundError: No module named 'wender.perceive.tab_manager' |
| tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_session_registry_register_resolve_close | FAIL | + ok |
| tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_tab_manager_ensure_tab_and_close | XFAIL | ModuleNotFoundError: No module named 'wender.perceive.tab_manager' |
| tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_active_reply_delivered_while_late_reply_discarded | XFAIL | TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence' |
| tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_expired_request_ttl_tombstones_id_and_discards_late_reply | XFAIL | TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence' |
| tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestTargetRespawnAndNumericIDReuse.test_target_respawn_reuses_numeric_target_id_with_generation_fencing | XFAIL | ModuleNotFoundError: No module named 'wender.perceive.tab_manager' |
| tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestWindowSchedulerOwnerConformance.test_window_scheduler_submit_step_complete_stop_telemetry | ERROR | AttributeError: 'NoneType' object has no attribute 'metadata_lock' |
| tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_atomic_budget_refusal | ERROR | wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap |
| tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_config_required | FAIL | AssertionError: ValueError not raised |
| tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_last_credit_admits | ERROR | wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap |
| tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_replay_cancel_and_commit | ERROR | wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap |
| tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_1_generation_and_epoch_non_repetition | XFAIL | AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent |
| tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_2_reply_matching_and_tombstones | XFAIL | AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent |
| tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence | XFAIL | AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent |
| tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_negative_mutant_close_caller_tab_or_send_after_stop_raises | XFAIL | AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent |
| tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_ownership_matrix_caller_and_broker_combinations | XFAIL | AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent |
| tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues | XFAIL | AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent |
| tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_stop_between_ownership_registration_and_cleanup_retains_tombstones | XFAIL | AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent |

## ABSENT

- A merged resolution of the reserved no-frame Godot observation contract is ABSENT in this snapshot.
- `wender.perceive.tab_manager` and the related required broker/TTL integration prerequisites are ABSENT where the preserved tests report them; no fallback API was invented. Existing merged session-registry and WriterFence APIs were used only as actually present.
- Live Godot pixels, engine-bound corroboration for unavailable frames, and live application execution are ABSENT. No pixels are manufactured to substitute for that evidence.
- Proof of full-repository acceptance or acceptance by the orchestrator is ABSENT. A pull request only collects the owned changes.

## Preserved detailed observations

<details>
<summary>All non-passing pre-repair original-method outcomes</summary>

### tests.test_fx2_f4_j2_c11_skill_unit_promotion_and_markdown.TestFx2F4J2C11SkillUnitPromotionAndMarkdown.test_parse_skill_md_literal_target_v1_valid — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f4_j2_c11_skill_unit_promotion_and_markdown.py", line 200, in test_parse_skill_md_literal_target_v1_valid
    parsed = parse_skill_md(literal_md)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/remember/skills.py", line 238, in parse_skill_md
    raise SkillRejected("invalid Markdown envelope")
wender.remember.skills.SkillRejected: invalid Markdown envelope
```

### tests.test_fx2_f4_j2_c11_skill_unit_promotion_and_markdown.TestFx2F4J2C11SkillUnitPromotionAndMarkdown.test_parse_skill_md_preserves_unicode_without_normalization — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f4_j2_c11_skill_unit_promotion_and_markdown.py", line 345, in test_parse_skill_md_preserves_unicode_without_normalization
    parsed = parse_skill_md(literal_unicode_md)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/remember/skills.py", line 238, in parse_skill_md
    raise SkillRejected("invalid Markdown envelope")
wender.remember.skills.SkillRejected: invalid Markdown envelope
```

### tests.test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.TestGodotUiTreeValidatorContract.test_valid_empty_table_control — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py", line 193, in test_valid_empty_table_control
    self.assertEqual(errs, [])
AssertionError: Lists differ: ["sidecar.nodes['7eaad74be8e53b4d'] has ta[226 chars]ce'"] != []

First list contains 3 additional elements.
First extra element 0:
"sidecar.nodes['7eaad74be8e53b4d'] has table summary linkage but base role is 'Table'"

+ []
- ["sidecar.nodes['7eaad74be8e53b4d'] has table summary linkage but base role is "
-  "'Table'",
-  "sidecar.nodes['15438069f85b1173'] non-summary node (role='Chart') forbids "
-  "'as_of_tick'",
-  "sidecar.nodes['15438069f85b1173'] non-summary node (role='Chart') forbids "
-  "'refresh_cadence'"]
```

### tests.test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.TestGodotUiTreeValidatorContract.test_valid_nonempty_table_control — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j1_godot_uitree_base_and_sidecar_validator.py", line 185, in test_valid_nonempty_table_control
    self.assertEqual(errs, [])
AssertionError: Lists differ: ["sidecar.nodes['7eaad74be8e53b4d'] has ta[380 chars]ce'"] != []

First list contains 5 additional elements.
First extra element 0:
"sidecar.nodes['7eaad74be8e53b4d'] has table summary linkage but base role is 'Table'"

+ []
- ["sidecar.nodes['7eaad74be8e53b4d'] has table summary linkage but base role is "
-  "'Table'",
-  "sidecar.nodes['2755d137f1c099a0'] has row linkage but base role is 'Row'",
-  "sidecar.nodes['d9f2f0cae48f573f'] has cell linkage but base role is 'Cell'",
-  "sidecar.nodes['15438069f85b1173'] non-summary node (role='Chart') forbids "
-  "'as_of_tick'",
-  "sidecar.nodes['15438069f85b1173'] non-summary node (role='Chart') forbids "
-  "'refresh_cadence'"]
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorInitializationContract.test_godot_executor_coincident_or_partial_endpoints_refuses — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 340, in test_godot_executor_coincident_or_partial_endpoints_refuses
    GodotExecutor(
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorInitializationContract.test_godot_executor_omitted_pair_off — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 321, in test_godot_executor_omitted_pair_off
    exec_inst = GodotExecutor(
                ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorInitializationContract.test_godot_executor_valid_endpoints_initialization — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 303, in test_godot_executor_valid_endpoints_initialization
    exec_inst = GodotExecutor(
                ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_boolean_tick_or_seq — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 432, in test_reject_boolean_tick_or_seq
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 386, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_duplicate_json_keys — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 405, in test_reject_duplicate_json_keys
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 386, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_nested_float — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 423, in test_reject_nested_float
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 386, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_payload_authority_fields — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 450, in test_reject_payload_authority_fields
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 386, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_raw_unicode_line_separator_in_string — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 441, in test_reject_raw_unicode_line_separator_in_string
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 386, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_unknown_fields — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 414, in test_reject_unknown_fields
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 386, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_batch_reject_later_record_preserves_earlier_valid_commands — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 570, in test_batch_reject_later_record_preserves_earlier_valid_commands
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 475, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_current_boundary_controls_no_economic_tick_constraint — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 519, in test_current_boundary_controls_no_economic_tick_constraint
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 475, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_economic_command_requires_committed_tick_plus_one — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 503, in test_economic_command_requires_committed_tick_plus_one
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 475, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_multiple_trusted_streams_sequence_isolated — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 554, in test_multiple_trusted_streams_sequence_isolated
    exec_stream1 = self._get_executor(context="stream_1")
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 475, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_stream_sequence_gap_rejects_sequence — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 531, in test_stream_sequence_gap_rejects_sequence
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 475, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_stream_sequence_replay_rejects_duplicate_seq — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 540, in test_stream_sequence_replay_rejects_duplicate_seq
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 475, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_unresolved_schema_rejects_schema — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 494, in test_unresolved_schema_rejects_schema
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 475, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotMailboxFramingContract.test_read_outbox_batches_malformed_batch_rejects_whole — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 36, in decode_batches
    parsed = json.loads(head.decode("utf-8"))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/decoder.py", line 338, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/decoder.py", line 356, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 22 (char 21)

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/godot.py", line 900, in read_outbox_batches
    decoded = decode_batches(raw_bytes)
              ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 41, in decode_batches
    raise ValueError("Malformed batch payload: %s" % e) from e
ValueError: Malformed batch payload: Expecting value: line 1 column 22 (char 21)

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 237, in test_read_outbox_batches_malformed_batch_rejects_whole
    batches, pending = read_outbox_batches(bad_payload, codec.decode_batches)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/godot.py", line 902, in read_outbox_batches
    raise ValueError(f"outbox batch decoding failed: {exc}") from exc
ValueError: outbox batch decoding failed: Malformed batch payload: Expecting value: line 1 column 22 (char 21)
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotPerceiveContract.test_parse_ui_state_positive — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 133, in test_parse_ui_state_positive
    family, suffix = parse_ui_state("menu.main_menu:v1", registries)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/godot.py", line 266, in parse_ui_state
    raise ValueError(f"unknown UI state family: {family!r}")
ValueError: unknown UI state family: 'menu.main_menu'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotPerceiveContract.test_validate_uitree_valid_positive — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 156, in test_validate_uitree_valid_positive
    self.assertEqual(violations, [])
AssertionError: Lists differ: ["top-level keys ['nodes'] != ['actionable[330 chars]a']"] != []

First list contains 5 additional elements.
First extra element 0:
"top-level keys ['nodes'] != ['actionable', 'ax_sha256', 'ax_stable_sha256', 'counts', 'nodes', 'prune', 'schema', 'source', 'viewport']"

+ []
- ["top-level keys ['nodes'] != ['actionable', 'ax_sha256', 'ax_stable_sha256', "
-  "'counts', 'nodes', 'prune', 'schema', 'source', 'viewport']",
-  "base source.kind must be 'godot'",
-  "base prune must have exact keys ['name', 'version']",
-  "base counts must have exact keys ['actionable', 'nodes', 'raw']",
-  "sidecar top-level keys ['annotations'] != ['base_sha256', 'nodes', 'schema']"]
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_e2e_8_step_simulation_and_replay_battery — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 365, in test_e2e_8_step_simulation_and_replay_battery
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_godot_executor_initialization_and_dispatch — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 348, in test_godot_executor_initialization_and_dispatch
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_duplicated_applied_outcome — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 467, in test_negative_control_duplicated_applied_outcome
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_reordered_outcome — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 482, in test_negative_control_reordered_outcome
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_stale_hash — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 434, in test_negative_control_stale_hash
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_wrong_action — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 420, in test_negative_control_wrong_action
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_parse_ui_state_contract — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 289, in test_parse_ui_state_contract
    family, suffix = parse_ui_state("button.primary", regs)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/godot.py", line 266, in parse_ui_state
    raise ValueError(f"unknown UI state family: {family!r}")
ValueError: unknown UI state family: 'button.primary'
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_validate_uitree_contract — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 302, in test_validate_uitree_contract
    self.assertEqual(violations, [])
AssertionError: Lists differ: ["sidecar top-level keys ['ax_sha256', 're[50 chars]a']"] != []

First list contains 1 additional elements.
First extra element 0:
"sidecar top-level keys ['ax_sha256', 'refresh_cadence'] != ['base_sha256', 'nodes', 'schema']"

+ []
- ["sidecar top-level keys ['ax_sha256', 'refresh_cadence'] != ['base_sha256', "
-  "'nodes', 'schema']"]
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_write_inbox_batch_contract — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 332, in test_write_inbox_batch_contract
    write_inbox_batch(records, self.codec.encode_batch, sink)
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/godot.py", line 996, in write_inbox_batch
    c_rec = validate_inbox_record(rec)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/godot.py", line 936, in validate_inbox_record
    raise ValueError(f"invalid command keys (unknown={unknown}, missing={missing})")
ValueError: invalid command keys (unknown=['action', 'person_id'], missing=['args', 'cmd', 'seq', 'tick'])
```

### tests.test_layer_check.TestLayerCheck.test_real_repo_clean — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_layer_check.py", line 14, in test_real_repo_clean
    self.assertEqual(violations, [])
AssertionError: Lists differ: [{'file': 'wender/act/godot_window_driver.[1002 chars]y'"}] != []

First list contains 4 additional elements.
First extra element 0:
{'file': 'wender/act/godot_window_driver.py', 'line': 87, 'type': 'missing_header', 'importer': 'wa.act.godot_window_driver', 'imported': 'wender/perceive/godot_window_target.py', 'message': "imported module 'wender/perceive/godot_window_target.py' is missing @module header"}

Diff is 1218 characters long. Set self.maxDiff to None to see it.
```

### tests.test_repo_conventions.TestConventions.test_module_headers — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_repo_conventions.py", line 30, in test_module_headers
    self.assertIn(k, m, f)
AssertionError: 'book' not found in {'id': 'wa.act.budget_governor', 'layer': 1, 'owner': 'ACT', 'deps': ['wa.perceive.session_registry']} : wender/act/budget_governor.py
```

### tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_during_route_replay — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py", line 278, in test_stopstate_first_appears_during_route_replay
    self.assertEqual(len(res["steps"]), 4)
AssertionError: 3 != 4
```

### tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_post_action_observation — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py", line 264, in test_stopstate_first_appears_post_action_observation
    self.assertEqual(len(res["steps"]), 1)
AssertionError: 0 != 1
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_adapter_functions_contracts — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 70, in test_adapter_functions_contracts
    self.assertEqual(godot_executor.node_id_for_control_path(path), expected_node_id)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: module 'wender.act.godot_executor' has no attribute 'node_id_for_control_path'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_loan_no_guessed_size_threshold — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 271, in test_loan_no_guessed_size_threshold
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_mandate_policy_owner_vs_ceo — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 492, in test_mandate_policy_owner_vs_ceo
    self.assertEqual(res_owner.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_negative_overblocking_control_permitted_nonirreversible_action — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 516, in test_negative_overblocking_control_permitted_nonirreversible_action
    self.assertEqual(res.get("status"), "OK")
AssertionError: 'rejected' != 'OK'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_proposal_mismatch_mutants_independent — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 316, in test_proposal_mismatch_mutants_independent
    self.assertEqual(res_missing.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_fixture_slot — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 192, in test_table_driven_irreversible_commands_fixture_slot
    self.assertEqual(res.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_refuse_main_save — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 240, in test_table_driven_irreversible_commands_refuse_main_save
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_sandbox_proposal_and_confirm — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 143, in test_table_driven_irreversible_commands_sandbox_proposal_and_confirm
    self.assertEqual(res.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_trusted_context_ignores_payload_forgeries — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 439, in test_trusted_context_ignores_payload_forgeries
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestJQ2AM6J3FixturesAndPositiveControls.test_window_frames_sequence_validation — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 290, in test_window_frames_sequence_validation
    wf_bad_seq = WindowFrames(
                 ^^^^^^^^^^^^^
  File "<string>", line 8, in __init__
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/session_registry.py", line 322, in __post_init__
    raise FrameValidationError("frame sequence must be strictly increasing")
wender.perceive.session_registry.FrameValidationError: frame sequence must be strictly increasing
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_1_admission_and_service_cap_config_required — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 439, in test_inv_m6_1_admission_and_service_cap_config_required
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_1_edf_dispatch_and_deadline_ties_submission_order — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 460, in test_inv_m6_1_edf_dispatch_and_deadline_ties_submission_order
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_2_fence_boundary_stop_after_boundary — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 479, in test_inv_m6_2_fence_boundary_stop_after_boundary
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_3_deadline_never_restarts_across_retries — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 536, in test_inv_m6_3_deadline_never_restarts_across_retries
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_3_timeout_after_send_returns_unknown_retains_consumption_quarantines — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 517, in test_inv_m6_3_timeout_after_send_returns_unknown_retains_consumption_quarantines
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_3_unsent_expiry_refuses_and_refunds_once — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 498, in test_inv_m6_3_unsent_expiry_refuses_and_refunds_once
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_reconcile_quarantine_requires_terminal_acknowledgment — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 555, in test_reconcile_quarantine_requires_terminal_acknowledgment
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestActiveWaiterRetentionAndConnectionWideUniqueness.test_connection_wide_request_uniqueness_and_active_waiter_retention — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 404, in test_connection_wide_request_uniqueness_and_active_waiter_retention
    self.assertNotEqual(tr_a.handle.canonical_id, tr_b.handle.canonical_id)
                        ^^^^^^^^^^^
AttributeError: 'Handle' object has no attribute 'handle'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestActiveWaiterRetentionAndConnectionWideUniqueness.test_lane_local_fencing_on_overflow_or_crash — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 409, in test_lane_local_fencing_on_overflow_or_crash
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestHealthyControlsAndValueContracts.test_duck_typing_and_frame_ref_rgb_uint8_array — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 231, in test_duck_typing_and_frame_ref_rgb_uint8_array
    fr = FrameRef(h, 1, 0, 100, 100, rgb_data, "sha256_mock")
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/session_registry.py", line 140, in __post_init__
    raise FrameValidationError("RGB content digest mismatch")
wender.perceive.session_registry.FrameValidationError: RGB content digest mismatch
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestHealthyControlsAndValueContracts.test_shared_dataclasses_field_layout_and_immutability — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 188, in test_shared_dataclasses_field_layout_and_immutability
    fr = FrameRef(h, 0, 1, 640, 480, np.zeros((480, 640, 3), dtype=np.uint8), "digest_123")
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/session_registry.py", line 140, in __post_init__
    raise FrameValidationError("RGB content digest mismatch")
wender.perceive.session_registry.FrameValidationError: RGB content digest mismatch
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestInterleavedRepliesAndTransportCrash.test_interleaved_late_replies_active_replies_and_transport_crash — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 375, in test_interleaved_late_replies_active_replies_and_transport_crash
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_session_registry_register_resolve_close — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 446, in test_session_registry_register_resolve_close
    self.assertEqual(rcpt.status, "ok")
AssertionError: 'closed' != 'ok'
- closed
+ ok
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_tab_manager_ensure_tab_and_close — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 451, in test_tab_manager_ensure_tab_and_close
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_active_reply_delivered_while_late_reply_discarded — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 327, in test_active_reply_delivered_while_late_reply_discarded
    client = CdpPipe(chrome_bin="/bin/true", clock=fake_clock, writer_fence=mock_fence)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_expired_request_ttl_tombstones_id_and_discards_late_reply — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 285, in test_expired_request_ttl_tombstones_id_and_discards_late_reply
    client = CdpPipe(chrome_bin="/bin/true", clock=fake_clock, writer_fence=mock_fence)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestTargetRespawnAndNumericIDReuse.test_target_respawn_reuses_numeric_target_id_with_generation_fencing — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 341, in test_target_respawn_reuses_numeric_target_id_with_generation_fencing
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestDeficitFairnessAndStarvationDrainContract.test_gate_g_m6_2_fairness_bound_and_positive_control — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 268, in test_gate_g_m6_2_fairness_bound_and_positive_control
    scheduler.submit(req_patient)
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 186, in submit
    return Receipt(action_id=req.action_id, handle=req.handle, status="ENQUEUED")
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: Receipt.__init__() missing 1 required positional argument: 'reason'
```

### tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestDeficitFairnessAndStarvationDrainContract.test_negative_mutant_unbounded_edf_promotions_starves_patient — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 299, in test_negative_mutant_unbounded_edf_promotions_starves_patient
    scheduler.submit(req_patient)
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 186, in submit
    return Receipt(action_id=req.action_id, handle=req.handle, status="ENQUEUED")
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: Receipt.__init__() missing 1 required positional argument: 'reason'
```

### tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestDeficitFairnessAndStarvationDrainContract.test_separately_mark_focus_settle_and_quarantine_stalls — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 330, in test_separately_mark_focus_settle_and_quarantine_stalls
    scheduler.submit(ActionRequest(self.t1, "a1", 1, {}, 1, 1000))
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 186, in submit
    return Receipt(action_id=req.action_id, handle=req.handle, status="ENQUEUED")
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: Receipt.__init__() missing 1 required positional argument: 'reason'
```

### tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestWindowSchedulerOwnerConformance.test_window_scheduler_owner_import_and_initialization — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 353, in test_window_scheduler_owner_import_and_initialization
    scheduler = ws_cls(
                ^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestWindowSchedulerOwnerConformance.test_window_scheduler_submit_step_complete_stop_telemetry — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 373, in test_window_scheduler_submit_step_complete_stop_telemetry
    scheduler = ws_cls(
                ^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m1_j1_session_registry_handles.TestSessionRegistryContract.test_gate_g_m1_1_stale_handles_never_resolve_and_respawn — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j1_session_registry_handles.py", line 222, in test_gate_g_m1_1_stale_handles_never_resolve_and_respawn
    self.assertEqual(receipt.status, "closed")
AssertionError: 'cleanup_pending' != 'closed'
- cleanup_pending
+ closed
```

### tests.test_jq2a_m1_j1_session_registry_handles.TestSessionRegistryContract.test_register_supported_kinds_and_aliasing — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j1_session_registry_handles.py", line 193, in test_register_supported_kinds_and_aliasing
    child_screen_handle = registry.register("xvfb_screen", "shared-dest-1", capsule_transport, owned=False)
                          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/session_registry.py", line 405, in register
    raise AliasConflictError("duplicate registration cannot change ownership")
wender.perceive.session_registry.AliasConflictError: duplicate registration cannot change ownership
```

### tests.test_jq2a_m1_j1_session_registry_handles.TestSessionRegistryContract.test_repeated_respawn_including_large_generations — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j1_session_registry_handles.py", line 263, in test_repeated_respawn_including_large_generations
    h_fresh = registry.register("godot_window", canonical_id, transport, owned=True)
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/session_registry.py", line 398, in register
    raise QuarantinedTargetError("destination has unresolved cleanup/STOP")
wender.perceive.session_registry.QuarantinedTargetError: destination has unresolved cleanup/STOP
```

### tests.test_jq2a_m1_j1_session_registry_handles.TestSessionRegistryRecordsAndSchema.test_record_schemas_and_field_order — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j1_session_registry_handles.py", line 82, in test_record_schemas_and_field_order
    fr = FrameRef(
         ^^^^^^^^^
  File "<string>", line 10, in __init__
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/session_registry.py", line 140, in __post_init__
    raise FrameValidationError("RGB content digest mismatch")
wender.perceive.session_registry.FrameValidationError: RGB content digest mismatch
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_atomic_budget_refusal — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 371, in test_production_budget_governor_atomic_budget_refusal
    gov.reserve(h1, cost=5, deadline_ns=100, now_ns=0)
  File "/workspace/scratch/f120695b013c/baseline/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_config_required — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 406, in test_production_budget_governor_config_required
    with self.assertRaises(ValueError):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: ValueError not raised
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_last_credit_admits — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 352, in test_production_budget_governor_last_credit_admits
    res1 = gov.reserve(h, cost=9, deadline_ns=100, now_ns=0)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_replay_cancel_and_commit — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 388, in test_production_budget_governor_replay_cancel_and_commit
    res = gov.reserve(h, cost=5, deadline_ns=100, now_ns=0)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/baseline/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerHealthyControls.test_canonical_dataclasses_field_ordering_and_immutability — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 272, in test_canonical_dataclasses_field_ordering_and_immutability
    spec = StreamSpec(width=1280, height=720, slots=4, quota_bytes=1048576)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<string>", line 7, in __init__
  File "/workspace/scratch/f120695b013c/baseline/wender/perceive/session_registry.py", line 248, in __post_init__
    raise RegistryError("stream quota insufficient for owned RGB slots")
wender.perceive.session_registry.RegistryError: stream quota insufficient for owned RGB slots
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_1_generation_and_epoch_non_repetition — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 433, in test_inv_m1_1_generation_and_epoch_non_repetition
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_2_reply_matching_and_tombstones — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 453, in test_inv_m1_2_reply_matching_and_tombstones
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 474, in test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_negative_mutant_close_caller_tab_or_send_after_stop_raises — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 344, in test_negative_mutant_close_caller_tab_or_send_after_stop_raises
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_ownership_matrix_caller_and_broker_combinations — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 402, in test_ownership_matrix_caller_and_broker_combinations
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 370, in test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_stop_between_ownership_registration_and_cleanup_retains_tombstones — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/baseline/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 316, in test_stop_between_ownership_registration_and_cleanup_retains_tombstones
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>Unchanged post-repair blocker traces</summary>

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorRecordValidationContract.test_reject_raw_unicode_line_separator_in_string — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 502, in test_reject_raw_unicode_line_separator_in_string
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 387, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_batch_reject_later_record_preserves_earlier_valid_commands — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 717, in test_batch_reject_later_record_preserves_earlier_valid_commands
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 551, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotExecutorSemanticsContract.test_unresolved_schema_rejects_schema — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 570, in test_unresolved_schema_rejects_schema
    executor = self._get_executor()
               ^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 551, in _get_executor
    return GodotExecutor(
           ^^^^^^^^^^^^^^
TypeError: GodotExecutor.__init__() got an unexpected keyword argument 'inbox_endpoint'
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotMailboxFramingContract.test_read_outbox_batches_malformed_batch_rejects_whole — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 36, in decode_batches
    parsed = json.loads(head.decode("utf-8"))
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/__init__.py", line 346, in loads
    return _default_decoder.decode(s)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/decoder.py", line 338, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/json/decoder.py", line 356, in raw_decode
    raise JSONDecodeError("Expecting value", s, err.value) from None
json.decoder.JSONDecodeError: Expecting value: line 1 column 22 (char 21)

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 900, in read_outbox_batches
    decoded = decode_batches(raw_bytes)
              ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 41, in decode_batches
    raise ValueError("Malformed batch payload: %s" % e) from e
ValueError: Malformed batch payload: Expecting value: line 1 column 22 (char 21)

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 244, in test_read_outbox_batches_malformed_batch_rejects_whole
    batches, pending = read_outbox_batches(bad_payload, codec.decode_batches)
                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 902, in read_outbox_batches
    raise ValueError(f"outbox batch decoding failed: {exc}") from exc
ValueError: outbox batch decoding failed: Malformed batch payload: Expecting value: line 1 column 22 (char 21)
```

### tests.test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.TestGodotPerceiveContract.test_parse_ui_state_positive — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j2_godot_t2_mailbox_framing_and_ordering.py", line 132, in test_parse_ui_state_positive
    family, suffix = parse_ui_state("menu.main_menu:v1", registries)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 266, in parse_ui_state
    raise ValueError(f"unknown UI state family: {family!r}")
ValueError: unknown UI state family: 'menu.main_menu'
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_e2e_8_step_simulation_and_replay_battery — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 369, in test_e2e_8_step_simulation_and_replay_battery
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_negative_control_stale_hash — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 437, in test_negative_control_stale_hash
    executor = GodotExecutor(
               ^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/godot_executor.py", line 373, in __init__
    raise ValueError("trusted_context must be a dict")
ValueError: trusted_context must be a dict
```

### tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation.TestGodotScorecardE2ESimulation.test_parse_ui_state_contract — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py", line 288, in test_parse_ui_state_contract
    family, suffix = parse_ui_state("button.primary", regs)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/perceive/godot.py", line 266, in parse_ui_state
    raise ValueError(f"unknown UI state family: {family!r}")
ValueError: unknown UI state family: 'button.primary'
```

### tests.test_layer_check.TestLayerCheck.test_real_repo_clean — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_layer_check.py", line 14, in test_real_repo_clean
    self.assertEqual(violations, [])
AssertionError: Lists differ: [{'file': 'wender/act/godot_window_driver.[1002 chars]y'"}] != []

First list contains 4 additional elements.
First extra element 0:
{'file': 'wender/act/godot_window_driver.py', 'line': 87, 'type': 'missing_header', 'importer': 'wa.act.godot_window_driver', 'imported': 'wender/perceive/godot_window_target.py', 'message': "imported module 'wender/perceive/godot_window_target.py' is missing @module header"}

Diff is 1218 characters long. Set self.maxDiff to None to see it.
```

### tests.test_repo_conventions.TestConventions.test_module_headers — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_repo_conventions.py", line 30, in test_module_headers
    self.assertIn(k, m, f)
AssertionError: 'book' not found in {'id': 'wa.act.budget_governor', 'layer': 1, 'owner': 'ACT', 'deps': ['wa.perceive.session_registry']} : wender/act/budget_governor.py
```

### tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_during_route_replay — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py", line 278, in test_stopstate_first_appears_during_route_replay
    self.assertEqual(len(res["steps"]), 4)
AssertionError: 3 != 4
```

### tests.test_fx2_f4_j4_explore_stopstate_and_drift_recovery.TestExploreStopstateAndDriftRecovery.test_stopstate_first_appears_post_action_observation — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f4_j4_explore_stopstate_and_drift_recovery.py", line 264, in test_stopstate_first_appears_post_action_observation
    self.assertEqual(len(res["steps"]), 1)
AssertionError: 0 != 1
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_adapter_functions_contracts — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 70, in test_adapter_functions_contracts
    self.assertEqual(godot_executor.node_id_for_control_path(path), expected_node_id)
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: module 'wender.act.godot_executor' has no attribute 'node_id_for_control_path'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_loan_no_guessed_size_threshold — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 270, in test_loan_no_guessed_size_threshold
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_mandate_policy_owner_vs_ceo — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 491, in test_mandate_policy_owner_vs_ceo
    self.assertEqual(res_owner.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_negative_overblocking_control_permitted_nonirreversible_action — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 515, in test_negative_overblocking_control_permitted_nonirreversible_action
    self.assertEqual(res.get("status"), "OK")
AssertionError: 'rejected' != 'OK'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_proposal_mismatch_mutants_independent — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 315, in test_proposal_mismatch_mutants_independent
    self.assertEqual(res_missing.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_fixture_slot — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 191, in test_table_driven_irreversible_commands_fixture_slot
    self.assertEqual(res.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_refuse_main_save — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 239, in test_table_driven_irreversible_commands_refuse_main_save
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_table_driven_irreversible_commands_sandbox_proposal_and_confirm — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 142, in test_table_driven_irreversible_commands_sandbox_proposal_and_confirm
    self.assertEqual(res.get("status"), "NEEDS_CONFIRM")
AssertionError: 'rejected' != 'NEEDS_CONFIRM'
```

### tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards.TestGodotConfirmAndMainSaveGuards.test_trusted_context_ignores_payload_forgeries — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py", line 438, in test_trusted_context_ignores_payload_forgeries
    self.assertEqual(res.get("status"), "CONSENT_MAIN_SAVE")
AssertionError: 'rejected' != 'CONSENT_MAIN_SAVE'
```

### tests.test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.TestWindowSchedulerDeadlineEDFAndTimeoutCancellation.test_inv_m6_2_fence_boundary_stop_after_boundary — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j3_deadline_edf_and_timeout_cancellation.py", line 479, in test_inv_m6_2_fence_boundary_stop_after_boundary
    scheduler = WindowScheduler(
                ^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestActiveWaiterRetentionAndConnectionWideUniqueness.test_lane_local_fencing_on_overflow_or_crash — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 414, in test_lane_local_fencing_on_overflow_or_crash
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestInterleavedRepliesAndTransportCrash.test_interleaved_late_replies_active_replies_and_transport_crash — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 380, in test_interleaved_late_replies_active_replies_and_transport_crash
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_session_registry_register_resolve_close — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 451, in test_session_registry_register_resolve_close
    self.assertEqual(rcpt.status, "ok")
AssertionError: 'closed' != 'ok'
- closed
+ ok
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestProposedComponentContracts.test_tab_manager_ensure_tab_and_close — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 456, in test_tab_manager_ensure_tab_and_close
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_active_reply_delivered_while_late_reply_discarded — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 332, in test_active_reply_delivered_while_late_reply_discarded
    client = CdpPipe(chrome_bin="/bin/true", clock=fake_clock, writer_fence=mock_fence)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestRequestTTLAndTombstoning.test_expired_request_ttl_tombstones_id_and_discards_late_reply — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 290, in test_expired_request_ttl_tombstones_id_and_discards_late_reply
    client = CdpPipe(chrome_bin="/bin/true", clock=fake_clock, writer_fence=mock_fence)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
TypeError: CdpPipe.__init__() got an unexpected keyword argument 'writer_fence'
```

### tests.test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.TestTargetRespawnAndNumericIDReuse.test_target_respawn_reuses_numeric_target_id_with_generation_fencing — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j4_reply_ttl_and_dead_tab_eviction.py", line 346, in test_target_respawn_reuses_numeric_target_id_with_generation_fencing
    from wender.perceive.tab_manager import TabManager
ModuleNotFoundError: No module named 'wender.perceive.tab_manager'
```

### tests.test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.TestWindowSchedulerOwnerConformance.test_window_scheduler_submit_step_complete_stop_telemetry — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j2_deficit_fairness_and_starvation_drain.py", line 373, in test_window_scheduler_submit_step_complete_stop_telemetry
    scheduler = ws_cls(
                ^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/window_scheduler.py", line 539, in __init__
    self._lock = writer_fence.metadata_lock
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'metadata_lock'
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_atomic_budget_refusal — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 371, in test_production_budget_governor_atomic_budget_refusal
    gov.reserve(h1, cost=5, deadline_ns=100, now_ns=0)
  File "/workspace/scratch/f120695b013c/repo/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_config_required — FAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 406, in test_production_budget_governor_config_required
    with self.assertRaises(ValueError):
         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: ValueError not raised
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_last_credit_admits — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 352, in test_production_budget_governor_last_credit_admits
    res1 = gov.reserve(h, cost=9, deadline_ns=100, now_ns=0)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

### tests.test_jq2a_m6_j4_global_and_per_target_budget_governor.TestBudgetGovernorProductionConformance.test_production_budget_governor_replay_cancel_and_commit — ERROR

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m6_j4_global_and_per_target_budget_governor.py", line 388, in test_production_budget_governor_replay_cancel_and_commit
    res = gov.reserve(h, cost=5, deadline_ns=100, now_ns=0)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/f120695b013c/repo/wender/act/budget_governor.py", line 198, in reserve
    raise DeadlineInfeasible("DEADLINE_INFEASIBLE: cannot fit service cap")
wender.act.budget_governor.DeadlineInfeasible: DEADLINE_INFEASIBLE: cannot fit service cap
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_1_generation_and_epoch_non_repetition — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 433, in test_inv_m1_1_generation_and_epoch_non_repetition
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_2_reply_matching_and_tombstones — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 453, in test_inv_m1_2_reply_matching_and_tombstones
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 474, in test_inv_m1_3_supported_target_kinds_and_capsule_child_equivalence
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_negative_mutant_close_caller_tab_or_send_after_stop_raises — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 344, in test_negative_mutant_close_caller_tab_or_send_after_stop_raises
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_ownership_matrix_caller_and_broker_combinations — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 402, in test_ownership_matrix_caller_and_broker_combinations
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 370, in test_positive_control_owned_healthy_close_is_idempotent_and_sibling_continues
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

### tests.test_jq2a_m1_j5_harvest_broker_lifecycle.TestHarvestBrokerLifecycleContracts.test_stop_between_ownership_registration_and_cleanup_retains_tombstones — XFAIL

```text
Traceback (most recent call last):
  File "/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m1_j5_harvest_broker_lifecycle.py", line 316, in test_stop_between_ownership_registration_and_cleanup_retains_tombstones
    raise AssertionError("Owning implementation jq2a-m1-g1-harvest-broker is absent")
AssertionError: Owning implementation jq2a-m1-g1-harvest-broker is absent
```

</details>

<details>
<summary>Reserved Godot exact original outcomes</summary>

```json
{
  "path": "tests/test_jq2a_m8_c1_godot_target_implementation.py",
  "changed": false,
  "results": {
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_backpressure_complete_batches_and_oversize_protocol_error": {
      "outcome": "ERROR",
      "VM_seconds": 0.003736,
      "details": [
        "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py\", line 118, in test_backpressure_complete_batches_and_oversize_protocol_error\n    target.perceive(_fixture_encode_batch([base, sidecar] + [\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py\", line 255, in perceive\n    return Observation(self.handle, self.epoch, self._frame_seq, dpr,\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"<string>\", line 9, in __init__\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py\", line 167, in __post_init__\n    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):\n                                                     ^^^^^^^^^^^^^^^^^\nAttributeError: 'NoneType' object has no attribute 'handle'\n"
      ],
      "tests_run": 1
    },
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_dotted_control_healthy_slash_mutant_rejected_at_target_only": {
      "outcome": "ERROR",
      "VM_seconds": 0.001106,
      "details": [
        "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py\", line 90, in test_dotted_control_healthy_slash_mutant_rejected_at_target_only\n    obs = target.perceive(_fixture_encode_batch([base, sidecar]))\n          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py\", line 255, in perceive\n    return Observation(self.handle, self.epoch, self._frame_seq, dpr,\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"<string>\", line 9, in __init__\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py\", line 167, in __post_init__\n    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):\n                                                     ^^^^^^^^^^^^^^^^^\nAttributeError: 'NoneType' object has no attribute 'handle'\n"
      ],
      "tests_run": 1
    },
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_executor_public_admission_not_game_completion": {
      "outcome": "ERROR",
      "VM_seconds": 0.002619,
      "details": [
        "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py\", line 167, in test_executor_public_admission_not_game_completion\n    target.perceive(_fixture_encode_batch([base, sidecar]))\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py\", line 255, in perceive\n    return Observation(self.handle, self.epoch, self._frame_seq, dpr,\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"<string>\", line 9, in __init__\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py\", line 167, in __post_init__\n    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):\n                                                     ^^^^^^^^^^^^^^^^^\nAttributeError: 'NoneType' object has no attribute 'handle'\n"
      ],
      "tests_run": 1
    },
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_explicit_bytes_do_not_touch_filesystem": {
      "outcome": "ERROR",
      "VM_seconds": 0.003028,
      "details": [
        "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py\", line 209, in test_explicit_bytes_do_not_touch_filesystem\n    obs = target.perceive(_fixture_encode_batch([base, sidecar]))\n          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py\", line 255, in perceive\n    return Observation(self.handle, self.epoch, self._frame_seq, dpr,\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"<string>\", line 9, in __init__\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py\", line 167, in __post_init__\n    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):\n                                                     ^^^^^^^^^^^^^^^^^\nAttributeError: 'NoneType' object has no attribute 'handle'\n"
      ],
      "tests_run": 1
    },
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_frame_identity_tick_and_basis_corroboration_healthy_and_mutants": {
      "outcome": "ERROR",
      "VM_seconds": 0.003093,
      "details": [
        "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py\", line 151, in test_frame_identity_tick_and_basis_corroboration_healthy_and_mutants\n    obs2 = target.perceive(_fixture_encode_batch([{\"tick\": 12}]), frame=sibling)\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py\", line 255, in perceive\n    return Observation(self.handle, self.epoch, self._frame_seq, dpr,\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"<string>\", line 9, in __init__\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py\", line 167, in __post_init__\n    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):\n                                                     ^^^^^^^^^^^^^^^^^\nAttributeError: 'NoneType' object has no attribute 'handle'\n"
      ],
      "tests_run": 1
    },
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_missing_gates_and_duplicate_session_binding_fail_closed": {
      "outcome": "ERROR",
      "VM_seconds": 0.002464,
      "details": [
        "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py\", line 192, in test_missing_gates_and_duplicate_session_binding_fail_closed\n    target.perceive(_fixture_encode_batch([base, sidecar]))\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py\", line 255, in perceive\n    return Observation(self.handle, self.epoch, self._frame_seq, dpr,\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"<string>\", line 9, in __init__\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py\", line 167, in __post_init__\n    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):\n                                                     ^^^^^^^^^^^^^^^^^\nAttributeError: 'NoneType' object has no attribute 'handle'\n"
      ],
      "tests_run": 1
    },
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_public_compatibility_reexports_have_exact_identity": {
      "outcome": "PASS",
      "VM_seconds": 0.000184,
      "details": [],
      "tests_run": 1
    },
    "tests.test_jq2a_m8_c1_godot_target_implementation.GodotTargetImplementation.test_separate_base_sidecar_and_partial_bytes_are_not_accepted_early": {
      "outcome": "ERROR",
      "VM_seconds": 0.002136,
      "details": [
        "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/repo/tests/test_jq2a_m8_c1_godot_target_implementation.py\", line 109, in test_separate_base_sidecar_and_partial_bytes_are_not_accepted_early\n    obs = target.perceive(_fixture_encode_batch([sidecar]))\n          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/godot_window_target.py\", line 255, in perceive\n    return Observation(self.handle, self.epoch, self._frame_seq, dpr,\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"<string>\", line 9, in __init__\n  File \"/workspace/scratch/f120695b013c/repo/wender/perceive/session_registry.py\", line 167, in __post_init__\n    if (self.handle, self.epoch, self.frame_seq) != (self.frame.handle, self.frame.epoch, self.frame.frame_seq):\n                                                     ^^^^^^^^^^^^^^^^^\nAttributeError: 'NoneType' object has no attribute 'handle'\n"
      ],
      "tests_run": 1
    }
  },
  "cause": "wender/perceive/godot_window_target.py:255 passes chosen=None to canonical Observation; session_registry.py:167 dereferences self.frame.handle. Missing or rejected frame remains unavailable; no frame synthesized. Owner w8u-wa-godot or w8u-wa-fence required before conformance."
}
```

</details>

<details>
<summary>Additional valid-fixture protected probes</summary>

```json
{
  "raw_u2028": {
    "record": "{\"tick\":1,\"seq\":1,\"cmd\":\"move\",\"args\":{\"dir\":\"north\u2028south\"}}",
    "actual": {
      "status": "admitted",
      "reason": "OK",
      "cmd": "move",
      "seq": 1,
      "tick": 1,
      "economic_effect": true
    },
    "sink_calls": 1,
    "expected_original_assertion": "status in (REJECTED, ERROR)",
    "classification": "protected live parser failure; never fixed by malformed schema"
  },
  "batch_rejection_sequence": [
    {
      "status": "admitted",
      "reason": "OK",
      "cmd": "econ_trade",
      "seq": 1,
      "tick": 1,
      "economic_effect": true
    },
    {
      "status": "rejected",
      "reason": "TICK_WINDOW"
    },
    {
      "status": "rejected",
      "reason": "SEQUENCE"
    }
  ],
  "unknown_schema_reason": {
    "status": "rejected",
    "reason": "ACTION_UNAVAILABLE"
  },
  "caller_basis_stale_hash_without_engine_evidence": {
    "status": "admitted",
    "reason": "OK",
    "cmd": "hire",
    "seq": 1,
    "tick": 1,
    "economic_effect": true
  }
}
```

</details>

<details>
<summary>Initial dependency hydration observation</summary>

```json
{
  "tests.test_jq1_a5_affordance_constellation_spec.TestDocumentation.test_claim_mapping_from_utf8_sibling_module": {
    "outcome": "ERROR",
    "tests_run": 1,
    "VM_seconds": 0.000883,
    "details": [
      "Traceback (most recent call last):\n  File \"/workspace/scratch/f120695b013c/baseline/tests/test_jq1_a5_affordance_constellation_spec.py\", line 1398, in test_claim_mapping_from_utf8_sibling_module\n    doc = (root / \"docs\" / \"spec\" / \"jq1_a5_affordance_constellation_spec.md\").read_text(encoding=\"utf-8\")\n          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/pathlib.py\", line 1027, in read_text\n    with self.open(mode='r', encoding=encoding, errors=errors) as f:\n         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File \"/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/pathlib.py\", line 1013, in open\n    return io.open(self, mode, buffering, encoding, errors, newline)\n           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\nFileNotFoundError: [Errno 2] No such file or directory: '/workspace/scratch/f120695b013c/baseline/docs/spec/jq1_a5_affordance_constellation_spec.md'\n"
    ],
    "output": ""
  }
}
```

</details>
