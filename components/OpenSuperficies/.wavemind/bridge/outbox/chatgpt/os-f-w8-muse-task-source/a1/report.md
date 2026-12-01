# W8 Muse task source — os-f-w8-muse-task-source a1

## Source evidence

- Repository: oguirado/OpenSuperficies.
- Explicit read ref on every source fetch: bridge/integration.
- GitHub ref resolution observed commit: a708a46fb64b1d55f06337e6c3ce2045682eddd1.
- The task card/task metadata named b6bd02c49c855191f51507050054b35521207c1c as its earlier observed source commit. The actual ref resolution was **different**; this report uses the commit observed from GitHub.
- Read task.md and task.json at the assigned inbox at ref bridge/integration, and all seven bound paths at that ref:
  - src/w8muse/driver.go
  - src/w8muse/registration.go
  - src/w8muse/protocol.go
  - src/w8muse/README.md
  - cmd/srf-w8-muse/main.go
  - src/workerbridge/json.go
  - docs/design/W8_WORKER_BANK.md
- Branch created from that resolved GitHub commit: bridge/os-f-w8-muse-task-source/a1.
- GitHub connector read-back of all six implementation/test/fixture files at the task branch succeeded.

## Evidence answers

- E0 (request_index 0), SHA-256 of exact bytes of src/w8muse/driver.go at bridge/integration: 0872d3ab9f1385e2bb1d14f3fa0f272aeead33ce77e6c21e0a65d7d380fe1a33. Calculated from the connector-returned ASCII file text using SHA-256 validated against the abc test vector.
- E1 (request_index 1), driver.go line 18: type Item struct {
- E2 (request_index 2), cmd/srf-w8-muse/main.go line 63 (leading TAB preserved below):
    
    	var items []w8muse.Item
- E3 (request_index 3), registration.go line 21:
    
    var taskPattern = regexp.MustCompile(`^[a-z0-9]+(?:-[a-z0-9]+)*$`)
- E4 (request_index 4), protocol.go line 17: const MaxHeader = 1 << 20

## Changes

- src/w8wave/musesource/source.go — bounded strict queue/brief parsing, passive freezing, read-only builder registration and lease checks, bounded credit admission, strict wave validation, hashed manifest.
- src/w8wave/musesource/source_test.go — three-line strict-decoder deterministic control, SHA checks, credit admission, refusal conditions, fixtures and 65-item/oversized/unregistered cases.
- src/w8wave/musesource/README.md — source CLI usage, W8 versus operator queue semantics, resource and seat admission controls.
- cmd/srf-w8-muse-source/main.go — offline CLI and exclusive manifest-first, wave-last file publication.
- cmd/srf-w8-muse-source/main_test.go — command refusal and exclusive-file checks.
- testdata/w8wave/musesource/cases.json — must-FAIL negative fixtures.
- .wavemind/bridge/outbox/chatgpt/os-f-w8-muse-task-source/a1/report.md — this evidence report.
- .wavemind/bridge/outbox/chatgpt/os-f-w8-muse-task-source/a1/result.json — normalized result envelope.

All paths are within the task's exclusive write areas plus its two assigned outbox deliverables.

## Test output observed

**No Go unit test ran against the actual repository checkout in this ChatGPT VM.** The sandbox contains the uploaded prompt but not the repository source tree or go.mod. This VM exposes 5 CPUs (VM observation), so CPU 0 was selected instead of the conductor's CPU 10-14 target.

Attempted [VM]:

    taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/musesource/... ./cmd/srf-w8-muse-source/...

The Go tool returned process rc 1 **before tests started**, reporting:

    pattern ./src/w8wave/musesource/...: directory prefix src/w8wave/musesource does not contain main module or its selected dependencies
    pattern ./cmd/srf-w8-muse-source/...: directory prefix cmd/srf-w8-muse-source does not contain main module or its selected dependencies

Three attempted local grep probes each returned rc 2, "src/w8wave: No such file or directory", **not** a passing acceptance gate. A separate read-only text scan of source package files fetched from the task branch found none of the forbidden patterns, but cannot substitute for the orchestrator-side host grep.

Individual outcomes (all AUSENTE — NOT RUN):

| Test | Observed |
|---|---|
| TestPositiveThreeLineQueueStrictDeterministic | AUSENTE (not run) |
| TestCreditCapNoSecondWave | AUSENTE (not run) |
| TestMustFailFixtures (four fields, relative path, duplicate ID, unknown output field, guest inference) | AUSENTE (not run) |
| TestAdditionalMustFailCases (oversized brief, 65 items, unregistered task, guest inference) | AUSENTE (not run) |
| TestExitCodeNormalization | AUSENTE (not run) |
| TestInvalidQueueLeavesNoOutput | AUSENTE (not run) |
| TestOpenWaveIsIndeterminate | AUSENTE (not run) |
| TestExclusivePublicationCannotOverwrite | AUSENTE (not run) |
| TestInvalidCLIArguments | AUSENTE (not run) |

The conductor must execute the exact prescribed host gate on the real repository before acceptance.

## Limitations

- Source-only submission. No live model, seat call, runner, network operation or W8 host measurement was performed.
- Seat readiness and existing-wave state must be established by an authoritative external operator/controller. The CLI fails closed without --seat-ready; setting that flag is not itself evidence of seat availability.
- The source only writes wave and frozen manifest, and does not create registration or dispatch to a runner.
- Isolated positive tests inject a read-only registration-check fake; production Build validates the real bridge.
- The external designs W8X_DESIGN_v2 and W8_PHASE2_DESIGN_v3.1 were not included. Only the restated objective and bound source files were available.
- Corrective commits followed the initial per-file commits for source.go and README.md, all on the same task branch. No write to main or any excluded path.
- A pull request collects work but does not certify acceptance.

## ABSENT

- Actual Go test PASS/FAIL results and passing acceptance gate: AUSENTE.
- Verified live free-seat count, open-wave reconciliation and host dispatch: AUSENTE.
- Full external design files: AUSENTE.
- W8 production timings or benchmark measurements: AUSENTE.
