# os-f-bid-02-tiling a1 — builder report

## Source evidence

- Surface: ChatGPT, GitHub connector (`chatgpt-mcp`). The GitHub `git/ref/heads/bridge/integration` read resolved to commit `e41737c9ac9abefc720e4e43d927ce0bc6214457` before branch creation.
- Read `.wavemind/bridge/inbox/chatgpt/os-f-bid-02-tiling/a1/task.md` and `task.json` by `fetch_file` with `ref=bridge/integration`.
- Read each bound file using `fetch_file` with explicit `ref=bridge/integration`: `go.mod` (base64, then byte decoding and SHA-256), `src/holdingscap/holdingscap.go`, and `src/holdingscap/README.md`. No source file was modified.
- Discrepancy: the task card and metadata recorded source commit `8709410afc6ac468973ced6cc6f426526d376f84`, but the live branch ref returned `e41737c9ac9abefc720e4e43d927ce0bc6214457`. The latter was actually observed and used for branch creation and evidence reads; the older commit was not asserted as the live source.
- Branch creation from the observed commit was confirmed: `bridge/os-f-bid-02-tiling/a1`. After each of the three production/test/spec writes, `fetch_file` on that branch returned blob SHAs matching the locally tested files (`457b3139c6b99418a2a806426cc7914389a20a83`, `8a43c56e06e5c0661a01b5b40edc0684c0ebe1c1`, and `75497f2f9f012046a60a8fbded233dc86295d7ef`).

## Evidence answers

- **E0 (request_index 0)** — exact SHA-256 of `go.mod` bytes at `bridge/integration`: `fc1cff9b62683f3c9887417555e5ce7d9e9b9d5039f9a5fa5c17b9b1add183e2`.
- **E1 (request_index 1)** — first line of `src/holdingscap/holdingscap.go`, without the line terminator: `// Package holdingscap drives Holdings test capsules for computer-use work:`.

## Changes

1. `src/browserid/tiling/tiling.go` — stdlib-only, deterministic widest-first grid planner for one identity, default/override minima, 1..16 windows, 7680x4320 display ceiling, typed errors, row-major non-overlapping half-open rectangles, Chromium position/size argv fragments, and pure display/local coordinate transforms. Does not handle any profile files.
2. `src/browserid/tiling/tiling_test.go` — external-package public API tests `TestBidTiling*` for exact geometry on both specified displays, rectangle remainders, argv, inverses and holes, typed refusals, maximum size, and brute-force per-pixel non-overlap on small virtual displays.
3. `docs/spec/browserid_tiling.md` — public layout contract, row/column and remainder policy, refusal taxonomy, tested limits, and explicit boundaries excluding browser/capsule actions.
4. `.wavemind/bridge/outbox/chatgpt/os-f-bid-02-tiling/a1/report.md` — this observed-evidence report.
5. `.wavemind/bridge/outbox/chatgpt/os-f-bid-02-tiling/a1/result.json` — machine-readable task result with unchanged identifiers, evidence answers and null artifact hashes.

## Test output observed

- A first local attempt, `GO111MODULE=off go test ./src/browserid/tiling/`, **FAILED setup** because the external-package test import could not be resolved outside a GOPATH. This was a local harness configuration issue, not a passing test result; the failure was retained.
- Set up an isolated local GOPATH link to the same tested source. Ran `GOPATH=/mnt/data/os_f_bid_02_gopath GO111MODULE=off go test -race -count=1 opensuperficies.local/srf/src/browserid/tiling -run TestBidTiling -v` under local `go1.23.2 linux/amd64`. Result: **PASS**, seven top-level `TestBidTiling*` tests, with all ten exact-geometry subtests passing and zero reported race failures.
- Positive assertions: both exact geometry tables at N=1,2,3,4 (and N=6 at 3840x2160); remainder assignment on 2561x1801; Chromium argv; inverse coordinate mapping for N=1,2,3,4,6; 7680x4320 with N=16; exhaustive non-overlap and occupied-cell coverage on small grids.
- Expected must-FAIL assertions: 2560x1800 with N=6, 3840x2160 with N=7, undersized or impossible minimum-cell layouts => `insufficient_space`; malformed profile, out-of-range display/count and negative minima => `invalid_input`; out-of-window points and unused grid cells => `outside_window`; unallocated surface IDs => `unknown_surface`. All were confirmed to refuse in the local passing run.
- After the three implementation-file pushes, the GitHub Actions branch query returned `total_count=0`; no CI acceptance run was available **at that observation**. This query does not establish CI success.

## Limitations

- Local test execution used Go 1.23.2 and `GO111MODULE=off` because the repository's `go.mod` requires Go 1.26.0. It is a useful offline unit check, not the exact orchestrator gate. The bridge-gate CI is authoritative for the acceptance command.
- No live Chromium, X11, container, keyboard serialisation, profile locking, credentials, frames, network or operating-system input was exercised or implemented: they are outside this unit-level task.
- A pull request is for collection/review; it is not acceptance or a merge.

## ABSENT

- The bridge-gate acceptance outcome at the time of this report is **ABSENT** (not verified as passed).
- Runtime/browser-managed window placement and any live capsule behavior are **ABSENT** (not part of this unit package).
