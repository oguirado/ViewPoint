# P1 OS certificate Area A — builder report (a1)

## Source evidence

Repository `oguirado/OpenSuperficies`. GitHub connector read **explicit `ref=bridge/integration`** for task card, metadata and all five bound source files. The branch-ref API identified the actual starting commit **`1372a80c59c8d3384c64adac49a735f6eb4bffc4`**; task.md/task.json still cite the older `8694c75c0d9e5f5fca30d8d1e8f5c04d21874933`. The worker branch `bridge/p1-os-certificate/a1` was created from the current, explicitly resolved SHA, not the older task-card SHA. This difference is recorded rather than silently reconciled.

- `src/w8wave/certificate/certificate.go`: Git blob SHA-1 `a7cb563f860573675093d2f153f249a9a64f3b8b`; direct UTF-8 file bytes/line 1456 read via `fetch_file(ref=bridge/integration)`; SHA-256 independently calculated (self-tested SHA-256 implementation).
- `src/w8wave/certificate/certificate_test.go`: blob `7db2809162d92fb2024bb470d39461c0d3b65678`.
- `src/w8wave/harvest/types.go`: blob `999323e00f713497c1fd1792304484ce5cd49c66`.
- `src/w8wave/aggregator/aggregator.go`: blob `26f5fe18ba7d1c08bad2f0bedafbb8e2bde46d70`.
- `go.mod`: blob `32540dc88f2a5fabeebca6c9e6c9e6088fa21955` (`go 1.26.0`).
- Task card `.wavemind/bridge/inbox/chatgpt/p1-os-certificate/a1/task.md`, blob `afdef6e1515221b3dd4fbbdf07a8a67f61cae6d2`, and task.json, blob `23d0b02dd924d2290fea17abd756b8d263eb34e2`.

## Evidence answers

- **E0 (request_index 0):** `1e003505335395f9c41e074a8cfc95a0b5d50083a9b80c5d93e21a2abe7653e6` — SHA-256 of the exact returned source text bytes of `src/w8wave/certificate/certificate.go` at `bridge/integration`.
- **E1 (request_index 1):** `type AggregatorPort interface {` — exact line 1456 without newline.

## Changes

1. `src/w8wave/proto1cert/ports.go` — new read-only `AggregatorEvidence` / `HarvestEvidence` ports (`Manifest`, `Snapshots`, `Account`), structural required-field refusals, finite frozen-inventory lineage bound, nested deep copies, normalized upstream errors, and exclusively `certificate.EvaluateFromPorts` for all gate and outcome decisions. No cleanup, publication or persistence API.
2. `src/w8wave/proto1cert/proto1_unit_test.go` — exactly named `TestProto1Certificate`, two independently summed green controls, mandatory must-FAIL evidence mutants plus distinct unresolved-violation, deadline and unknown-activity negatives, missing-input/error taxonomy, deep-copy/alias controls, in-memory side-effect spy, finite cap and fixed-seed barrier concurrency.
3. `docs/spec/p1_os_certificate.md` — type/field order, source coordinates, `rc` taxonomy, accounting closure ≠ success, coverage/origin/lease invariants, frozen budget, independently authored fixture SHA-256 and arithmetic, TARGET mutation inventory, unavailable producer capabilities and outside-grant defects.
4. `.wavemind/bridge/outbox/chatgpt/p1-os-certificate/a1/result.json` — canonicalizable one-line result; evidence answer indices 0/1, exact identifiers and file artifact paths with `sha256:null`.
5. `.wavemind/bridge/outbox/chatgpt/p1-os-certificate/a1/report.md` — this source-bound report.

All writes are scoped to the five exclusive allowed paths on the dedicated branch. No `main` writes or merges are authorized.

## Test output observed

This sandbox provides Go **1.23.2**, CPU affinity **0-4**, and no complete local checkout at the resolved `bridge/integration` commit. A separate local compile-only scaffold with **non-production certificate type stubs** was used solely for syntax/type-shape checking; it is *not* accepted gate, provider, or validator evidence:

```text
$ GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off go test -run '^$' ./src/w8wave/proto1cert/
ok  opensuperficies.local/srf/src/w8wave/proto1cert  0.001s [no tests to run]
$ GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off go test -list '^TestProto1Certificate$' ./src/w8wave/proto1cert/
TestProto1Certificate
ok  opensuperficies.local/srf/src/w8wave/proto1cert  0.003s
```

The **exact prescribed** shell command was also attempted in that scaffold, but CPU binding fails **before Go runs**:

```text
taskset: failed to set pid 2207's affinity: Invalid argument
gate_rc=1
```

This is explicitly **NOT** an exact gate run in the required Go 1.26 VM on the current full repository. VM named-test discovery and anchored verbose run: **AUSENTE**. Revision-bound producer green receipts on host: **AUSENTE**. Host test results: **AUSENTE**. Running code against stubbed gate evaluators would not be a valid positive or negative control and is not counted.

**TARGET** 2 green controls before **11** must-FAIL evidence perturbations (the 8 mandatory plus unresolved-violation, deadline-violation and unknown-activity cases). **OBSERVED** green controls: null; mutation kills: null/11 TARGET; survivors: null/11 TARGET; equivalents: null; invalid controls: null. No mutation outcome is claimed observed; crashes, skips, missing prerequisites and compilation-only tests cannot kill mutants. Host timing, cost and performance proof: null / AUSENTE. No VM timing figure is claimed.

## Limitations

- PR collection is **not** acceptance; host/conductor must apply the owned files to the current source and run the exact specified Go 1.26 `taskset -c 10-14` command. Do not merge on this report alone.
- Strict structural presence can be verified on typed Go records, but a zero-valued non-pointer counter does not distinguish explicitly supplied 0 from an absent producer field. Producers must attest presence; unavailable producer adapters/host receipts cannot be fabricated.
- The TARGET snapshot bound `1+2N` intentionally refuses unbounded heartbeat/no-op series. Producing adapters must compact valid lineages before projection. No retries, live clocks, external exec, network calls, VM launches or disk frames are involved in Area A.
- **PRODUCTION_DEFECT (outside grant):** `src/w8wave/certificate/certificate.go:1494-1505` omits `SchemaStats` when building `EvaluationInput`, allowing zero-valued parser counters without an attested producer (`:652-675`). `certificate.go:878-894` checks local stage conservation but not adjacency between stages. Neither source file was changed.
- No authoritative producer root authenticity, verified host lease cleanup, transport capability, measured VM budget or full integration trace can be asserted solely from synthetic in-memory projection evidence.

## ABSENT

Real Go 1.26 VM gate green receipt **AUSENTE**; real host rerun **AUSENTE**; real input schema presence attestation **AUSENTE**; aggregator/harvest-to-certificate production adapters in the two bound producer files **AUSENTE**; VM/host timings **AUSENTE**; execution cost **AUSENTE**; external execution/network transport evidence **AUSENTE**; mutation kill measurements **AUSENTE**. These are not silently filled with zeros.
