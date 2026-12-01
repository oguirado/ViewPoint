# os-f-bid-01-identity-store / a1 — implementation report

## Source evidence

- Surface: ChatGPT GitHub connector (`chatgpt-mcp`), builder `chatgpt-f`.
- Read `.wavemind/bridge/inbox/chatgpt/os-f-bid-01-identity-store/a1/task.md` and `task.json` using `fetch_file` with explicit `ref=bridge/integration`.
- Read exactly `go.mod`, `src/holdingscap/holdingscap.go`, and `src/holdingscap/README.md` with explicit `ref=bridge/integration`. Verified `go.mod` unchanged when read by the observed live commit.
- Resolved `refs/heads/bridge/integration` through the GitHub connector's Git ref GET to **`e41737c9ac9abefc720e4e43d927ce0bc6214457`** before creating the writer branch from that commit. The task metadata records the earlier `d87cdc16410cb755cb0dd5714ff13ddfe350f02e`; this is **not** the commit observed at the live ref during this attempt. A later branch comparison found the integration ref had moved again (writer was behind by one commit). No source evidence was inferred from the repository default branch.
- Writer branch: `bridge/os-f-bid-01-identity-store/a1`. Every contents write supplied that branch, and both Go files were read back from that branch. The read-back Git blob SHAs are `e69877e23907bf4029e3fbc0fe2fd41df3d5ecbe` for production and `4db52634267bdcbb09601f53be760cac8a605877` for tests; they match the locally tested files.

## Evidence answers

- **E0 (request_index 0), SHA-256 of exact `go.mod` bytes at `bridge/integration`:** `fc1cff9b62683f3c9887417555e5ce7d9e9b9d5039f9a5fa5c17b9b1add183e2`.
- **E1 (request_index 1), verbatim line 1 of `src/holdingscap/holdingscap.go`:** `// Package holdingscap drives Holdings test capsules for computer-use work:`

## Changes

1. `src/browserid/store/store.go` — stdlib-only `store` package with strictly validated public `Identity` metadata; persistent 0600 JSON under private 0700 store directories, opaque 0700 profile directories; atomic same-directory write/rename; typed `BusyError`; token-digest-verified `Release`; exclusive cross-process flock for mutations; monotonic persisted acquisition counters; restart-persistent locks with explicit counter-checked `Reclaim`; redacted JSONL audit; a narrow fakeable filesystem port to prove profile contents are never opened or enumerated.
2. `src/browserid/store/store_test.go` — offline, race-enabled public-path `TestBidStore*` battery with successful creation, reads, state transitions, persistence, auditing, mode checks and boundary checks, plus required **must-FAIL** negative cases.
3. `docs/spec/browserid_store.md` — contract, refusal behavior, tested limits, limitations of conservative offline registrable-domain checking and local filesystem assumptions.
4. `.wavemind/bridge/outbox/chatgpt/os-f-bid-01-identity-store/a1/report.md` — this evidence, test and limitations report.
5. `.wavemind/bridge/outbox/chatgpt/os-f-bid-01-identity-store/a1/result.json` — exact bridge-result-v1 handoff record.

All commits were made only on the dedicated writer branch. No changes to `go.mod`, `go.sum`, `Makefile`, sealed trees, other agents' inbox/outbox paths, or the default branch.

## Test output observed

Run locally against the exact Go blobs now on the writer branch, as a standalone stdlib package. The available local Go was **go1.23.2**, while `go.mod` requires **go1.26.0**, so the repository-level acceptance gate is delegated to bridge CI.

```text
cd /mnt/data/osbid/src/browserid/store && GO111MODULE=off go test -race -count=1 -run TestBidStore -v
--- PASS: TestBidStoreCreateGetPrivateModesAudit
--- PASS: TestBidStoreMustFailInvalidIDsTraversal
--- PASS: TestBidStoreMustFailBadMetadataFields
--- PASS: TestBidStoreMustFailDuplicateCreate
--- PASS: TestBidStoreMustFailConcurrentAcquire
--- PASS: TestBidStoreMustFailWrongTokenAndOldLease
--- PASS: TestBidStoreDurableLockExplicitReclaim
--- PASS: TestBidStoreMustFailCorruptMetadata
--- PASS: TestBidStoreRecordLoginAndAuditNoToken
--- PASS: TestBidStoreMustFailProfilePayloadRead
--- PASS: TestBidStoreMustFailOrphanProfileAndMetadataSymlink
--- PASS: TestBidStoreBoundaries
PASS
ok   _/mnt/data/osbid/src/browserid/store  1.111s
```

**Positive results:** valid identity creation/reload, private metadata/profile modes, audit entries without lease token or profile contents, acquire/release/re-acquire with increasing counter, explicit stale-lease reclaim after reopening the store, up to sixteen allowed domains and boundary-length identifiers all pass.

**Must-FAIL results:** invalid/traversing profile IDs (including separators, dot segments, uppercase and invalid lengths), invalid browser/labels/domains/timestamps, duplicate creation, simultaneous acquisition, wrong-token and stale release, stale-counter reclaim, corrupt metadata, orphan profile and metadata symlink, and fake-filesystem interception of any attempt to open files below the profile root all reject as required. These negative-case test functions **PASS** because the forbidden operations were refused.

**Bridge-gate command (TARGET, not a local result):**
```sh
bash -c "env -u OS_CU_TEST taskset -c 10-14 go test -race -count=1 ./src/browserid/store/ -run TestBidStore"
```
The local test runner exit status is not a CLI contract and this task introduces no CLI.

## Limitations

- The package targets a Linux local filesystem supporting `flock`, `O_NOFOLLOW`, append and atomic rename. Network filesystem behavior and multi-host coordination have not been certified.
- Registrable-domain validation uses a conservative fixed subset of compound public suffixes; it does not ship a full changing Public Suffix List. Uncommon valid domains may be refused.
- Audit append and metadata rename are distinct durable operations rather than an atomic cross-file transaction. On an audit failure, storage may have changed while the method returns an error; the operator must inspect/quarantine before retrying.
- No browser capsule, credential read, live login, Docker, network, X11, subprocess, screen frame or CLI has been exercised. Browser credentials are intentionally outside this package's API and tests.
- A pull request collects the candidate work; only the external bridge-gate can accept it.

## ABSENT

- Formal bridge-gate CI acceptance: AUSENTE pending observation of the PR's checks, unless separately confirmed by a GitHub Actions run.
- Production browser-capsule integration, real credential/profile payloads, up-to-date authoritative Public Suffix List coverage, and multi-host lock guarantees: AUSENTE; not part of this offline unit-level task.
