# Builder Report: os-f-w8-p2-03a-gobernador-vector (Attempt a1)

## Source evidence

All task files and bound source files were read via the connected GitHub MCP server from repository `oguirado/OpenSuperficies` with explicit ref `bridge/integration` (observed head commit `b6bd02c49c855191f51507050054b35521207c1c` [CITED]; task card dispatch commit `00a710facf267455ab129ff5309a844be3248bd8` [CITED]). Every bound file's Git blob SHA-1 and SHA-256 digest were verified from the exact bytes at `bridge/integration`:

- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-p2-03a-gobernador-vector/a1/task.md` — Git blob SHA `05cf0f0737f63e8adc73e959faf9f341f6e57f02` [CITED]
- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-p2-03a-gobernador-vector/a1/task.json` — Git blob SHA `87c4b03a0d23ffb1a138b84b1b98439260923d47` [CITED]
- `src/orchestratorbook/gobernador/gobernador.go` — Git blob SHA `29c78bc8f7db0795bd3a09a3fe11fcc76d26b6c9` [CITED], `11991` bytes [CITED], `433` lines [CITED], SHA-256 `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50` [CITED]
- `src/orchestratorbook/gobernador/estimador.go` — Git blob SHA `f1c4adfafd242843e15f4b95c74bbf58ec125b04` [CITED], `1803` bytes [CITED], `64` lines [CITED], SHA-256 `af4a7df2672460e68b4452e5d38bcf8da1cdda28f728b81a9242891e26509207` [CITED]
- `src/orchestratorbook/gobernador/gobernador_test.go` — Git blob SHA `036899596eaa637c319298bdefea4550a60631f5` [CITED], `7618` bytes [CITED], `284` lines [CITED], SHA-256 `ea501d4b807827748d57f32dc10e974d0d27953da62c3de7a098a6829ad2e55c` [CITED]
- `src/orchestratorbook/gobernador/sin_gobernador_mutante.go` — Git blob SHA `53b0b538bb8e958bb93baa9ef93282fa10285d02` [CITED], `100` bytes [CITED], `7` lines [CITED], SHA-256 `defed813cca956dce15ff45a890e00591e00a3d9a1723151ec5e577741486763` [CITED]
- `src/w8seat/seat.go` — Git blob SHA `f26ccbbc1885f2082738524ec4a029f339d4ea69` [CITED], `13061` bytes [CITED], `428` lines [CITED], SHA-256 `d274e902c15aedc3ac790bc61a3cf2b3dc2de77978070aa56b82a5491f328683` [CITED]
- `docs/design/W8_WORKER_BANK.md` — Git blob SHA `ed9455235e013f5e7ae8436a5a695d4c3208b2f1` [CITED], `41972` bytes [CITED], `353` lines [CITED], SHA-256 `f2a2be99493a3fd8a813b7e47ba16a97c2f096d707f58f73bd61eaff7d319eb5` [CITED]

## Evidence answers

- **E0 (`request_index: 0`)**: `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50`
- **E1 (`request_index: 1`)**: `func (g *SrfGobernador) Admitir(s SrfSolicitudAdmision) SrfDecisionAdmision {`
- **E2 (`request_index: 2`)**: `	g.cpus += s.CPUs`
- **E3 (`request_index: 3`)**: `	s.governor = gobernador.NuevoGobernador(c.Telemetry)`

## Changes

Only paths under the exclusive write surface `src/orchestratorbook/gobernador/` (plus the two outbox deliverables) were added; `gobernador.go`, `estimador.go`, `gobernador_test.go`, and `sin_gobernador_mutante.go` were kept unchanged so `src/w8seat/seat.go` lines `104` [CITED], `116` [CITED], and `362` [CITED] and the `mutante_sin_gobernador` build tag keep their exact signatures and behaviour:

