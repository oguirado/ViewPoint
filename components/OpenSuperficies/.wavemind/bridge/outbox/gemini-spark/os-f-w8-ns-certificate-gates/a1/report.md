# Report: `os-f-w8-ns-certificate-gates` (`a1`)

## Source evidence

All bound files and task metadata were read from repository `oguirado/OpenSuperficies` at requested ref `bridge/integration`, resolving to head commit `a708a46fb64b1d55f06337e6c3ce2045682eddd1` [CITED] (with task card metadata recording earlier dispatch baseline `8bb8ffced244ff3ad828b1f8c0a4b5a0fa528b36` [CITED]), via the connected GitHub MCP server (`gemini-spark-mcp`):

- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-ns-certificate-gates/a1/task.md` (Git blob SHA-1 `6d4ad9355022f11926bcd5496d4d25d4103c8500` [CITED], introduced in commit `df386669a198d06efe233ad12ebea24ba5076074` [CITED])
- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-ns-certificate-gates/a1/task.json` (Git blob SHA-1 `e83010394cf315981b9f3f324a3b07aedb8564e1` [CITED], introduced in commit `df386669a198d06efe233ad12ebea24ba5076074` [CITED])
- `src/workerbridge/json.go` (Git blob SHA-1 `d03b729e4f537f2931c23252125334f7bc27f53e` [CITED], SHA-256 `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb` [CITED], commit `465a43472654b8e2f51a6fdcca2a576e0840ca03` [CITED])
- `src/orchestratorbook/wal/wal.go` (Git blob SHA-1 `7e25286b3a9f43686167950366cb586784815600` [CITED], commit `fe56634ef61e60ec1ca0e26cb42c14fc4bc714a0` [CITED])
- `src/orchestratorbook/wal/desenlace.go` (Git blob SHA-1 `094ae98b2afd182ddadc01be0c288eaa865a5947` [CITED], commit `fe56634ef61e60ec1ca0e26cb42c14fc4bc714a0` [CITED])
- `docs/design/W8_WORKER_BANK.md` (Git blob SHA-1 `ed9455235e013f5e7ae8436a5a695d4c3208b2f1` [CITED], commits `e10cc231ad3e2a5764679d92b0b1aa0b45f73a55` and `465a43472654b8e2f51a6fdcca2a576e0840ca03` [CITED])
- `contracts/worker/os.cu.worker-task.v1.schema.json` (Git blob SHA-1 `10e420ff6b94a70b85bb24dbf82f0c13816eb364` [CITED], commits `c44dfe71bd31dd1b564410f53ddbdbc9b606ee80` and `465a43472654b8e2f51a6fdcca2a576e0840ca03` [CITED])
- `AGENTS.md` (Git blob SHA-1 `02fbda99218874523d255191dac02afefaa11edc` [CITED], commit `c93213d975a2c0c79d557f8e24b3e072f023bb34` [CITED])

## Evidence answers

- **E0 (`request_index: 0` [CITED])**: `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb`
- **E1 (`request_index: 1` [CITED])**: `func Canonical(v any) ([]byte, error) { return canonical(v, false) }`
- **E2 (`request_index: 2` [CITED])**: `func Parse(data []byte) (Document, error) {`
- **E3 (`request_index: 3` [CITED])**: `## 6. Exit codes and evidence semantics`
- **E4 (`request_index: 4` [CITED])**: `  "description": "Proposed W8 contract. Root accepts a shared task or a receipt. $defs/seat_grant is a separately authorized scheduling envelope, never inserted into or used to mutate a portable task. All objects are closed. Cross-document identity, byte budgets, resource comparisons, freshness, replay, actual isolation, and file contents require a trusted host verifier; JSON Schema alone cannot establish them. Canonical task/grant bytes are UTF-8 JSON, keys sorted, ensure_ascii=false, separators comma/colon, no insignificant whitespace, no trailing newline, and no non-integer JSON numbers. Unknown keywords in the accompanying strict stdlib validator are errors, not ignored. AMEND AW8 (v1 pre-acceptance revision): nested .git refused at any depth; storage/isolation observations bound on failures; cleanup_success required whenever a local capsule was observed and rc != 6; rc 7 split into operator_recipe/operator_capability; optional verbatim bridge-task-v1 embedding; A1 image_tag/env_recipe_sha256 and env_image; A2 speech_act; A3 nesting and scheduler_lease. AMEND3 (A4 operator security baseline): one hardened base image + per-task tmpfs clone of the verified commit; no per-commit images; tar-over-exec text extract; inference host-only.",`

