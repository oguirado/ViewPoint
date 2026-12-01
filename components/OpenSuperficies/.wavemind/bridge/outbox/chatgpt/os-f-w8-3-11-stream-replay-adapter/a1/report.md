# Stream replay adapter — task os-f-w8-3-11-stream-replay-adapter a1

## Source evidence
GitHub connector reads explicitly targeted `bridge/integration`: task.md, task.json, src/workerbridge/json.go, src/orchestratorbook/wal/wal.go, src/orchestratorbook/arrendador/arrendador.go, src/w8muse/protocol.go and docs/design/W8_WORKER_BANK.md. The current resolved tip was `53df5672ba3b018db1c9ce5bc29317e5eee94676`, not the older `457aa6b598df9f36b06573a337dad53752930387` recorded in the task metadata. The worker branch starts at the observed tip. No sealed source was modified.

## Evidence answers
- E0, request_index 0, SHA-256 of src/workerbridge/json.go: `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb`
- E1, request_index 1, SHA-256 of src/orchestratorbook/wal/wal.go: `6fd8ef7360b67c7287157c4a0fe4377a1f2c87fcc9180fd29f0315f08e580e83`

Both digests came from complete connector-returned source contents encoded as UTF-8; the SHA-256 implementation passed the standard abc vector.

## Changes
- src/w8evidence/streamreplay/adapter.go: offline host adapter; fakeable Verifier, BodyStore, Journal, Sink, Clock and bounded Bus ports; full-body authentication, contiguous durable replay, collision quarantine, downstream-gated deletion and independent bounded STOP control lane.
- src/w8evidence/streamreplay/identity.go: semantic-only reproduction identity using the existing workerbridge canonicalizer; w8-repro-v1 domain, 8-byte big-endian canonical length, full-byte collision comparison and append-only paid-attempt witness union.
- src/w8evidence/streamreplay/adapter_test.go: offline in-memory fakes and deterministic positive/refusal tests.
- .wavemind/bridge/outbox/chatgpt/os-f-w8-3-11-stream-replay-adapter/a1/report.md: source and test report.
- .wavemind/bridge/outbox/chatgpt/os-f-w8-3-11-stream-replay-adapter/a1/result.json: protocol collection result.

## Test output observed
Executed locally in an isolated temporary module: `go test -race -p 5 -count=1 -v ./src/w8evidence/streamreplay/...`. Ten test functions passed, final output: `PASS` and `ok opensuperficies.local/srf/src/w8evidence/streamreplay 1.013s`. All three GitHub source files were read back on the explicit task branch; their Git blob IDs matched the tested local originals.

Positive controls passed: predecessor releases held successor, same-sequence replay is idempotent, separate sender progresses under flood, unresolved intent can be retried, distinct provenance witnesses accumulate, and canonical identity domain/length checks pass.

Every required must-FAIL fixture rejected the forbidden outcome:
- Gap acknowledged: no acknowledgement.
- Changed replay merged: quarantined, code 6.
- Forged sender: refused, code 5.
- Stale epoch: refused, code 5.
- Truncated body: quarantined, code 6.
- Early body deletion: prevented until durable downstream confirmation.
- Hash collision merged: distinct full canonical identities remained separate.
- Flood starving STOP: STOP delivered through independent control capacity ahead of full data lane.

Additional tests refused unavailable body/policy, storage-mark faults, malformed speech act and invalid bounds. Static forbidden-pattern scan returned no matches.

## Limitations
The local tests used Go 1.23.2 and a small in-memory workerbridge stub because the repository declares Go 1.26.0. They validate this offline adapter but do not constitute the official repository test gate, whose outcome is not known here. Actual production verifier, body store, bus, durable journal/sink, and downstream acknowledgement implementations must be supplied and reviewed. The adapter does not register any extensions or modify reserved infrastructure. Host authority remains HOLD until review and merge.

## ABSENT
Actual repository Go 1.26 acceptance run, host integration, real durable downstream acknowledgement, Docker or microVM execution, and acceptance certificate: AUSENTE.
