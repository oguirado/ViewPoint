# Builder report: jq2a-m7-c1-replay-scorecard / a1

## Source evidence

- Prompt binding: `PROMPT-ID jq2a-m7-c1-replay-scorecard a1 442dde554d9262ed`.
- Repository: `oguirado/wender-agent`; requested ref: `bridge/integration`.
- GitHub `fetch_commit` resolved that ref to
  `21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`. The writer branch
  `bridge/jq2a-m7-c1-replay-scorecard/a1` was created from that exact SHA and its
  initial head was read back and confirmed.
- Read the task card and metadata through the GitHub connector at explicit
  `ref="bridge/integration"`. Their older `observed_source_commit` is
  `84f9a58db0ff5c419a48196ae9ad12677df22686`; the actual resolved source above
  governs this attempt's branch. The identifiers, nonce, lease, key and paths
  match the attached instruction.
- Read all ten bound files through `github_fetch_file` with the explicit
  integration ref. Retrieved their base64 content, decoded exact bytes, and
  recomputed each Git blob SHA-1. Follow-up reads at the pinned commit confirmed
  all ten blob SHAs match the integration-ref reads:
  `tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py`,
  `tests/test_jq1_a9_five_replicas_e2e_harness.py`,
  `docs/spec/jq1_a9_offline_replicas_blueprint.md`,
  `tests/test_godot_t2_adapter.py`, `wender/act/actor.py`,
  `wender/act/godot_executor.py`, `wender/learn/replay.py`,
  `wender/perceive/cdp_pipe.py`, `wender/perceive/godot.py`, and
  `wender/state/schema.py`.
- Supporting package modules, the existing HTML fixture and
  `js/inpage/viewport.js` were fetched through the connector at the explicit
  pinned commit for the offline regression runs. Existing source/test content
  was not modified. The baseline was run before the new implementation.
- `wender/perceive/session_registry.py` was absent at the source ref (GitHub
  404). The old test dependency `wender/perceive/godot_adapter.py` was also
  confirmed absent at the pinned commit (GitHub 404).
- The new production module and implementation test did not exist at the
  integration ref. GitHub file-at-ref, branch creation, explicit-branch file
  creation/update and pull-request capabilities were verified before writing.

## Evidence answers

E0 / request_index 0: SHA-256 of the exact 20,849 bytes of
`tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py`:

```text
5e9ae207f309748b0ef07ae6bf72b23c731c57acfb5c2b2be678e0756494fcb2
```

E1 / request_index 1: verbatim line 1, without its line terminator:

```text
# @module {"id":"tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation","layer":3,"owner":"TESTS","deps":["wa.state.schema"]}
```

E2 / request_index 2: SHA-256 of the exact 9,382 bytes of
`wender/learn/replay.py`:

```text
8989657117a5bef4388d348f22383a449755a2aa251fba7c67c8b692875bf8ac
```

E3 / request_index 3: verbatim line 1, without its line terminator:

```text
# @module {"id":"wa.learn.replay","layer":2,"owner":"LEARN","deps":["wa.state.schema","wa.state.diff","wa.remember.skills","wa.remember.program_map","wa.learn.explore"],"book":"HB-WA-s3-remember"}
```

## Changes

1. `wender/learn/multiwin_scorecard.py`: implements `run_trial`, `score_windows`,
   `canonical_bytes`, the exact frozen scorecard records and integer `FakeClock`.
   It composes injected registry, stream, perception/reducer, scheduler, actor
   and authoritative-terminal interfaces; preflights all 35 non-M7 prerequisite
   gates before callbacks; and computes all five M7 gates from replay evidence.
   It snapshots the scenario before callbacks, preserves structural identities,
   uses immutable RAM frame/claim copies and compares independently reset
   interleaved, isolated and repeated runs. A shared manifest and seal prevent
   missing targets, actions or rows from disappearing from denominators.
   The nine independent mandatory metrics preserve integer counts, per-target
   support, drops, stalls, queue maxima, faults, quarantines and recovery
   generations. Every mandatory metric and gate must pass. Readiness, frame
   exactness, guards, focus, geometry, ownership, reservation/cap checks and
   absolute deadlines are checked before sends. Resource/focus uncertainty
   quarantines; stale or replayed recovery cannot release a newer fence.
