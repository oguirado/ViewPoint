# JQ1 A6 multiwindow harvest — builder report

## Source evidence

Task `jq1-a6-multiwindow-harvest`, attempt `a1`, worker `chatgpt-f`, thread
`f-jq1-a6-multiwindow-harvest`, role `builder`, surface `chatgpt-mcp`.

PROMPT-ID jq1-a6-multiwindow-harvest a1 582dd9524ca60416

The attached prompt was read from its supplied workspace copy. Source reads used
the installed GitHub connector for `oguirado/wender-agent`, explicitly specifying
`bridge/integration`. The connector resolved that ref to
`f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` before any repository write.

The task card and metadata were read first at the explicit requested ref:

- `.wavemind/bridge/inbox/chatgpt/jq1-a6-multiwindow-harvest/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/jq1-a6-multiwindow-harvest/a1/task.json`

**Source discrepancy:** both task files name older source commit
`6981b293a00a5d8f7afa2a841c79dd738b585426`. The attached user instruction to
resolve and use the actual requested ref takes precedence. The bound audit also
identifies an older audit snapshot at
`docs/spec/WA_S1_PERCEIVE_CONTRACTS.md:5`; its actor-stub discussion at line 103
is not used to override the implemented current executor at
`wender/act/cdp_executor.py:218`. No other instruction conflict was found in the
task objective.

All eight bound files were read as full UTF-8 content at `bridge/integration`,
then retrieved in base64 at the resolved commit. Their returned Git blob IDs
matched across both refs. Decoded bytes were checked against Git's blob hashing
format before staging them unchanged for offline imports. A later check confirmed
all eight staged snapshots remained byte-identical.

| Bound source | Connector-observed Git blob ID |
|---|---|
| `wender/perceive/cdp_port.py` | `1876ed753adfa8a5d75a72b105a3af3b8dff8535` |
| `wender/perceive/cdp_pipe.py` | `642ce9bef372026826636697b67ca7304f690b77` |
| `wender/perceive/browser.py` | `bb17bba78a788417ac17347f08b3e7ab3c14ab19` |
| `wender/perceive/ax.py` | `5242a502ef59ec154b780aded124fcb5732d361d` |
| `wender/act/cdp_executor.py` | `62763ad9a3a768a01a1b2225cb3b43c821f1036d` |
| `docs/spec/KNOWN_ISSUES_P1_WEB.md` | `dcbb2fcd2ab06b258c8397765ded0854ddefcbc8` |
| `docs/spec/WA_S1_PERCEIVE_CONTRACTS.md` | `277e1c504846dfd9b1c3f66a433e3572a4e379f5` |
| `tests/test_known_issues_p1_web.py` | `08a1b70196e0923f2585336ecf70d2699843f5b5` |

Package initializers `tests/__init__.py`, `wender/__init__.py`, and
`wender/perceive/__init__.py` were additionally fetched at the explicit resolved
commit solely to reproduce package imports. They were staged unchanged and are
not deliverables or source evidence for the requested answers.

E0 was computed using Python `hashlib.sha256` on the exact decoded
`cdp_port.py` bytes. E1 was read from those bytes' 98th line without its line
terminator. A separate base64 fetch at `bridge/integration` was compared
byte-for-byte with the pinned local snapshot before packaging these answers.

Before the first repository write, connector metadata was inspected and verified
to expose explicit-ref reads (`github_fetch_file`), branch creation from SHA
(`github_create_branch`), per-file explicit-branch creation/update
(`github_create_file` / `github_update_file`), and opening a pull request with
explicit head/base (`github_create_pull_request`).

The connector confirmed creation of `bridge/jq1-a6-multiwindow-harvest/a1`
using the resolved SHA. A subsequent explicit read of that branch's commit
confirmed its initial head was
`f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`.
The collection target is `bridge/integration`.

## Evidence answers

### E0 — request_index 0

Exact-byte SHA-256 of `wender/perceive/cdp_port.py` at the requested ref:

```text
8039995a9a91a8f0d91226b05408473059cfbdd0e7c4a65f0e23dd72a9077b46
```

### E1 — request_index 1

Verbatim line 98, including its four leading spaces and excluding its terminator:

```python
    def attach_url(self, url_prefix):
```

## Changes