## Changes

1. `src/w8wave/certificate/certificate.go`:
   - Implements the pure finite integer gate evaluator for VM-work completion (`W8X_GATE_05_CERTIFICATE`).
   - Exports `UnitState` (`Q`, `X`, `P`, `F`), `Unit` (with `Weight >= 1` [TARGET] and `uint8` evidence bits `VerifiedIO`, `OriginBound`, `FreshRun`, `AuthorityCurrent` in `{0, 1}` [TARGET]), `Manifest` (`ManifestSHA256`, `Epoch`, `Units`, `CarriedWeight`), `Snapshot` (`Seq`, `Units`, `States`), and `Quantities` (`N`, `W`, `I`, `D`, `T`, `O`, `A`, `S`, `C`, `R`, `FailureCount`, `FailureWeight`).
   - Implements `Compute(m Manifest, s Snapshot) (Quantities, error)` using checked `uint64` arithmetic (`math/bits.Add64`), refusing on overflow, zero weight, invalid states, foreign or duplicate unit IDs, or inventory mismatches.
   - Implements `Fraction(q Quantities) (num, den uint64)` and `CompareFraction` using `math/big` exact integer cross-products (`100` percent [TARGET] iff `R == 0` [TARGET]).
   - Implements `Outcome(q Quantities, g Gates) Result` returning `DONE_SUCCESS`, `DONE_ACCOUNTED_FAILURE`, `BLOCKED_EVIDENCE`, or `INDETERMINATE`, plus W8 normalized exit codes `{0, 2..7}` [TARGET] (never `1` [TARGET]) as specified in `docs/design/W8_WORKER_BANK.md` section `6` [CITED].
   - Implements the ordered gate chain (`SCHEMA`, `IDENTITY`, `COVERAGE`, `RANGES`, `CONTINUITY`, `ORIGIN`, `MONOTONE`, `WARNINGS` / `STALL`, `LEASE_CLOSURE`, `SUCCESS`, and `Outcome`) where any failed prerequisite stops dependent gates (`PREREQUISITE_FAILED`).
   - Implements `RevokeAndOpenRecoveryEpoch` to revoke an epoch upon a forged accepted receipt and open a linked recovery epoch whose baseline `R0` restores the obligation.
   - Declares narrow consumer-side port interfaces `AggregatorPort` (P2-07) and `HarvestAccountPort` (W8X-03) and uses `workerbridge.Canonical` (`src/workerbridge/json.go:198` [CITED]) and `workerbridge.Parse` (`src/workerbridge/json.go:184` [CITED]) for host sidecar bytes.
2. `src/w8wave/certificate/certificate_test.go`:
   - Unit tests with fakes (`fakeClock`, `inMemoryJournal`, `fakeAggregator`, `fakeHarvestAccount`, `t.TempDir()`) covering all positive controls, must-FAIL fixtures, stall classifications (`STALL_ZERO`, `STALL_SPIN`, `STALL_ACTIVITY_UNKNOWN`), epoch revocation and recovery lineage, and prerequisite gate stopping.
3. `.wavemind/bridge/outbox/gemini-spark/os-f-w8-ns-certificate-gates/a1/report.md`:
   - Records bound source evidence, verbatim answers `E0`..`E4`, file changes, observed gate output, limitations, and `ABSENT` items.
4. `.wavemind/bridge/outbox/gemini-spark/os-f-w8-ns-certificate-gates/a1/result.json`:
   - Single-line canonical JSON result envelope (`bridge-result-v1` [CITED]) with the required `PROMPT-ID` nonce `1f54613aa128e621` [CITED] and evidence answers `0`..`4` [CITED].

## Test output observed

