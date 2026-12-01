# W8X harvest pipeline — builder collection report

**Status: implementation and fake-based tests prepared for collection; required Go validation BLOCKED: GO_TOOLCHAIN_UNAVAILABLE. This report does not certify acceptance.**

PROMPT-ID os-f-w8x-03-harvest-pipeline a1 d41fc0046f972d52

Task: `os-f-w8x-03-harvest-pipeline`; attempt: `a1`; branch: `bridge/os-f-w8x-03-harvest-pipeline/a1`; collection target: `bridge/integration`.

Numeric provenance: identifiers, schema versions, source line numbers, hashes, command options, observed source counts and literal tool output in this report are **CITED**. Synthetic fixture values and implementation limits are **TARGET**. Environment observations are labeled **VM**. No host timings, model cost, throughput or acceptance results are claimed as MEASURED.

## Source evidence

Repository `oguirado/OpenSuperficies` was read through the installed GitHub connector. The requested integration ref was resolved before implementation. Every bound-file fetch passed `ref=bridge/integration` explicitly. Git blob SHAs were checked against the tree of the resolved commit; the local exact bytes were independently checked against those same Git blob SHAs before answering the evidence requests.

- Requested ref: `bridge/integration`.
- Observed commit: `a708a46fb64b1d55f06337e6c3ce2045682eddd1`.
- Source-binding mode: `mcp`.
- The task card and metadata were read first at the requested ref: `.wavemind/bridge/inbox/chatgpt/os-f-w8x-03-harvest-pipeline/a1/task.md` and the adjacent `task.json`.
- The task card names older commit `8db4d6ce0600ce4298a586e01f3351748b1da274`. The explicit user instruction to resolve the actual integration ref governs; all bound blobs matched the observed commit above.
- Connector descriptions were inspected in this session for explicit-ref reads, branch creation from a SHA/ref, per-file explicit-branch create/update, and pull-request creation. Publication uses only the assigned branch and permitted paths, with one per-file commit.

| Bound file read at the requested ref | Git blob SHA at observed commit |
| --- | --- |
| `src/w8muse/driver.go` | `c163877cca8abb9aff4ca969c6defae274872b44` |
| `src/w8muse/protocol.go` | `f4ca33856a8b30eb46c493dfa90ddf09c4f5f6fa` |
| `src/w8muse/registration.go` | `f721e9303f77a5fb6417f012c146fce7a1c76b1a` |
| `cmd/srf-w8-muse/main.go` | `b3fb7b5545cb5ee493b649ad6a8b45517ed64a24` |
| `src/workerbridge/json.go` | `d03b729e4f537f2931c23252125334f7bc27f53e` |
| `src/workerbridge/codec.go` | `7f6a4b0425d3959978eb7692d5dac3f4edf8a935` |
| `src/orchestratorbook/wal/wal.go` | `7e25286b3a9f43686167950366cb586784815600` |
| `src/orchestratorbook/wal/desenlace.go` | `094ae98b2afd182ddadc01be0c288eaa865a5947` |
| `docs/design/W8_WORKER_BANK.md` | `ed9455235e013f5e7ae8436a5a695d4c3208b2f1` |
| `docs/design/w8d/W8_AMENDMENTS.md` | `79bd05feeab2d178b52531d7cb16524e16acba11` |
| `contracts/worker/os.cu.worker-task.v1.schema.json` | `10e420ff6b94a70b85bb24dbf82f0c13816eb364` |
| `AGENTS.md` | `02fbda99218874523d255191dac02afefaa11edc` |

Additional merged contract/model sources read at the same explicit integration ref included `go.mod`, `go.sum`, `src/workerbridge/{schema.go,export_def.go,parity.go,launch.go,worker.schema.json}`, `src/orchestratorbook/wal/recuperacion.go`, `src/kernelbook/flock/flock.go`, `testdata/workerbridge/codec.json`, and `contracts/worker/tests/test_worker_task_schema.py`.

