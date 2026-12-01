# jq2a-m6-c1-window-scheduler a1 — implementation report

## Source evidence

Repository: `oguirado/wender-agent`. Requested explicit ref: `bridge/integration`.
Observed source commit: `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`.
The GitHub connector resolved that ref before the source reads and a later
pre-publication ref read confirmed it unchanged. The task branch was created
from that exact commit and its initial head was verified as the same commit.
No default-branch source was used.

```text
PROMPT-ID jq2a-m6-c1-window-scheduler a1 1cab4a81e9f4d5b3
```

The attached prompt was read from its supplied scratch copy. The task card and
metadata were read first at the requested ref, followed by all nine bound files.
Their base64 payloads were decoded without text normalization and checked against
the connector's returned Git blob SHA. All nine local source snapshots were
rechecked unchanged before publication. SHA-256 evidence below is computed from
those exact bytes, not guessed from Git object IDs.

The task card/metadata at
`.wavemind/bridge/inbox/chatgpt/jq2a-m6-c1-window-scheduler/a1/` name the older
commit `2174cf9caebafabe5b0e3d3f10fe74763493110b`. The attached instruction to
resolve and read the actual requested ref governs; task identity, nonce, lease,
key and attempt were retained unchanged.

| Bound file | Bytes | Git blob SHA | SHA-256 |
| --- | ---: | --- | --- |
| `docs/spec/jq1_a6_multiwindow_harvest.md` | 43041 | `93110d167902c59c9026f5e23d9fc50af98723d4` | `44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2` |
| `docs/spec/jq1_a7_actor_safety_contract.md` | 33152 | `5b59c8e1a9cceab77a4dea1549ae9f5fe3d1a2f5` | `24bf3937a24c9526d51c164631d88cece8ead9f9ba25ccde6307166f5e0dd65e` |
| `wender/act/actor.py` | 3281 | `18162d8073338ed1ecebc84c0baad1b865b29763` | `44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e` |
| `wender/act/cdp_executor.py` | 22974 | `99ed2a7589d3458aeeaa220d7d0804d34e43d5f0` | `cbe70dd2a7ab9028b5de525b6587a973c5fd74a6faaa9a022386f573c8e29e33` |
| `tests/test_jq1_a6_multiwindow_harvest.py` | 64228 | `1cbd223ff6a473ba613b78eec18377f446d91cb1` | `796f2a33c07d69bc7e395d31df7cddbefaf6166019e7b86a9200841edc921860` |
| `tests/test_fx2_f1_j3_stopstate_wall_matrix.py` | 18944 | `bff32b1d1bd8392a6b6b0daa9e3d2fd8a450662e` | `04a92bcbf126b786ff1098772627f9d1ed877b56d57aed68bda928b12049bca3` |
| `tests/test_jq1_a6_stop_signals.py` | 9826 | `82f9d5b9619a2b7608dbe88814fa366b1ba45978` | `d8f29bc19e2c9a91cee8de2c5c69a3946ea29ed2bd0d9583b7322e40246bac89` |
| `tests/test_jq1_a6_wait_profile_budget.py` | 5793 | `694e595b7404de9d6490cd16e03fef78495d4bb3` | `d895793748ca8127311c249891de89be34d863cc91abb357b1df5aef2132048b` |
| `wender/perceive/cdp_pipe.py` | 16033 | `7fb8bf849457a72f206141abbdce1d5dd0f2a0df` | `c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1` |

The following unmodified files were additionally fetched through the same
connector with explicit `bridge/integration` refs to execute the offline import
closure. These are source copies, not changed artifacts:

| Additional file | Git blob SHA |
| --- | --- |
| `wender/__init__.py` | `b74413c33cbf7c3fc20b4dc6c67b1731e568b600` |
| `wender/perceive/__init__.py` | `1c8825116c9cd5ae9490b70e93b7b53fb37b4f4e` |
| `wender/act/__init__.py` | `7bdaa3056ffe2e1f905ff604cbd9f9aa1e6134a3` |
| `tests/__init__.py` | `e69de29bb2d1d6434b8b29ae775ad8c2e48c5391` |
| `wender/perceive/ax.py` | `c6a654f31ae493a5342b4f08b5f1d7c6c149ddb9` |
| `wender/perceive/cdp_port.py` | `60bce00a68ff659c1c5b9496d690313056ab0de9` |
| `wender/perceive/stopstate.py` | `2d601c7c595d1a900f4a8e45ceab8e948bb5800c` |
| `wender/perceive/wait.py` | `f140d77360f99d8bcd2845ba51605ddbe702186a` |
| `wender/perceive/text.py` | `e4964c2c439d2abd274de90077ccd48c0958e3cc` |

