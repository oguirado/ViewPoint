# JQ1 A9 offline replicas blueprint — builder report

## Source evidence

PROMPT-ID jq1-a9-offline-replicas-blueprint a1 bce65ce87b0041bd

Repository: `oguirado/wender-agent`. Requested source ref: `bridge/integration`.
The GitHub connector resolved that ref to commit
`f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` before source reads.
The task card and task metadata were read first at the explicit requested ref,
followed by all eight bound files below. Every file read used an explicit ref;
no default-branch source was used. Each returned file blob SHA matched the
resolved commit's non-truncated recursive tree.

| Bound file read at `bridge/integration` | Git blob SHA |
|---|---|
| `wender/perceive/ax.py` | `5242a502ef59ec154b780aded124fcb5732d361d` |
| `wender/perceive/browser.py` | `bb17bba78a788417ac17347f08b3e7ab3c14ab19` |
| `wender/act/cdp_executor.py` | `62763ad9a3a768a01a1b2225cb3b43c821f1036d` |
| `wender/learn/chrome_driver.py` | `0024828ee6f97345714ccdda3e2a1233ae3cb864` |
| `wender/learn/replay.py` | `331ff440a9e0477230c9b288a543251b7c4f9cd6` |
| `docs/spec/KNOWN_ISSUES_P1_WEB.md` | `dcbb2fcd2ab06b258c8397765ded0854ddefcbc8` |
| `tests/test_p1_demo_chrome.py` | `a8c28b55321fab883185789d33d586a404f05d8b` |
| `tests/test_known_issues_p1_web.py` | `08a1b70196e0923f2585336ecf70d2699843f5b5` |

The AX file was also retrieved with `encoding="base64"` at
`bridge/integration`. Its decoded bytes exactly matched the UTF-8 source
materialized in the VM. Python hashlib computed E0 over those exact bytes;
E1 is the 119th source line, without its terminator.

Supporting reads at the same explicit ref included `wender/state/schema.py`,
the `wender`, `perceive`, `act`, `state` and `tests` package initializers,
`js/inpage/viewport.js`, and `AGENTS.md`. Their blob SHAs also matched the
resolved commit tree. The architectural specification derives its implemented
contracts from the six requested architectural sources; supporting reads
provided the actual schema implementation and package context for VM execution.
The companion does not call the viewport script.

### Source discrepancies and scope precedence

The task card and metadata record the older source commit
`100a0e8be3de4c2b7a6fc33901c3534b685015da`. The operator explicitly required
resolving and reading the current `bridge/integration` ref. This work therefore
uses the observed `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0` snapshot and reports
the discrepancy rather than claiming to have worked from the older commit.

The repository's generic `AGENTS.md` external-agent branch convention names
`web/<tool>/<task-id>`. The operator's exclusive write rule names
`bridge/jq1-a9-offline-replicas-blueprint/a1`; the operator's exact branch
instruction takes precedence.

Before the first GitHub mutation, connector declarations were inspected and
confirmed explicit-ref file reads, branch creation from a commit, per-file
create/update with an explicit branch, and pull-request creation. The requested
task branch was created from the resolved commit and read back at that exact
base before file commits. The four allowed artifacts below form the entire
intended change set. The pull request is for collection into
`bridge/integration`; acceptance remains with the orchestrator.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact bytes of `wender/perceive/ax.py` read at
`bridge/integration`:

```text
ad9045b047b504b6566365be3b0e97fb2db7bebe407594c174a2b49c7a2688f7
```

### E1 — request_index 1

Verbatim line 119, without its line terminator:

```python
def prune(raw_nodes):
```

## Changes

| Allowed artifact | Change and purpose |
|---|---|
| `tests/test_jq1_a9_offline_replicas_blueprint.py` | Adds five independent RAM-only reference replicas with 27 states and 28 declarative transition rows; exact raw AX/property/value and border-quad conformance; reachability, deterministic transitions and missing-edge negatives; proposed AX-only profile adapters; production pruning, boxes and STATE validation; Storage Law guards; three absent-API behavior pins and one isolated WP1-03 executor behavior pin. |
| `docs/spec/jq1_a9_offline_replicas_blueprint.md` | Specifies the source-backed implemented contracts with file:line citations, every replica and transition, raw schemas and geometry, proposed profile rules, missing signatures marked AUSENTE, narrow CDP interfaces, and a complete self-contained HTML/JS generator recipe for intended consumers under `tests/fixtures/sites/`. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a9-offline-replicas-blueprint/a1/result.json` | Supplies the exact identifiers, nonce, MCP source binding, both evidence answers and all four artifact paths. It is one JSON line with no trailing newline, and all required `sha256` fields are null. |
| `.wavemind/bridge/outbox/chatgpt/jq1-a9-offline-replicas-blueprint/a1/report.md` | Records source evidence, discrepancies, changes, all observed test-run outcomes and material limitations. |

The existing supplied tests were reviewed to avoid duplicating generic symbol
checks, candidate-action classification, screenshot decoding or replay
admission. The new passing production integration boundary is AX pruning,
border geometry and STATE construction/validation, plus one narrowly scoped
Potencia pointer-fallback probe.

The initial Perplexity draft allowed the entry sample to be skipped. Review
added a distinct `entered` state and negative assertions for skipping either
the parent entry or the elbow. Both forbidden routes now raise before mutation.
The proposed waiter uses a bounded iterator so it cannot consume a snapshot
beyond its declared budget.

## Test output observed

Environment: Python 3.12.14 in the VM, from the connector-materialized repository
root `wender-agent/`. Bytecode writes were disabled with the process
environment variable `PYTHONDONTWRITEBYTECODE=1`.

Required invocation:

```bash
python3 -m unittest tests.test_jq1_a9_offline_replicas_blueprint
```

### Final required VM gate — exit 0

```text
.............xxxx.....
----------------------------------------------------------------------
Ran 22 tests in 0.530s

