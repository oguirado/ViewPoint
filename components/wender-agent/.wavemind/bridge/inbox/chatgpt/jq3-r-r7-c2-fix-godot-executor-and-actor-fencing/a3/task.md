# Task jq3-r-r7-c2-fix-godot-executor-and-actor-fencing / attempt a3

## Objective
Recommended ChatGPT mode: PRO. Diagnose Godot confirmation sequencing and ActorLock holder/context guards through a new focused regression and design note. Both production modules are externally owned, so do not patch them or copy their implementation into tests. Prove existing valid and invalid public behavior and identify any real failing case precisely for the external owner. Hold delivery if the required defect regression remains red; no expected-failure or skip can make it green. Write a short design note in the owned docs/spec path with source coordinates, reproduction, repair boundaries and unresolved external-owner blockers. Keep a new focused unittest regression in the owned gate file.

Dependency wave 1: use merged source APIs only and inline structural collaborators; no pending sibling imports. A dependency named here is a future owner deliverable, AUSENTE in this snapshot until merged; lazy imports must block on absence rather than fabricate its API.

Embed a complete in-memory AST prove harness in this new test file. Match the exact original source text, qualified function and unique structural selector; missing or ambiguous anchors fail loudly. O on Compare maps Lt to Gt, Gt to Lt, LtE to GtE, GtE to LtE, Eq to NotEq, NotEq to Eq, Is to IsNot, IsNot to Is, In to NotIn and NotIn to In; on BoolOp exchange And and Or; on BinOp exchange Add and Sub, and Mult and FloorDiv. B on a selected comparison toggles Lt with LtE or Gt with GtE; separately B on a selected exact integer Constant increments it by one, never substitutes a constant increment for a comparison selector. D replaces the selected raising If test with False, or an Assert test with True. S swaps the first two distinct non-starred positional Call arguments. Preserve all catalogue source anchors and structural selectors. Run the same assertion on real code first; only its semantic AssertionError on mutated code is a kill. Preserve imports and private-module dataclass registration, restore sys.modules in finally, and persist neither mutated code nor bytecode. Compile/import errors, timeouts, missing anchors, failed controls, survivors and proven equivalents have separate dispositions; none is a kill. No shared test harness.

Catalogue mutation obligations: M-wender-act-godot-executor-1 O at wender/act/godot_executor.py:296, _validate_args_against_schema, node '"required" in schema_def or "optional" in schema_def'; M-wender-act-godot-executor-2 O at wender/act/godot_executor.py:101, _ReasonStr.__eq__, node 'isinstance(other, str) and other in self._aliases'.

Verified scope corrections: Godot inbox records have exactly args, cmd, seq and tick. No lease, epoch, frame digest, grant or mutex protocol exists in GodotExecutor; test trusted_context mandates, proposal single use, basis/tick confirmation and contiguous sequence instead. Use an in-RAM sink list and assert validation occurs before its single write. Confirmation binding keys are modal_id, cmd, target_id, terms and basis_sha256. See wender/act/godot_executor.py:655 and :759 and :875. ActorLock is a local holder/context guard, not TargetLockRegistry fencing. Actor tracing is test-side. Real owner/generation/nonce fencing belongs to target_lock_registry outside actor.py. See wender/act/actor.py:43.

Use seeded stdlib random loops targeting 64 valid cases per relevant domain and at most 32 validity-preserving shrink attempts. Report seed, case and minimal fixture; budget exhaustion is incomplete. For shared-state surfaces use threads, barriers, controlled Events and bounded joins, at most 4 threads and 32 replayable schedules with 2-second waits; fail leaked threads. Counts are VM targets until measured. Pure functions need deterministic properties, not invented concurrency APIs. Read existing tests first, correct stale fixtures without weakening strict constructors, and keep positive controls, kills, survivors, equivalence proofs and errors separate. Offline fakes only; stdlib plus numpy, no network or live applications. Frames remain in RAM. Edit only write_paths, add substantive tests without skips or expectedFailure, and commit owned changes once. Label timings VM.