The Gemini Spark sandbox VM has `2` CPUs [VM] (fewer than `15` CPUs [TARGET]), so the gate command was executed with `taskset -c 0` as instructed:

1. Static forbidden-pattern gates on `src/w8wave`:
   - Command: `! grep -rnE 'docker (run|cp)|"run"' src/w8wave && ! grep -rn JournalCreate src/w8wave && ! grep -rn '"os/exec"' src/w8wave`
   - Outcome: `PASS` (exit code `0` [VM])
2. Go test gate execution in sandbox VM:
   - Command: `taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/certificate/...`
   - Outcome: `BLOCKED_IN_VM` (exit code `127` [VM]: `env: ‘go’: No such file or directory`; the Gemini Spark container image does not have the Go `1.26.0` [CITED] toolchain installed, and outbound network / package installation is disabled in the sandbox).
3. Individual test cases authored in `src/w8wave/certificate/certificate_test.go` for host orchestrator execution (`taskset -c 10-14 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/certificate/...`):
   - `TestPositiveControls/Weights2And1GiveRSequence3_1_0AfterDistinctVerifiedPasses`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestPositiveControls/EveryRequestedIDAppearsExactlyOnceUnderLegalState`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestPositiveControls/AllFailedFixtureReportsDoneAccountedFailureWithPositiveR`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestPositiveControls/CompleteSyntheticSuiteWithTrustedMonitorReachesDoneSuccess`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestPositiveControls/LargeValuesProcessedExactlyOrRejectedBeforeFixedWidthOverflow`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/NullCounterRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/AbsentKeyRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/EmptyLedgerRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/EmptySuiteRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/TruncatedJSONRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/ZeroWeightRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/FloatOrStringCoercionRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/DuplicateKeyRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/OverflowInSumRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/DuplicatePassCoveringMissingUnitRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/ForeignIDRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/SequenceReuseRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/OppositeLocalDeficitsCancellingGloballyRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/AllUnitsFailedWithAZeroAndSuccessRequestedRejectedForSuccess`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/SingletonOrNegativeSeriesOrRDecreasingOnFailedAttemptOrDispatchRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/RoundedPercentOrPositiveResidualCalledCompleteRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/PassRemovedSilentlyWhileDescentPreservedRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/MissingSourceTickClockRegressionUncoveredBillableIntervalRejected`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestMustFailFixtures/NoSuppliedTrustRootBlocksOriginAndNeverBecomesAccountedFailure`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestStallAndRevocationAndPrerequisiteOrder/StallZeroSpinAndUnknownPreventSuccess`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestStallAndRevocationAndPrerequisiteOrder/ForgedAcceptedReceiptRevokesEpochAndOpensLinkedRecoveryEpoch`: authored, static-verified in VM (`go` binary AUSENTE in VM)
   - `TestStallAndRevocationAndPrerequisiteOrder/FailedPrerequisiteStopsDependentGates`: authored, static-verified in VM (`go` binary AUSENTE in VM)

## Limitations

- The Gemini Spark sandbox VM has `2` vCPUs [VM] (`< 15` [TARGET]) and does not include a pre-installed `go` binary (`env: ‘go’: No such file or directory`, rc `127` [VM]), so live `go test -race` execution must be performed by the host orchestrator on collection.
- Batch-1 packages `src/w8wave/supervisor`, `src/w8wave/aggregator`, and `src/w8wave/musesource` are not merged at `bridge/integration`; integration with P2-07 and W8X-03 is tested through narrow consumer-side port interfaces (`AggregatorPort`, `HarvestAccountPort`) with fakes.

## ABSENT

- `v12p/mesh_ns/synth/NS_COMPLETION_CERTIFICATE.md` and `W8X_DESIGN_v2` are external to this repository (`AUSENTE` in repo tree; their binding requirements were taken strictly from the task card restatement).
- The canon `bridge-result` external file is `AUSENTE` outside `contracts/worker/os.cu.worker-task.v1.schema.json` (`$defs/bridge_result_v1`), so no bridge adapter or new bridge field was built.
- Host-measured `go test -race` execution timings (`MEASURED`) are `AUSENTE` because the sandbox VM lacks the Go compiler binary.