The session verified all four required connector capabilities before its first
write: explicit-ref file reads, branch creation from an exact commit,
per-file create/update on an explicit branch, and pull-request creation.
The only permitted mutation destination is
`bridge/jq2a-m6-c1-window-scheduler/a1`; collection targets `bridge/integration`.

## Evidence answers

### E0 (request_index 0)

SHA-256 of docs/spec/jq1_a6_multiwindow_harvest.md:

```text
44379c59cdc8d6360e85f0ccb9e4cb777ca555d93b6cdc091df0d2f69fe951b2
```

### E1 (request_index 1)

Verbatim line 1 of docs/spec/jq1_a6_multiwindow_harvest.md:

```text
# JQ1 A6: multiwindow harvest proposal (C9 / WP1-06)
```

### E2 (request_index 2)

SHA-256 of wender/act/actor.py:

```text
44c84bfc546b2f7503508969b0e0cbbb52e8496ebfb01bb6dd66f8b6b03dd15e
```

### E3 (request_index 3)

Verbatim line 1 of wender/act/actor.py:

```text
# @module {"id":"wa.act.actor","layer":1,"owner":"ACT","deps":[],"book":"HB-WA-s2-act"}
```

### E4 (request_index 4)

SHA-256 of wender/perceive/cdp_pipe.py:

```text
c83dcb196c4dada20de1a8a42fe8e061d287b082032e0d5cc9894ac6a11a9cf1
```

## Changes

Only the five allowed paths are changed. Each is published in its own commit;
`result.json` is the final file commit.

| File | Purpose |
| --- | --- |
| `wender/act/window_scheduler.py` | Production WindowScheduler with injected ownership/budget/readiness interfaces; immutable shared-record fallbacks only for an exactly absent provider; a shared WriterFence, DispatchContext, Completion and lock-order validation; bounded admission, FIFO target queues with bounded urgent EDF across heads, whole-job deadlines, retained uncertain claims, positive reconciliation and deterministic telemetry. |
| `tests/test_jq2a_m6_c1_window_scheduler_implementation.py` | 43 ordinary public-path tests using production scheduler/fence logic and typed dependency fixtures. Covers adversarial claim/STOP barriers, healthy independent progress, fairness, deadlines, terminal accounting, aliases, evidence validation and ownership capability isolation. |
| `docs/spec/jq2a_m6_c1_window_scheduler.md` | Chosen provider signatures, source coordinates, invariants, feasibility/fairness conditions, prerequisite gates, structural fallback policy and blocked integration limits. |
| `.wavemind/bridge/outbox/chatgpt/jq2a-m6-c1-window-scheduler/a1/report.md` | This source/evidence/change/test/limitations record, including unsuccessful observed runs. |
| `.wavemind/bridge/outbox/chatgpt/jq2a-m6-c1-window-scheduler/a1/result.json` | Exact requested one-line result schema, identity/nonce binding, evidence answers and all five changed artifacts. Every sha256 field remains null as explicitly required by the attached prompt. No trailing newline. |

The effective claim and STOP boundary is shared with writers. Preparations are
published atomically before provider callbacks; no provider, clock, dispatch or
transport callback runs under scheduler metadata locks. Budget reservation
already exists before final authorization. Every real send must use the exact
issued permit. A permit remains published, but revoked, throughout unlocked
terminal lease release and budget settlement, preventing another scheduler from
starting the same resource midway through cleanup.

The fair cursor reserves a target before one possible urgent promotion. Each
fair target claim costs one TARGET regardless of budget cost. The public bound
is `2 * max_targets` selection slots for a continuously eligible target, subject
to the documented service-cap/provider assumptions. FIFO within a target keeps
later submissions from displacing its existing backlog.

Timeout after a possible send emits UNKNOWN, fences the canonical resource and
retains ownership/credits. Unsent cancellations refund exactly once. A late
positive acknowledgment can settle ownership but cannot rewrite an earlier
UNKNOWN/STOP outcome. Epoch revocation is separate from a permanent user STOP.
Foreign actor/focus capabilities are validated before becoming cleanup authority;
an invalid returned token cannot release or quarantine another job's incumbent.

### Gate distinctions exercised by the new tests