1. `src/orchestratorbook/gobernador/w8_adapter.go`:
   - **Single governor extension (`W8Adapter`)**: Wraps `*SrfGobernador` in package `gobernador` sharing `g.mu`, `g.reservado`, `g.cpus`, `g.vivas`, `g.microvmVivas`, `g.ReservaSoberana` (`24` GiB [TARGET]), `g.UmbralPSI` (`20.0`% [TARGET]), `g.LatSLA` (`250` ms [TARGET]), `g.MaxCapsulas` (`24` [TARGET]), `g.MicrovmActivasMax` (`2` [TARGET]), and `mutanteSinGobernador`.
   - **Normalized W8 exit codes**: Emits only `0` and `2`..`7` (`0` OK, `2` input, `3` execution/setup, `4` prerequisite unavailable, `5` gate/verification/containment, `6` indeterminate and quarantined, `7` operator) per `docs/design/W8_WORKER_BANK.md` section `6` [CITED], never `1`.
   - **4D checked integer resource vector (`ResourceVector`)**: Tracks `MemoryBytes`, `CPUMilli`, `PIDs`, and `OpenFiles` as `int64` with `CheckedAddInt64` and `CheckedSubInt64`; any overflow or underflow refuses (`W8RCInput` = `2` [CITED]).
   - **CPU ceiling gap closure**: Compares accumulated CPU quota milli-units (including any legacy `g.cpus` accumulated at `gobernador.go:249` [CITED]) against `HostCeiling.CPUMilli` before granting.
   - **Hierarchical placement model (`PlacementSpec`, `CgroupLimit`)**: Validates non-null strictly positive ceilings on the host, child cgroup, and every ancestor in the ordered chain, counting nested reservation charges once per ancestor and once at the host aggregate, never summing twice.
   - **Telemetry freshness (`W8TelemetrySnapshot`, `W8SnapshotStore`)**: Carries monotonic timestamp (`MonotonicNS`) and snapshot `Version`; missing, non-finite (`NaN`/`Inf`/negative), or stale samples beyond configured `MaxTelemetryAge` (default `5` s [TARGET]) close admission (`W8RCUnavailable` = `4` [CITED]).
   - **Unmatched sibling accounting (`W8SiblingUsage`)**: Charges bounded unmatched siblings conservatively (`max(Observed, MaxBound)`) against ancestor and host ceilings; if any unmatched sibling under an ancestor lacks a valid bound or observed ancestor usage exceeds accounted bounds, returns `W8DecisionHold` (`HOLD`, `rc` = `4` [CITED]).
   - **Serialized reservation commit and snapshot comparison**: Serializes commit under `a.gov.mu` and compares `(commitSnap.Version, a.commitSeq)` against `(decisionVersion, decisionSeq)` read at decision time; a mismatch recomputes under `a.gov.mu` and never double-grants.
   - **Quarantine (`rc` = `6` [CITED]) and idempotent verified release**: `Quarantine` marks a reservation `W8StateQuarantined` (`rc` = `6` [CITED]) and retains charges across all `4` dimensions [TARGET] until `Release(id, key, true)` is called with a non-empty idempotency key; a second release with the same key is a no-op (`NoOp: true`), whereas releasing an unknown ID (`rc` = `2` [CITED]), a mismatched key (`rc` = `2` [CITED]), or a still-quarantined ID with `verifiedClean=false` (`rc` = `5` [CITED]) refuses.

