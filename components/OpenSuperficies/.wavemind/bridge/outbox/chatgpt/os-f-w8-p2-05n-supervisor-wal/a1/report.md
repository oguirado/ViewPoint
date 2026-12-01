# W8-P2-05 wave supervisor / WAL adapter — attempt a1

## Source evidence

- **CITED source:** GitHub connector `fetch` resolved `refs/heads/bridge/integration` to commit `b6bd02c49c855191f51507050054b35521207c1c`. All file reads below used `fetch_file(repository_full_name="oguirado/OpenSuperficies", ref="bridge/integration")` explicitly.
- **CITED discrepancy:** the task card and metadata name `d23b767191f458e2b2b822e9447bcef8f3b931c2` as their source commit; the actually resolved branch tip was `b6bd02c49c855191f51507050054b35521207c1c`. The branch was created from the *observed* tip, not the stale task-card pin.
- **CITED bound files read:** `src/orchestratorbook/wal/desenlace.go`, `src/orchestratorbook/wal/wal.go`, `src/orchestratorbook/wal/recuperacion.go`, `src/orchestratorbook/wal/wal_test.go`, `src/w8muse/protocol.go`, `src/w8muse/README.md`, `src/w8builder/journal.go`, `docs/design/W8_WORKER_BANK.md`; also `go.mod` and `src/kernelbook/flock/flock.go` for dependency inspection. No source was read from the default branch.
- **CITED tool capabilities verified:** explicit-ref `fetch_file`, `create_branch` with a commit SHA, branch-bound `create_file`/`update_file`, and `create_pull_request` are exposed by the active GitHub connector.
- **CITED prompt provenance:** `PROMPT-ID os-f-w8-p2-05n-supervisor-wal a1 a1e9e2994266b7dd`, supplied as the current task attachment.

## Evidence answers

- **E0 (request_index 0)** SHA-256 of the exact UTF-8 bytes of `src/orchestratorbook/wal/desenlace.go` at `bridge/integration`: `ea81e87ba381feb53df5d7749b71e7a12f4825154a5a824f4ab1600255fc9829`. Calculated on the connector-returned complete source; the SHA-256 routine was independently checked against the `abc` test vector.
- **E1 (request_index 1)** line 77: `func DesenlaceDeRC(rc SrfRCMotor) SrfDesenlace {`
- **E2 (request_index 2)** line 263: `func (l *LibroConsumo) EscribirDesenlace(txID, clave string, desenlace SrfDesenlace, rc SrfRCMotor, detalles any) (uint64, error) {`
- **E3 (request_index 3)** line 222: `| 6 | Indeterminate. Quarantine. |`
- **E4 (request_index 4)** line 31: `func JournalCreate(ctx context.Context, r Runner, j CapsuleJournal, argv []string, in io.Reader, out io.Writer) error {`

## Changes

- `src/orchestratorbook/wal/w8_desenlace.go`: new pure W8 return-code adapter; `CONFIRMADO` requires the same attempt ID, a true execution-start flag, and all four host-validated evidence booleans. W8 codes never use the distinct motor return-code mapper.
- `src/w8wave/supervisor/types.go`: bound workload and attempt identities, injected seat-only Submit/Wait/Collect protocol, infrastructure classification, operator requeue request, result and restart-policy types.
- `src/w8wave/supervisor/ledger.go`: hash-bound durable chain keyed by task, commit, gate argv and environment manifest digests; fsynced WAL intent/outcome before dispatch and after receipt; deterministic attempt IDs; fail-closed open-intent replay, auditable operator requeue, persisted restart intensity and halt markers. Cap: **TARGET 3 total attempts** per chain, including the original; renewing a lease never resets the cap.
- `src/w8wave/supervisor/supervisor.go`: OTP-like wave/attempt supervision; one-for-one isolation of independent workloads; rest-for-one recovery for the read-only wait/collect children; seat-down refusal gives rc 6 / EN_DUDA with no automatic retry; only a classified, clean infrastructure refusal can mint another distinct attempt. A restart intensity breach stops the parent wave.
- `src/w8wave/supervisor/bodies.go`: injected aggregator acknowledgement check, strict attempt-bound SHA-256 references, content verification, symlink rejection and deletion only from `run_dir/bodies`. Unacknowledged or mismatched files survive.
- `src/w8wave/supervisor/supervisor_test.go`: positive and must-fail fixtures for return-code aliases, seat-down holds, infrastructure retries, poison classifications, restart/replay cap, operator requeue, read-stage restarts, parent escalation, concurrent supervisors, prohibited side effects and recycled identity.
- `src/w8wave/supervisor/bodies_test.go`: tests acknowledged-only reaping, unacknowledged retention, tamper, symlink and recycled identity refusal, and acknowledgement error propagation.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-p2-05n-supervisor-wal/a1/report.md`: this observed evidence and test report.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-p2-05n-supervisor-wal/a1/result.json`: canonical task identity and evidence answers, with all artifact SHA-256 fields null as directed.

