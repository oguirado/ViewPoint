# W8-P2-02a — arrendador TOCTOU repair (a1)

## Source evidence

- **[CITED]** Repository: `oguirado/OpenSuperficies`; source reference: `bridge/integration`.
- **[CITED]** Explicitly resolved `bridge/integration` in this connector session to commit `b6bd02c49c855191f51507050054b35521207c1c`. Read both task card and metadata at this ref first, then all bound files using `mcp__GitHub__fetch_file(ref="bridge/integration")`: `src/orchestratorbook/arrendador/arrendador.go`, `arrendador_test.go`, `sin_epoca_mutante.go`, `src/orchestratorbook/wal/wal.go`, `src/w8seat/seat.go`, and `docs/design/W8_WORKER_BANK.md`.
- **[CITED]** The task card/metadata include an earlier `observed_source_commit`, `5e245405c292df8bfdfe35097f5c6a97a7c07b8a`; the live ref resolved above is the actual source head used for the task branch and evidence.
- **[CITED]** Defect verified at the source: `Escribir` independently released the lessor lock after token authentication and lease validation, permitting `RevocarCapsula` between checks and the WAL/storage commit. `RevocarCapsula` changed memory before reporting journal failure.
- **[CITED]** After writing, both changed code files were read back with explicit ref `bridge/os-f-w8-p2-02a-arrendador-toctou/a1`. The original exported signatures of `Conceder`, `Validar`, `RevocarCapsula`, `AutenticarToken`, `NuevoSrfArrendador`, `NuevaBarreraAlmacenamiento` and the `LeaseSession` structure were compared against source and found byte-identical.

## Evidence answers

- **E0 [CITED]**, SHA-256 of original `arrendador.go` bytes at `bridge/integration`: `b73ea00b0045716f099f726a193a6514b7b24b710adad01d2aaf9f319f323a05`. Computed from the explicit-ref connector file content using a SHA-256 implementation validated against the standard `abc` test vector.
- **E1 [CITED]**, exact source line 541 (including its leading tab; no terminator):

```go
	if !b.arrendador.AutenticarToken(l.Capsula, l.Destino, l.Epoca, l.Token) {
```

- **E2 [CITED]**, exact source line 277:

```go
func (a *SrfArrendador) RevocarCapsula(capsula string) error {
```

- **E3 [CITED]**, exact source line 95 of `src/w8seat/seat.go` (including its leading tab; no terminator):

```go
	lessor, e := arrendador.NuevoSrfArrendador(nil, book)
```

## Changes

- `src/orchestratorbook/arrendador/arrendador.go`: Added `BarreraAlmacenamiento.EjecutarConArriendo(LeaseSession, func() error) error`, holding `b.mu` then `a.mu` through token authentication, lease validation, the local WAL append and storage commit. `Escribir` now commits through this same critical section, using lock-held lessor validation helpers and preserving the `mutante_sin_epoca` switch. No transport or seat I/O was introduced into the locked scope.
- `src/orchestratorbook/arrendador/arrendador.go`: After an unsuccessful revoke WAL append or sync, leave memory and token invalidation untouched; latch degraded, refuse `Conceder` with `ErrSrfArrendadorDegradado`, expose `Degradado`, and recover only via `ComprobarSaludWAL` after pending revocations are journalled and synced. Rebinding WAL does not replay old grants over degraded memory and does not implicitly clear degraded.
- `src/orchestratorbook/arrendador/toctou_test.go`: Added `TestRevokeWriteRace` with held-commit interleaving and repeated concurrent real writes/revocations, checking WAL commit order; `TestRevokeWALFailStaysRevoked` with failed append, revoked token and epoch, degraded grant refusal, explicit health recovery and positive WAL replay; compile-time exported-signature/struct compatibility fixtures.
- `src/orchestratorbook/arrendador/toctou_test.go`: Follow-up fixture correction rebinds the storage boundary to the reopened WAL, as well as the lessor, before the recovery positive control.
- This `report.md` and the companion `result.json` are the only outbox deliverables. No excluded paths, mod files, build tags or protocol/schema files were edited.

## Test output observed

**[TARGET]** Gate from task card: `taskset -c 10-14 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/orchestratorbook/arrendador/... ./src/w8seat/...`.

**[VM observation]** Available CPU count: 5; affinity set: `0-4`. The task's fewer-than-15-CPUs fallback was used, with the identical Go command and `taskset -c 0`:

```text
$ taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/orchestratorbook/arrendador/... ./src/w8seat/...
pattern ./src/orchestratorbook/arrendador/...: directory prefix src/orchestratorbook/arrendador does not contain main module or its selected dependencies
pattern ./src/w8seat/...: directory prefix src/w8seat does not contain main module or its selected dependencies
GO_GATE_RAW_STATUS=1
```

**[VM observation]** The command was attempted from the available sandbox `/mnt/data`, which contains the uploaded task prompt, not a checked-out OpenSuperficies Go module (`GOMOD=/dev/null`). The Go tool's raw exit code was 1 (execution/setup failure); the shell wrapper returned W8-compliant exit code 3. This is **not** a passing or a failing test result: the tests did not execute.

Separate outcome ledger:

- `TestRevokeWriteRace/commit_critical_section`: **AUSENTE — not executed (setup prerequisite)**.
- `TestRevokeWriteRace/wal_commit_order`: **AUSENTE — not executed (setup prerequisite)**.
- `TestRevokeWALFailStaysRevoked`: **AUSENTE — not executed (setup prerequisite)**.
- Exported API compile-time fixtures: **AUSENTE — no Go compilation in this sandbox**. Explicit-ref source-signature comparison passed as a static readback check.
- Existing `src/orchestratorbook/arrendador/...` tests (including WAL replay and `mutante_sin_epoca`): **AUSENTE — not executed**.
- `src/w8seat/...` tests and integration compile gate: **AUSENTE — not executed**.
- **[CITED]** Repository content and both committed Go files were verified by readback at the task branch; GitHub accepted the file writes, but that does not establish build or test success.

## Limitations

- The only available Go execution environment does not contain a repository checkout and cannot run the requested package paths. No docker, sudo, network fetch, frames, binary fixtures or prohibited repository edits were used.
- The gate remains for the orchestrator/host to run; this PR is a collection proposal, not acceptance. No assertion of race-freedom or passed tests is made without a completed gate.
- The source ref advanced from the commit recorded in the task metadata; actual source evidence and branch base use the explicitly resolved current commit stated above.

## ABSENT

- Executed race test results, executed negative/positive fixture results, and a verified complete Go build: **AUSENTE**.
- Benchmark/runtime timings and performance claims: **AUSENTE**.