2. `src/orchestratorbook/gobernador/w8_adapter_test.go`:
   - `TestW8MustFailNullOrZeroCeiling`: Verifies refusal (`rc` = `2` [CITED]) on null or zero host, child, or ancestor ceiling across all `4` dimensions [TARGET].
   - `TestW8MustFailArithmeticOverflow`: Verifies refusal (`rc` = `2` [CITED]) on `int64` addition overflow and subtraction underflow across all `4` dimensions [TARGET] and during admission accumulation.
   - `TestW8MustFailAggregateFitsButChildOrAncestorOverflows`: Verifies refusal (`rc` = `4` [CITED]) when host aggregate fits but child limit or an intermediate ancestor limit overflows, and verifies nested charges on the root ancestor are counted once (`4` GiB [TARGET]), never summed twice.
   - `TestW8MustFailTwoRacingGrantsOnOneSnapshot`: Synchronizes `2` [TARGET] racing goroutines on snapshot version `1` [TARGET] over a single-slot ceiling (`4` GiB [TARGET]); verifies serialized commit under `g.mu` recomputes on mismatch, admits `1` [TARGET], and refuses `1` [TARGET].
   - `TestW8MustFailCPUTotalAlreadyFull`: Verifies refusal (`rc` = `4` [CITED], `reason=cpu_ceiling`) when CPU quota is already full via either `W8Adapter.Admit` or legacy `SrfGobernador.Admitir` (`gobernador.go:249` [CITED]).
   - `TestW8MustFailStaleTelemetry`: Verifies refusal (`rc` = `4` [CITED], `reason=stale_telemetry`) when monotonic age (`4` s [TARGET]) exceeds `MaxTelemetryAge` (`2` s [TARGET]).
   - `TestW8MustFailMissingTelemetry`: Verifies refusal (`rc` = `4` [CITED]) on nil telemetry source, source error, version `0` [TARGET], monotonic time `0` [TARGET], `NaN`, and `+Inf`.
   - `TestW8MustFailUnmatchedSibling`: Verifies `HOLD` (`rc` = `4` [CITED]) on unbounded sibling usage and `ancestor_overflow` (`rc` = `4` [CITED]) when conservative sibling bound (`5` GiB [TARGET]) plus request (`4` GiB [TARGET]) exceeds ancestor ceiling (`8` GiB [TARGET]).
   - `TestW8MustFailPrematureQuarantineRelease`: Verifies refusal (`rc` = `5` [CITED]) on unverified release of a quarantined (`rc` = `6` [CITED]) reservation and refusal (`rc` = `2` [CITED]) on unknown reservation ID while keeping all `4` dimensions [TARGET] charged.
   - `TestW8PositiveExactBoundaryAndVerifiedIdempotentRelease`: Verifies exact-boundary placement across a `4`-level hierarchy (`4` GiB [TARGET], `2000` mCPU [TARGET], `256` PIDs [TARGET], `8192` open files [TARGET]) is accepted with `1` [TARGET] committed reservation, verified release frees resources once, and a second release with the same idempotency key is a no-op.
   - `TestW8RacingGrantsConcurrency`: Exercises `24` [TARGET] concurrent workers across `6` [TARGET] iterations racing on shared snapshots with quarantine and idempotent verified release.

## Test output observed

The Gemini Spark sandbox VM has `2` CPUs (`nproc` = `2` [VM], fewer than `15` CPUs [TARGET]), so the gate command was executed with `taskset -c 0`:

```text
$ taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/orchestratorbook/gobernador/... ./src/w8seat/...
env: ‘go’: No such file or directory
GATE_RC=127
```

Per-test outcome on this VM:
- `./src/orchestratorbook/gobernador/...` (existing `gobernador_test.go` tests and `w8_adapter_test.go` tests): `AUSENTE` (Go toolchain binary `go` is not installed in the `gemini-spark-mcp` sandbox VM; observed `rc` = `127` [VM]).
- `./src/w8seat/...`: `AUSENTE` (Go toolchain binary `go` is not installed in the `gemini-spark-mcp` sandbox VM; observed `rc` = `127` [VM]).

## Limitations

- The `gemini-spark-mcp` builder sandbox VM does not have a Go compiler/runtime installed (`go` binary `AUSENTE` in `PATH` and filesystem) and has `2` virtual CPUs [VM] rather than the `15`+ host CPUs (`10-14` [CITED]).
- Execution of `go test -race` is therefore deferred to the orchestrator's host-side gate verification upon collection of the pull request.

## ABSENT

- Live host execution of `taskset -c 10-14 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/orchestratorbook/gobernador/... ./src/w8seat/...`: `AUSENTE` in the `gemini-spark-mcp` sandbox VM because the `go` toolchain is not present in the container image.
- External campaign document `v12p/mesh_w8d/W8_PHASE2_DESIGN_v3.1.md` and `VM_AUCTION_QUEUE_DESIGN`: `AUSENTE` from the repository tree (their binding requirements were read from the restated specification in `task.md`).