The C3 golden literal was absent from the integration tree. Supplemental read-only evidence was obtained at explicit ref `bridge/os-w8d-c3-switchboard-protocol/a1`, observed commit `3f1e1319f3bc977968a32f1cf4223583ca9a3a06`, from `docs/design/w8d/C3_SWITCHBOARD.md` and `contracts/worker/tests/test_w8d_c3_switchboard.py::test_repro_golden_vector`. Only its exact golden text is pinned in this package. No unmerged C3, supervisor, aggregator or Muse-source package is imported. The integration-bound evidence answers below do not use supplemental sources.

Instruction conflicts were resolved in favor of the explicit user task: `AGENTS.md` requests a `web/<tool>/<task-id>` branch and broader CU/hyperbook gates; this task requires the assigned bridge branch and its harvest-only gate. Sealed-tree restrictions were retained. The current task also explicitly requires separate buckets for forced equal-key/different-byte collisions, which takes precedence over the older supplemental C3 behavior that rejected such collisions.

## Evidence answers

Answers were computed from exact bytes whose Git blob SHAs matched the observed integration tree. Quoted lines exclude their line terminators. The indentation in the final quoted definitions is significant.

### E0 — SHA-256 of `src/w8muse/driver.go`

```text
0872d3ab9f1385e2bb1d14f3fa0f272aeead33ce77e6c21e0a65d7d380fe1a33
```

### E1 — `src/w8muse/driver.go`, line 160

```text
func Run(ctx context.Context, c Config, i Item) (Result, error) {
```

### E2 — `src/w8muse/protocol.go`, line 39

```text
type Seat interface {
```

### E3 — `src/orchestratorbook/wal/wal.go`, line 263

```text
func (l *LibroConsumo) EscribirDesenlace(txID, clave string, desenlace SrfDesenlace, rc SrfRCMotor, detalles any) (uint64, error) {
```

### E4 — `src/orchestratorbook/wal/desenlace.go`, line 19

```text
	DesenlaceEnDuda SrfDesenlace = "EN_DUDA"
```

### E5 — `contracts/worker/os.cu.worker-task.v1.schema.json`, line 1739

```text
    "receipt": {
```

## Changes

| Changed file | Purpose |
| --- | --- |
| `src/w8wave/harvest/README.md` | Documents queue credits, the trusted port contracts, recovery, exact accounting, the C3 fixture, and the process-local/reference-store limitations. |
| `src/w8wave/harvest/pipeline.go` | Implements bounded downstream-first handoffs, finite linked retries, the existing consumption WAL boundary, query-only recovery, receipt retention, exact accounting and capability-gated publication. |
| `src/w8wave/harvest/pipeline_test.go` | Adds fake-only controls and regressions for bounded flow, prohibited submissions, refusal, retries, account closure, recovery, publication HOLD, contradiction retention and concurrency. |
| `src/w8wave/harvest/receipt.go` | Checks candidate containment and immutable bindings; verifies the unchanged worker receipt/grant/schema, A4 and resource observations, text-only in-memory extraction, evidence and purge. |
| `src/w8wave/harvest/receipt_test.go` | Adds complete synthetic receipt controls and negative binding, containment, purge, archive, source-answer and diagnostic-budget fixtures. |
| `src/w8wave/harvest/sink.go` | Provides a mutex-protected reference sink with exact-byte collision buckets, deterministic witness union, independent local receipt retention, and immutable publication reservations. |
| `src/w8wave/harvest/sink_test.go` | Pins C3 canonical bytes and checks collision isolation, input/frame/argv separation, idempotent reordered witness union, local receipts and same-identity publication reconciliation. |
| `src/w8wave/harvest/testdata/repro-golden.json` | Contains the exact inherited C3 golden JSON bytes with no length prefix and no trailing newline. |
| `src/w8wave/harvest/types.go` | Defines the requested exported stages, frozen wave and inventory, narrow ports, shared wave barrier, W8 return-code mapping, capability and account types. |
| `src/w8wave/harvest/usage_test.go` | Checks sticky cost-conflict recovery and preservation of known usage from indeterminate outcomes without a repeated submit. |
| `.wavemind/bridge/outbox/chatgpt/os-f-w8x-03-harvest-pipeline/a1/report.md` | Source-bound evidence, implementation decisions, actual validation output and limitations. |
| `.wavemind/bridge/outbox/chatgpt/os-f-w8x-03-harvest-pipeline/a1/result.json` | Exact task identifiers, source binding and nonce, evidence answers, all changed artifact paths, and the collection signal. Every `sha256` field is null as explicitly requested. |

