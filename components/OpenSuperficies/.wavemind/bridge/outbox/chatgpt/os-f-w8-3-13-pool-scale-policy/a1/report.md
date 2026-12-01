# os-f-w8-3-13-pool-scale-policy / a1

## Source evidence

- Repository: `oguirado/OpenSuperficies`; requested ref: `bridge/integration`.
- GitHub connector `fetch` read `refs/heads/bridge/integration` as commit `53df5672ba3b018db1c9ce5bc29317e5eee94676`; `fetch_file` explicitly read the task card and metadata at `bridge/integration`, and the five bound source files at that resolved commit.
- The task metadata names older source commit `1760176b9a4c1430e45149ea59af9af5b6c2f3b7`. The live ref advanced; the actual implementation is based on the observed live commit rather than asserting that the old commit is current.
- Bound files read: `src/orchestratorbook/gobernador/gobernador.go` (blob `29c78bc8f7db0795bd3a09a3fe11fcc76d26b6c9`), `src/orchestratorbook/gobernador/estimador.go` (blob `f1c4adfafd242843e15f4b95c74bbf58ec125b04`), `src/orchestratorbook/arrendador/arrendador.go`, `src/w8seat/lifecycle.go`, and `docs/design/W8_WORKER_BANK.md`.
- Existing Governor uses `SrfSolicitudAdmision` for RAM/CPU admission, while the lessor binds lease epochs and the W8 lifecycle distinguishes revoke from cleanup evidence. These are authority boundaries, not replaceable local implementations. This change exports **ports**, not a new governor, launcher, lease service or journal.

## Evidence answers

- E0 / request_index 0, SHA-256 exact UTF-8 bytes of `src/orchestratorbook/gobernador/gobernador.go`: `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50`.
- E1 / request_index 1, SHA-256 exact UTF-8 bytes of `src/orchestratorbook/gobernador/estimador.go`: `af4a7df2672460e68b4452e5d38bcf8da1cdda28f728b81a9242891e26509207`.
- Hashes computed from explicit-ref GitHub connector UTF-8 file reads using a SHA-256 implementation independently checked with the standard `abc` digest. No hash was inferred from a Git blob SHA-1.

## Changes

- `src/w8evidence/scalepolicy/policy.go`: pure, stdlib-only, fail-closed integer/rational scale-out policy. Caller-frozen CPU, RAM, PID, FD, ancestor, freshness, headroom, pressure, tail, dwell and reaction bounds. Capture requires matching raw-text digest plus a behavioral marker; inventory alone cannot qualify capacity. Missing or stale metrics return HOLD. Width is incremented only from last qualified width, not treated as launch authority.
- The same module accounts for distinct guest RAM, VMM, tmpfs, host CLI, collector, startup and resident lifecycle liabilities; `THINK` can return active CPU only. Warm/booting/stopping/quarantined liabilities remain charged. Inference-seat count is never capacity. Fresh cold entries need explicit cleanup/freshness evidence.
- `Governor`, `BootPermitter` and `CleanupVerifier` interfaces enforce complete-vector reservation before a single ordered permit, fence entry ID/generation/lease/epoch, reject concurrent duplicate claims, and require bound verified cleanup before release. A denied boot permit retains liability. Sharing and restore are intentionally not implemented.
- `src/w8evidence/scalepolicy/policy_test.go`: in-memory fixtures, concurrent-claim tests, ordered-port assertions, and cleanup/refusal tests. No Docker, sudo, network, X11, subprocess, model calls or disk binary/frame artifacts.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-13-pool-scale-policy/a1/report.md`: this audit trail.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-13-pool-scale-policy/a1/result.json`: bridge result, generated last.
- No `go.mod`, `go.sum`, `Makefile`, sealed area, production launcher or runtime file changed.

## Test output observed

The **isolated local implementation/prototype** was run in a temporary Go module (Go `1.23.2`; repository `go.mod` declares Go `1.26.0`). Command:

```text
go test -race -p 5 -count=1 -v ./src/w8evidence/scalepolicy/...
PASS
ok   opensuperficies.local/srf/src/w8evidence/scalepolicy  1.021s
```

Positive controls observed PASS: bounded next width 1; incremental width 3 above last-qualified 2; guard regression returns HOLD at last-qualified width; reservation precedes permit; verified cleanup releases exactly once; active CPU-only release retains RAM.

Must-FAIL control fixtures observed PASS (each expected HOLD/refusal): stale telemetry; partial ancestor vector; invented RAM estimate; unknown RAM; pressure violation; dirty reuse; missing reset proof; inference-seat count as capacity; inventory-only behavior; raw digest mismatch; missing frozen policy; missing CPU bound; partial resident memory; excess tail latency; insufficient dwell; missing reaction reserve; insufficient physical headroom; host limit; ancestor limit; quarantined, THINK and booting retained liabilities; absent PID observation; unknown ancestor CPU; unqualified active width; censored capture.

Fake concurrency and release guards observed PASS: 24 parallel claim attempts yielded only one reservation/permit; no early release on revoke intent, wrong generation, lease, epoch or partial cleanup; denied boot permit retained reservation; denied cleanup witness blocked release; unbound reservation or missing order refused boot. The isolated code was also scanned for the three prohibited patterns specified in the task gate; no matches.

**Execution caveat:** the local tested prototype and the GitHub-published source have the same policy design but are not byte-identical. GitHub connector readback verified both published files and no prohibited strings; the exact published commit has **not** been run through `go test` from this session. A GitHub Actions branch-run query returned `total_count: 0`. The orchestrator must execute its declared `go test -race` gate on the PR commit. These observations are not acceptance certification.

## Limitations

- TARGET unit evidence only: the local `Capture` and `Snapshot` types are synthetic policy carriers, not public wire parsers or measured host truth.
- `Governor.Reserve`, ordered boot permit, and cleanup verification are fakeable caller-supplied ports; production authority stays HOLD pending integration review.
- No template sharing, restore, worker startup, host instrumentation, admission token issuance, live cgroup telemetry, or capacity calibration is claimed.
- The conservative resident RAM calculation can double-count measured RAM and reservations; this can HOLD an admissible outer rather than over-admit. There is no automatic release for failed permits.
- Unexpected/unbound governor receipts are held fail-closed with generation fencing; operational reconciliation remains a host responsibility.
- No new CLI/script was introduced; exit-code protocol is unchanged, and `go test` status is only runner status.

## ABSENT

- Published-commit exact Go race test evidence: AUSENTE (no CI workflow run observed).
- Measured host resource envelopes, verified boot authority, proven production cleanup: AUSENTE.
- Operator acceptance/merge and host authority: AUSENTE. PR collection is not acceptance.