| Requested gate | Production-path tests and healthy controls |
| --- | --- |
| G M6 1 | `test_claim_is_atomic_before_actor_provider_returns`, `test_contended_step_dispatches_once_and_independent_target_progresses`, and `test_two_schedulers_contend_for_one_canonical_claim` distinguish the non-atomic check/claim mutation while an unrelated target can proceed during a paused callback. |
| G M6 2 | `test_urgent_edf_is_bounded_by_reserved_fair_cursor` keeps urgent and patient queues populated, checks all service gaps against the declared bound, and varies budget cost independently of unit fairness. Equal-deadline order is also pinned. |
| G M6 3 | `test_readiness_and_ownership_wait_do_not_restart_deadline`, `test_possible_send_timeout_quarantines_without_refund_or_replay`, late-ack, shared-clock and reservation-time feasibility tests distinguish timeout-refund/restart mutations and exercise terminal unsent refusals. |
| G M6 5 | STOP before the first send and between action/cleanup sends is pinned; nonconflicting focus domains progress while conflicting domains serialize. Capsule/screen aliases share the actuation resource and STOP fence. |

These are observed offline implementation results, not orchestrator acceptance.

## Test output observed

### Required new module — final run

Command (exit status 0):

```text
python3 -m unittest tests.test_jq2a_m6_c1_window_scheduler_implementation
```

Final exact output; elapsed duration is a VM measurement, not a host-speed claim:

```text
...........................................
----------------------------------------------------------------------
Ran 43 tests in 0.071s

OK
```

The file has 43 ordinary test methods and no expectedFailure/skip decorators.
Tests use fake clocks, in-memory providers, barrier synchronization and NumPy
RGB arrays. Fixtures make file, network and process I/O raise. Syntax parsing
of the production and test modules succeeded. No live display, browser, Godot
binary, network connection or process launch occurs inside these tests.

### Existing bound offline regressions — unsuccessful baseline retained

Command (exit status 1):

```text
python3 -m unittest tests.test_jq1_a6_multiwindow_harvest tests.test_fx2_f1_j3_stopstate_wall_matrix tests.test_jq1_a6_stop_signals tests.test_jq1_a6_wait_profile_budget
```

| Module | Tests | Observed result |
| --- | ---: | --- |
| `tests.test_jq1_a6_multiwindow_harvest` | 57 | 57 ordinary passes |
| `tests.test_fx2_f1_j3_stopstate_wall_matrix` | 25 | 6 ordinary passes, 17 unexpected successes, 2 expected failures |
| `tests.test_jq1_a6_stop_signals` | 19 | 19 ordinary passes |
| `tests.test_jq1_a6_wait_profile_budget` | 7 | 7 ordinary passes |

The combined regression command is **not passing**. Its pre-existing matrix
has 17 unexpectedly successful expectedFailure pins and two still-failing
assertions. No out-of-scope test decorators/assertions or production providers
were changed. Expected failures are never counted as passing gate evidence.
Exact output (VM duration):

```text
...............................................................uuuuuuuuuuuuuxuuuxu..........................
======================================================================
UNEXPECTED SUCCESS: test_deceptive_hosts_and_userinfo_url (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_deceptive_hosts_and_userinfo_url)
UNEXPECTED SUCCESS: test_evidence_locality_and_url_sanitization (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_evidence_locality_and_url_sanitization)
UNEXPECTED SUCCESS: test_invisible_widget_frame_url (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_invisible_widget_frame_url)
UNEXPECTED SUCCESS: test_malformed_ax_alone_without_wall (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_malformed_ax_alone_without_wall)
UNEXPECTED SUCCESS: test_malformed_ax_with_cloudflare_challenge_headers (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_malformed_ax_with_cloudflare_challenge_headers)
UNEXPECTED SUCCESS: test_malformed_ax_with_google_sorry_url (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_malformed_ax_with_google_sorry_url)
UNEXPECTED SUCCESS: test_malformed_ax_with_http_429_alone (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_malformed_ax_with_http_429_alone)
UNEXPECTED SUCCESS: test_near_miss_cookie_consent_controls (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_near_miss_cookie_consent_controls)
UNEXPECTED SUCCESS: test_near_miss_generic_verify_controls (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_near_miss_generic_verify_controls)
UNEXPECTED SUCCESS: test_near_miss_login_controls (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_near_miss_login_controls)
UNEXPECTED SUCCESS: test_precedence_google_sorry_over_unusual_traffic (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_precedence_google_sorry_over_unusual_traffic)
UNEXPECTED SUCCESS: test_recaptcha_v2_absent_cue (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_recaptcha_v2_absent_cue)
UNEXPECTED SUCCESS: test_recaptcha_v2_hidden_parent_cue (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_recaptcha_v2_hidden_parent_cue)
UNEXPECTED SUCCESS: test_reject_malformed_ax_suppression_mutants (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_reject_malformed_ax_suppression_mutants)
UNEXPECTED SUCCESS: test_reject_script_frame_conflation_mutants (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_reject_script_frame_conflation_mutants)
UNEXPECTED SUCCESS: test_turnstile_hidden_parent_cue (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_turnstile_hidden_parent_cue)
UNEXPECTED SUCCESS: test_unchanged_input_objects (tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_unchanged_input_objects)
----------------------------------------------------------------------
Ran 108 tests in 0.029s

FAILED (expected failures=2, unexpected successes=17)
```

