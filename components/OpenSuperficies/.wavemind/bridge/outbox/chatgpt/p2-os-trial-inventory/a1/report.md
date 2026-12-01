# p2-os-trial-inventory a1 — ChatGPT Area F builder report

## Source evidence

- Repository: `oguirado/OpenSuperficies`. Explicit read ref `bridge/integration`, resolved with GitHub connector to commit `94bafd1d57513712492289096bfe5f67640c4687` (task-card metadata recorded `cd61dc19a10a06222206031faecd9740ae9f3218`; the branch advanced, so the actual observed commit is reported).
- Required bytes actually read from `bridge/integration` via `mcp__GitHub__fetch_file` for `.wavemind/bridge/inbox/chatgpt/p2-os-trial-inventory/a1/task.md`, `task.json`, `src/w8wave/aggregator/aggregator.go`, `go.mod`, and `src/workerbridge/json.go`. Origin `bridge/integration` contained every required dependency; no local-only source path was used.
- Source inventory blob SHA (Git object, not SHA-256): `26f5fe18ba7d1c08bad2f0bedafbb8e2bde46d70` (`aggregator.go`), 55,062 characters. The SHA-256 below was computed over those UTF-8 file bytes by an independently self-tested SHA-256 implementation (empty/`abc` controls passed).
- Host-independent external control verification: Python stdlib base64 decode, placeholder expansion, compact JSON re-encode and SHA-256 exactly matched `cc7a8b9e12fb11b1a38a27122dc1241028c3cfa8e306409da24709e69a3ba6e9` (inventory) and `f645d38f21ee759525d0d419bcc917706852f2d8bc3b1b55864196ef3daa2b4b` (observation). A standalone Go 1.23.2 stdlib serializer probe also confirmed both exact bytes and SHA-256 controls: inventory 347 bytes, observation 509 bytes. The repo Go test file asserts the same fixed controls; the repo Go tests were not executable on this local host.

## Evidence answers

- E0 (request_index 0, exact bytes `src/w8wave/aggregator/aggregator.go`): `17ab3a799cfaed79e2bb740a21ab6167b0b640f6ceef10a053bac18956167507`.
- E1 (request_index 1, line 324 verbatim without newline): `func ComputeIdentity(r ReproRecord, hashFn HashFunc) (ReproIdentity, error) {`.

## Changes

All writes use explicit branch `bridge/p2-os-trial-inventory/a1`, created from observed commit `94bafd1d57513712492289096bfe5f67640c4687`. The following files were committed through the connected GitHub `create_file` endpoint; each was read back at that branch and compared byte-for-byte with the authored snapshot:

- `src/w8wave/p2trialinventory/contract.go`: new host-held HMAC provenance boundary, ordered strict inventory and observation decoders, independently sealed trial obligations, full execution and suite pins, baseline comparison projection, complete farm bundle reducer, idempotent exact re-delivery and fail-closed HOLD/conflict gate.
- `src/w8wave/p2trialinventory/p2_unit_test.go`: exact-name `TestProto2Unit`; 15 deterministic top-level subtests and several table-driven negative scenarios, independent literal obligations and comparison projection and frozen external vectors, real parser/custody/hashing and zero I/O code path.
- `docs/spec/p2_os_trial_inventory.md`: frozen API with source-line anchors, schemas, refusal mapping, provenance predicates, independent oracles, comparability invariants, non-claims.
- `.wavemind/bridge/outbox/chatgpt/p2-os-trial-inventory/a1/report.md`: this evidence and limitations report.
- `.wavemind/bridge/outbox/chatgpt/p2-os-trial-inventory/a1/result.json`: exact bridge-result-v1 metadata and evidence answers, all sha256 slots intentionally null.

Per-file content commits are expected on this connector, which exposes explicit-branch Contents writes; branchless tree/commit APIs and `main` were not used. This preserves the restriction to exactly the five permitted write paths. GitHub readback confirmed exact byte equality for the first three files. No merge was attempted.

## Test output observed

### Exact acceptance gate and prior VM limitations

The exact gate from the task metadata, without changing any parameter:

```sh
bash -c "env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH bash -euo pipefail -c 'mkdir -p /workspace/.gotmp; export GOTMPDIR=/workspace/.gotmp; go test -list ^TestProto2Unit$ ./src/w8wave/p2trialinventory/ | grep -Fx TestProto2Unit; go test -count=1 ./src/w8wave/p2trialinventory/ -run ^TestProto2Unit$'"
```

The earlier local VM invocation failed before Go with `taskset: failed to set pid 671's affinity: Invalid argument`. This sandbox has Go 1.23.2, not the repository's Go 1.26.0; the standalone exact host gate is **AUSENTE**, not a claimed local pass. Historical push-run #39614326960 failed before Go at `mkdir: cannot create directory ‘/workspace’: Permission denied`; this historical failure remains acknowledged. The later PR gate ran successfully.