Only these four repository paths are deliverables:

| Path | Change and purpose |
|---|---|
| `docs/spec/jq1_a6_multiwindow_harvest.md` | Review proposal for C9 / WP1-06 with exact source anchors; current-versus-proposed contracts; target selection, direct navigation, leases, session queues, STOP fencing, provenance, completion/extraction, ownership cleanup, failure matrix, and Wave Mind review gates. MemoryWeb tools/safety/permissions are explicitly AUSENTE. |
| `tests/test_jq1_a6_multiwindow_harvest.py` | Strict fake CDP, in-memory AX fixtures, test-local executable broker model, existing-production pins, and two separately decorated known-gap expected failures. No production broker is implemented or wired. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a6-multiwindow-harvest/a1/report.md` | This source-bound report, including evidence answers, actual VM test outputs and failures, changes, and limitations. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a6-multiwindow-harvest/a1/result.json` | One-line bridge-result-v1 JSON with the supplied identifiers, nonce, observed commit, evidence answers, four artifact paths, and null sha256 fields. |

The model's important proposed decisions are:

- Lease by normalized configured origin, with caller-assigned question identity;
  reject contention before CDP and release only the exact owned token.
- Reuse a single matching page; reject ambiguous matches unless explicitly
  selected; create once at `open_url` only when no matching page exists.
  Flatten attach, Page enable, and direct route navigation use the resulting
  session. Trusted caller-owned session/target bindings are checked before use.
- Keep event queues separate by session. Test-only question, lease-generation,
  and navigation tags are checked on ingress and consumption. Bound early attach
  events are reconciled to the acknowledged session before further commands.
- Admit the three healthy fixtures together and submit the same question to all
  before draining their interleaved answers. Each success/failure retains its
  own site, target, session, question, and generation.
- Observe the independent tab's actual fixture `/sorry/` redirect, fence it,
  and release its lease locally while healthy siblings finish. STOP/timeout/
  cancellation send no further commands or callbacks for the terminal job,
  including remote cleanup; deferred resources remain explicit.
- Distinguish completed answers from extracted answers. User copy controls and
  active generation do not establish fixture completion. Extraction reads only
  the transient raw AX answer region and excludes its UI trailer.
- Allow at most three classified transient observation errors within the logical
  wait budget, with no automatic question resubmission. Unknown setup outcomes
  and incomplete cleanup prevent automatic readmission until review.
- Preserve caller-owned targets and sessions, account for acknowledged resources
  returned after cancellation, and collect a receipt/release the lease even when
  cleanup raises. The existing CdpPort `Browser.close` prohibition remains pinned.

Read-only independent review identified the additional failure-path regressions
described below. They were fixed within the test-local reference; production
source snapshots were not edited.

## Test output observed

The required command was run in the VM from the staged repository root:

```sh
python3 -m unittest tests.test_jq1_a6_multiwindow_harvest
```

`PYTHONDONTWRITEBYTECODE=1` was exported to avoid import bytecode artifacts.
All duration strings below are **VM unittest diagnostics**, not performance
measurements or timing assertions. No browser, network, display, GPU, external
service, live account, or real sleep was used. Raw AX remained in memory;
no frames were produced or written.

### VM run 1 — initial model, exit 0

```text
.....x.x.......................................
----------------------------------------------------------------------
Ran 47 tests in 0.018s

OK (expected failures=2)
```

### VM run 2 — nine added adversarial regressions, exit 1

This run deliberately exercised newly identified concrete failure paths against
the initial model. It observed eight failures and one error. The failures were
not marked expected, skipped, or removed. Their output is retained verbatim:

