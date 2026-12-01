# P1 OS exact-path Muse source — builder report (a1)

## Source evidence

Repo `oguirado/OpenSuperficies`; read each bound file through the GitHub connector with **explicit `ref=bridge/integration`**: `src/w8wave/musesource/source.go`, `source_test.go`, `src/w8muse/driver.go`, `src/workerbridge/worker.schema.json`, `src/workerbridge/json.go`, `go.mod`; also `task.md` and `task.json` at their registered inbox paths. Ref `refs/heads/bridge/integration` resolved in this session to **`1372a80c59c8d3384c64adac49a735f6eb4bffc4`**. The task metadata records earlier commit `f6987a17f665211747ab89c3e8f7a82a9b7a26fb`, whose `source.go` Git blob matches the current ref's Git blob SHA `4ef0395a1152811bc02099ae87a698529d2aa1cb`. Branch created from the live, observed integration commit. This report does not assert that the ref will not advance later.

PROMPT-ID p1-os-exactpaths a1 6b679b945e5a493e

## Evidence answers

- E0 / `request_index=0`: **`aed462efcd617bd3805951c3b4aa3c21ef714a7d164e5ffa3e976c3f9bb88cf1`** — SHA-256 of exact UTF-8 file bytes for `src/w8wave/musesource/source.go` at `bridge/integration`, independently computed from fetched bytes with SHA-256; known `abc` test vector matched.
- E1 / `request_index=1`: **`func Build(queue []byte, cfg Config) ([]byte, []byte, error) {`** — verbatim line 340 without newline.

## Changes

All GitHub writes used explicit branch `bridge/p1-os-exactpaths/a1`, based on `1372a80c59c8d3384c64adac49a735f6eb4bffc4`. No edits to `main`, integration, manifests, schema, inbox or another worker's outbox.

1. `src/w8wave/musesource/proto1_exact_paths.go`: new `BuildExact`; exact file-name and symlink checks; full-queue validation; real builder registration/expected/ledger checks; pre/post snapshots; at-most-two-seat cap retaining `Config.MaxInFlight`; ordered Muse wire and canonical hashed sidecar. Legacy `Build` and worker schema unchanged.
2. `src/w8wave/musesource/proto1_unit_test.go`: one discoverable `TestProto1Exactpaths` with real temporary bridge/ledger registrations, positive independent hash/wire checks, fixed-seed order, two goroutines with barrier, read-only filesystem sink spy, and the named refusal fixtures.
3. `docs/spec/p1_os_exactpaths.md`: interface, field ordering, refusal taxonomy, budgets, source line citations, defects outside exclusive paths, tests and limitations.
4. `.wavemind/bridge/outbox/chatgpt/p1-os-exactpaths/a1/report.md`: this evidence and limitation report.
5. `.wavemind/bridge/outbox/chatgpt/p1-os-exactpaths/a1/result.json`: required canonical identifiers and evidence answers; `sha256` metadata placeholders stay `null` as requested.

Initial three implementation files were read back through the GitHub connector at `bridge/p1-os-exactpaths/a1` and matched the submitted content exactly. No further files are authorized.

## Test output observed

The prescribed shell gate was attempted as written from the available local scratch area (the repository is **not** checked out there), returning exit **1**, with no Go test listing or run:

```text
taskset: failed to set pid 658's affinity: Invalid argument
```

This environment permits CPU IDs **0–4**, not the required **10–14**, and provides `/usr/local/go/bin/go` version **go1.23.2** while `go.mod:3` requires **go1.26.0**. Consequently: **BLOCKED: GATE_ENVIRONMENT**. Go test green status is **AUSENTE**. No `TestProto1Exactpaths` pass/fail, revision-bound green receipts, test execution counts, mutation kills/survivors/equivalents, VM timing, host metrics, cost, runtime publication, or actual seat state is claimed. The source and owned test files were formatted locally with `gofmt`, but formatting is not a passing test. Target tests are enumerated in the design note; mutation denominators and results are **null/AUSENTE**, not zero. Host reruns remain AUSENTE.

The gate required for collection (not verified green):

```bash
bash -c "env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH go test -list '^TestProto1Exactpaths$' ./src/w8wave/musesource/ | grep -Fxq TestProto1Exactpaths && env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH go test -count=1 ./src/w8wave/musesource/ -run '^TestProto1Exactpaths$' -v"
```

## Limitations

This is a **draft and blocked implementation**, not a verified delivery or acceptance receipt. Do not count the attempted gate as a passed control or any mutation as killed. GitHub review and a suitable VM (Go 1.26, cores 10–14, actual current checkout) must run the exact gate before integration. All registered metadata checks use real bridge validators, but a stable path snapshot does not provide an atomic filesystem transaction. Newly created output file paths may not exist at preflight; the grant names are registered, not filesystem capabilities.

`PRODUCTION_DEFECT` (outside write grant): the legacy `Build` marshals map-based wire objects in alphabetical field order at `src/w8wave/musesource/source.go:373-380,395`, unlike the `w8muse.Item` struct ordering at `src/w8muse/driver.go:18-23`. The new entry point normalizes its own wire and source hash, without altering legacy behavior.

## ABSENT

- Executed and passing specified VM gate: **AUSENTE** (affinity error and outdated local toolchain).
- Host rerun, integration merge, external publication and acceptance verdict: **AUSENTE**.
- Mutation-kill denominator, survivors, equivalences and invalid controls: **AUSENTE** (TARGET fixtures only).
- Independent in-driver publisher/sink injection, a verified repository-root capability on `Config`, an authoritative seat-credit API, and any `MaxWaveTasks` producer function: **AUSENTE** from bound sources; none was invented.
- Evidence of application launch, network transports, frame files, guest inference, new producer gates, execution costs or timings: **AUSENTE**.

Status: **BLOCKED: GATE_ENVIRONMENT** pending real VM gate, even though branch writes were confirmed. PR is for review, not acceptance.
