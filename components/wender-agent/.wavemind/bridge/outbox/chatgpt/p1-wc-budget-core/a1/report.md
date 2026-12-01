# p1-wc-budget-core / a1 — builder report

**Status:** GitHub Actions CI success on the prior PR merge checkout; local VM lacks a full checkout. Final conductor host acceptance remains authoritative.
**Repository:** oguirado/wender-agent
**Branch:** bridge/p1-wc-budget-core/a1
**Base:** bridge/integration resolved to 9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7
**Evidence binding:** PROMPT-ID p1-wc-budget-core a1 01888148dbd2c0b9
**Surface:** ChatGPT GitHub connector (chatgpt-mcp), explicit source ref reads.

## Source evidence

Read both task.md and task.json at ref bridge/integration before writing,
then read these two bound source files with explicit ref=bridge/integration.
Cross-checked their Git blob SHA at the resolved immutable commit
9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7.
Ref resolution was confirmed by the GitHub git-ref endpoint.
The task metadata's 1f5623b3512ea842de4db52b7e4eb468bc61f63f
is not the live integration head observed at read time.

- wender/act/budget_governor.py: original Git blob 75ff40a6bfa32a6f6e871df89713f4358e29946c; 359 content lines plus terminal newline; unmodified source was read.
- wender/perceive/session_registry.py: Git blob 142c03c4f5d14b90d119489a43673ff8a086f93f; 598 content lines plus terminal newline.
- The full focused test source published to the branch was subsequently
  read back (Git blob c9fb0553cd84f4f2e1a431bb5a4e6e7fb2244378).
  A local byte copy has identical git hash.

## Evidence answers

| index | answer |
|---|---|
| E0 / 0 | 15ec1056b147e21e7e2493765d9b0ecd243e1d1002f76cacbd8e597230d2c2c3 |
| E1 / 1 | `class BudgetError(RuntimeError):` |
| E2 / 2 | b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d |
| E3 / 3 | `class RegistryError(ValueError):` |

E0 and E2 are SHA-256 over the UTF-8 bytes returned by GitHub for each
explicit-ref source; both source contents contained only ASCII and ended
with a newline. The SHA-256 routine was checked against the standard
`abc` and empty-string vectors. E1 and E3 are verbatim lines 35 and 25,
respectively, without line terminators.

## Changes

- `wender/act/budget_governor.py`: Removed absent-provider fallback;
  validated exact positive generation; added weak issued-token identity
  for genuine idempotent late cancel versus foreign copied or
  cross-governor tokens; preflighted rollover refunds and both ledger
  capacities atomically *before* retiring old holds or advancing the
  generation fence. Kept public reserve/commit/cancel signatures and
  src2 action_id/settle extension.
- `tests/test_p1_wc_budget_core_unit.py`: 10 offline unit tests for
  exact deadlines, invalid/foreign/duplicate tokens, global and target
  conservation, generation rollover refusals, aliases, eight-thread
  barrier contention, real SessionRegistry RGB24 FrameRef provenance,
  immutable RAM/digest, real WriterFence STOP/UNKNOWN behavior with a
  fake external transport, and seven in-memory semantic mutation
  candidates with original controls first.
- `docs/spec/p1_wc_budget_core.md`: Source/line anchors, interface,
  refusal types and atomic-ledger argument, offline ports boundary,
  target-versus-measured performance and unresolved owner evidence.
- `.wavemind/bridge/outbox/chatgpt/p1-wc-budget-core/a1/report.md`:
  This explicit evidence and observed-test-status report.
- `.wavemind/bridge/outbox/chatgpt/p1-wc-budget-core/a1/result.json`:
  Canonical collection metadata with exact nonce, evidence answers,
  artifact enumeration and null artifact sha256 placeholders.

All edits are restricted to the five allowed paths, with an explicit
branch parameter on every file write. No writes to main/integration,
no branch merges, and no edits to other inbox/outbox or protocol state.

## Test output observed

The exact requested command was run again in the available Python 3.13 VM,
at `/mnt/data/p1_wc_vm`. This directory has the fetched test module,
but no `wender` package or full private repository checkout.

```sh
python3 -m unittest tests.test_p1_wc_budget_core_unit
```

Local exit code: **1**. Raw stdout is empty. Captured raw stderr is below;
its ten errors all arise from missing `wender`, before any production
implementation or mutation can be exercised:

<details><summary>Exact local stderr (10 errors)</summary>