The two remaining expected-failure assertion traces were inspected separately:

```text
tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_recaptcha_v2_visible_cue_with_frame_url
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_fx2_f1_j3_stopstate_wall_matrix.py", line 313, in test_recaptcha_v2_visible_cue_with_frame_url
    self.assertTrue(verdict.get("is_stop"))
AssertionError: False is not true

tests.test_fx2_f1_j3_stopstate_wall_matrix.TestStopStateWallMatrixProduction.test_turnstile_visible_cue_with_frame_url
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_fx2_f1_j3_stopstate_wall_matrix.py", line 357, in test_turnstile_visible_cue_with_frame_url
    self.assertTrue(verdict.get("is_stop"))
AssertionError: False is not true
```

### Implementation iterations — failures preserved

The first implementation/test integration run had 26 tests, one failure and
seven errors. The typed `InvalidRequest` behavior was permitted by the task,
so invalid-input fixtures were corrected to assert that exact exception. The
initial urgent-queue fixture used a deadline below the declared feasibility
window; it was corrected while retaining the urgent-versus-patient distinction.
Production was extended to normalize valid raw RGB WindowFrames. Exact observed
initial output follows; these failures are superseded by the final passing run.

```text
.EEEEE.......E..............FE
======================================================================
ERROR: test_bad_frame_evidence_is_refused_without_budget_or_dispatch (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_bad_frame_evidence_is_refused_without_budget_or_dispatch) (index=0)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 681, in test_bad_frame_evidence_is_refused_without_budget_or_dispatch
    self.rejected(self.request(a, "bad%d" % index,
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 279, in rejected
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 425, in _snapshot
    raise InvalidRequest("observation identity or epoch mismatch")
wender.act.window_scheduler.InvalidRequest: observation identity or epoch mismatch

======================================================================
ERROR: test_bad_frame_evidence_is_refused_without_budget_or_dispatch (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_bad_frame_evidence_is_refused_without_budget_or_dispatch) (index=1)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 681, in test_bad_frame_evidence_is_refused_without_budget_or_dispatch
    self.rejected(self.request(a, "bad%d" % index,
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 279, in rejected
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 425, in _snapshot
    raise InvalidRequest("observation identity or epoch mismatch")
wender.act.window_scheduler.InvalidRequest: observation identity or epoch mismatch

======================================================================
ERROR: test_bad_frame_evidence_is_refused_without_budget_or_dispatch (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_bad_frame_evidence_is_refused_without_budget_or_dispatch) (index=2)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 681, in test_bad_frame_evidence_is_refused_without_budget_or_dispatch
    self.rejected(self.request(a, "bad%d" % index,
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 279, in rejected
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 433, in _snapshot
    raise InvalidRequest("observation and frame sequences differ")
wender.act.window_scheduler.InvalidRequest: observation and frame sequences differ

======================================================================
ERROR: test_bad_frame_evidence_is_refused_without_budget_or_dispatch (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_bad_frame_evidence_is_refused_without_budget_or_dispatch) (index=3)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 681, in test_bad_frame_evidence_is_refused_without_budget_or_dispatch
    self.rejected(self.request(a, "bad%d" % index,
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 279, in rejected
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 428, in _snapshot
    dpr = _integer(obs.dpr_ppm, "dpr_ppm", 1)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 170, in _integer
    raise InvalidRequest(name + " must be an integer >= " + str(minimum))
wender.act.window_scheduler.InvalidRequest: dpr_ppm must be an integer >= 1

======================================================================
ERROR: test_bad_frame_evidence_is_refused_without_budget_or_dispatch (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_bad_frame_evidence_is_refused_without_budget_or_dispatch) (index=4)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 681, in test_bad_frame_evidence_is_refused_without_budget_or_dispatch
    self.rejected(self.request(a, "bad%d" % index,
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 279, in rejected
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 431, in _snapshot
    frame = _copy_frame(obs.frame, handle, epoch)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 404, in _copy_frame
    raise InvalidRequest("frame content digest mismatch")
wender.act.window_scheduler.InvalidRequest: frame content digest mismatch

======================================================================
ERROR: test_invalid_incarnation_closed_record_epoch_and_kind_refuse (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_invalid_incarnation_closed_record_epoch_and_kind_refuse)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 322, in test_invalid_incarnation_closed_record_epoch_and_kind_refuse
    self.rejected(self.request(unsupported, "kind"))
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 279, in rejected
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 411, in _snapshot
    handle = _handle(request.handle)
             ^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 185, in _handle
    return Handle(*_handle_key(handle))
                   ^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 180, in _handle_key
    raise InvalidRequest("unsupported kind or empty canonical identity")
wender.act.window_scheduler.InvalidRequest: unsupported kind or empty canonical identity

======================================================================
ERROR: test_window_frame_sequences_are_local_ordered_and_length_matched (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_window_frame_sequences_are_local_ordered_and_length_matched)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 449, in _snapshot
    owned = _copy_frame(frame, handle, epoch)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 392, in _copy_frame
    if _handle_key(frame.handle) != _handle_key(handle) or frame.epoch != epoch:
                   ^^^^^^^^^^^^
AttributeError: 'numpy.ndarray' object has no attribute 'handle'

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 692, in test_window_frame_sequences_are_local_ordered_and_length_matched
    self.rejected(self.request(handle, "bad%d" % index,
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 279, in rejected
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 458, in _snapshot
    raise InvalidRequest("malformed request/evidence") from exc
wender.act.window_scheduler.InvalidRequest: malformed request/evidence

======================================================================
FAIL: test_urgent_edf_is_bounded_by_reserved_fair_cursor (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_urgent_edf_is_bounded_by_reserved_fair_cursor)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 431, in test_urgent_edf_is_bounded_by_reserved_fair_cursor
    self.accepted(self.request(urgent, "u%d" % index, deadline=1000, cost=1))
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 272, in accepted
    self.assertIsInstance(result, Ticket, repr(result))
AssertionError: Receipt(action_id='u16', handle=Handle(kind='cdp_tab', canonical_id='urgent', generation=1), status='REFUSED', reason='INFEASIBLE_DEADLINE') is not an instance of <class 'wender.act.window_scheduler.Ticket'> : Receipt(action_id='u16', handle=Handle(kind='cdp_tab', canonical_id='urgent', generation=1), status='REFUSED', reason='INFEASIBLE_DEADLINE')

----------------------------------------------------------------------
Ran 26 tests in 0.063s

FAILED (failures=1, errors=7)
```

