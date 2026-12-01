# os-f-w8-vma-auction-core / a1 — builder report

## Source evidence

- Read task card and metadata at `.wavemind/bridge/inbox/chatgpt/os-f-w8-vma-auction-core/a1/{task.md,task.json}`, explicitly at `bridge/integration`, using the authenticated GitHub connector.
- Resolved `bridge/integration` to commit `a708a46fb64b1d55f06337e6c3ce2045682eddd1` before creating the task branch. The task card itself names earlier commit `d754e94ece0c613aeb4965a6eed87ec329b3d9fc`; the live ref had moved. All source file reads explicitly supplied `ref=bridge/integration`.
- Read these bound files: `src/orchestratorbook/gobernador/gobernador.go`, `src/orchestratorbook/gobernador/estimador.go`, `src/orchestratorbook/arrendador/arrendador.go`, `src/orchestratorbook/wal/wal.go`, `src/orchestratorbook/wal/recuperacion.go`, `src/workerbridge/json.go`, `docs/design/W8_WORKER_BANK.md`, `docs/design/w8d/W8_AMENDMENTS.md`, and `AGENTS.md`.
- The implementation does not alter or import the not-yet-merged `supervisor`, `aggregator`, or `musesource` packages. No changes to sealed trees, other source packages, `go.mod`, or `go.sum`.

## Evidence answers

- E0 (request_index 0): `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50` — SHA-256 of exact UTF-8 bytes returned for `src/orchestratorbook/gobernador/gobernador.go` at `bridge/integration`, calculated with a checked SHA-256 implementation and known-vector self-tests. [CITED]
- E1 (request_index 1), exact line 189: `func (g *SrfGobernador) Admitir(s SrfSolicitudAdmision) SrfDecisionAdmision {` [CITED]
- E2 (request_index 2), exact line 33: `type SrfTelemetria interface {` [CITED]
- E3 (request_index 3), exact line 136 of `arrendador.go`: `func (a *SrfArrendador) Conceder(capsula string, destino uint32, titular string, ttl time.Duration, irrevers bool) (LeaseSession, error) {` [CITED]
- E4 (request_index 4), exact line 131 of `recuperacion.go`: `func SrfRecuperar(libro *LibroConsumo) (*ResultadoRecuperacion, error) {` [CITED]

## Changes

- `src/w8wave/auction/types.go`: checked uint64 resource vector, exact 128-bit rational comparisons, closed economic record types, bounded limits, versioned certificates, and the *only* `Governor.Reserve` admission port plus `Commit` fencing validation.
- `src/w8wave/auction/price.go`: host-scoped, typed, fresh PSI / memory event / headroom samples; hard-close and dwell latch; checked exact rational monotone pricing with startup fee and ceiling.
- `src/w8wave/auction/select.go`: byte-bound closed JSON input, deterministic capped menu processing, density-ranked F_FAST heuristic, complete-gang scratch reservations, XOR groups, wallet liability checks, best singleton comparison, and independent `VerifyFull` recomputation. Returns HOLD/ABSTAIN rather than an infeasible grant.
- `src/w8wave/auction/queue.go`: exact queue-state set; pure CAS-gated transitions; priority STOP, reserved cleanup and terminal completion latch; no quarantine-to-success path; W8 exit code normalizer.
- `src/w8wave/auction/ledger.go`: `Ledger` port with mutex-protected, in-memory *test/reference* adapter, shared principal credits, room caps, complete escrow, idempotent settlement, immutable replay, and refund from existing escrow only.
- `src/w8wave/auction/{price_test.go,select_test.go,queue_test.go,ledger_test.go}`: synthetic positive controls and explicit adversarial regressions, no external services or clocks.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-vma-auction-core/a1/report.md`: this verified source / test / limitation record.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-vma-auction-core/a1/result.json`: bridge receipt with `mcp` binding, observed source commit, request-index answers and null artifact digests.

## Test output observed

