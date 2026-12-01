# W8-P2-06 OpenSwitchboard switchboard extension — attempt a1

## Source evidence

- PROMPT-ID `os-f-w8-p2-06-switchboard-ext a1 d53d3de0423698e1` [CITED]; task.md and task.json were read at explicit `bridge/integration` with the GitHub connector.
- Bound source paths read explicitly at `bridge/integration`: `contracts/worker/os.cu.worker-task.v1.schema.json`, `docs/design/W8_WORKER_BANK.md`, `docs/design/w8d/W8_AMENDMENTS.md`, `docs/design/w8d/packs/D4.md`, `docs/design/w8d/math/M7.md`, `docs/design/w8d/math/M9.md`, `docs/design/w8d/synth/S3_FOLDIN.md`, `src/workerbridge/json.go`, `src/orchestratorbook/arrendador/arrendador.go`, `src/orchestratorbook/wal/wal.go`, `scripts/ng/sbd-prueba.sh`, `AGENTS.md`. The C3 protocol and its Python reference tests were additionally fetched read-only from `bridge/os-w8d-c3-switchboard-protocol/a1`.
- Historical task metadata identified `af7226e654dc38ee9658641382564f0be5e3ee8d`; the explicit `bridge/integration` head was later resolved to `a708a46fb64b1d55f06337e6c3ce2045682eddd1` and the permitted task branch was created from that observed SHA. After branch creation, the integration head advanced to `f12821e24f24e540bea5fba46986bd9ff52c7d34`. All four evidence source blobs were fetched again at explicit `bridge/integration` with unchanged blob SHAs; evidence lines below refer to that confirmed content. No protected reference was modified.
- The schema E0 hash is SHA-256 of the exact UTF-8 bytes returned by `GitHub.fetch_file` at explicit `bridge/integration`, independently computed using a SHA-256 implementation with a known test-vector check [CITED].

## Evidence answers

