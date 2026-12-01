# Task fx2-f2-j3-actor-lock-concurrency Report

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Bound source files read at `bridge/integration`:
  - `wender/act/actor.py`
  - `docs/spec/jq1_a7_actor_safety_contract.md`
  - `tests/test_jq1_a7_bare_lock.py`
  - `tests/test_jq1_a7_holder_order.py`
  - `tests/test_jq1_a7_path_shape.py`

## Evidence answers
- **E0 (request_index 0)**: `02f32224d78f97bb0c770b7052a28bdf287ccf856a0fb38a3c89533e230f09a3` (SHA-256 of `wender/act/actor.py` at `bridge/integration`).
- **E1 (request_index 1)**: `class ActorLock:` (Verbatim line 28 of `wender/act/actor.py` at `bridge/integration`).

## Changes
- `tests/test_fx2_f2_j3_actor_lock_concurrency.py`: Created test suite to test `ActorLock` multi-threaded contention using barriers, events, bounded joins and captured thread exceptions while holding winner lock until all contenders attempt acquisition. Added release-time handover, primitive release failure, retained holder metadata, pre-acquired sentinel propagation, bare-context refusal, and `acquire(None)` validation. Added `choose_path` extensions covering bare bytes inputs, collection of bytes, unhashable types, order/duplicate permutations preserving documented preference, and unknown label handling. Applied `@unittest.expectedFailure` with fix ID `fx2-f2-executor-actor-chromedriver` only to tests demonstrating missing implementation in `wender/act/actor.py`.
- `.wavemind/bridge/outbox/jules/fx2-f2-j3-actor-lock-concurrency/a1/result.json`: Deliverable result JSON file.
- `.wavemind/bridge/outbox/jules/fx2-f2-j3-actor-lock-concurrency/a1/report.md`: Deliverable report Markdown file.

## Test output observed
- Command: `python3 -m unittest -v tests.test_fx2_f2_j3_actor_lock_concurrency`
- VM Execution time: `0.005s`
- Summary: `Ran 12 tests in 0.005s` - `OK (expected failures=5)`
- Observed outcomes:
  - `test_contention_with_barriers_events_and_captured_exceptions`: `ok` (Healthy control)
  - `test_release_time_handover`: `ok` (Healthy control)
  - `test_acquire_none_raises_value_error_before_primitive_access`: `expected failure` (Fix ID: fx2-f2-executor-actor-chromedriver)
  - `test_bare_context_refuses_unowned_entry`: `expected failure` (Fix ID: fx2-f2-executor-actor-chromedriver)
  - `test_pre_acquired_sentinel_exception_propagation`: `ok` (Healthy control)
  - `test_primitive_release_failure_retains_holder_metadata`: `expected failure` (Fix ID: fx2-f2-executor-actor-chromedriver)
  - `test_retained_ownership_metadata_during_release_hook`: `expected failure` (Fix ID: fx2-f2-executor-actor-chromedriver)
  - `test_choose_path_bare_bytes_raises`: `expected failure` (Fix ID: fx2-f2-executor-actor-chromedriver)
  - `test_choose_path_collection_of_bytes_returns_none`: `ok` (Healthy control)
  - `test_choose_path_duplicates_and_unknown_labels`: `ok` (Healthy control)
  - `test_choose_path_preference_order_permutations`: `ok` (Healthy control)
  - `test_choose_path_unhashable_elements_raises_typeerror`: `ok` (Healthy control)

## Limitations
- Tests are executed offline in the sandbox VM environment.
- Only missing implementations in `wender/act/actor.py` are decorated with `@unittest.expectedFailure` referencing fix ID `fx2-f2-executor-actor-chromedriver`.

## ABSENT
- No external services, browser instances, or disk frame files were used.