- Local workspace, Go `go1.23.2`, only `[VM] 5` available CPUs: the repository declares Go `1.26.0`. For isolation, tested this stdlib-only package under a *temporary, uncommitted* `go 1.23` module. The original gate CPU set `taskset -c 10-14` is unavailable here; used the permitted fallback `taskset -c 0`. These results are VM-only, **not host MEASURED acceptance**.
- First exploratory `go test -race` run had a `[VM]` FAIL in `TestInvalidTariffAndOverflow`: the test fixture incorrectly expected overflow for `max uint64 * 2/3` (which fits); fixed the fixture to a tariff that genuinely overflows. No assertion was loosened. All subsequent gates are green.
- Static scans `! grep -rnE 'docker (run|cp)|"run"' src/w8wave`, `! grep -rn JournalCreate src/w8wave`, and `! grep -rn '"os/exec"' src/w8wave` each returned success (`[VM] rc 0`).
- `taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 -v ./src/w8wave/auction/...`: `[VM] rc 0`, `PASS`.
- Individual observed outcomes: `TestEscrowSettlementReplayAndRefund` PASS; `TestSettlementAboveEscrowAndProtectedCap` PASS; `TestConcurrentSharedPrincipalDoubleSpend` PASS; `TestConcurrentSettlementsOnlyOneDebit` PASS; `TestPriceCeilingAndHigherPSINotCheaper` PASS; `TestPressureFailClosedAndSustainedDwell` PASS (missing PSI, stale sample, absent floor, cross-host, memory event, hard PSI close, below floor all PASS); `TestInvalidTariffAndOverflow` PASS; `TestCheckedRatAndVec` PASS; `TestQueueGatesAndSingleCompletionLatch` PASS; `TestSTOPCASQuarantineAndRevoke` PASS; `TestFfastHeuristicNeverClaimsOptimum` PASS; `TestFfastXORAndPartialGang` PASS; `TestIncompletePlacementNeverConsumesResidual` PASS; `TestAwardVersionWalletAndAuthority` PASS; `TestMenuCapsUnknownFieldsAndBudgetHOLD` PASS; `TestHighBidCannotOverridePressureClose` PASS; `TestQuoteFreshnessAndTemporalConstraints` PASS.
- `go vet ./src/w8wave/auction/...`: `[VM] rc 0`.
- `taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=10 ./src/w8wave/auction/...`: `[VM] rc 0`.

## Limitations

- This is a **pure auction/queue core**, not a runnable host auction service. Integration to `SrfGobernador.Admitir`, `SrfArrendador.Conceder`, the existing durable WAL, host telemetry collection and wallet persistence belongs to the future host adapter; no second lease/grant/journal authority was added. The test governor is a fake and never admits actual workloads.
- Prices returned by `Price` must be bound by the host to `Epoch.Versions` and the current host-scoped tick; the host must recheck wallet, membership, snapshot, lease and policy versions *atomically* in its `Governor.Reserve` adapter. The selection's immutable epoch and versioned proposal alone cannot prevent changes after selection.
- Lifecycle intervals are explicit half-open **absolute ticks**; the selector first-fits complete packs into immutable per-tick residual capacity and does not optimize temporal shifting. Quality is always `heuristic`, never `optimum` or VCG. The `PressureLatch` is pure state returned to the caller; the host must persist and feed back recovery dwell state.
- A pure `Transition(State,Event)` cannot itself verify external member-cleanup evidence or remember a previous suite failure; the host must bind `TotalMembers`, `ProvenClean`, and `SuiteFailed` to the existing durable lifecycle record. Revoke/STOP alone cannot free a reservation.
- The in-memory ledger is a reference control only; it cannot satisfy crash-durable recovery, funding provenance, or an externally authorized wallet adapter. It does not exchange micro-credits for provider quota or currency.
- Hard bounds fail closed on malformed/oversized inputs. The byte cap precedes JSON decoding; structured menu count and work caps precede solving (JSON parsing of already byte-bounded input is still required to inspect nested menus).
- The full repository integration gate using Go 1.26 and the repository's actual dependencies has not run here. The conductor must rerun the exact requested gate on its host.

## ABSENT

- `VM_AUCTION_QUEUE_DESIGN.md` is an external campaign path not present in the repository; its binding requirements were supplied in the task card. Additional off-repository design details were not independently verified.
- The host's atomic reservation adapter, production wallet backing store, live PSI/memory/headroom samples, provider quota funding and performance measurements are AUSENTE in this worker environment.
- Host acceptance and PR merge status are AUSENTE; a pull request is for collection, not acceptance.