| Request | Exact answer |
|---|---|
| E0 | `8fff6785748d226c1651212da2e891a71ab29b9101d098f9050e98c23ad35e3d` |
| E1 | `    "speech_act": {` |
| E2 | `        "body": {` |
| E3 | 3. Communication = OpenSwitchboard (scr-sbd-* pieces: conectar, conferencia, buzon, actuar, vigia-enjambre). DEFAULT independent workers posting structured results to a mailbox + one aggregator; ROOMS only when sharing improves outcomes (a finding re-targets related workers); structured speech acts (finding, repro, affected, status), never free chat; vigia-enjambre flags stuck/duplicate workers for reassignment. |
| E4 | Clone, `.git`, caches, tmp, the stdout/stderr rings and patch staging live in capsule tmpfs, as do UI frames under `/dev/shm` inside the capsule. With swap at 0 (memswap = mem, GC `GC:161`), untrusted code is never paged to NVMe. Frames never touch disk. Evidence is capped at 102400 bytes per attempt, receipt first. The base image carries no secrets, no frames and no repository code (schema constants). |
| E5 | func (a *SrfArrendador) RevocarCapsula(capsula string) error { |

## Changes

- `src/w8wave/switchboard/types.go` — strict closed speech-act validation with original byte retention; sidecar, C3 normalizer and canonical repro identity validation; SHA-256 [VM local] `{sha[p]}`.
- `src/w8wave/switchboard/body.go` — host-only content-addressed in-memory and durable-directory body stores, no-replace publication and full-body integrity; SHA-256 [VM local] `{sha[p]}`.
- `src/w8wave/switchboard/room.go` — grant-scoped topic rooms, exclusive memberships, terminal obligations and nonforgeable room opening markers; SHA-256 [VM local] `{sha[p]}`.
- `src/w8wave/switchboard/adapter.go` — mailbox/topic/whisper transport ports, native mapping, authenticated lease and attestation checks, pulse quotas, STOP lane, replay, fair draining, watchdog and arrendador fencing request; SHA-256 [VM local] `{sha[p]}`.
- `src/w8wave/switchboard/switchboard_test.go` — stdlib-only fake-clock, fake-transport, fake-verifier and store fixtures, all JW8D-06 vectors and regression checks; SHA-256 [VM local] `{sha[p]}`.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-p2-06-switchboard-ext/a1/report.md` — this source/evidence/limitations record.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-p2-06-switchboard-ext/a1/result.json` — canonical bridge-result-v1 envelope with null SHA fields, exact identifiers and source nonce; committed last.

No frozen schema, inbox, other worker's files, unrelated package, `go.mod`, `go.sum`, runtime script or protected branch was modified.

## Test output observed

Execution context: local standalone build scaffold, `go version go1.23.2 linux/amd64` [VM], original repository uses Go `1.26.0` [CITED]. The local scaffold substitutes a narrow `workerbridge` parser implementation because the full repository was unavailable in the VM; the committed code imports the actual merged repository package, not this test stand-in. Only the five source files above are published.

- `! grep -rnE 'docker (run|cp)|"run"' src/w8wave` — pass, rc `0` [VM].
- `! grep -rn JournalCreate src/w8wave` — pass, rc `0` [VM].
- `! grep -rn '"os/exec"' src/w8wave` — pass, rc `0` [VM].
- `taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/switchboard/...` — pass, rc `0` [VM]. The VM exposes five CPUs (less than fifteen), so `-c 0` follows the provided fallback [CITED]. This is the prescribed Go test gate with VM CPU-mask substitution, not a host Go 1.26 gate result.
- `taskset -c 0 env -u OS_CU_TEST go vet ./src/w8wave/switchboard/...` — pass, rc `0` [VM].
- `gofmt -l src/w8wave/switchboard/*.go` — no unformatted files [VM].

Individual top-level test observations (each **PASS** [VM]):

- `TestJW8D06TwentyTwoGoldenVectors` — PASS [VM].
- `TestMalformedExactBytesAndBase64Refusals` — PASS [VM].
- `TestBodyStoresContentAddressAndNoReplace` — PASS [VM].
- `TestReplayGapEquivocationAndFullTransport` — PASS [VM].
- `TestAdmissionFencingFloodAndIndependentStop` — PASS [VM].
- `TestRoomAuthorizationConferenceAndWhisper` — PASS [VM].
- `TestNativeOutageVerifierScoreAndWatcher` — PASS [VM].
- `TestCanonicalReproMatchesC3Golden` — PASS [VM].
- `TestReadCursorRejectsForgedEpochOrNativeAct` — PASS [VM].
- `TestForgedRoomAndFairDrain` — PASS [VM].
- `TestReproRefusesUnboundIdentityAndUnsafePaths` — PASS [VM].
- `TestExitCodesDoNotEmitOne` — PASS [VM].

The JW8D-06 test includes all 22 named valid/invalid cases [TARGET/CITED]. The C3 repro golden is 761 bytes [TARGET] with digest `4e4d3b0b2679041be017a73ffb043bec9674aecf368dc57392e3b03b5d316934` [CITED], using `w8-repro/1` without a length prefix.

## Limitations

- Native OpenSwitchboard Go client, deployed native checker, live host identity transport, verifier/Merkle attestation provider and deployed backend parity are **AUSENTE**; this package deliberately defines host ports tested with fakes and does not pretend to integrate a real daemon.
- The P2-05 janitor and P2-07 aggregator implementations are not merged at the task source ref [CITED]; only the consumer-side `Acknowledged` port is used. Deployment must bind actual consumer implementations with authenticated journal boundaries.
- The existing arrendador `RevocarCapsula` is capsule-wide [CITED]. A sibling sharing a capsule prevents reassignment (rc `4` [CITED]) until independently authenticated C2 destination-scoped fencing is available.
- Native bus cursor generation/rotation, production crash recovery and verifier-reconciliation durability remain external prerequisites; a fake port cannot establish these properties.
- The real Go 1.26 repository-specific host gate and full merged `workerbridge` compile are **AUSENTE** from this VM run; the conductor must run them on the actual integration context.

## ABSENT

No evidence was fabricated for the deployed native adapter, host verifier, authenticated retention journal, actual consumer parity, real scheduler rollout, production throughput, costs, production benchmark, or host acceptance. VM pass does **not** certify collection or acceptance.
