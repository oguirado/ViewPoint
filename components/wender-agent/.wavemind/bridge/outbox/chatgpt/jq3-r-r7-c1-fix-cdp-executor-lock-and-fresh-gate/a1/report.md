# CDP executor lock and freshness repair — collection report

Task: `jq3-r-r7-c1-fix-cdp-executor-lock-and-fresh-gate`, attempt `a1`  
Branch: `bridge/jq3-r-r7-c1-fix-cdp-executor-lock-and-fresh-gate/a1`  
Target: `bridge/integration`  
Status: owned implementation and required VM gate complete; ready for collection. Acceptance remains the orchestrator's decision.

## Source evidence

- Read the attached complete instruction, including `PROMPT-ID jq3-r-r7-c1-fix-cdp-executor-lock-and-fresh-gate a1 7762a7656bb316ed`.
- Resolved `oguirado/wender-agent` ref `bridge/integration` through the GitHub connector to commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` before creating the task branch from that exact commit.
- Read the task card and metadata first at explicit ref `bridge/integration`: `.wavemind/bridge/inbox/chatgpt/jq3-r-r7-c1-fix-cdp-executor-lock-and-fresh-gate/a1/task.md` and `task.json`.
- Read both bound files at explicit ref `bridge/integration`: `wender/act/cdp_executor.py` and `tests/test_jq2a_m2_j3_cdp_executor_lock_and_fresh_gate.py`.
- Read the existing implementation tests `tests/test_jq2a_m2_c2_focus_executor_implementation.py`, and the merged implementation dependencies `wender/perceive/ax.py`, `wender/state/schema.py`, `wender/act/focus_policy.py`, `wender/act/coordinates.py`, `wender/perceive/session_registry.py`, `wender/act/target_lock_registry.py`, and their package initializers (including `tests/__init__.py`), all with explicit ref `bridge/integration`.
- Retrieved source as base64, decoded the exact bytes into the VM, and verified every fetched Python file against its Git blob SHA. The baseline executor Git blob is `f24fc01d93dd1585f11ff3be8a234897296ae1c5`, 35,769 bytes.
- Before the final gate, resolved `bridge/integration` again to the same commit and re-read the executor plus all six implementation dependencies. Every byte and Git blob matched the original snapshot. The final VM gate therefore used current integration source with only the owned executor patch and new gate overlaid.
- The task metadata records the older source commit `8ef849970e13410077b2358a627808d5509c96c2`. Per the complete instruction, the actual current explicit-ref read and branch base above govern this work; the older metadata value was not used as the checkout identity.
- Connector read-at-ref, create-branch-from-SHA, explicit-branch create/update-file and open-PR capabilities were inspected before any remote write. No default-branch read or write was used.

## Evidence answers

E0 (request_index 0), SHA-256 of the exact baseline executor bytes:

```text
eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc
```

E1 (request_index 1), baseline line 762 without its line terminator, preserving twelve leading spaces:

```text
            _verify_expect(post, target, expect)
```

## Changes

| Path | Reason and resulting behavior |
| --- | --- |
| `wender/act/cdp_executor.py` | Freeze the validated request and recorded nodes; require explicit authority capabilities and matching acknowledged session; validate current identity/epoch/sequence and actual RGB/digest with the merged FrameRef constructor; check optional action/state aliases; repeat element-focus and observed-node identity checks after the fresh reader; use the real fresh snapshot for effect evidence; revalidate legacy retry/fallback identity while retaining backendless legacy routes, one authorized action attempt, quarantine and L-path bounds. |
| `tests/test_jq3_r_r7_c1_fix_cdp_executor_lock_and_fresh_gate.py` | New self-contained offline gate with strict merged value records, inline structural authorities, pinned regression, deterministic properties, bounded schedules and complete in-memory AST mutation harness. |
| `docs/spec/jq3_r_r7_c1_fix_cdp_executor_lock_and_fresh_gate.md` | Design note with original source coordinates, reproduction, exact catalogue anchors, repair boundaries and external-owner blockers. |
| `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c1-fix-cdp-executor-lock-and-fresh-gate/a1/report.md` | This source, failure, validation and limitation record. |
| `.wavemind/bridge/outbox/chatgpt/jq3-r-r7-c1-fix-cdp-executor-lock-and-fresh-gate/a1/result.json` | Exact task identity and evidence manifest, one JSON line without a trailing newline; every sha256 field remains null. |

Only these five exclusive paths are prepared for publication. Existing tests, target-lock registry, focus policy, session registry, inboxes and other outboxes are unchanged. Each file is submitted once through an explicit-branch contents operation, with the result manifest last.

## Test output observed

All durations below are VM measurements. Offline fakes only; frames remain in RAM; no browser, network transport or live application was used by tests.

### Existing baseline suites

Observed before production edits:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_jq2a_m2_c2_focus_executor_implementation tests.test_jq2a_m2_j3_cdp_executor_lock_and_fresh_gate

Ran 23 tests in 0.008s
FAILED (errors=4)
```

