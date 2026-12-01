# P1 OS Switchboard / a1 — builder report

**Status: BLOCKED: VM_GATE_UNAVAILABLE.** Implementation and focused named tests have been authored. The mandatory Go 1.26 / CPU 10–14 gate cannot be run in this environment; this report is neither a green VM/host test receipt nor permission to merge. A pull request is a collection artifact, not acceptance.

## Source evidence

- Repo: `oguirado/OpenSuperficies`. GitHub connector `fetch_file` explicitly read `bridge/integration` for `.wavemind/bridge/inbox/chatgpt/p1-os-switchboard/a1/task.md`, `task.json`, and all six bound sources (`src/w8wave/switchboard/types.go`, `adapter.go`, `body.go`, `room.go`, `switchboard_test.go`, and `go.mod`). No reading from default branch.
- GitHub ref resolution: `refs/heads/bridge/integration` commit **`8784670c024e9869242ceb7503a02ecf221adb9e`**, observed at runtime. Module path `opensuperficies.local/srf`, directive `go 1.26.0`.
- **SOURCE_REVISION_DIFFERENCE:** bound `task.md` / `task.json` mention `902f3c3c4a7e622a6d886178b8bc52546b6c7b15`, which differs from the actual observed live ref. Branch creation used the observed current head; no revision-bound producer green receipt for either commit was observed.

## Evidence answers

- E0 / request_index 0: **`59aeedf90704b1e89291f0ab355c0080ce0905212805d02f241bf163f8b46394`**, SHA-256 of exact bytes of `src/w8wave/switchboard/types.go` fetched as base64 with explicit `ref=bridge/integration`, computed independently; independent implementation cross-checked with SHA256 standard empty and abc vectors.
- E1 / request_index 1: **`func ParseSpeechAct(raw []byte, g Grant) (SpeechAct, error) {`**, verbatim line 104 of that same file, without line terminator.

## Changed paths and purposes

1. `src/w8wave/sbbridge/coordinator.go` — host-only, live epoch-fenced coordinator over existing adapter and parser; strict Grant/source matching; finite ingress policy; complete-body integrity, media guard, replay/gap/quarantine; STOP and cursor/A-completion accountancy.
2. `src/w8wave/sbbridge/proto1_unit_test.go` — one discoverable `TestProto1Switchboard` test using real parser and adapter against purely in-memory transport, independent expected source/hashes, adversarial must-FAIL checks, no-persistence spy, and barrier-controlled multi-sender fairness.
3. `docs/spec/p1_os_switchboard.md` — protocol field/port ordering, refusal taxonomy, positive and negative fixtures, source coordinates, budgets, AUSENTE capabilities and out-of-grant defects.
4. `.wavemind/bridge/outbox/chatgpt/p1-os-switchboard/a1/report.md` — this actual source/test/limitations report.
5. `.wavemind/bridge/outbox/chatgpt/p1-os-switchboard/a1/result.json` — required one-line bridge-result-v1 identifiers, E0/E1, source-bound nonce, artifacts, unknown hashes null.

All GitHub writes use the branch `bridge/p1-os-switchboard/a1` explicitly. No deletion, rename, module change, producer change, inbox, main, STATE or sealed protocol modification was requested or performed. No frames on disk, X, Xvfb, docker, network process or guest execution.

## Test output actually observed

- **Local offline synthetic-stub compile smoke only:** `go test -run '^TestDoesNotExist$' ./src/w8wave/sbbridge/ -v` emitted `PASS` and `ok ... [no tests to run]`. The stub imitates API shapes and **is not the actual producer**, hence this result does not demonstrate correctness against the repository. It is neither an independent positive control nor a valid mutant kill.
- **Mandatory literal gate attempted in the local VM:** failed with exit status 1 and `taskset: failed to set pid 2407's affinity: Invalid argument`. Installed Go here is `go1.23.2 linux/amd64`; allowed local CPU affinity is `0-4`, while required command pins CPUs `10-14` and source declares Go 1.26. The complete repository and revision-bound producer receipts are not present as a local checkout. Therefore the actual anchored test was NOT discovered or executed against the bound source.
- **TARGET only, not measured:** one authenticated status/repro positive, 15 named must-FAIL subtests, 9 invalid-policy subcases, 1 pending-repro negative, and one deterministic two-sender barrier/fairness positive. These are authored fixture counts, not executed pass/fail statistics. Real complete-body and parser checks require an authentic Go 1.26 source environment.
- **Mutation campaign:** AUSENTE. Kills `null` / denominator `null`; survivors `null` / denominator `null`; equivalents `null` / denominator `null`; invalid controls `null` / denominator `null`. An empty run, skipped gate, compile prerequisite failure or crash is NOT a mutant kill. VM timings, host reruns, proof cost, producer receipts and acceptance are AUSENTE/null, not zero.

## Limitations and PRODUCTION_DEFECT notes

- **BLOCKED: VM_GATE_UNAVAILABLE.** No real named green test receipt, revision-bound producer green run, mutation score or host acceptance. Work must not be treated as merge-ready solely because these files exist.
- Deployed `EpochAuthority` and production completion attestation are not described in bound producer files: AUSENTE. Host must serialize epoch/grant changes against coordinator admission and expose only the guarded entrypoint. The media guard rejects obvious pixel/frame/STATE leaks and large encodings; cryptographic proof against arbitrary steganography or a native signed frame-free classifier is AUSENTE.
- **PRODUCTION_DEFECT outside grant:** `src/w8wave/switchboard/adapter.go:333-352` stores source body in host memory before the native fetch; a failed native body check blocks publication but may leave stored memory. No out-of-scope adapter edit.
- **PRODUCTION_DEFECT outside grant:** `adapter.go:302-310` charges direct adapter replays to flood quota; coordinator short-circuits authenticated byte-identical replays on the guarded path.
- **PRODUCTION_DEFECT guarded locally:** `adapter.go:353-355` stamps `RoomEpoch` without checking caller's current authenticated room epoch; coordinator explicitly checks the fresh host snapshot prior to dispatch.

## ABSENT

Native producer activation receipts, signed bus/room epoch authority, atomic cross-process epoch/grant swaps, authentic source checkout with Go 1.26 / CPU 10–14 gate, actual named unit test results, mutation score, host rerun, timings/costs, and orchestrator decision: **AUSENTE**.

**Collection target:** one draft PR `bridge/p1-os-switchboard/a1` into `bridge/integration`, never main. Collection is not acceptance.