After those fixture corrections, the 31-test run still exposed the valid raw
RGB WindowFrames implementation gap; exact observed output:

```text
..............................E
======================================================================
ERROR: test_window_frame_sequences_are_local_ordered_and_length_matched (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_window_frame_sequences_are_local_ordered_and_length_matched)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 449, in _snapshot
    owned = _copy_frame(frame, handle, epoch)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 392, in _copy_frame
    if _handle_key(frame.handle) != _handle_key(handle) or frame.epoch != epoch:
                   ^^^^^^^^^^^^
AttributeError: 'numpy.ndarray' object has no attribute 'handle'

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 698, in test_window_frame_sequences_are_local_ordered_and_length_matched
    self.accepted(self.request(handle, "good", payload={"window_frames": values}))
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 271, in accepted
    result = (scheduler or self.scheduler).submit(request)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 545, in submit
    request, stamps = _snapshot(request)
                      ^^^^^^^^^^^^^^^^^^
  File "/workspace/scratch/aab350f5d64a/wender-agent/wender/act/window_scheduler.py", line 458, in _snapshot
    raise InvalidRequest("malformed request/evidence") from exc
wender.act.window_scheduler.InvalidRequest: malformed request/evidence

----------------------------------------------------------------------
Ran 31 tests in 0.060s

FAILED (errors=1)
```