2. `tests/test_jq2a_m7_c1_replay_scorecard_implementation.py`: 24 ordinary tests
   call the production public paths with typed fixtures, NumPy frames and fake
   clocks. One fixture uses the actual current `GodotExecutor` and production
   complete-batch outbox reader with an injected RAM transport/codec. Forbidden
   filesystem/frame I/O, network, processes and real clocks raise in the
   offline fixture. There are no `expectedFailure` or skip markers.
3. `docs/spec/jq2a_m7_c1_replay_scorecard.md`: API and adapter protocol, shared
   record fallback, prerequisite ordering/evidence boundary, invariant reasoning,
   metrics, recovery semantics, source coordinates and blocked limits.
4. This `report.md`: exact source evidence, observed results and limitations.
5. `result.json`: exact attempt identifiers, full prompt binding/nonce, four
   evidence answers and all five changed paths. It is one JSON line without a
   trailing newline; all artifact/content `sha256` fields remain null exactly
   as requested.

### Discriminating implementation evidence

| Required gate | Ordinary tests and distinction |
| --- | --- |
| G-M7-1 | Repeated seed/trace bytes match; changing report diagnostic wall time does not change bytes; changing a semantic timestamp remains observable; callback mutation cannot rewrite future scenario inputs. |
| G-M7-2 | Shared reducer state fails despite perfect pooled confusion and matching terminals; isolated reducers pass; per-window operation counts are compared with isolated replay. |
| G-M7-3 | All five target kinds with equal string IDs preserve separate full handles, seeded histories and cursors; omitted Godot rows and overwritten tab identities fail. |
| G-M7-4 | Per-window integer TP/FP/FN/TN sum explicitly; repeated scene names across handles are valid; missing/mixed seals, foreign/duplicate rows, absent support and silent misses fail. |
| G-M7-5 | Explicit crash/timeout expectations are retained; UNKNOWN and local admission never establish success; acknowledged newer incarnations progress; stale/replayed recovery cannot clear a newer fence. |

Additional controls exercise every required safety telemetry field, candidate
cost reservation, independently charged global/shared-resource budgets,
eligibility stalls, the `2*N` dispatch-opportunity bound, capsule/child resource
aliases, readonly borrowed frame copies, exact pixels, partial Godot batches,
and unavailable/expected-failure prerequisites refusing before callbacks.

## Test output observed

All elapsed durations below are **VM timings**, not measurements of host speed.

### Final required gate

Command:

```text
python3 -m unittest tests.test_jq2a_m7_c1_replay_scorecard_implementation
```

Observed final output, exit code 0:

```text
........................
----------------------------------------------------------------------
Ran 24 tests in 0.470s

OK
```

Counts: 24 tests; zero ordinary failures, errors, skips, expected failures or
unexpected successes. Independent final confirmations observed 24 tests in
0.515s, 0.474s and 0.443s VM, also OK.

### Existing offline regression modules

Command:

```text
python3 -m unittest tests.test_fx2_f9_j4_godot_scorecard_e2e_simulation tests.test_jq1_a9_five_replicas_e2e_harness tests.test_godot_t2_adapter
```

Observed after implementation, exit code 1:

```text
xxxxxxxxxxxxx.......u..........
======================================================================
UNEXPECTED SUCCESS: test_wp1_02_to_05_chained_pipeline (tests.test_jq1_a9_five_replicas_e2e_harness.TestWP1PipelineExpectedFailure.test_wp1_02_to_05_chained_pipeline)
Chaining wait_done -> press/insert_text -> text.extract -> stopstate.detect.
----------------------------------------------------------------------
Ran 31 tests in 2.548s

FAILED (expected failures=13, unexpected successes=1)
```

Counts: 31 tests; zero ordinary failures or errors; thirteen expected failures;
one unexpected success; zero skips. The complete baseline before implementation
had the same counts in 2.550s VM. An additional baseline run with forbidden
network/process/frame-write guards had the same counts in 2.555s VM, without a
guard firing. Therefore the existing regression command remains nonzero; it is
not reported as passing.