OK (expected failures=4)
```

The displayed duration is **VM** runtime, not a live-site timing or benchmark.
All 18 ordinary conformance tests passed. Four expected failures remain visible:

| Gap | Observed suite interpretation |
|---|---|
| WP1-02 | The production `wender.perceive.wait.wait_done` module/API is absent. The import is inside its individual expected-failure method; the proposed behavior ignores the user-copy trap. |
| WP1-04 | The production `wender.perceive.text.extract` module/API is absent. The proposed behavior retains answer blocks and excludes trailer/footer chrome. |
| WP1-05 | The production `wender.perceive.stopstate.detect` module/API is absent. The proposed behavior returns STOP and a human handoff for the synthetic wall. |
| WP1-03 | A no-expectation JS click leaves the Potencia replica in `menu`, although the intended behavior is `slider`. Setup and schema verification run outside `expectedFailure`; only the desired state assertion is decorated. A separate ordinary test verifies that an explicit `expanded=true` expectation reaches the existing pointer fallback successfully. |

Expected failures do not implement or certify the missing production behavior.
The Google wall has no outgoing action transition; read-only observations remain
available. Every initial state and every transition source/destination is
validated through the real production projection. Scoped guards observe zero
write/network/process/sleep attempts during the exercised model paths.

### Earlier VM runs — retained failures

Two earlier required-command runs occurred while the documentation was still
being completed. Both failed the reasoning-artifact coverage assertion because
the draft lacked the literal `DOM.getBoxModel` marker. Their other ordinary
checks passed; neither failure is hidden.

First run, before adding the narrow WP1-03 integration pair: exit 1. The failure
was `test_reasoning_artifact_covers_replicas_and_unsupported_operations`.
The AssertionError echoed the long in-progress document; the tool truncated
that dump. Observed failure reason: `'DOM.getBoxModel' not found`.
Observed ending:

```text
Ran 20 tests in 0.412s

FAILED (failures=1, expected failures=3)
```

Second run, after the WP1-03 pair and Perplexity corrections but before the
documentation marker was complete: exit 1. Observed output:

```text
.........F...xxxx.....
======================================================================
FAIL: test_reasoning_artifact_covers_replicas_and_unsupported_operations (tests.test_jq1_a9_offline_replicas_blueprint.BlueprintFixtureConformance.test_reasoning_artifact_covers_replicas_and_unsupported_operations)
----------------------------------------------------------------------
AssertionError: False is not true : reasoning artifact missing marker: DOM.getBoxModel

----------------------------------------------------------------------
Ran 22 tests in 0.424s

FAILED (failures=1, expected failures=4)
```

The second excerpt omits only the local traceback path/line. Both earlier
durations are **VM** runtimes. Completing the specification resolved the
ordinary documentation failure; the final gate above passed.

### Additional offline authoring checks

The documentation author generated all five HTML strings in RAM, extracted
their inline scripts and ran `node --check -` for each script through stdin.
All five syntax checks exited 0. The documented tables were compared with the
reference declarations. Observed compact results:

```text
5 HTML strings generated in RAM; 5 inline scripts parsed; no browser run or fixture files written.
Documentation tables match all 28 reference transition rows exactly, in order.
```

The root also validated the result JSON's exact key set, identifiers, nonce,
MCP mode, four artifact entries, null digest fields, evidence answers and absent
trailing newline. These authoring checks are separate from the required
unittest gate and from live-browser acceptance.

## Limitations

This is a finite architectural reference and conformance suite. Perplexity and
Gemini are synthetic target replicas, not empirically observed acceptance runs.
The reported source runs concern Google and ChatGPT; even their synthetic
labels, IDs and geometry are declared fixture data rather than captured trees.

The HTML/JS recipe was generated and syntax-checked offline. It was not rendered
in Chromium. Browser-assigned AX/backend IDs, generic wrappers, fonts and
actual layout may differ; a future consumer must establish that mapping. The
five intended HTML fixture paths are documented without requiring or creating
them. The reference models one whole-string query insertion and discrete
pointer checkpoints, not arbitrary editing or continuous pointer geometry.

`ProposedProfileAdapter` implements local reference behavior.
`ProposedProductionAdapter` labels a hypothetical future argument mapping.
Neither establishes an implemented production signature. The STOP detector and
completion/extraction adapters are tested separately; a production coordinator
that gives STOP priority is not supplied here.

The suite uses existing repository Python modules and the standard library.
It runs offline without network, GPU, desktop or real Chromium. It requests no
screenshots and generates no frames. The runtime write guard protects the
exercised Python paths; it is not a claim of a universal OS sandbox. No screenshot
or replay pipeline was duplicated.

This change does not certify orchestrator acceptance, live-site success or
production readiness of the absent operations. The requested pull request is a
collection artifact.

## ABSENT

- Production implementation and callable signature for
  `wender.perceive.wait.wait_done`: **AUSENTE**.
- Production implementation and callable signature for
  `wender.perceive.text.extract`: **AUSENTE**.
- Production implementation and callable signature for
  `wender.perceive.stopstate.detect`: **AUSENTE**.
- Production executor `press`, `insert_text` and general hover/L-path operation
  signatures in the supplied executor corpus: **AUSENTE**.
- Empirical Perplexity/Gemini acceptance, real-browser equivalence of the HTML
  recipe, screenshot/replay acceptance and a combined production STOP/wait
  coordinator: **AUSENTE**.
- No requested bound file, evidence hash or requested source line was absent.

