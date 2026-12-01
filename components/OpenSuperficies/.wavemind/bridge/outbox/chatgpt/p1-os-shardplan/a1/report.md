# P1 OS shardplan / a1 — builder collection report

## Source evidence

Read task.md, task.json and the seven bound producer files using the GitHub connector with explicit `ref=bridge/integration`. The ref resolved to `1372a80c59c8d3384c64adac49a735f6eb4bffc4`. The dispatch metadata had recorded an earlier `a5aa4a1a4266222d24bb9151f4fa4af08ac1c87f`. Source SHA-256 was calculated over the exact decoded UTF-8 bytes and the implementation was checked with the standard SHA-256 `abc` vector.

## Evidence answers

- E0: `src/w8wave/musesource/source.go` SHA-256 = `aed462efcd617bd3805951c3b4aa3c21ef714a7d164e5ffa3e976c3f9bb88cf1`.
- E1: line 27 (verbatim, with a leading tab): `	MaxQueueBytes = 256 << 10`.

## Changes

- `src/w8wave/shardplan/plan.go`: strict suite/ledger manifest decoding, exact integer-only SHA-256 field seals, whole-module disjoint coverage and measured durations, trusted host resource/registration checks, no implicit leases, two-seat credit limit and individually registered Muse source compilation.
- `src/w8wave/shardplan/proto1_unit_test.go`: anchored `TestProto1Shardplan`; independent SHA-256 goldens; two unequal-duration shards; real task/expected/lease-ledger fixture files; nine must-FAIL cases, strict JSON controls, credit-limit control and barrier-synchronized concurrency.
- `docs/spec/p1_os_shardplan.md`: interface ordering, finite budgets, refusal taxonomy, source coordinates, independently determined evidence and unresolved dependencies.
- `.wavemind/bridge/outbox/chatgpt/p1-os-shardplan/a1/result.json` and this `report.md`: source binding and collection evidence.

## Test output observed

- An isolated Go 1.23 surrogate harness (using local replacements for the unavailable source producer packages) successfully listed `TestProto1Shardplan` and ran its anchored verbose test. Observed: one green registered-source control, one credit control, 9/9 must-FAIL rejections, 5/5 strict malformed/path refusals and eight barrier-concurrent identical builds. No empty runs, skips or crashes observed. These are **surrogate-only results**, not revision-bound repository tests; real mutant kill rate is AUSENTE.
- The exact required command was attempted: `bash -c "env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH go test -list '^TestProto1Shardplan$' ./src/w8wave/shardplan/ | grep -Fxq TestProto1Shardplan && env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH go test -count=1 ./src/w8wave/shardplan/ -run '^TestProto1Shardplan$' -v"`. It returned `exit=1`, diagnostic `taskset: failed to set pid ... affinity: Invalid argument`. This sandbox is limited to CPUs 0–4, lacks the real repository checkout, and has Go 1.23.2 instead of the project's Go 1.26.0. No actual-source gate passed.

## Limitations

**BLOCKED: HOST_GATE_UNAVAILABLE**. This pull request is a collection candidate, not a claim of passing host acceptance. Running the exact pinned-CPU gate against `bridge/integration` with revision-bound green producer prerequisites must be completed on the host. Host time, runner status, proof and costs are AUSENTE/null rather than measured zero.

**PRODUCTION_DEFECT 1 (outside grant):** `src/w8muse/registration.go:80-86` requires live surface `os-capsule`, but `src/workerbridge/worker.schema.json:2489-2500` omits `os-capsule` from `bridge_task_v1.surface`. Both Muse and source validation use that schema; a live-positive registered capsule fixture cannot succeed without an outside-owner fix. The source fixture uses schema-valid `chatgpt-mcp`, which is not a live Muse proof.

**PRODUCTION_DEFECT 2 (outside grant):** `src/w8wave/musesource/source.go:379-395` marshals source items from maps, which alphabetizes keys rather than the typed Item order in `src/w8muse/driver.go:18-23`. Rewriting the source item bytes here would invalidate `wave_sha256` recorded by the producer.

No shell execution, X server, Xvfb, docker, network, application launch, on-disk frame bytes, lease grant/release, publication or PR merge was performed by the compiler. Scratch witness and expected_outputs verification are new compiler-side contracts, not existing musesource APIs.

## ABSENT

- Exact real-source Go 1.26/CPU 10–14 gate, revision-bound producer receipts, live os-capsule registration positive and host authorization: AUSENTE.
- Actual runner raw status, tested coverage/persistence, host resource attestation, timings, measured cost and real-source mutant survival/equivalence/invalid-control accounting: AUSENTE.