The core admits only frozen inventory work, assigns the existing Muse tuple key, records intention in the supplied consumption WAL before submission, and never provides a direct runner path. Queue credit is returned after downstream acknowledgement. Rejected candidates have dispositions. Retry lineage and the original-inclusive attempt cap remain finite.

Local evidence is retained before cleanup can complete. Failed receipt evidence, gate-result contradictions, and usage conflicts survive query-only recovery. A changed terminal receipt or historic wave binding remains quarantined. Every attempt keeps its own receipt, cost and cleanup state even when its finding merges.

C3 identity is supplied by the Identity port under `w8-repro/1`; harvest does not compute a replacement repro hash. The reference sink partitions by external key, exact canonical bytes and frozen input/frame bindings, unions witnesses deterministically, and retains contradictory outcomes. The inherited golden is 761 bytes [CITED], has no trailing newline or length prefix, and hashes to `4e4d3b0b2679041be017a73ffb043bec9674aecf368dc57392e3b03b5d316934`.

Live publication remains held until a pinned verifier, canonical `os-capsule` surface and writer authorization are injected. The immutable publication reservation precedes the external write; an existing or uncertain reservation permits only reconciliation against the same identity. Local receipt collection and timing are independent of publication delay.

Accounts preserve every obligation, distinguish fully accounted failure from success, count executed gate observations separately from accepted sends, retain failures while cleanup is unresolved, and keep throughput as an exact numerator plus nullable interval. Total cost includes retries once each; missing or conflicting usage remains null with reason `AUSENTE`.

No module manifest, checksum manifest, frozen schema, command, sealed tree, other harvest sibling package, or existing source package is part of this change.

## Test output observed

### Required gate — attempted, blocked before Go started

The VM reported 9 CPUs [CITED, VM] and affinity 0–8 [CITED, VM]. The user-authorized low-CPU substitution was therefore applied. Working directory was the local source mirror. The command below is the requested gate with only the permitted `taskset -c 0` substitution:

```sh
! grep -rnE 'docker (run|cp)|"run"' src/w8wave && ! grep -rn JournalCreate src/w8wave && ! grep -rn '"os/exec"' src/w8wave && taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/harvest/...
```

Exact observed output:

```text
env: ‘go’: No such file or directory
```

Observed shell exit code: **127 [CITED, VM]**. This is an environment command-launch result, not a W8 return code.

| Gate component | Observed result |
| --- | --- |
| Forbidden launch-pattern scan | PASS: no matches; the chained gate continued. |
| Forbidden journal-constructor scan | PASS: no matches; the chained gate continued. |
| Forbidden process-execution import scan | PASS: no matches; the chained gate continued. |
| Go package compilation | NOT RUN: Go executable absent. |
| Go unit tests | NOT RUN: Go executable absent. |
| Race detector | NOT RUN: Go executable absent. |
| Go formatter | NOT RUN: formatter executable absent. |

The integration tree had no pre-existing `src/w8wave` files. The local scan covered the entire newly added wave package surface. No toolchain installation, dependency download, networked test, runtime, display, model call or real external publisher was attempted.

### Each authored Go test

The table lists the 55 top-level tests [CITED from the source inventory] separately. Their table subcases were also NOT RUN; the Go test runner did not start or instantiate any subtest. Static source review is not a passing test result.