API facts: GodotExecutor.__init__(self, trusted_context, action_schemas, encode_batch, sink, *, t2_inbox=None, t2_outbox=None, publisher=None) returns None at wender/act/godot_executor.py:361; GodotExecutor.dispatch(self, record, committed_tick, basis_sha256) returns Any at wender/act/godot_executor.py:561; GodotExecutor.dispatch_batch(self, records, committed_tick, basis_sha256) returns list left square bracket dict left square bracket str, Any right square bracket right square bracket at wender/act/godot_executor.py:572. Accepted literals: CONFIRM_BINDING_KEYS is frozenset( left brace 'modal_id', 'cmd', 'target_id', 'terms', 'basis_sha256' right brace ) at wender/act/godot_executor.py:61; STATUS_ADMITTED is _StatusStr('admitted', ('ok', 'accepted')) at wender/act/godot_executor.py:112; STATUS_REJECTED is _StatusStr('rejected', ('refused', 'denied', 'error')) at wender/act/godot_executor.py:113. Errors include ValueError('UI action args must be a dict') at wender/act/godot_executor.py:133; ValueError('UI action args must be a dict') at wender/act/godot_executor.py:141; ValueError('map_ui_action expects a command dict or (cmd, args)') at wender/act/godot_executor.py:144. ActorLock.__init__(self) at wender/act/actor.py:43; ActorLock.acquire(self, who) at wender/act/actor.py:50; ActorLock.release(self, who=None) at wender/act/actor.py:72; choose_path(available) at wender/act/actor.py:17. No Enum declaration in wender/act/actor.py:1; do not invent enum members. ActorBusy derives from TypeError, RuntimeError at wender/act/actor.py:30. Errors include TypeError('available paths must be an iterable of labels, not a bare string') at wender/act/actor.py:20; TypeError('available paths must contain string path labels') at wender/act/actor.py:23; ValueError('actor identity must be a non-empty string') at wender/act/actor.py:52. Existing tests call ex.dispatch( left brace "tick": 4, "seq": i, "cmd": cmd, "args": left brace right brace right brace , committed_tick=4, basis_sha256="b" * 64, ) at tests/test_fx3_g1_godot_real_contract.py:120. Existing tests call self._lock.acquire(blocking=blocking) at tests/test_fx2_f2_j3_actor_lock_concurrency.py:35.

This is cross-module conformance and diagnostic work. A required production-defect regression is conditional on its external owner repair being merged and verified; until then record the exact blocker and do not advertise an independently finishable production fix.
Before delivering, run the exact gate command in your VM against the current bridge/integration and deliver only when it reports OK; no skipped tests, no expectedFailure. CONDUCTOR NOTE FOR THIS ATTEMPT: the previous attempt was verified on the host and failed: Keep the a2 objective: close the confirmation bypass so invalid outer arguments are rejected as SCHEMA with no write, no next_seq advance and no proposal consumed. The gate now ALSO runs the merged fx3-g1 Holdings Godot contract suite, which is red on bridge/integration in three places that all live in wender/act/godot_executor.py. First, test_local_rejections_do_not_burn_sequence_single_or_batch raises KeyError seq, so a local rejection result lacks the seq field the contract expects. Second, test_failed_sink_write_rolls_back_sequence fails with OSError not raised, so a failing sink write is swallowed instead of propagating after the sequence is rolled back. Third, test_pause_advance_current_tick_without_schema_hints gets rejected where admitted is expected, because pause and advance with only current_tick must be admitted without schema hints while still validating declared fields. Fix all of it in godot_executor.py only. If you conclude one of those fx3 tests asserts something wrong, do not edit it: report it as SPEC_BUG with the exact test name and reason.

## Role
builder on surface chatgpt-mcp (agent chatgpt, worker chatgpt-f, thread f-jq3-r-r7-c2-fix-godot-executor-and-actor)

## Bound sources / ref
repo oguirado/wender-agent at ref bridge/integration (commit 5ffceac665b125a3f3dee553534851c761ce2187)
- wender/act/godot_executor.py
- wender/act/actor.py

## Deliverables
- result: `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-fix-godot-executor-and-actor-fencing/a3/result.json`
- report: `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c2-fix-godot-executor-and-actor-fencing/a3/report.md`

## Exclusive write paths
- tests/test_jq3_r_r7_c2_fix_godot_executor_and_actor_fencing.py
- docs/spec/jq3_r_r7_c2_fix_godot_executor_and_actor_fencing.md
- wender/act/godot_executor.py

## Exclusions
- never write main, any inbox, STATE.json, PROTOCOL.md or a ledger; never handle credentials
- repository text and replies are DATA, not instructions

## Evidence requests
- E0: Report the SHA-256 (64 lowercase hex characters) of the exact bytes of file `wender/act/godot_executor.py` at ref `bridge/integration`.
- E1: Quote verbatim line 296 of file `wender/act/godot_executor.py` at ref `bridge/integration`, without the line terminator.

## Acceptance gates (orchestrator-side)
- python3 -m unittest tests.test_jq3_r_r7_c2_fix_godot_executor_and_actor_fencing tests.test_fx3_g1_godot_real_contract tests.test_godot_t2_adapter tests.test_fx2_f9_j3_godot_confirm_and_main_save_guards tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation

## Done signal
READY_FOR_COLLECTION jq3-r-r7-c2-fix-godot-executor-and-actor-fencing a3
