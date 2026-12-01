# jq1-a7 actor safety contract — builder report

Task: `jq1-a7-actor-safety-contract`; attempt: `a1`; thread:
`f-jq1-a7-actor-safety-contract`; worker: `chatgpt-f`.
Branch: `bridge/jq1-a7-actor-safety-contract/a1`. Pull request target: `bridge/integration`.

## Source evidence

The GitHub connector resolved `bridge/integration` to
[`f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`](https://github.com/oguirado/wender-agent/commit/f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0)
before reading repository source. The two task files were read first at the
explicit ref:

- `.wavemind/bridge/inbox/chatgpt/jq1-a7-actor-safety-contract/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/jq1-a7-actor-safety-contract/a1/task.json`

All seven bound source files were then fetched with `ref=bridge/integration`
and `encoding=base64`. Their decoded bytes were used without newline or text
normalization. The local Git blob calculation for each matched the connector
file SHA, and each matched the resolved commit tree.

| Bound path | Verified Git blob SHA (not an artifact SHA-256) |
| --- | --- |
| `wender/act/actor.py` | `4ec08cb190668a9b3da00b4bad6953d2ccd0e966` |
| `wender/act/cdp_executor.py` | `62763ad9a3a768a01a1b2225cb3b43c821f1036d` |
| `wender/perceive/ax.py` | `5242a502ef59ec154b780aded124fcb5732d361d` |
| `docs/spec/WA_S2_ACT_CONTRACTS.md` | `5c97b3d2f132927efe478fb2631e71fe0373a91c` |
| `tests/test_layers.py` | `941dfce19d8750bb31c9eb9f2f182c201b7242e5` |
| `tests/test_wa1_executor_pins.py` | `0ceb3e4f1e3e3f06364b2f3308654046188d76e9` |
| `tests/test_layer_check.py` | `1b7b8476d7cc67ad2330aa0a0f9aaac99315f0fd` |

Additional explicit-ref reads materialized only the offline import closure and
supporting layer-rule evidence: `tests/__init__.py`, `wender/__init__.py`,
`wender/act/__init__.py`, `wender/perceive/__init__.py`,
`wender/state/__init__.py`, `wender/state/schema.py`,
`tools/__init__.py`, and `tools/layer_check.py`. Their blob SHAs also matched
the same commit tree. `AGENTS.md` was read as repository data. No source was
taken from the default branch or from conversation memory.

Two source discrepancies were handled under the attached instruction:

- The task card and metadata record older source commit
  `7dd2d87adc32cf4e34a22fdb014046cb9d5cf24f`. The attached instruction requires
  resolving and reading the live requested ref, so this delivery uses the
  observed commit above. The historical source commit inside
  `docs/spec/WA_S2_ACT_CONTRACTS.md:5` is likewise not this session's source binding.
- `AGENTS.md` describes a generic `web/<tool>/<task-id>` branch convention.
  The explicitly authorized task branch `bridge/jq1-a7-actor-safety-contract/a1` takes precedence.

Before any repository write, this session inspected the connector declarations
for explicit-ref file reads, branch creation from a SHA, explicit-branch
create/update-file operations, and pull-request creation with explicit head and
base. The task authorizes one per-file commit on its branch and one collection
pull request; acceptance remains with the orchestrator.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact 1,541 bytes of `wender/act/actor.py` read at
`bridge/integration`:

```text
02f32224d78f97bb0c770b7052a28bdf287ccf856a0fb38a3c89533e230f09a3
```

### E1 — request_index 1

Verbatim line 145 of `docs/spec/WA_S2_ACT_CONTRACTS.md` at the same ref, excluding
the line terminator:

```text
| F-ACT-01 — Bare context entry does not establish exclusion | `wender/act/actor.py:45-46` returns `self` without acquisition, but `wender/act/actor.py:49` always releases. `with ActorLock():` therefore enters without owning a lock and attempts to release an unlocked primitive on exit. The bound test covers only acquisition before entry (`tests/test_layers.py:50`). | Enter a new lock directly and attempt a competing acquisition during the body; record the lack of exclusion and cleanup outcome. Separately test an exception in the body and inspect whether release failure replaces it. Decide the intended bare-context contract before setting a normative expected result. |
```

## Changes

| Changed path | Purpose |
| --- | --- |
| `tests/test_jq1_a7_actor_safety_contract.py` | Add stdlib unittest pins for actual actor/executor behavior and a separately labeled local PROPOSAL reference model. Isolate the missing-fresh-snapshot gate defect as an expected failure with valid exact fingerprints and an irreversible click. |
| `docs/spec/jq1_a7_actor_safety_contract.md` | Deliver C6 safety decisions for F-ACT-01 through F-ACT-06, verified source/line citations, a proposed higher-layer dependency-injected adapter, initial/fresh identity gates, dependency and failure matrices, and future host evidence requirements. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a7-actor-safety-contract/a1/report.md` | Preserve source binding, exact evidence answers, changes, observed VM test output and limitations. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a7-actor-safety-contract/a1/result.json` | Provide the exact one-line bridge-result-v1 collection envelope, unchanged identifiers and nonce, both evidence answers, and all four changed artifact paths with null sha256 values. |

Production pins exercise path preference, the still-unwired `execute` stub,
per-instance exclusion, empty/transitional ownership metadata, real L0/L1 ties
at both gates, fresh backend identity, identity downgrade refusal, irreversible
coordinate refusal, and the current possibility of reversible coordinate
fallback after an ambiguous runtime reply.

The required defect is distinct from the excluded Jules fingerprint-null and
bare-context tests. A real recorded descriptor retains both fingerprints.
The first fresh-gate read raises `StopIteration` before dispatch. The desired
condition is `ActionError` plus zero transport calls; current code instead sends
three commands and can return a successful receipt. See
`wender/act/cdp_executor.py:241-254` and `283-304`.
Fixture assertions are outside expected-failure suppression, and separate normal
tests pin the successful control and the exact unsafe trace.

The local model proves only its own executable policy: wrong-owner/stale-token
release refusal, authoritative nonempty ownership metadata, one shared logical
surface entry across API/AX/coordinates, independent surfaces, deterministic
contention from fresh validation through cleanup, one attempt with no weaker-path
fallback, and quarantine after cleanup/release failure. It does not implement a
production registry or connect `actor.execute` to the executor.

Independent source/design review found and corrected two precision issues:
host gate refusal permits preceding read-only observation transport but forbids
action dispatch, while the isolated fixture requires zero fake transport calls;
cleanup/release failure now yields a quarantined terminal model outcome while
retaining the primary outcome and owner metadata. Final narrow review confirmed
those corrections and the selector/authority alignment.

## Test output observed

The final required command ran from the materialized repository root
`/workspace/scratch/d006e61e7dc1/wender-agent` with
`PYTHONDONTWRITEBYTECODE=1` to avoid generated bytecode:

```sh
python3 -m unittest tests.test_jq1_a7_actor_safety_contract
```

**Observed VM output; exit code 0. The duration is VM timing, never MEASURED.**

```text
.........................x...
----------------------------------------------------------------------
Ran 29 tests in 0.015s

OK (expected failures=1)
```

This is 29 tests: 28 passing and one expected failure; no unexpected failures,
errors, unexpected successes or skips. Earlier development revisions also ran
successfully with 28 tests and the same single expected failure before the final
selector-validation test was added; those are earlier revisions, not the final
artifact's test count.

A separate focused run used `unittest.TestResult` to retain the expected-failure
trace and verify that it was exactly the requested defect. Observed VM
diagnostic; exit code 0:

```text
Focused expected-failure diagnostic (VM; real repository executor, mocked transport):
testsRun=1 failures=0 errors=0 expectedFailures=1 unexpectedSuccesses=0
tests.test_jq1_a7_actor_safety_contract.TestProductionSnapshotGates.test_missing_fresh_snapshot_gate_defect_must_fail_closed_before_any_transport
Traceback (most recent call last):
  File "/workspace/scratch/d006e61e7dc1/wender-agent/tests/test_jq1_a7_actor_safety_contract.py", line 310, in test_missing_fresh_snapshot_gate_defect_must_fail_closed_before_any_transport
    self.assertEqual(
AssertionError: Tuples differ: (False, 3) != (True, 0)

First differing element 0:
False
True

- (False, 3)
+ (True, 0) : missing-fresh-snapshot gate defect: unobserved freshness cannot authorize mutation; error=None; events=['fresh-gate:StopIteration', 'DOM.scrollIntoViewIfNeeded', 'DOM.resolveNode', 'Runtime.callFunctionOn', 'post-state']
```

The comparison tests two predicates together:
`(isinstance(error, ActionError), transport.send.call_count)`.
Observed `(False, 3)` versus required `(True, 0)` demonstrates that freshness
was not observed, no refusal occurred, and dispatch followed. A future production
fix must update the observed-behavior pin and remove expectedFailure from the
normative regression after reviewing the changed behavior.

The suite uses only `unittest`, `unittest.mock`, and the repository modules.
Reads, transport, waits and lifecycle contention are deterministic injected
callbacks/mocks. No browser, network, desktop, GPU, actual sleeps, races, frames
or screenshots are used by these tests.

Artifact preflight additionally verified 16 unchanged source/support files,
74 valid cited source ranges, the exact result schema/evidence, and a single-line
result with no trailing newline. One initial export combined artifact text and
base64 into an oversized tool response; response truncation caused a JSON parse
error (`SyntaxError: Unexpected token 'W', "Warning: t"... is not valid JSON`).
The export made no file or repository change. The metadata check was rerun with
bounded output and the content export was split per file. This packaging error
did not affect either observed unittest result; it is preserved here rather than
presented as a successful export.

## Limitations

- This is a safety design and executable pinning delivery. Production behavior
  is unchanged; `actor.execute` remains the layer-1 stub at
  `wender/act/actor.py:54-55`.
- The reference model is explicitly local. Its registry, token, phases, receipt
  shape and adapter API are PROPOSAL, not existing public repository interfaces
  or proof of thread/process atomicity.
- A future higher-layer host must compose the actor port with `run_ax_action`
  using dependency injection; a direct layer-1 import of the layer-2 executor
  would violate existing layer rules. No forbidden import is introduced.
- Setting `retries=1` and `allow_coordinates=False` is proposed containment,
  not a complete fix. The existing executor can skip missing freshness and reuse
  a pre-dispatch gate snapshot. The design requires guarded fresh reads and an
  independent post-dispatch semantic verifier, plus ownership through cleanup.
- The source materialization covers the bound files and import closure, not a
  full clone. The required new module was run; full-suite, host integration,
  browser execution, performance benchmarking and real concurrent ownership
  testing were not performed.
- The test suite intentionally exposes one open production defect through
  expectedFailure. A passing VM gate or collection PR does not certify fixes,
  safety of deployment, or orchestrator acceptance.

## ABSENT

**AUSENTE** from the inspected production actor interface: canonical surface
registry and alias/generation lifecycle; ownership-capability and guarded-release
API; atomic owner publication; injected actor adapter; host authorization and
snapshot-generation envelopes; transaction journal, command fencing and durable
ambiguity reconciliation; quarantine recovery and cancellation/deadline policy.

**AUSENTE as validation evidence:** production host integration, real mutex/process
proof, authenticated surface/actor binding, actual irreversible application
execution and semantic verification, and orchestrator acceptance. These must be
provided before F-ACT-01 through F-ACT-06 or the missing-fresh-snapshot gate defect
are declared fixed. No requested evidence answer is ABSENT: E0 and E1 were both
established from exact bound bytes.

READY_FOR_COLLECTION jq1-a7-actor-safety-contract a1
