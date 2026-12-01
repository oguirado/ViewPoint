# P1 OS governor / a1 — builder report

## Source evidence

- Repository: `oguirado/OpenSuperficies`; explicit GitHub connector `fetch_file` reads at `ref=bridge/integration`, including the task card/metadata and all five bound source files, plus `auction/select.go` and its producer tests for fixture verification.
- `bridge/integration` was initially observed at `1372a80c59c8d3384c64adac49a735f6eb4bffc4`; before branch creation the ref advanced to `8784670c024e9869242ceb7503a02ecf221adb9e`. The bound file Git blob SHAs were rechecked and **unchanged** at the latter commit. The branch `bridge/p1-os-governor/a1` was created from `8784670c024e9869242ceb7503a02ecf221adb9e` using the GitHub connector. The task card's older advertised commit is `4bf4cba072b58a5a8e54000fb89cd002f6103717`; do not combine receipts across revisions.
- Verified file blob SHA1 for `src/w8wave/pool/pool.go`: `4597bd010ef700173d0a781fcb8c8fc9c3448602`. SHA-256 below is calculated from the exact ASCII bytes returned for that explicit GitHub source file, independently of the module (custom standalone SHA-256 computation).

## Evidence answers

- E0 `src/w8wave/pool/pool.go` SHA-256 (lowercase): `008b9bebaeca06ad330e962b7ff0b219d5f5bcc088fc1e11d266abcd862cd38a`
- E1 line 45 verbatim: `type Vec struct { MemBytes, CPUMilli, PIDs, Files uint64 }`

## Changes

1. `src/w8wave/govbridge/adapter.go` — explicit named-dimension `pool.Vec` ⇄ `auction.Vec` adapters with checked arithmetic; staged immutable epoch/award; `auction.Commit` full admission validation; exact ID/version/generation host checks; independently authenticated release capability, matching key and exact-once accounting; finite wave (64), seat (2) and four resource ceilings; conservative shadow holds when a host cannot attest non-allocation; `ManagedPool` masks the keyless legacy release port. Uses only Go standard library beyond producer packages.
2. `src/w8wave/govbridge/proto1_unit_test.go` — anchored `TestProto1Governor`; independent constructed award/wallet expectations, real producer calls named in fixtures, host-authority in-memory spy, sink write spy, per-resource overflow/ceiling fixtures, swapped-unit/stale-version/malformed-host/denial/wrong-ID/generation/replay/expiration/uncertain-cleanup tests; fixed-seed (`13`) barrier race of 16 contenders and cancellation retention.
3. `docs/spec/p1_os_governor.md` — ordering, conversions, refusal taxonomy, finite budgets, source line references, observed and missing test evidence, production boundary defects, host prerequisites recorded **AUSENTE**.
4. `.wavemind/bridge/outbox/chatgpt/p1-os-governor/a1/report.md` — this report.
5. `.wavemind/bridge/outbox/chatgpt/p1-os-governor/a1/result.json` — machine-readable result and evidence answers.

## Test output observed

- **REQUIRED EXACT VM GATE: FAILED/BLOCKED (not green).** It was attempted exactly with `taskset -c 10-14` in the available sandbox. Observed `taskset: failed to set pid 727's affinity: Invalid argument` and `EXACT_GATE_RC=1`. Available affinity is CPUs `0-4`, available `/usr/local/go/bin/go` is `go1.23.2`, the checked source `go.mod` requires Go `1.26.0`, and no GitHub repository checkout exists locally. Therefore the exact command could not even perform its `-list` precondition and has **no real-producer pass**. Host rerun **AUSENTE**.
- **Local synthetic stand-in smoke only, not a real-producer receipt:** in a separate throwaway module with minimal substitute `pool`/`auction` declarations, `go test -list '^TestProto1Governor$'` listed `TestProto1Governor`; `go test -count=1 -run '^TestProto1Governor$' -v` returned `PASS` (`ok ... 0.006s`); `go test -race -count=1 -run '^TestProto1Governor$'` returned `ok ... 1.051s`. Those producer stand-ins were never written to GitHub and do not count as valid producer controls, real VM times or host evidence.
- Within that **synthetic** smoke, the positive asserted 1 host admission, 1 trusted release, zero sink writes, fixed wallet settlement, and same-key unchanged counters; 16-worker barrier yielded 2 accepted and 14 capacity refused, with 2 live host holds. These were **synthetic VM observations**, not host deployment findings.
- **Synthetic mutation smoke only** (after baseline green): tested four injected mutants in copies of the adapter (`>=`→`>` seat bound, omit independent cleanup, drop released counter, accept conflicting key). All four caused named unit-test failures: **kills 4/4, survivors 0/4, equivalents 0/4, invalid controls 0/4**, but the authoritative real-producer mutant denominator and kill result are **AUSENTE**, not zero. Crash/skip/compile failure was not counted as a kill.
- A full green run against `bridge/integration` and independent host rerun remain **AUSENTE**. Do not mark the task complete or merge this draft on the basis of smoke substitutes.

## Limitations

- **BLOCKED: REQUIRED_VM_GATE_UNAVAILABLE.** The branch/PR is a reviewable **draft**, not an accepted or gate-green delivery. Full repository compilation, Go 1.26 compatibility, host persistence, actual admission and cleanup attestation, budget/timing, production ledger settlement, WAL and host integration cannot be verified here.
- `HostPort` is a narrowly declared **required** trusted capability; no host implementation was present in bound source. In particular `VerifyNoHold` must prove no allocation after malformed/error admissions; failure charges an unreleasable indeterminate shadow hold until durable host reconciliation. `CheckCleanup` must independently authenticate the cleanup record and `ReleaseHold` must be durably idempotent by ID, generation and key. Do not use the in-memory test host in production.
- `pool.Governor.Release` receives neither key nor cleanup proof (`src/w8wave/pool/pool.go:62`), and `auction.Governor` has no release operation (`src/w8wave/auction/types.go:279`). Direct exposure of `pool.Pool` would bypass the managed key binding; use only `ManagedPool` for untrusted entry points. **PRODUCTION_DEFECT** outside this write grant: no atomic undo/reconcile response in `auction.Commit` for host allocation followed by invalid echo (`auction/types.go:285-306`); the adapter conservatively charges indeterminate capacity rather than claiming cleanup.

## ABSENT

- Required VM gate green receipt; exact host rerun and production admission / cleanup / no-allocation attestation; durable host WAL/recovery API; real-producer mutant outcomes; host budgets and costs; any actual guest captures/frames (none performed). These are **AUSENTE**, not false or zero measurements.

**Collection status:** draft branch/PR may be reviewed; not safe to certify acceptance before real revision-bound gate and host verification.