A later preparation-barrier test exposed an actual scheduler progress defect:
A's pending actor preparation prevented independent B from being selected.
The fair visit now commits at its atomic target claim, and stale urgent
preparations are requeued without authorization. The unchanged healthy B
assertion passes in the final run. Exact earlier failing output:

```text
F
======================================================================
FAIL: test_claim_is_atomic_before_actor_provider_returns (tests.test_jq2a_m6_c1_window_scheduler_implementation.WindowSchedulerTests.test_claim_is_atomic_before_actor_provider_returns)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/aab350f5d64a/wender-agent/tests/test_jq2a_m6_c1_window_scheduler_implementation.py", line 466, in test_claim_is_atomic_before_actor_provider_returns
    self.assertIn("b", self.dispatch.sends)
AssertionError: 'b' not found in []

----------------------------------------------------------------------
Ran 1 test in 0.011s

FAILED (failures=1)
```

Further concurrency review reproductions exposed and led to fixes for
completion racing STOP, an unsent retry being falsely completed during release,
a second scheduler advancing the shared deadline, registry retirement preventing
STOP/reconciliation, loss of feasibility during reservation, old-epoch writes,
and a second scheduler entering during terminal accounting. Capability review
also found and fixed foreign-token cleanup authority. The final ordinary pins
exercise those corrected paths; no production behavior was replaced with a
local scheduler model.

## Limitations

- Integration dispatch remains blocked until the prerequisite owner modules and
  their gates are available and compatible with the documented structural APIs.
  Typed offline dependency fixtures establish scheduler behavior only.
- The unchanged `wender/perceive/cdp_pipe.py` writes at line 323 and starts a
  response-only deadline at line 335; it has no shared scheduler fence check.
  Wiring that pipe/executor directly cannot establish the requested STOP
  guarantee. Transport/actor changes are outside this task's write paths.
- The service cap is a configured provider bound used for feasibility. The
  scheduler does not forcibly preempt arbitrary blocking Python callbacks.
  Providers must be nonblocking at metadata boundaries and pass remaining
  absolute time to bounded transport/verification/extraction operations.
- Active and quarantined leases cannot be recycled solely on expiry. Registry
  epoch changes must publish through the fence before exposing new evidence;
  incarnation retirement must invalidate the old handle. Budget aliases must
  match canonical actuation resources. Provider acquisition failure must not
  conceal a grant; release/settlement must have atomic or safely idempotent
  failure semantics. Those are required integration obligations, not proven
  properties of absent modules.
- Live queue/population is bounded, including uncertain retained jobs. Request
  identity tombstones and telemetry are lifetime history; persistent crash
  recovery, cross-process coordination and history compaction are not supplied.
- The older multiwindow proposal at lines 162-185 releases local leases after
  STOP/timeout. Current INV-M6-3 supersedes that proposal: possible-send claims
  remain held until acknowledgment/reconciliation. The conflict is explicit.
- Existing offline regressions are not all green. The two STOP detection
  assertions and the 17 unexpected successes require their owners/conductor.
  This task changes no out-of-scope tests to manufacture a passing result.
- No live integration, full-repository/host gate, host timing or orchestrator
  acceptance was established. The PR is collection only; no merge is requested.

## ABSENT

At explicit ref `bridge/integration`, each of these reads returned GitHub API
404 / NOT_FOUND, not an implemented success:

| Missing owner module | Structural contract used by this implementation |
| --- | --- |
| `wender/perceive/session_registry.py` | Exact frozen canonical-record fallback layouts plus injected current-record/canonical-resource methods. |
| `wender/act/target_lock_registry.py` | Local Protocol for atomic nonblocking actor grant, token-validated release and quarantine. |
| `wender/act/focus_policy.py` | Local Protocol for focus-domain lease grant, token-validated release and quarantine. |
| `wender/act/budget_governor.py` | Local Protocol for atomic global/canonical-target reserve and consumed/unsent terminal settlement. |

The corresponding integration prerequisite gates are **AUSENTE**. Integrated
stream/readiness evidence, an actual shared-fence transport writer, real CDP/X11/
Xvfb/capsule/Godot dispatch, and host acceptance are also **AUSENTE** from this
offline delivery. The externally injected `chain.is_settled` protocol has no
cross-repository import. Production dispatch requires explicit prerequisite
attestations; the `offline=True` test setting does not certify integration.

No source-evidence answer is ABSENT: E0 through E4 were computed/quoted from
the exact bound source bytes. All changed-file/content sha256 fields in
`result.json` intentionally remain null according to this task's format.