| Test | File | Outcome |
| --- | --- | --- |
| `TestFreezeExactInventoryAndDefensiveCopies` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineCompleteReceiptsRestoreEveryBoundary` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineUnsafeCandidatesNeverReachSubmitter` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineSeatRefusalIsDoubtAndNeverResubmits` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineUnknownPurgeHoldsCreditUntilMatchingResolution` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineOverproductionCannotOverflowOrExecute` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineNoInputLeavesInventoryVisible` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineDuplicateCandidateDoesNotInflateAttempts` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineRetriesStayLinkedAndWithinBudget` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineDedupStillCollectsEveryReceiptAndCost` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelinePublicationHoldsWithoutCompleteCapability` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineLostExternalAcknowledgmentOnlyReconciles` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelinePersistedIntentionIsQueryOnly` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineAccountNeverConfusesAccountedWithSuccessful` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineMissingUsageIsNullWithAUSENTE` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineDeadlineAndCancellationNeverAdmitWork` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineRejectsInvalidConfiguration` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestExitCodeNeverUsesLegacyOne` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineReturnedAccountCannotMutateLifecycle` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineConcurrentRunHasOneDispatch` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineNextWaveWaitsForActiveCleanup` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineInjectedCapabilityReleasesPublicationHold` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineHistoricBindingMismatchStaysQuarantined` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineCancellationDuringExtractionNeverDispatchesFollowingWork` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineGeneratorMutationCannotChangeFrozenDispatch` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineRecoveredFailureCannotBeErasedByLaterDoneReceipt` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineUnknownAttemptCannotResolveFromForgedReceiptAndCleanupAlone` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestPipelineUnresolvedFailureReceiptRemainsVisibleAfterLateSuccess` | `pipeline_test.go` | NOT RUN — Go unavailable |
| `TestReceiptCompleteSyntheticControl` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestReceiptExplainedFailureIsNotSuccess` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestCandidateRefusesUnsafeAdmission` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestCandidateMuseKeyCannotChangeAcrossWaves` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestReceiptMustFailFixtures` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestReceiptStrictDuplicateKeys` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestReceiptRejectsArchiveLinksAndBinaryText` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestReceiptValidationDoesNotMutateEvidence` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestReceiptSHA256AnswerMustMatchObservedSource` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestFailedReceiptWithoutExtractStillHonorsEvidenceBudget` | `receipt_test.go` | NOT RUN — Go unavailable |
| `TestC3GoldenIdentityPortBytes` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestIdentityRefusesMissingInputAndCanonicalDrift` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestExactWitnessUnionPreservesContradictionsAndProvenance` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestWitnessUnionIndependentOfDeliveryOrder` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestForcedIdentityCollisionUsesSeparateExactByteBuckets` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestChangedFrozenInputsNeverMerge` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestOrderedCanonicalFramesStayDistinct` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestMemorySinkDefensiveCopies` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestReceiptUnionKeepsFailuresCleanupAndUnknownCost` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestReceiptCostsAndAttemptBindingsAreNotFindingDedup` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestPublicationCapabilityHoldsUntilAllPrerequisites` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestPublicationReservationCrashIsQueryOnly` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestPublicationSnapshotMayPrecedeLaterWitnessUnion` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestPublicationRefusesForgedIdentityAndAcknowledgements` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestConcurrentWitnessUnionAndSinglePublicationReservation` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestCanceledSinkOperationsLeaveNoState` | `sink_test.go` | NOT RUN — Go unavailable |
| `TestRecoveredDoubtfulUsageEvidenceIsPreserved` | `usage_test.go` | NOT RUN — Go unavailable |

### Supplemental schema and fixture checks

A scratch-only Python reconstruction of the current Go fixture JSON was checked with the bound repository model (`SchemaSubset` and `validate_bundle`). Command: `python -B review/validate_receipt_fixture.py`, from the scratch root. Observed process exit code: 0 [CITED, VM]. Exact output:

```text
PASS synthetic receipt rc=0: frozen schema and cross-document bindings
PASS synthetic receipt rc=5: frozen schema and cross-document bindings
PASS flat artifact fixture: report.txt
LIMITATION Go compilation and Go test execution remain unavailable
```

The safe receipt and the gate-failure receipt each passed the frozen schema and cross-document model check. This does not execute Go and does not establish byte parity with Go tar serialization. The Go negative fixtures remain unexecuted.

Independent local Python checks also compared the golden fixture to the literal extracted from C3, checked canonical sorted compact UTF-8 JSON, checked the byte count and absence of a newline, and recomputed its SHA-256. Exact environment/fixture output:

```text
VM CPU count: 9
VM affinity: 0,1,2,3,4,5,6,7,8
Go executable: None
gofmt executable: None
PASS C3 fixture exact bytes, canonical JSON, SHA-256 and no newline
Authored top-level Go tests: 55
src/w8wave/harvest/pipeline_test.go: 28
src/w8wave/harvest/receipt_test.go: 10
src/w8wave/harvest/sink_test.go: 16
src/w8wave/harvest/usage_test.go: 1
```

Bound-source byte verification output:

```text
PASS all bound local bytes match the explicitly read Git blob SHAs
["0872d3ab9f1385e2bb1d14f3fa0f272aeead33ce77e6c21e0a65d7d380fe1a33", "func Run(ctx context.Context, c Config, i Item) (Result, error) {", "type Seat interface {", "func (l *LibroConsumo) EscribirDesenlace(txID, clave string, desenlace SrfDesenlace, rc SrfRCMotor, detalles any) (uint64, error) {", "\tDesenlaceEnDuda SrfDesenlace = \"EN_DUDA\"", "    \"receipt\": {"]
```

Non-test tooling observations retained: an initial supplemental fixture lookup under `src/testdata/workerbridge/codec.json` returned not found; the correct `testdata/workerbridge/codec.json` was then read at the explicit integration ref. A scratch `review` directory listing was initially run from the source-mirror directory and returned a path-not-found diagnostic; this did not affect source bytes, the gate, or the validation scripts at their absolute scratch paths.

## Limitations

- Go compilation, race behavior, test execution and formatter output are unverified. The conductor must run the required gate with its repository toolchain. Source review and Python fixture checks cannot substitute for that gate.
- The implementation is the requested orchestration core. The future supervisor and aggregator, live Muse seat connection, consumer verifier and writer capability are injected ports, not implemented adapters in this task.
- Host proof fields require a trusted adapter. The adapter must authenticate the host receipt, A4 probes, absolute grant freshness, actual repository branch-manifest evidence and cleanup. Guest-controlled flags cannot be used as those proofs.
- `MemorySink` is an in-memory reference adapter. A live adapter must durably preserve exact-byte observations and publication reservations, including the uncertain-write boundary. Reusing the same in-memory instance models that boundary only within its process.
- `WaveBarrier` is shared within the host process. On process restart, the host must reconstruct the active wave and its shared WAL/store state before allowing another wave to generate; this package does not introduce another durable lifecycle journal.
- Recovery requires the host generator to redeliver the same immutable attempt identities from its active wave, a consistent view of existing WAL records, and authenticated Extractor resolution. A changed historical identity cannot be silently reassigned.
- An empty or invalid local receipt remains missing evidence or held when host cleanup cannot be proved. No success is inferred from a completion marker or from accepted submission alone.
- A finding publication is immutable once reserved. Later witnesses remain in the local exact union and do not mutate or reissue the already reserved external publication.
- No production latency, throughput, model usage, monetary cost, live runtime safety, or real consumer acceptance was measured. Synthetic clocks and amounts are TARGET fixtures only.

## ABSENT

- Installed Go compiler and formatter: **AUSENTE** in this VM.
- Executed Go/race-test results, compiler diagnostics and formatter verification: **AUSENTE**.
- The external design document and fix log named by the task: **AUSENTE** from this repository; implementation follows the binding content restated in the explicit user task. Any upstream claim of passing embedded design gates is not an observation by this worker.
- Merged supervisor, aggregator and Muse-source package implementations at the observed integration baseline: **AUSENTE**; no such imports were added.
- Live consumer verifier/writer authorization, production durable Sink adapter, real host execution or publication evidence: **AUSENTE**.
- Real cost and timing measurements and orchestrator acceptance: **AUSENTE**. A PR is collection only.
