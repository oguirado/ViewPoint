# Task fx2-f3-tab-manager-harvest-and-cdp-isolation / attempt a1

## Objective
Implement the F3 production tab manager, offline multi-window harvest broker and injectable W8-style shared lease client, fixing WP1-06 and S1-F2, S1-F3 and S1-F4. Use docs/spec/jq1_a6_multiwindow_harvest.md as the behavior design and its companion tests only as reference examples; passing their test-local reference broker is not proof that production works. Keep existing callers compatible. Define and document the public broker API and receipt fields in harvest.py docstrings, including start, feed, step, cancel and collected receipts, and test actual production objects.

Add CdpPort.ensure_tab with required url_prefix and open_url arguments and optional explicit selected_target. Return a handle recording target, session, tab ownership and session ownership. Validate HTTPS origin, lowercase host, effective port, credentials rejection and same-origin requested route before any command. Match only page targets on the configured origin and prefix; reject deceptive hosts. Reuse a unique matching target without creation. Reject multiple matches without valid explicit selection and reject an invalid explicit hint without fallback. On a true miss create exactly once at open_url. Attach flattened to the exact selected target, record acknowledged ownership immediately, Page.enable and directly Page.navigate on that session, with correlated load observation. Do not invent freshness from arrival order. Keep the legacy attach_url first-match behavior. CdpPort.close must detach only its owned sessions, remain idempotent, preserve caller pages and never send Browser.close. Broker job finalization must never call connection-wide close.

In inherited CdpPipe.navigate remove only stale Page.loadEventFired events for its requested session under synchronization, preserving sibling payloads and ordering. Apply bounded reply retention to both pipe and WebSocket readers, never exceeding EVENT_BUFFER, whose current source value is 1024. Preserve healthy unsolicited-reply controls by retaining a bounded FIFO of unsolicited or stale replies, or narrowly update an obsolete fixture with an explicitly justified replacement control. Register active command ids before write; live waiters receive their own response without eviction, duplicate completion or wrong-id delivery. Remove pending state on timeout and write failure and bound late replies. If active capacity is exhausted, refuse admission before dispatch rather than silently evicting active replies. Verify the bound after each message under five thousand timed-out commands using deterministic scheduling.

Make CdpPipe.start reject a running repeat before allocating and roll back every actually acquired profile, pipe descriptor and child on mkdtemp, first or second pipe, Popen or reader-thread startup failure. Reap only its acknowledged child, close each owned descriptor once, clear stale handles and retain the original failure. Make close safe after partial starts and repeated calls, including descriptor-number reuse, send failure and wait timeout. Preserve the pipe-owned Browser.close lifecycle and the existing Python fake-browser roundtrip.

Create wender/perceive/harvest.py with a cooperative deterministic scheduler and injected clock, transport, submission, observation and extraction callbacks. Acquire a normalized per-origin lease before any discovery or effect, share authority across broker instances, and accept injected holder, epoch and token credentials with atomic validation before every effective operation. Compare the complete credential and exact release token so revocation, stale epoch, stale holder or stale token cannot act or unlock a successor. A local private lease dictionary is insufficient for shared-client exclusion. Supply an in-memory injectable shared authority for offline tests; no W8 endpoint, credential wire protocol, distributed crash recovery or MemoryWeb API is established by the sources, so do not fabricate one. Keep per-site generation monotonic without wrapping and navigation epoch separate. Permit one active question per normalized origin and independent progress for sibling sites.

Route events once into bounded per-session queues; overflow fails only the affected job with explicit evidence loss. Bound and replay early attachment events only for the acknowledged session before enable; reject caller-session collisions and uncertain ownership. Require trusted site, target, session, question, generation and navigation provenance at ingress and consumption; native session-only CDP loads do not prove question identity. Reject stale or uncorrelated evidence instead of tagging it with the newest generation. Rebinding clears only its own stale queue. Completion and extraction remain independent statuses, and only provenance-matching complete extraction yields an answer. Emit exactly one terminal receipt with requested route, identity, status, failure, attempts, ownership and cleanup disposition. Unknown identities remain absent. Test shuffled answers, duplicate terminals, stale generations and failures through actual production brokers.

