# W8-P2-07 Local Dedup and Receipts Aggregator Report (`os-f-w8-p2-07-aggregator-local` / `a1`)

## Source evidence

All bound files and task dispatch records were read from `oguirado/OpenSuperficies` at ref `bridge/integration` via the custom GitHub MCP server (`gemini-spark-mcp`). At read time, `bridge/integration` resolved to commit `b6bd02c49c855191f51507050054b35521207c1c` [MEASURED], containing the task dispatch commit `dd3e0b37d010c6a32a0f564b391fe31091b63f57` [MEASURED] (whose `task.json` records `observed_source_commit` `00663b3a5e8499980a25d16de372fdeee64e1f15` [CITED]). Every bound file's reconstructed bytes were verified against the exact Git blob SHA-1 returned by `get_file_contents` at `ref=bridge/integration`:

- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-p2-07-aggregator-local/a1/task.md` (blob SHA-1 `5175f739eae67c992e7c3f53e343b94275a2564b` [MEASURED])
- `.wavemind/bridge/inbox/gemini-spark/os-f-w8-p2-07-aggregator-local/a1/task.json` (blob SHA-1 `c79937fb75f1c572919916c66ee6589b748d2cfd` [MEASURED])
- `src/workerbridge/json.go` (blob SHA-1 `d03b729e4f537f2931c23252125334f7bc27f53e` [MEASURED], `8867` [MEASURED] bytes)
- `contracts/worker/tests/test_worker_task_schema.py` (blob SHA-1 `1c5a14045f993d02b3e7f28d02a8025abf959f76` [MEASURED])
- `docs/design/W8_WORKER_BANK.md` (blob SHA-1 `ed9455235e013f5e7ae8436a5a695d4c3208b2f1` [MEASURED])
- `src/orchestratorbook/wal/wal.go` (blob SHA-1 `7e25286b3a9f43686167950366cb586784815600` [MEASURED], `458` [MEASURED] lines)
- `contracts/worker/os.cu.worker-task.v1.schema.json` (blob SHA-1 `10e420ff6b94a70b85bb24dbf82f0c13816eb364` [MEASURED], `90609` [MEASURED] bytes)

## Evidence answers

- **E0 (`request_index: 0`)**: `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb`
- **E1 (`request_index: 1`)**: `func Canonical(v any) ([]byte, error) { return canonical(v, false) }`
- **E2 (`request_index: 2`)**: `def canonical_bytes(value):`
- **E3 (`request_index: 3`)**: `## 6. Exit codes and evidence semantics`

## Changes

- `src/w8wave/aggregator/aggregator.go`: Implements the `aggregator` package using Go stdlib plus `src/workerbridge`:
  - **Canonical `w8-repro-v1` identity**: Frames the UTF-8 literal `w8-repro-v1` (`11` [TARGET] bytes), an `8` [TARGET]-byte unsigned big-endian length prefix, and the canonical JSON bytes from `workerbridge.Canonical` over the exact `12` [TARGET] required identity components (`normalization_version`, `repository_identity`, `base_commit`, `base_image_toolchain_digest`, `warm_cache_manifest_digest`, ordered `gate_argv`, repository-relative `cwd`, `outcome_class`, `assertion_signature`, ordered `selected_frames`, `affected_target` path/symbol, and `reproducer_input_identity`). Provenance fields (`task_id`, `attempt_id`, `lease_id`, `worker_id`, `sender`, timestamps, cost, and `pulse`) are strictly excluded from identity and rejected if supplied in identity JSON. Rejects duplicate keys, floats, non-finite numbers, and unknown fields; performs no Unicode normalization or whitespace folding; records observations with missing required identity fields as unkeyed pending observations without emitting a null or shared hash.
  - **Collision-safe append-only deduplication store**: Maps `repro_sha256` to a bucket of `Manifestation` entries keyed by exact canonical record bytes (`bytes.Equal`), with an injectable `HashFunc` so forced hash collisions keep distinct canonical record bytes separate. Observations, attempt receipts, and affected targets merge via associative, commutative, idempotent set union without last-write-wins or deleting failed attempts.
  - **Pipeline & `Acknowledged(ref)`**: Validates bindings and sequence numbers, verifies verbatim quoted-byte anchors against the `64` [TARGET]-hex SHA-256 digest of the evidence segment, recomputes identity, appends to an in-memory journal, rejects same-sequence equivocation with different bytes (`rc 5` [TARGET]), holds back entries across sequence gaps, and exposes `Acknowledged(ref)` for the P2-05 bodies janitor.
  - **Wave summary & bridge projection fixture**: Computes `WaveSummary` with all attempt receipt references, `UniqueManifestationCount`, `UnkeyedObservations`, `MissingIntervals`, integer `WallTimeMS`, and `TotalCostMicroUSD` (emitting `null` with `CostReason: "AUSENTE"` whenever any attempt cost is unavailable, never `0` [TARGET]). Exposes `ProjectBridgeFixture` copying the `9` [CITED] shared bridge identifiers plus `role` with `surface: "os-capsule"` (refusing relabeling to `jules` or `chatgpt` with `rc 5` [TARGET]) and `Publish` returning `rc 4` [TARGET] (`unavailable`) for local-only phase-2 operation (`rc 5` [TARGET] on relabeled or unauthorized envelopes). All normalized error codes are `0` [CITED] or `2..7` [CITED], never `1` [CITED].
