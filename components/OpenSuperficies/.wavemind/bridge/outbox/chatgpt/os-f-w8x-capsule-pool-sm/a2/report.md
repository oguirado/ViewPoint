# os-f-w8x-capsule-pool-sm a2 — pool state-machine report

## Source evidence

- [CITED] Repository: `oguirado/OpenSuperficies`; explicit source ref: `bridge/integration`; branch resolved at `f12821e24f24e540bea5fba46986bd9ff52c7d34`.
- [CITED] Read the task card `.wavemind/bridge/inbox/chatgpt/os-f-w8x-capsule-pool-sm/a2/task.md` and task metadata `task.json` at that explicit commit.
- [CITED] Read these eight bound files at that explicit commit: `src/orchestratorbook/gobernador/gobernador.go`, `src/orchestratorbook/arrendador/arrendador.go`, `src/orchestratorbook/wal/wal.go`, `src/orchestratorbook/wal/recuperacion.go`, `src/w8seat/lifecycle.go`, `docs/design/W8_WORKER_BANK.md`, `docs/design/w8d/W8_AMENDMENTS.md`, `AGENTS.md`.
- [CITED] The task card and task metadata cite an earlier source commit `a708a46fb64b1d55f06337e6c3ce2045682eddd1`; the actual integration ref observed in this session is `f12821e24f24e540bea5fba46986bd9ff52c7d34`. All evidence answers below refer to the actual resolved ref, not the task card's stale commit.
- [CITED] Source binding nonce: `1d74fd03c71d9f09`. The complete supplied prompt identifier is `PROMPT-ID os-f-w8x-capsule-pool-sm a2 1d74fd03c71d9f09`.

## Evidence answers

- **E0 / request_index 0** [CITED]: SHA-256 of exact UTF-8 bytes of `src/orchestratorbook/gobernador/gobernador.go`: `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50`. SHA-256 implementation self-check against the standard `abc` vector succeeded.
- **E1 / request_index 1** [CITED]: line 270, verbatim, without terminator: `func (g *SrfGobernador) Liberar(reserva uint64, cpus float64, clase string) {`
- **E2 / request_index 2** [CITED]: line 263, verbatim, without terminator: `func (g *SrfGobernador) Devolver(d SrfDecisionAdmision, clase string) {`
- **E3 / request_index 3** [CITED]: line 24, verbatim, without terminator:

> 1. RAM only: per-task tmpfs workspace, purged at task end. NO per-commit images on disk: ONE hardened base image (rare build, gated by the operator approval file JW8-02); per task clone the verified commit (bridge/integration after an operator merge) into tmpfs with a warm dependency cache volume (e.g. /opt/cache). Only text results (md/json reports, receipts) cross to the host via the guide's extract path (tar-over-exec with assertions), never docker cp.

- **E4 / request_index 4** [CITED]: line 117, verbatim, without terminator: `### 3.3 Warm dependency cache volume`.

## Changes

- `src/w8wave/pool/pool.go`: new Go stdlib-only deterministic state machine. Includes the closed EntryState enum; disabled-by-default template restore; strict RAM-only template compatibility; checked four-dimensional capacity; per-entry charged reservations; governor/boot-permit/cleaner/clock consumer-side ports; mutex-protected version-fenced exclusive claims; dirty and quarantine states; ordered fence/collect/stop/purge/verify/release lifecycle; proof and generation checks; release idempotency; immutable snapshots and validated journal restore; and W8 rc classification.
- `src/w8wave/pool/pool_test.go`: offline in-memory fakes and tests covering the required must-FAIL cases, the [TARGET] cap 10 with [TARGET] template hold 2 / dirty-old hold 4 / warm-new hold 4 replacement scenario, snapshot fidelity, overflow, cleanup order and racing exclusive claims.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8x-capsule-pool-sm/a2/report.md`: this evidence, changes, tests and limitations report.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8x-capsule-pool-sm/a2/result.json`: protocol result and evidence answers (all content/artifact sha256 fields deliberately null per instruction).
- All writes use the exclusive branch `bridge/os-f-w8x-capsule-pool-sm/a2`. The Go files were read back from that branch after publication.

## Test output observed

- [VM] Local standalone Go toolchain: `go1.23.2 linux/amd64`. This is **not** the repository's [CITED] `go 1.26.0` toolchain; therefore no Go 1.26 acceptance claim is made.
- [VM] Available CPU affinity `0-4` (five CPUs). Exact published gate's `taskset -c 10-14` could not set affinity and exited **rc 1** at the `taskset` step. This is a local invocation failure, not a W8 runtime exit code.
- [VM] Three static prohibited-pattern grep checks completed successfully under a local staging tree `src/w8wave`.
- [VM] CPU fallback per task instructions: `taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/pool/...`, with `GO111MODULE=off` set solely for the standalone staging tree. Result **rc 0**; Go reported `ok`. This is a local copy of the authored sources, not an execution on GitHub/host.
- [VM] `TestCompatibilityMustFail`: PASS, including [TARGET] disk, used, dirty, mutable and drifted-pin negative fixtures.
- [VM] `TestCapacityAndVerifiedReplacement`: PASS, including [TARGET] duplicate claim, stale version, over-budget replacement, unfenced/unverified/unknown release, idempotency, positive replacement, snapshot restore and mismatched version.
- [VM] `TestQuarantineAndProof`: PASS, including [TARGET] quarantine counted as charged and release only after verified proof.
- [VM] `TestDisabledRestorationAndBackpressure`: PASS, including [TARGET] disabled template restore claim and empty-pool rc 4.
- [VM] `TestCheckedOverflowAndPermit`: PASS, including [TARGET] overflow rejection and boot-permit rejection.
- [VM] `TestWrongOrderAndImmutableSnapshots`: PASS, including [TARGET] cleanup ordering and invalid journal snapshot.
- [VM] `TestRacingClaimExactlyOneWinner`: PASS under `-race`, exactly one winner ([VM] local test observation).
- [VM] Separate verbose test invocation: **rc 0**; all above tests PASS.

## Limitations

- This task builds the pure pool model only. Live launcher integration is owned by `os-cu-0`; no launch, Docker, X11, network or file I/O was used for tests.
- `Governor` has intentionally narrow `Reserve`/`Release` signatures and still requires a host adapter over `SrfGobernador.Admitir`/`Liberar` and durable admission reconciliation. `Restore` reconstructs the pool's hold ledger from a validated snapshot; it does not independently replay the external governor ledger.
- The `BootPermit` port must be backed by the globally ordered launch permit at integration time. In the model, only qualified cold preparation invokes it; template restoration remains disabled unless explicitly enabled.
- External cleanup proof attestation is the responsibility of the `Cleaner` port. The model checks Verified, entry identity, generation and internal cleanup sequencing, but cannot itself prove an actual stopped/purged capsule.
- The local test environment does not contain the source repository Go 1.26 dependency context or the full [CITED] integration gate; host validation and conductor review remain necessary. A PR is collection, not acceptance.

## ABSENT

- `W8X_DESIGN_v2.md` was [CITED] explicitly noted as outside the repository; only the task's restated binding requirements were available.
- Full host-side Go 1.26 gate result: **AUSENTE**.
- Host's live ordered boot-permit and governor adapters and their end-to-end verification: **AUSENTE**.
- Host timing/cost or production cleanup proof measurements: **AUSENTE**.