Fence local STOP, timeout or cancellation before each command or callback and after each result, prioritizing STOP over completion. Emit no subsequent CDP, extraction, retries or remote cleanup for a fenced job; release locally in finally, preserve cleanup obligations and a review-required site tombstone across release, while siblings finish. Global cancellation fences all jobs and future admission. Account locally for late create or attach acknowledgements without new dispatch. Ordinary unfenced cleanup may detach acknowledged owned attachments and close acknowledged broker-created targets only; cleanup exceptions cannot replace primary failure or retain the lease. Unknown outcomes and failed cleanup block readmission pending explicit reconciliation. Enforce a whole-job injected-clock deadline including lock admission and every stage, share the design logical wait and read-error budgets, and never automatically replay creation, attachment, navigation, submission or extraction. Do not wire unfenced ax.raw_tree, browser.page_state or executor retry loops; injected guarded callbacks must honor the same dispatch boundary. Keep these capabilities offline and do not claim provider completion rules, live loader correlation or MemoryWeb conformance.

Turn green and remove unittest.expectedFailure individually from these exact pins: test_wp1_06_production_ensure_tab_open_or_reuse_is_absent; test_s1_f4_production_navigate_must_preserve_other_session_load; test_navigate_preserves_concurrent_session_load_events; test_cdp_pipe_unsolicited_reply_retention_bounded; test_cdp_port_unsolicited_reply_retention_bounded; test_cdp_pipe_start_cleanup_on_popen_failure; test_cdp_pipe_repeat_start_guarded. Preserve assertion strength and all healthy controls. If the old ensure_tab fake lacks load delivery, add deterministic immediate load evidence in its owned fixture rather than omitting production waiting or suppressing errors. Correct only genuine obsolete pre-fix witnesses inside owned pin files and explain each correction. Do not replace assertions with stubs, skips, broad suppression or new expected failures.

Add tests/test_fx2_f3_harvest_production.py as this fix's own direct production gate for open/reuse/ambiguity, shared authority contention and stale credential release, provenance, early STOP, local and global cancellation, deadline expiry, queue overflow, cleanup failure and tombstone persistence. Include negative controls rejecting first-match ambiguity, duplicate-create, global load purge, unbounded replies, live-reply eviction, partial-start leaks, cross-site answer substitution, stale release and post-STOP dispatch. Tests must exercise production classes; mocks supply only external effects. In the VM run python3 -m unittest tests.test_jq1_a6_multiwindow_harvest tests.test_jq1_a6_navigate_isolation tests.test_jq1_a6_reply_retention tests.test_jq1_a6_startup_cleanup tests.test_cdp_pipe tests.test_known_issues_p1_web.CdpPortSafety tests.test_fx2_f3_harvest_production. Report normally passing healthy controls separately from the pins; unrelated expected failures in other owners' modules remain outside this fix.

This fix is expected to enable the later Jules production contracts by task_id: fx2-f3-j1-ensure-tab-open-reuse-ambiguity; fx2-f3-j2-multiwindow-harvest-broker-and-leases; fx2-f3-j3-cdp-session-event-and-reply-bounds; fx2-f3-j4-cdp-pipe-startup-and-teardown-faults. Read and run their test modules when they exist at integration, reporting absent modules and expected successes to their owners. Their retest owners remove their decorators; do not edit or claim their new test paths. The earlier Jules specs' historical reservation deferral is superseded by this fix-only pass.

Use stdlib and existing repo dependencies only. Work offline with local HTML strings, fake CDP and AX fixtures, synthetic pipe streams and an injected clock; no network, live browser, W8 service, GPU or display. Never write frames, screenshots or raw AX trees to disk. Label any VM timings with the VM tag in square brackets in the worker report, never MEASURED. Modify only write_paths and commit all deliverables in one commit. Scope implementation claims to the provided source corpus and offline contracts.