### Independent local unit controls (isolated offline copy)

The production `contract.go` and `p2_unit_test.go` copy exactly matched published GitHub blob hashes `3aae50e02da9a9a2f033e021765e99447218df3b` and `c51c787ff9aa04c112f2616daf146681dfce32c7`. The copied real merged `src/workerbridge/json.go` matched blob `d03b729e4f537f2931c23252125334f7bc27f53e`, with no mock of the parser, reducer, hashing or provenance. The temporary standalone module used a Go 1.23 directive solely for compatibility testing, not a change to the repository. No network, external modules or media I/O were used.

```sh
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off go test -list '^TestProto2Unit$' ./src/w8wave/p2trialinventory/ | grep -Fx TestProto2Unit
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off go test -count=1 ./src/w8wave/p2trialinventory/ -run '^TestProto2Unit$'
```

Observed output after restoring the healthy original files:

```text
TestProto2Unit
ok   opensuperficies.local/srf/src/w8wave/p2trialinventory  0.034s
```

The exact entrypoint executed **15/15 passing named subtests**: three positive-only controls plus twelve negative/mixed controls (including several additional table-driven scenarios). Each covered outcome was checked against its test's concrete oracle; these counts are not live farm trials or an exhaustive negative denominator. Previously observed independent Python and Go stdlib JSON-vector checks matched SHA-256 `cc7a8b9e12fb11b1a38a27122dc1241028c3cfa8e306409da24709e69a3ba6e9` and `f645d38f21ee759525d0d419bcc917706852f2d8bc3b1b55864196ef3daa2b4b`.

A separate semantic mutation experiment modified **only isolated temporary copies**; each test mutant compiled and failed a targeted required subtest. Valid=**6**, killed=**6**, infra/timeouts/invalid sites excluded. Mutations: duplicate conflict acceptance; bypassed host MAC; foreign farm/commit acceptance; missing-population success; unknown-case admission; changed-image comparability. Healthy original rerun succeeded; the committed source was never mutated.

### CI evidence

- PR URL: https://github.com/oguirado/OpenSuperficies/pull/80 ; head `bridge/p2-os-trial-inventory/a1` and base `bridge/integration`. GitHub PR metadata confirms it is open and the five changed files are exactly the allowed write paths; no merge was performed.
- **SUCCESS**: https://github.com/oguirado/OpenSuperficies/actions/runs/39620475740 ; workflow `bridge-gate`, event `pull_request`, head SHA `17a16e2ab43cbc9d61ab77b0cc41699775b6bb74`, job ID `119292272034` (`gate`), Go 1.26.0. The acceptance step and the whole run completed **successfully**. The exact gate logged:

```text
2026-10-21T14:51:23.6634360Z ##[group]bash -c "env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH bash -euo pipefail -c 'mkdir -p /workspace/.gotmp; export GOTMPDIR=/workspace/.gotmp; go test -list ^TestProto2Unit$ ./src/w8wave/p2trialinventory/ | grep -Fx TestProto2Unit; go test -count=1 ./src/w8wave/p2trialinventory/ -run ^TestProto2Unit$'"
2026-10-21T14:51:33.2615704Z TestProto2Unit
2026-10-21T14:51:33.2616603Z ok   opensuperficies.local/srf/src/w8wave/p2trialinventory  0.011s
2026-10-21T14:51:33.2617660Z ##[endgroup]
```

- Historical red push run on the same code SHA: https://github.com/oguirado/OpenSuperficies/actions/runs/39614326960 ; `/workspace` permission denied before Go. The later PR run is green on the PR merge; both observations are retained.
- This report update triggers a later revision's check. Its conclusion must be read separately after publication and must not be invented here.

## Limitations

The successful PR CI is the applicable GitHub Actions gate and is **not** the conductor's authoritative aarch64 host acceptance. No live farm, transport, capsule boot, host inference, deadline authority or runtime authority was exercised. Host-only HMAC key provisioning is an external trusted custody boundary, not an API granting guest authority. The source/report/result files were written only via explicitly branched GitHub Contents calls. The connector creates per-file commits; no branchless tree/commit APIs or modifications to main, integration, other agent files or sealed manifests. An open PR is a collection artifact, not a merge or formal acceptance.

## ABSENT

- Conductor/aarch64 host acceptance and collection receipt: **AUSENTE**.
- Live launcher, deadline authority, production farm transport and timing measurements: **AUSENTE**.
- Standalone local execution of the *exact* Go 1.26 host-root gate: **AUSENTE** (the later PR CI ran that gate successfully).