## Test output observed

**VM partial harness, not host MEASURED:** the local VM exposed **5 CPUs (VM)**, Go **1.23.2 (VM)** and no checked-out repository. The actual `go.mod` requires **Go 1.26.0 (CITED)**. Therefore a scratch copy of the new Go package was compiled using a temporary stdlib-only WAL shim; this exercises supervisor and adapter logic but does **not** constitute the full repository gate. The command used the permitted low-CPU substitution `taskset -c 0`, with `OS_CU_TEST` unset, `-race -p 5 -count=1`. Source grep negatives all passed in the VM scratch copy.

Individual observed test verdicts (**VM partial harness**, not certified GitHub branch CI):
- `TestReapBodiesOnlyAfterAggregatorAcknowledgement`: PASS
- `TestReapRejectsRecycledIdentityAndDigestTampering`: PASS
- `TestReapRefusesSymlinkedBodies`: PASS
- `TestReapAbstainsOnAckError`: PASS
- `TestAdapterFullRCTable` (before/after dispatch, missing evidence, unknown and forbidden codes): PASS
- `TestWaveHoldsWhenSeatDown`: PASS
- `TestCleanInfrastructureRetryThenSuccessAndReplay`: PASS
- `TestRetryPoisonClassesNeverRepeat`: PASS
- `TestAttemptCounterPersistsAcrossSupervisorAndLease`: PASS
- `TestOpenIntentionReplayAbstainsAndIsIdempotent`: PASS
- `TestOperatorRequeueIsAuditableAndIdempotent`: PASS
- `TestRecycledSeatIdentityCannotConfirm`: PASS
- `TestRestForOneWithinAttempt` (wait and collect): PASS
- `TestRestartIntensityStopsParentWave`: PASS
- `TestConcurrentSupervisorsShareWALLock`: PASS
- `TestForbiddenSurfaceMutationFixtures`: PASS
- `TestWALRecycledAttemptIdentityIsPoison`: PASS
- `TestInfrastructureRequiresVerifiedCleanupAndNoExecution`: PASS
- `TestMissingSuccessEvidenceIsNotConfirmation`: PASS

The observed VM scratch suite ended with `ok opensuperficies.local/srf/src/w8wave/supervisor`; the shim WAL package itself reported `[no test files]`. GitHub production source blob SHAs for the new adapter and four production supervisor files matched the tested VM drafts. The published tests were reviewed from the branch; no assertion is made that GitHub Actions or the real WAL package has been exercised here.

## Limitations

- **AUSENTE:** execution of the exact official `go test -race` gate against the checked-out `bridge/integration` repository using Go 1.26.0; the local VM has neither the toolchain nor the complete source/dependencies. The real `wal_test.go` suite and actual flock implementation have not been executed locally.
- **AUSENTE:** live B3 seat or aggregator integration, capsule lifecycle operations, janitor actions, wall-clock host measurements, and host acceptance-gate verdict. All protocol interactions in the VM harness used injected fake seats/acknowledgers.
- The body reaper checks the digest, file type and filesystem identity immediately before removal; as a stdlib-only implementation it does not provide an atomic directory-FD unlink fence against a malicious process concurrently replacing a path. The authoritative aggregator acknowledgement remains a trusted injected dependency.
- WAL audit records use existing types, with no schema change, and are intended to share `LibroConsumo` only under its exclusive-process file lock. This work deliberately does not instantiate a second capsule creator, janitor or independent TTL service.
- A PR is a collection vehicle only. No merge or acceptance is claimed.

## ABSENT

- Full-host acceptance: AUSENTE.
- Live seat availability, real gates, extraction/purge/probe receipts and aggregator acknowledgements: AUSENTE.
- W8 measured throughput, latency, cost, complete cross-process stress data and external phase-2 design file: AUSENTE.