The four observed errors were retained and not converted to skips or expected failures:

1. `test_cdp_executor_accepts_lease_and_focus_kwonly_arguments`, bound test line 274: `ActionError: target-aware action missing authority prerequisite AUSENTE`.
2. `test_focus_policy_grant_and_classify`, line 262, `FocusPolicy(None, None)`: `FocusRefused: session registry.get prerequisite AUSENTE`.
3. `test_stale_epoch_or_unregistered_lease_refuses`, line 417: `RegistryError: generation must be an integer >= 1` during the generation-zero lease constructor.
4. `test_target_lock_registry_acquire_and_release`, line 251, `TargetLockRegistry(None)`: `PrerequisiteAbsent: session registry required`.

These are separately owned stale fixtures/integration assumptions. The new gate uses real strict constructors and supplies only the explicitly permitted structural test collaborators.

### Pinned failure before changing production

Source: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea:wender/act/cdp_executor.py`, SHA-256 `eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc`. Original focus check: lines 720–722; fresh target read: line 730 (reader call inside helper at line 627); final checks/dispatch: lines 742–748.

The reader changes `observation.state["focused_node_id"]` to a sibling element. The assertion requires the per-instance fake CDP calls list to remain empty. It failed semantically because the baseline sent two keyboard events.

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_jq3_r_r7_c1_fix_cdp_executor_lock_and_fresh_gate.TestAuthorizedFreshness.test_keyboard_focus_change_during_fresh_read_refuses_before_send

F
======================================================================
FAIL: test_keyboard_focus_change_during_fresh_read_refuses_before_send (tests.test_jq3_r_r7_c1_fix_cdp_executor_lock_and_fresh_gate.TestAuthorizedFreshness.test_keyboard_focus_change_during_fresh_read_refuses_before_send)
Pinned pre-fix assertion: executor source SHA-256 eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/dea4719b1ce0/wender-agent/tests/test_jq3_r_r7_c1_fix_cdp_executor_lock_and_fresh_gate.py", line 148, in test_keyboard_focus_change_during_fresh_read_refuses_before_send
    self.assertEqual(case.cdp.calls, [], "focus changed during fresh read; no CDP write is authorized")
AssertionError: Lists differ: [('Input.dispatchKeyEvent', {'type': 'rawK[220 chars]s1')] != []

First list contains 2 additional elements.
First extra element 0:
('Input.dispatchKeyEvent', {'type': 'rawKeyDown', 'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13, 'modifiers': 0}, 's1')

+ []
- [('Input.dispatchKeyEvent',
-   {'code': 'Enter',
-    'key': 'Enter',
-    'modifiers': 0,
-    'type': 'rawKeyDown',
-    'windowsVirtualKeyCode': 13},
-   's1'),
-  ('Input.dispatchKeyEvent',
-   {'code': 'Enter',
-    'key': 'Enter',
-    'modifiers': 0,
-    'type': 'keyUp',
-    'windowsVirtualKeyCode': 13},
-   's1')] : focus changed during fresh read; no CDP write is authorized

----------------------------------------------------------------------
Ran 1 test in 0.001s

FAILED (failures=1)
```

The reported test line 148 belongs to the initial pinned regression file before the complete harness was added; the qualified test and assertion are retained in the delivered gate.

### Same assertion after repair

```text
.
----------------------------------------------------------------------
Ran 1 test in 0.001s

OK
```

### Final exact required gate

```text
python3 -m unittest tests.test_jq3_r_r7_c1_fix_cdp_executor_lock_and_fresh_gate

..........................
----------------------------------------------------------------------
Ran 26 tests in 0.533s

VM schedules {"completed": 32, "leaked_threads": 0, "seed": 3831558, "wait_seconds": 2, "worker_threads": 2}
VM mutation {"controls_passed": 6, "errors": [], "kills": ["M-wender-act-cdp-executor-1", "M-wender-act-cdp-executor-2", "R7-B-comparison-retries", "R7-B-integer-modifier-limit", "R7-D-reader-guard", "R7-S-target-lookup"], "proven_equivalents": [], "source_sha256": "be44e7595653c791101112251fd116e8f75060656482d13038ad2111d8fe5b3f", "survivors": []}
VM property {"domain": "effect_verification", "minimal_fixture": null, "seconds": 0.029607, "seed": 3831555, "shrink_attempts": 0, "valid_cases": 64}
VM property {"domain": "focus_and_freshness", "minimal_fixture": null, "seconds": 0.068869, "seed": 3831554, "shrink_attempts": 0, "valid_cases": 64}
VM property {"domain": "identity_and_digest", "minimal_fixture": null, "seconds": 0.04335, "seed": 3831553, "shrink_attempts": 0, "valid_cases": 64}
VM property {"domain": "legacy_retry_freshness", "minimal_fixture": null, "seconds": 0.011559, "seed": 3831557, "shrink_attempts": 0, "valid_cases": 64}
VM property {"domain": "lpath_geometry", "minimal_fixture": null, "seconds": 0.100403, "seed": 3831556, "shrink_attempts": 0, "valid_cases": 64}
OK
```

