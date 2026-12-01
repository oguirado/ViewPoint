# p1-wa-capability-plan / a1 — Area A builder report

## Source evidence

Read **at explicit ref `bridge/integration`**, using the connected GitHub MCP `fetch_file` action:

- `.wavemind/bridge/inbox/gemini-spark/p1-wa-capability-plan/a1/task.md`
- `.wavemind/bridge/inbox/gemini-spark/p1-wa-capability-plan/a1/task.json`
- `tests/test_repo_conventions.py` (first line and complete contents)
- `wender/perceive/ladder.py`
- `tools/anchors.py`

Task metadata recorded dispatch commit `a932d0c9b85ae4eec7d018489354758d02d38ee9`; the subsequent `compare_commits(bridge/integration, bridge/integration)` rebind observed branch HEAD `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. The source evidence is tied to **the named ref actually read**, and its available HEAD was rechecked as work progressed. The connected tool is ChatGPT's GitHub connector, **not** the Gemini Spark custom MCP surface identified in the original dispatch; identifiers are preserved as requested, but surface parity is **not established**.

Bound line facts: `tests/test_repo_conventions.py:25–30` requires `@module` fields; `wender/perceive/ladder.py:17,21` is a distinct perception-rung selector; `tools/anchors.py:26` defines zero-argument `scan()`. The new proto1 owner is independent of both utilities.

## Evidence answers

- **E0** (`request_index=0`), SHA-256 of the exact UTF-8/ASCII file bytes at `bridge/integration`, `tests/test_repo_conventions.py`: `f1fcd107ff7ed8f94a9e8c1022c7d1fa6a6fac25afe54bcf23832e57fe6a8426`.
- **E1** (`request_index=1`), literal line one without its line ending: `"""Repository conventions: module headers, unique anchors, llms.txt size, HyperBook admission,`.

## Changes

- `wender/learn/proto1_capabilities.py`: stdlib-only Area A production module with exact declarations and observation tri-state, deterministic module/resource-constrained placement, independently auditable suite identity, SHA-256 manifest/shard seals, full preflight, and runner outcome coverage verification. Valid `@module` metadata and anchors.
- `tests/test_p1_wa_capability_plan_unit.py`: focused independent producer tests for positive lanes, byte/digest golden, atomic whole-module case identity, independent evidence, exact refusal reasons, transitive exclusivity, offline live block, tampered coverage, bool integers, and barrier-forced deterministic concurrency.
- `docs/spec/p1_wa_capability_plan.md`: public API, serialized schema, refusal table, source line citations, and unresolved facts.
- `.wavemind/bridge/outbox/gemini-spark/p1-wa-capability-plan/a1/report.md`: this evidence and limitations report.
- `.wavemind/bridge/outbox/gemini-spark/p1-wa-capability-plan/a1/result.json`: one-line machine-readable result; artifact SHA values intentionally null by contract.

## Test output observed

Local isolated VM package layout from the fetched first-party package initializers, not a complete cloned repository. Exact gate command:

```text
$ python3 -m unittest tests.test_p1_wa_capability_plan_unit
..........................
----------------------------------------------------------------------
Ran 26 tests in 0.022s

OK
```

The full 26-test suite has no skips, expected failures or unexpected successes; all test cases in the suite execute. The positive runner fixture reports five cases in three distinct whole module classes (`pure`, `ram`, `capability`) with an explicitly available dependency. Missing observations, offline live dependencies, unavailable capabilities and malformed manifests cannot launch a child. Concurrent deterministic admission is enforced by a real barrier and fixed seed.

**VM semantic mutant campaign**: six attempted / six eligible / six killed. Mutants independently removed missing-evidence blocking, suite capability class from the identity digest, exact-int boolean rejection, runner case-ID comparison, offline live blocking and cross-shard exclusive-resource checking. The suite killed all six (nonzero exit). Restored exact source and reran the gate:

```text
..........................
----------------------------------------------------------------------
Ran 26 tests in 0.020s

OK
```

The time values above are **VM test durations only**, not host performance evidence.

## Limitations

- The mandated **full checkout** of current `bridge/integration` is not available in this isolated VM. A sparse import-compatible local layout was assembled from fetched package initializer text; therefore the required revision-bound full-checkout gate and host acceptance remain **unverified**, notwithstanding the green local unit gate.
- `PROTO1_DESIGN` is referenced by the task but was not located as a tracked readable spec file on the inspected GitHub tree at dispatch commit. Its detailed external contents were **not** invented. The interface documented here is a newly defined Area A owner contract based on the complete text of `task.md`.
- The GitHub connector differs from the dispatch's named `gemini-spark-mcp` surface. Source evidence was nevertheless fetched at the exact requested branch. No claim is made that the original surface identity was verified.
- No host-side timing, test worker fleet acceptance, GUI, Docker, X server, network or external live resources were exercised. In-memory fakes were confined to the external child-launch boundary; planning, integrity checking, case accounting and obligations executed as real production code.
- This report does not assert that a PR alone is acceptance; required integration tests and orchestration are downstream obligations.

## ABSENT

**AUSENTE:** complete repository checkout; host revision-bound green gate; host MEASURED latency; standalone tracked `PROTO1_DESIGN`; independent verification of `gemini-spark-mcp` surface; downstream collection/acceptance. **PRODUCTION_DEFECT:** no external defect was demonstrated by the available evidence; missing verification is not relabeled as a product defect.