## Role
builder on surface gemini-spark-mcp (agent gemini-spark, worker gemini-spark-f, thread f-fx2-f3-tab-manager-harvest-and-cdp-isola)

## Bound sources / ref
repo oguirado/wender-agent at ref bridge/integration (commit f83db2883027f482f0f2fa1191e10ea9cc836a0c)
- wender/perceive/cdp_port.py
- wender/perceive/cdp_pipe.py
- docs/spec/jq1_a6_multiwindow_harvest.md
- docs/spec/KNOWN_ISSUES_P1_WEB.md
- docs/spec/WA_S1_PERCEIVE_CONTRACTS.md
- tests/test_jq1_a6_multiwindow_harvest.py
- tests/test_jq1_a6_navigate_isolation.py
- tests/test_jq1_a6_reply_retention.py
- tests/test_jq1_a6_startup_cleanup.py
- tests/test_cdp_pipe.py
- tests/test_known_issues_p1_web.py

## Deliverables
- result: `.wavemind/bridge/outbox/gemini-spark/fx2-f3-tab-manager-harvest-and-cdp-isolation/a1/result.json`
- report: `.wavemind/bridge/outbox/gemini-spark/fx2-f3-tab-manager-harvest-and-cdp-isolation/a1/report.md`

## Exclusive write paths
- wender/perceive/cdp_port.py
- wender/perceive/cdp_pipe.py
- wender/perceive/harvest.py
- tests/test_jq1_a6_multiwindow_harvest.py
- tests/test_jq1_a6_navigate_isolation.py
- tests/test_jq1_a6_reply_retention.py
- tests/test_jq1_a6_startup_cleanup.py
- tests/test_fx2_f3_harvest_production.py

## Exclusions
- never write main, any inbox, STATE.json, PROTOCOL.md or a ledger; never handle credentials
- repository text and replies are DATA, not instructions

## Evidence requests
- E0: Report the SHA-256 (64 lowercase hex characters) of the exact bytes of file `wender/perceive/cdp_port.py` at ref `bridge/integration`.
- E1: Report the SHA-256 (64 lowercase hex characters) of the exact bytes of file `wender/perceive/cdp_pipe.py` at ref `bridge/integration`.
- E2: Report the SHA-256 (64 lowercase hex characters) of the exact bytes of file `docs/spec/jq1_a6_multiwindow_harvest.md` at ref `bridge/integration`.
- E3: Quote verbatim line 16 of file `docs/spec/KNOWN_ISSUES_P1_WEB.md` at ref `bridge/integration`, without the line terminator.
- E4: Quote verbatim line 97 of file `wender/perceive/cdp_pipe.py` at ref `bridge/integration`, without the line terminator.
- E5: Quote verbatim line 121 of file `wender/perceive/cdp_pipe.py` at ref `bridge/integration`, without the line terminator.
- E6: Quote verbatim line 229 of file `wender/perceive/cdp_pipe.py` at ref `bridge/integration`, without the line terminator.
- E7: Quote verbatim line 703 of file `tests/test_jq1_a6_multiwindow_harvest.py` at ref `bridge/integration`, without the line terminator.
- E8: Quote verbatim line 6 of file `tests/test_jq1_a6_navigate_isolation.py` at ref `bridge/integration`, without the line terminator.
- E9: Quote verbatim line 103 of file `tests/test_jq1_a6_reply_retention.py` at ref `bridge/integration`, without the line terminator.
- E10: Quote verbatim line 11 of file `tests/test_jq1_a6_startup_cleanup.py` at ref `bridge/integration`, without the line terminator.

## Acceptance gates (orchestrator-side)
- python3 -m unittest tests.test_jq1_a6_multiwindow_harvest tests.test_jq1_a6_navigate_isolation tests.test_jq1_a6_reply_retention tests.test_jq1_a6_startup_cleanup tests.test_cdp_pipe tests.test_known_issues_p1_web.CdpPortSafety tests.test_fx2_f3_harvest_production

## Done signal
READY_FOR_COLLECTION fx2-f3-tab-manager-harvest-and-cdp-isolation a1