```text
EEEEEEEEEE
======================================================================
ERROR: test_action_id_clock_telemetry_and_settlement (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_action_id_clock_telemetry_and_settlement)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 188, in test_action_id_clock_telemetry_and_settlement
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_alias_credit_is_shared_but_incarnations_are_distinct (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_alias_credit_is_shared_but_incarnations_are_distinct)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 168, in test_alias_credit_is_shared_but_incarnations_are_distinct
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_cost_deadline_and_account_refusals (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_cost_deadline_and_account_refusals)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 89, in test_cost_deadline_and_account_refusals
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_generation_rollover_preflight_and_spent_fence (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_generation_rollover_preflight_and_spent_fence)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 144, in test_generation_rollover_preflight_and_spent_fence
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_issued_identity_replays_and_unknown_send (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_issued_identity_replays_and_unknown_send)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 115, in test_issued_identity_replays_and_unknown_send
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_parallel_global_and_target_last_credit (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_parallel_global_and_target_last_credit)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 222, in test_parallel_global_and_target_last_credit
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_ports_frame_provenance_ram_and_cleanup (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_ports_frame_provenance_ram_and_cleanup)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 258, in test_ports_frame_provenance_ram_and_cleanup
    registry = importlib.import_module("wender.perceive.session_registry")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_ports_real_writer_fence_possible_send_then_stop (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_ports_real_writer_fence_possible_send_then_stop)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 314, in test_ports_real_writer_fence_possible_send_then_stop
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_public_contract_and_structural_handle (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_public_contract_and_structural_handle)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 52, in test_public_contract_and_structural_handle
    budget = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

======================================================================
ERROR: test_semantic_mutants_are_counted_only_after_green_controls (tests.test_p1_wc_budget_core_unit.TestBudgetCore.test_semantic_mutants_are_counted_only_after_green_controls)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_vm/tests/test_p1_wc_budget_core_unit.py", line 351, in test_semantic_mutants_are_counted_only_after_green_controls
    actual = importlib.import_module("wender.act.budget_governor")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender'

----------------------------------------------------------------------
Ran 10 tests in 0.004s

FAILED (errors=10)
```

</details>

This local outcome is **not** a production or CI failure. GitHub Actions
checks out the repository and installs its runtime dependencies; its
independent real-checkout result is reported next.

## CI evidence

**Verified through the GitHub connector:** PR
[**#258**](https://github.com/oguirado/wender-agent/pull/258),
`bridge/p1-wc-budget-core/a1` -> `bridge/integration`, is open.
The **pre-outbox-update pull_request run** completed with **success**.
The runner checked out merge commit
`cf536b2133d3170b0c0e3c0447c090836acd7e91`
(head `ad4b486be3a3d22494adec974083f7aef470f487`,
base `6ab006a7c293c9bd37c0e7b6e0ad2a886c2084a6`).

- Workflow: `bridge-gate`
- Check run: https://github.com/oguirado/wender-agent/actions/runs/39585879443
- Run ID: `39585879443`; job `gate`, ID `119174518438`
- Event: `pull_request`; status `completed`; conclusion **`success`**
- Gate: `python3 -m unittest tests.test_p1_wc_budget_core_unit`
- Test count: **10** non-skipped; observed result **`OK`**
- Semantic mutations: **7/7** valid mutants killed; **0** surviving,
  equivalent, invalid or missing-anchor cases.

Last lines of the **acceptance-gate log** read via
`fetch_workflow_job_logs`:

```text
2026-10-21T10:37:10.0829931Z ##[group]python3 -m unittest tests.test_p1_wc_budget_core_unit
2026-10-21T10:37:10.7276121Z ..........
2026-10-21T10:37:10.7277017Z ----------------------------------------------------------------------
2026-10-21T10:37:10.7277372Z Ran 10 tests in 0.219s
2026-10-21T10:37:10.7287095Z
2026-10-21T10:37:10.7287358Z OK
2026-10-21T10:37:10.7287778Z SEMANTIC_MUTANTS killed=7 valid=7 survived=0 equivalents=0 invalid=0 missing_anchors=0
2026-10-21T10:37:10.7288482Z ##[endgroup]
```

At the end of the full job log, cleanup completed with a Node.js 20
deprecation warning from the GitHub Actions runner; this did **not**
change its `success` conclusion.

The single outbox-update commit containing this report and
`result.json` will trigger a **new** `bridge-gate` run. This report
records the already-completed run as evidence; the new run's
conclusion must be read separately after pushing. The conductor's host
gate remains authoritative.

## Limitations

The available local container lacks the complete private repository.
The GitHub connector cannot run `unittest` inside the repository itself,
but it **can** read authoritative GitHub Actions workflow, job and logs
for the full checkout. The inspected PR CI run passed; keep this result
separate from the incomplete local-VM attempt. Do not confuse CI success
with the conductor's independently authoritative host acceptance.

An existing integration test uses generation zero and another accepts
unknown-foreign cancellation; these pre-existing expectations conflict
with the current task's canonical generation-positive/foreign-token
requirements. They were not changed or claimed as observed production
defects. Any reconciliation is owned outside these exclusive paths.

## ABSENT

- Local full-checkout exact-gate `OK` (the VM's source checkout is
  absent; CI has a separate passing result as documented above).
- Independent conductor/host-gate conclusion (CI does not certify it).
- A passing **post-update** run is not yet in this report; this commit
  triggers a fresh check, reviewed separately.
- Actual host timings for four 640x360 windows: capture-to-description
  p95 <=50ms, mean CPU <=8ms per window, scheduler p95 <=1ms,
  offline-transport p95 <=100ms (**all TARGET, not MEASURED**).
- Queue wait, actual CPU time, provider time, app outcome latency
  distributions and nonempty sample sizes.
- Live capsule credentials or transport evidence, UI image/profile,
  network quota, production detector-settled proof, and host
  STOP/ownership integration.
- Producer dependency `jq3-r-r7-c3-fix-budget-governor-and-window-s-5bb4c1`
  merged-and-green check as a separately verified PR; task metadata
  says merged, and source APIs exist, but that named green gate was not
  independently established here.

**Collection status:** The inspected GitHub Actions PR merge gate is
green (10/10 tests; 7/7 valid semantic kills). Independent conductor
host-gate acceptance remains unverified; the new outbox-update CI run
will be checked after this commit.