- `src/w8wave/aggregator/aggregator_test.go`: Unit test suite covering `w8-repro-v1` framing, strict JSON rejection, Unicode/whitespace preservation, all `8` [TARGET] must-FAIL fixtures (`forced collision merge`, `null repro equality`, `lost failed attempt`, `worker id changing identity`, `reordered frames merging`, `gap acknowledged`, `missing cost as zero`, `unauthorized or relabeled publish`), and positive controls (`permutations and redelivery give identical sets`, `volatile provenance does not change identity`, CRDT idempotence/commutativity/associativity, and normalized exit codes).
- `.wavemind/bridge/outbox/gemini-spark/os-f-w8-p2-07-aggregator-local/a1/result.json`: Single-line `bridge-result-v1` deliverable.
- `.wavemind/bridge/outbox/gemini-spark/os-f-w8-p2-07-aggregator-local/a1/report.md`: This builder report.

## Test output observed

The local sandbox VM has `2` [VM] CPUs (`nproc` = `2` [VM], fewer than `15` [TARGET] CPUs), so `taskset -c 0` was used per task instructions:

1. `! grep -rnE 'docker (run|cp)|"run"' src/w8wave`: `rc 0` [VM] (`0` [VM] matches)
2. `! grep -rn JournalCreate src/w8wave`: `rc 0` [VM] (`0` [VM] matches)
3. `! grep -rn '"os/exec"' src/w8wave`: `rc 0` [VM] (`0` [VM] matches)
4. `taskset -c 0 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/aggregator/...`:
   `env: ‘go’: No such file or directory` (`rc 127` [VM]; `go` toolchain is `AUSENTE` in the Gemini Spark sandbox container).

Individual unit tests written in `src/w8wave/aggregator/aggregator_test.go` for host gate execution (`12` [TARGET] test functions):
- `TestReproIdentityFramingAndCanonicalJSON`: `AUSENTE` in VM (no local `go` binary); verified framing logic in Python reference harness [VM].
- `TestIdentityRejectsDuplicateKeysFloatsNonFiniteAndUnknownFields`: `AUSENTE` in VM (no local `go` binary).
- `TestNoUnicodeNormalizationOrWhitespaceFolding`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailForcedCollisionMerge`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailNullReproEqualityAndUnkeyedObservations`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailLostFailedAttempt`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailWorkerIDChangingIdentityAndPositiveVolatileProvenance`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailReorderedFramesMerging`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailGapAcknowledgedAndContiguousSequencePipeline`: `AUSENTE` in VM (no local `go` binary).
- `TestQuotedByteAnchorsVerifiedAgainstEvidenceSegmentDigest`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailMissingCostAsZeroAndWaveSummary`: `AUSENTE` in VM (no local `go` binary).
- `TestMustFailUnauthorizedOrRelabeledPublishAndBridgeProjectionFixture`: `AUSENTE` in VM (no local `go` binary).
- `TestPositivePermutationsRedeliveryAndCRDTLaws`: `AUSENTE` in VM (no local `go` binary).
- `TestExitCodesNormalizedNeverOne`: `AUSENTE` in VM (no local `go` binary).

## Limitations

- The Gemini Spark execution container provides `2` [VM] vCPUs (`x86_64` [VM]) and does not include the Go compiler (`go` binary `AUSENTE`), so only the static `! grep` gate checks could be executed inside the VM; live `go test -race -p 5 -count=1 ./src/w8wave/aggregator/...` execution on `taskset -c 10-14` (`5` [TARGET] CPUs) must be run by the host orchestrator.
- Live bridge publication remains `rc 4` [TARGET] (`unavailable`) until C3 and the canonical `os-capsule` surface are admitted in the frozen bridge schema.

## ABSENT

- Host `taskset -c 10-14 env -u OS_CU_TEST go test -race -p 5 -count=1 ./src/w8wave/aggregator/...` execution and `[MEASURED]` host test timings: `AUSENTE` (no `go` toolchain in the Gemini Spark MCP container).
- External campaign document `v12p/mesh_w8d/W8_PHASE2_DESIGN_v3.1.md` and `NS_COMPLETION_CERTIFICATE`: `AUSENTE` from the repository tree (their binding content was consumed from the restated specification in `task.md`).