The unexpected success is the pre-existing WP1 pipeline test's obsolete
`@unittest.expectedFailure` pin. Its required APIs are present. It is outside
the owned paths and was left unchanged. The thirteen expected failures are
in the old Godot scorecard suite: eight fail to import the missing
`wender.perceive.godot_adapter`; five use an obsolete `GodotExecutor` fixture and
raise `ValueError: trusted_context must be a dict`. None is passing prerequisite
evidence.

### Development and preparation failures retained

- Initial partial-snapshot regression preparation produced six missing
  `viewport.js` errors. Fetching the pinned dependency resolved them. A later
  apparent result with fourteen expected failures was caused by missing
  deferred `wait`/`text` imports in that partial snapshot. Those dependencies
  were fetched; the final complete baseline is the thirteen expected failures
  plus one unexpected success reported above.
- The first implementation-suite development run observed `Ran 20 tests in
  0.267s`, `FAILED (failures=19)`. A fixture incorrectly inserted arbitrary
  objects into semantic observation-state diagnostics. Production rejected
  `unsupported canonical value: object`, which caused downstream missing-support
  and terminal assertions. The fixture fields were removed; explicit
  report-level diagnostic exclusion remains tested. That initial tool output
  was truncated, so no complete failed-test-ID list is invented.
- The next run observed `Ran 20 tests in 0.377s`, `FAILED (failures=1)` in
  `test_real_godot_executor_and_complete_outbox_with_independent_tab`.
  The fake engine emitted `status="applied"`; the current bound validator
  requires `accepted`, `rejected` or `proposed`. The observed error was
  `GodotError: invalid Holdings outcome status`. The fixture was corrected to
  `accepted` with explicit expected terminal `ACCEPTED`; production Godot
  validation was unchanged.
- The corrected initial suite passed twenty tests in 0.348s VM. Production
  review also observed a passing twenty-test run in 0.413s VM. Four material
  regressions were then added for scenario detachment, semantic timestamps,
  stale/replayed recovery and independently charged budget totals, producing
  the final 24-test passing suite.

## Limitations

- Actual production prerequisite integration is **AUSENTE** at this pinned
  source. The 35 prerequisite `PASS` records in healthy tests are explicitly
  caller-supplied typed-fixture evidence. They do not certify M1-M6 or M8 owner
  implementations. Missing records block the runner before reset/dispatch.
- The bound sources provide no sealed multiwindow confusion scorer. This
  implementation seals its own deterministic manifest and explicitly sums
  integer per-window counts; it does not pass duplicate scenes to an invented
  external aggregation API.
- The seal is an integrity hash, not a secret or producer attestation.
  Scheduler/resource/focus telemetry and prerequisite records remain injected
  interface inputs. Native ownership and concurrent scheduler acceptance
  require their owners' gates; this synchronous offline harness does not claim
  native concurrency certification.
- The caller supplies canonical resource aliases. The harness cannot infer
  that arbitrary capsule and screen IDs address the same destination.
- G-M7-3 validates all declared handles/kinds; the acceptance fixture declares
  all five supported kinds. Smaller scenarios report missing supported kinds
  rather than inventing their evidence.
- Isolated lanes retain recorded external resource/focus quarantine stalls to
  avoid falsely calling a legitimate sibling fault state bleed. These
  conditioned stalls are recorded in the manifest and provide no fabricated
  delivered-frame or operation support.
- Native capture, live Godot, a live browser/X server, network and process
  execution were not used. The test batch envelope is an explicit fixture
  codec, not a claim about the live Holdings transport framing.
- Simulated throughput uses integer successful actions divided by positive
  simulated nanoseconds. No hardware latency, host-speed or cost claim follows.
- No changes were made to the old reserved expected-failure tests or any other
  agent's surface. This pull request is collection, not acceptance.

## ABSENT

- Verified production prerequisite gate results for M1-M6 and M8: **AUSENTE**.
- Merged canonical `wender.perceive.session_registry` at the source ref: **ABSENT**.
- Legacy `wender.perceive.godot_adapter` at the pinned commit: **ABSENT**.
- Measured host speed, native capture, live target integration, G-T4 and G-T5:
  **AUSENTE**.
- A passing complete existing regression command: **ABSENT** because its
  pre-existing unexpected-success pin remains outside this task's ownership.
- Conductor acceptance: **ABSENT**; the conductor independently evaluates the PR.