```text
.....x.xFF.....FF.......F...................F......EF.F.
======================================================================
ERROR: test_unexpected_cleanup_exception_still_collects_primary_receipt (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_unexpected_cleanup_exception_still_collects_primary_receipt)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 382, in start
    self.ensure_tab(job, selected_target, caller_tab)
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 359, in ensure_tab
    self.command(job, "Page.enable", session_id=job.session_id)
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 307, in command
    reply = self.cdp.send(method, params, session_id=session_id)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/mock.py", line 1139, in __call__
    return self._mock_call(*args, **kwargs)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/mock.py", line 1143, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/mock.py", line 1204, in _execute_mock_call
    result = effect(*args, **kwargs)
             ^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 142, in _send
    raise failure
wender.perceive.cdp_pipe.CdpError: primary error

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1260, in test_unexpected_cleanup_exception_still_collects_primary_receipt
    job = self.broker.start(SITES[0])
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 389, in start
    self._finish(job, "SETUP_ERROR", completion="error", error=str(exc))
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 435, in _finish
    cleanup, errors = self._cleanup(job)
                      ^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/mock.py", line 1139, in __call__
    return self._mock_call(*args, **kwargs)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/mock.py", line 1143, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/mock.py", line 1198, in _execute_mock_call
    raise effect
RuntimeError: unexpected cleanup error

======================================================================
FAIL: test_already_buffered_old_navigation_answer_is_rejected_on_consumption (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_already_buffered_old_navigation_answer_is_rejected_on_consumption)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1170, in test_already_buffered_old_navigation_answer_is_rejected_on_consumption
    self.assertEqual(job.completion, "pending")
AssertionError: 'complete' != 'pending'
- complete
+ pending


======================================================================
FAIL: test_already_buffered_old_question_answer_is_rejected_after_caller_rebind (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_already_buffered_old_question_answer_is_rejected_after_caller_rebind)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1184, in test_already_buffered_old_question_answer_is_rejected_after_caller_rebind
    self.assertEqual(second.completion, "pending")
AssertionError: 'complete' != 'pending'
- complete
+ pending


======================================================================
FAIL: test_caller_session_target_mismatch_is_rejected_before_any_command (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_caller_session_target_mismatch_is_rejected_before_any_command)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1191, in test_caller_session_target_mismatch_is_rejected_before_any_command
    self.assertIsNotNone(job.receipt)
AssertionError: unexpectedly None

======================================================================
FAIL: test_cancellation_during_create_retains_late_acknowledged_resource_identity (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_cancellation_during_create_retains_late_acknowledged_resource_identity)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1250, in test_cancellation_during_create_retains_late_acknowledged_resource_identity
    self.assertEqual(job.receipt["target_id"], job.target_id)
AssertionError: None != 'created-1'

======================================================================
FAIL: test_failed_cleanup_blocks_readmission_without_holding_a_lease (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_failed_cleanup_blocks_readmission_without_holding_a_lease)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1213, in test_failed_cleanup_blocks_readmission_without_holding_a_lease
    self.assertEqual(second.receipt["status"], "REVIEW_REQUIRED")
AssertionError: 'SETUP_ERROR' != 'REVIEW_REQUIRED'
- SETUP_ERROR
+ REVIEW_REQUIRED


======================================================================
FAIL: test_stop_event_before_attach_reply_binding_prevents_enable_and_navigation (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_stop_event_before_attach_reply_binding_prevents_enable_and_navigation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1230, in test_stop_event_before_attach_reply_binding_prevents_enable_and_navigation
    self.assertIsNotNone(job.receipt)
AssertionError: unexpectedly None

======================================================================
FAIL: test_unknown_creation_outcome_blocks_readmission_until_review (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_unknown_creation_outcome_blocks_readmission_until_review)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1202, in test_unknown_creation_outcome_blocks_readmission_until_review
    self.assertEqual(second.receipt["status"], "REVIEW_REQUIRED")
AssertionError: 'SETUP_ERROR' != 'REVIEW_REQUIRED'
- SETUP_ERROR
+ REVIEW_REQUIRED


======================================================================
FAIL: test_untagged_completion_cannot_bypass_question_correlation (tests.test_jq1_a6_multiwindow_harvest.ReferenceModelTests.test_untagged_completion_cannot_bypass_question_correlation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/9ba2e4a0d255/wender-agent/tests/test_jq1_a6_multiwindow_harvest.py", line 1159, in test_untagged_completion_cannot_bypass_question_correlation
    self.assertEqual(job.completion, "pending")
AssertionError: 'complete' != 'pending'
- complete
+ pending


----------------------------------------------------------------------
Ran 56 tests in 0.027s

FAILED (failures=8, errors=1, expected failures=2)
```

The fixes added consume-time envelope checks and rebind/baseline cleanup,
required work-event correlation, checked caller session/target bindings,
retained uncertain-outcome/cleanup tombstones, buffered early attach events,
updated late acknowledged ownership after cancellation, and made final receipt
collection exception-safe.

