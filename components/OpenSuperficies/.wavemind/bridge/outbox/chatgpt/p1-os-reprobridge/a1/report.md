# P1 OS reprobridge A1 — builder report

## Source evidence

- Repository: `oguirado/OpenSuperficies`; explicit read ref **`bridge/integration`** via the installed GitHub connector (`fetch_file` on every source and task-card read). The branch ref lookup returned observed commit **`1372a80c59c8d3384c64adac49a735f6eb4bffc4`**.
- Read both `.wavemind/bridge/inbox/chatgpt/p1-os-reprobridge/a1/task.md` and `task.json`, and the required bound files `src/w8wave/aggregator/aggregator.go`, `src/w8wave/aggregator/c3_identity_test.go`, `src/w8wave/harvest/types.go`, `src/w8wave/harvest/testdata/repro-golden.json`, `src/w8wave/harvest/receipt.go`, `src/workerbridge/json.go`, `go.mod`. Additionally inspected `src/w8wave/harvest/pipeline.go`, `src/w8wave/harvest/sink.go`, relevant tests, and the source directory listing at the same explicit ref.
- The task metadata states observed source commit `dc77910fea53617c2b49f704cb1d11fcb642a053`, which is **not** the commit returned by the current branch ref. Did not silently substitute that stale commit or read from `main`.
- Read access confirmed; GitHub returned push permission and created the isolated branch from the current integration commit. Writes stayed on `bridge/p1-os-reprobridge/a1`.

## Evidence answers

- **E0 (request_index 0):** `17ab3a799cfaed79e2bb740a21ab6167b0b640f6ceef10a053bac18956167507`. Computed SHA-256 over the exact UTF-8 bytes returned by `fetch_file` for `src/w8wave/aggregator/aggregator.go` at `bridge/integration`; SHA-256 implementation self-checked on `abc` and the independent C3 golden digest.
- **E1 (request_index 1):** `type ReproRecord struct {` (verbatim aggregator line 83, no terminator).
- Source binding nonce: `PROMPT-ID p1-os-reprobridge a1 fe73ffea865149d9`.

## Changes

1. `src/w8wave/reprobridge/adapter.go` — stateless `harvest.Identity` adapter. Delegates all strict parsing, C3 canonical bytes, framing and default SHA-256 to `aggregator.ParseAndComputeIdentity`. Validates finite frozen binding, byte input, contextual cancellation and repo/commit/ordered argv agreement. Preserves raw source refusal errors and performs defensive byte copies. Adds explicit nullable native gate exit classification without pretending to authenticate host evidence.
2. `src/w8wave/reprobridge/proto1_unit_test.go` — exact named `TestProto1Reprobridge` with independent literal golden and SHA256, field-order checks, volatile metadata, native exit cases, real `harvest.MemorySink` receipt/witness union, immutable canonical bytes, single publication reservation, collision-safe consumer buckets, seeded concurrency barriers, twelve strict negative fixtures and cancelled-input controls. Uses in-memory sink spies and an external publisher transport double; no disk frames.
3. `docs/spec/p1_os_reprobridge.md` — owner interfaces, refusal taxonomy, exact byte and binding semantics, finite bounds, controls, unmeasured host results and source-line references; external defect reported without editing held producer.
4. `.wavemind/bridge/outbox/chatgpt/p1-os-reprobridge/a1/report.md` — this evidence, exact observed test blocker and limitations.
5. `.wavemind/bridge/outbox/chatgpt/p1-os-reprobridge/a1/result.json` — schema-bound summary with identifiers, the source binding nonce, E0/E1 and changed paths, all artifact SHA256 fields null.

## Test output observed

- Local `gofmt -w` parsed and formatted both proposed Go files without error (**syntax/format check only**, not a Go test).
- Exact requested command was attempted in the available **staging** directory, **not** an authenticated full repository checkout:

  ```sh
  bash -c "env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH go test -list '^TestProto1Reprobridge$' ./src/w8wave/reprobridge/ | grep -Fxq TestProto1Reprobridge && env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH go test -count=1 ./src/w8wave/reprobridge/ -run '^TestProto1Reprobridge$' -v"
  ```

  ```text
  taskset: failed to set pid 1257's affinity: Invalid argument
  GATE_EXIT=1
  ```

- The available environment allows affinity CPUs `0-4`, whereas the required exact gate pins `10-14`; it also has Go `1.23.2` and no complete repository checkout, while `go.mod:3` requires Go `1.26.0`. **No Go tests were executed.** `go test -list` produced no successful named-test evidence. This is a prerequisite failure, **not** a negative-control kill and **not** an OK result.
- Targeted, but **unmeasured** controls: 1 byte-exact positive vector; 12 strict must-FAIL fixtures; 1 ordered-frame alias refusal; 2 cancelled calls; 2 receipts and 2 witnesses in one finding; 16 barrier participants; one fresh reservation per finding. All test pass counts, mutation kills, survivors, equivalent controls and invalid controls remain **AUSENTE** until a valid host gate runs. This report makes no VM timing, cost, bandwidth or throughput claims.
- Connector writes for each of the first three paths were confirmed with Git commit SHAs and **verified by rereading the complete file contents from the explicit worker branch** before drafting this report.

## Limitations

- **BLOCKED: VM_GATE_UNAVAILABLE.** The task requires an OK result from its exact Go 1.26, `taskset -c 10-14` VM gate on current `bridge/integration`. That prerequisite is not met by this environment; do not certify the PR as accepted or the result as tested. The eventual host must run the exact gate and retain named green receipts before integration or acceptance.
- Source files `src/w8wave/aggregator/*`, `src/w8wave/harvest/*`, `src/workerbridge/*`, `go.mod`, the inbox, `PROTOCOL.md`, `STATE.json`, other outboxes and `main` were **not modified**. No X server, Xvfb, Docker, network application launch, disk frames, credential access, merge or branch-protection change was used by the implementation/tests.
- **PRODUCTION_DEFECT (outside grant):** `src/w8wave/harvest/sink.go:53-81` verifies byte-canonical JSON and 64-hex key syntax, but does not recompute the digest of returned canonical bytes. A compromised identity port could supply a syntactically valid forged key. The proposed adapter calls the actual aggregator; the sink owner must determine whether an additional independent trust-boundary check is required. Do not repair outside exclusive paths.

## ABSENT

- **AUSENTE:** real producer/host capability evidence authenticating raw native gate evidence, pinned guest image facts, actual receipt/cleanup authority and production consumer writer authorization. The private `validateCandidate`/`validateExtraction` cannot be imported (`src/w8wave/harvest/receipt.go:16-69`). Test-only strings do not confer authority.
- **AUSENTE:** successful host VM named-test listing, verbose green results, mutation kills/survivors denominators observed, revision-bound green receipts, host wall timings, actual costs, throughput and orchestrator acceptance.
- Pull request collection, if created, is **not** integration or acceptance. Do not treat publication as proof of passed tests.

READY_FOR_COLLECTION p1-os-reprobridge a1