The process exited 0. There are no skipped tests or expected failures.

### Measured domains and proof dispositions

| Domain | Seed | Completed valid fixtures |
| --- | ---: | ---: |
| Identity and digest aliases | 3831553 | 64 |
| Focus and freshness revalidation | 3831554 | 64 |
| Effect verification | 3831555 | 64 |
| L-path geometry | 3831556 | 64 |
| Legacy retry freshness | 3831557 | 64 |

There are 320 generated valid fixtures, with positive/refusal variants within each domain. Failure diagnostics preserve the seed, case index and reduced fixture. Shrinking preserves validity, has a maximum of 32 attempts, and reports exhaustion as incomplete. No property failure required shrinking in the final run.

The shared-state test completed 32 deterministic replayable schedules, seed 3831558, with two worker threads, barriers, controlled Events, waits and joins bounded to two seconds. Zero threads leaked.

The six production mutation obligations had six passing real controls and six semantic kills:

- `M-wender-act-cdp-executor-1`: original line 762, `_run_authorized_ax_action`, exact verification BoolOp, `op` selector, O.
- `M-wender-act-cdp-executor-2`: original line 655, `_authorized_input_events`, exact role comparison, `ops[0]` selector, O.
- `R7-B-comparison-retries`: exact `retries < 1` comparison, `ops[0]`; B toggles the comparison boundary.
- `R7-B-integer-modifier-limit`: exact integer 15 constant, `value`; B increments the selected constant.
- `R7-D-reader-guard`: exact raising reader-validation If, `test`; D replaces it with False.
- `R7-S-target-lookup`: exact `_node_by_id(fresh_nodes, target_node["id"])` Call; S swaps its first two distinct non-starred positional arguments.

Production obligations: survivors 0, proven equivalents 0, errors 0. Separate harness self-checks deliberately verify failed-control, missing/ambiguous-anchor, survivor, exhaustive-boolean equivalence, compilation/import/runtime-error and timeout dispositions; none of those is counted as a production kill. Actual timed-out and import-failing mutants are exercised. The harness also verifies every required O/B/D/S mapping, private-module dataclass registration, restoration of sys.modules and bytecode settings, and preservation of real imports. It writes neither mutant source nor mutant bytecode.

Tested repaired executor SHA-256: `be44e7595653c791101112251fd116e8f75060656482d13038ad2111d8fe5b3f`.

## Limitations

- Structural collaborators prove local executor behavior. Real end-to-end registry/lock/focus/fence wiring is not established.
- The merged `SessionRegistry` has `resolve`, frame admission and observation admission; it does not provide the executor/focus-policy `get` and `validate_observation` contract.
- The merged `TargetLockRegistry` does not provide the `owns(lease, *, now_ns)` interface required by `FocusPolicy`. Its `acquire(handle, owner, *, expires_ns, ...)`, `mark_inflight` and `reconcile_quarantine` are not the executor's `acquire(lease)/release(lease)/quarantine(lease)` fence interface. No substitute production adapter was invented.
- Separate authority validation, focus consumption and transport calls expose no common transaction. The repair rechecks current evidence immediately before dispatch; atomic cross-owner revocation versus first-send ordering requires an external-owner contract.
- Authorized execution remains one action attempt; that action may involve multiple protocol messages. It never enters the legacy retry or coordinate-fallback loop.
- Legacy calls without TARGET metadata retain their legacy identity and retry contract. They are not claimed to possess registry/focus authority. Metadata-bearing calls are routed to the authorized path and fail when authority is missing.
- Strict frame validation intentionally refuses malformed structural frames. The older implementation-test fixture using `rgb=b"pixels"` and an unrelated digest was inspected, remains outside the write scope, and is not used by the new gate. No full-repository passing-suite claim is made.
- No acceptance, real browser effect, production timing, model cost or remote CI result is claimed. PR creation is collection only.

## ABSENT

- A concrete merged authority combination satisfying all executor structural contracts.
- Real transport/session integration evidence and a cross-owner atomic revocation/dispatch contract.
- An implementation at the optional probed path `wender/act/writer_fence.py`: the connector returned GitHub 404 NOT_FOUND at explicit ref `bridge/integration`. This does not establish that every possible WriterFence definition is absent elsewhere.
- Repairs to separately owned stale fixtures and target-lock/registry/focus implementations.

No required bound source or required connector capability was absent.