### VM run 3 — nine regressions fixed, exit 0

```text
.....x.x................................................
----------------------------------------------------------------------
Ran 56 tests in 0.031s

OK (expected failures=2)
```

### VM run 4 — final ownership regression included, exit 0

A further review check rejects an automatic attach reply that aliases a known
caller-owned session before claiming or detaching it.

```text
.....x.x.................................................
----------------------------------------------------------------------
Ran 57 tests in 0.028s

OK (expected failures=2)
```

**Final observed gate: 57 tests; 55 ordinary passes; two expected failures.**
The two expected failures are confined to existing production gaps. A focused
diagnostic run confirmed the actual underlying failures rather than merely
counting their decorators:

```text
tests.test_jq1_a6_multiwindow_harvest.ProductionPins.test_wp1_06_production_ensure_tab_open_or_reuse_is_absent
AttributeError: 'CdpPort' object has no attribute 'ensure_tab'
tests.test_jq1_a6_multiwindow_harvest.ProductionPins.test_s1_f4_production_navigate_must_preserve_other_session_load
AssertionError: {'method': 'Page.loadEventFired', 'sessionId': 'B'} not found in deque([], maxlen=1024)
```

The WP1-06 absent-method access is inside its test method. S1-F4 uses the real
production navigation helper with a mocked immediate load and no live wait.
Every reference/model test runs normally. No acceptance is certified; the
orchestrator must run its own gate and assess the collection.

### Other observed tooling failure

The first attempt to stage all base64 source snapshots through one VM command
was rejected before a process started:

```text
exec_command failed: CreateProcess { message: "Rejected(\"Failed to create unified exec process: exec-server rejected request (-32603): Argument list too long (os error 7)\")" }
```

Staging was then performed one unchanged source file per VM command, validating
each Git blob. This was an argument-size failure, not a repository permission
denial, and no GitHub write was involved.

## Limitations

- This change is a review design and a finite offline reference model. It does
  not implement or wire a production tab manager or harvest broker.
- `CdpPort.attach_url` remains first-match attach-only
  (`wender/perceive/cdp_port.py:98`); `ensure_tab` remains absent. Production
  navigation still performs S1-F4's global load-event purge
  (`wender/perceive/cdp_pipe.py:231`).
- The synthetic `fixture.ax` event, Mock callbacks, trusted caller registry,
  generic AX rule names, and envelope fields are local test constructs. They
  are not MemoryWeb APIs or proof of current provider markup or valid routes.
- Native load events do not carry the model's question/generation identity.
  Real loader/frame correlation, authoritative observed-route verification,
  control/dispatch atomicity, broad hostile-input handling, cross-process
  leases, and crash recovery require separate production design and review.
- The eight-step wait budget, three transient-read-error bound, and 32-event
  session/early-attachment queue bounds are deterministic fixture policy,
  not measured throughput or real end-to-end timeout guarantees.
- Deferred cleanup intentionally preserves a strict terminal no-dispatch fence.
  Actual resource reconciliation and authorization to resume remain review
  obligations. No recovery is silently inferred from lease release.
- The current raw AX reader and executor have internal retry/dispatch behavior
  without this STOP fence (`wender/perceive/ax.py:83`,
  `wender/act/cdp_executor.py:283`). Current browser perception is sequential and
  does not release AX in a finally block (`wender/perceive/browser.py:45`).
  The proposal documents those boundaries without changing them.
- No live harvest, provider correctness, timing benchmark, MemoryWeb conformance,
  production acceptance, or merge is claimed.

## ABSENT

**AUSENTE in the supplied corpus:** MemoryWeb tool definitions, tool schemas,
permissions, safety contracts, STOP/resume semantics, and submission authority.
Adoption is contingent on reviewing those actual contracts with Wave Mind.

Also not established by this task: a production `ensure_tab` or harvest broker;
a complete real-provider completion/extraction adapter; live-session provenance
validation; production generation/loader correlation; distributed lease and
crash-recovery semantics; live-service results; performance measurements; or
orchestrator acceptance.

Neither E0 nor E1 is absent: both were computed/read from the verified exact
source bytes. The pull request is for collection and review only.

