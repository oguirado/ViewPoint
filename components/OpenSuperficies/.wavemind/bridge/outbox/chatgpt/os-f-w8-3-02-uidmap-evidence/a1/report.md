# os-f-w8-3-02-uidmap-evidence / a1

## Source evidence

- Repository: `oguirado/OpenSuperficies`.
- Read `.wavemind/bridge/inbox/chatgpt/os-f-w8-3-02-uidmap-evidence/a1/task.md` and `task.json` using the ChatGPT GitHub connector with explicit `ref=bridge/integration`.
- Read all four bound files at that explicit ref: `docs/design/W8_WORKER_BANK.md`, `src/w8seat/README.md`, `src/w8seat/profile.go`, and `src/w8seat/policy.go`.
- The explicitly resolved live `bridge/integration` branch object identified commit `69f02c5b0745eac7d14ddf54f78ee702fe45502d`, used to create branch `bridge/os-f-w8-3-02-uidmap-evidence/a1`. Task metadata instead records `cdf557781ae76220fc7ad054b6a6e24698b9c55c` as its source commit. This mismatch is disclosed; no assertion of identity between those commits is made.
- The implementation reads *supplied captures only*, not any host process, account, credential or environment file.

## Evidence answers

- E0 (request_index 0), exact UTF-8 bytes returned for `docs/design/W8_WORKER_BANK.md` at `bridge/integration`: SHA-256 `f2a2be99493a3fd8a813b7e47ba16a97c2f096d707f58f73bd61eaff7d319eb5`.
- E1 (request_index 1), exact UTF-8 bytes returned for `src/w8seat/README.md` at `bridge/integration`: SHA-256 `add124c78d41fbe7f89a1190c967835ec52c670a77115fac475b6c850c7d4544`.
- Both hashes were computed from the connector's UTF-8 file content, using an SHA-256 implementation checked against the standard `abc` test vector. They are not Git blob SHA-1 values.

## Changes

1. `src/w8evidence/uidmapcapture/uidmap.go`: stdlib-only bounded offline parsing of observed UID/GID maps, placeholder-only passwd/group records and subordinate ID grants; checks integer bounds, zero lengths, inside/outside overlaps, process-start and capture-owner binding, matching container coverage, dedicated non-login account, approved host ranges and subordinate grants. Keeps observed multi-entry mappings, translates supplied IDs, computes hashes of raw captures and emits sorted missing/contradiction reasons and nullable host IDs. Supplemental and device groups require explicit caller evidence and approval.
2. `src/w8evidence/uidmapcapture/uidmap_test.go`: in-memory success, negative-policy, boundary, parser, anti-credential and deterministic output fixtures; no host capture or external calls.
3. `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-02-uidmap-evidence/a1/report.md`: this evidence, changes, observations and limitations report.
4. `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-02-uidmap-evidence/a1/result.json`: bridge-result-v1 handoff with fixed identifiers, observed source binding, E0/E1 and null artifact hashes.

## Test output observed

- Local isolated Go stdlib package copy: `GO111MODULE=off go test -race -count=1 -v` returned `PASS` and `ok _/mnt/data/uidmapcapture 1.015s` using local Go 1.23.2; a second race-enabled check after the uint64 interval-union fix returned `PASS`, `ok _/mnt/data/uidmapcapture 1.012s`.
- Positive: the two-entry UID and GID maps bound to the same owned process passed; translated the supplied container UID/GID to the expected host identities, retained both entries, hashed unchanged input text and emitted byte-for-byte repeatable JSON.
- Must-FAIL fixtures each returned HOLD: different process start, different capture owner, missing gid_map, container root forbidden, inside-range overlap, outside-range overlap, arithmetic overflow, unexpected supplemental group, missing subuid grant, missing subgid grant, inconsistent UID/GID container coverage, unmapped UID, login-capable dedicated account, missing supplemental-group authorization, missing device-group evidence, unexpected device membership, and missing approved UID ranges.
- Further parser tests passed: maximum representable ID boundary, zero range, signed or malformed integers, excessive entry/line count, embedded NUL, non-placeholder passwd/group password fields, overlapping or overflowing subordinate grants and absence preservation as nil host identities.
- Connector write results confirmed the Go source commits and subsequent explicit-branch read-back confirmed both files exist in the task branch.
- Static local scan of the two Go files found none of the forbidden gate patterns. No Docker, sudo, network, X11, os/exec, model, subprocess or socket was exercised.

## Limitations

- Local Go is 1.23.2 whereas repository `go.mod` requests 1.26.0. The isolated test is useful unit evidence but **is not** the orchestrator's full repository `go test -race -p 5 -count=1 ./src/w8evidence/uidmapcapture/...` gate, which has not run here.
- The caller remains responsible for establishing actual capture ownership, process-start trustworthiness, effective supplemental/device group membership and approved host ranges; this package deliberately cannot inspect procfs, group databases or runtime daemon state. A `PASS` is conditional on those supplied observations being authentic.
- Local test copies were used for validation; the conductor must re-run the tests against the published branch before treating the change as accepted. The GitHub connector cannot execute the repository gate.
- The package adds no CLI or script; exit code 1 is never reinterpreted. Its failure contract is `HOLD`/`AUSENTE`, with go test statuses belonging only to the test runner.

## ABSENT

- Live host-owned UID/GID captures, independent process identity measurements, daemon/namespace observations and production policy approvals: AUSENTE.
- Orchestrator gate result, conductor acceptance and runtime integration: AUSENTE.
- Independent proof that the task-card commit `cdf557781ae76220fc7ad054b6a6e24698b9c55c` and the live observed `bridge/integration` head have identical file contents: AUSENTE.
