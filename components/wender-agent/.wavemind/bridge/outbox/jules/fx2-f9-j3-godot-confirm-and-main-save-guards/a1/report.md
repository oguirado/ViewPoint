# Task Report: fx2-f9-j3-godot-confirm-and-main-save-guards (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- PROMPT-ID: `PROMPT-ID fx2-f9-j3-godot-confirm-and-main-save-guards a1 71911dbda61a88b4`

## Evidence answers
- **E0 (request_index 0)**: `3f97bf979a649313c48ab5e9bc7a5474c60c75a9ae53155a31e23deb6239994f`
- **E1 (request_index 1)**: `def validate_state(s):`
- **E2 (request_index 2)**: `81d110832efa3fc357c4ab50ff4cd1a988e612fba4f7452d7fab759823bece01`
- **E3 (request_index 3)**: `def frame(msg):`
- **E4 (request_index 4)**: `def run_api_action(adapter: AppApiAdapter, spec: ApiCallSpec, confirm_irreversible: bool = False) -> dict:`

## Changes
- Created `tests/test_fx2_f9_j3_godot_confirm_and_main_save_guards.py`:
  - Contains contract tests for `wender.act.godot_executor.GodotExecutor`.
  - Verifies adapter API function contracts (`node_id_for_control_path`, `parse_ui_state`, `validate_uitree`, `read_outbox_batches`, `write_inbox_batch`).
  - Verifies proposal workflow (`NEEDS_CONFIRM`) and confirmation validation for all 12 irreversible commands (`ipo`, `sell_company`, `take_loan`, `sell_stake`, `buy_company`, `raise_round`, `pay_dividend`, `owner_advance`, `repay_advance`, `buy_property`, `pay_buyout`, `release_person`).
  - Verifies main-slot automation refusal (`CONSENT_MAIN_SAVE`) even with UI origin, fabricated consent fields, or valid confirmation.
  - Verifies sandbox and fixture slot admissibility.
  - Verifies trusted context parameter enforcement and mandate policies (`owner` vs `ceo`).
  - Verifies negative overblocking control (nonirreversible actions succeeding without confirmation on main slots).
  - All new-behaviour test methods carry `@unittest.expectedFailure` with comment `# fx2-f9-godot-t2-mailbox-and-uitree-adapter` and import target module inside test body.
- Created outbox deliverables: `result.json` and `report.md`.

## Test output observed
```
python3 -m unittest tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards
xxxxxxxxxx
----------------------------------------------------------------------
Ran 10 tests in 0.004s

OK (expected failures=10)
```

## Limitations
- Target module `wender.act.godot_executor` is not yet implemented in production code; contract tests are decorated with `@unittest.expectedFailure` until build task `fx2-f9-godot-t2-mailbox-and-uitree-adapter` lands.

## ABSENT
- Production implementation of `GodotExecutor` and adapter APIs (owned by build task `fx2-f9-godot-t2-mailbox-and-uitree-adapter`).
