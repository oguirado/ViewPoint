# os-f-w8-3-01-kvm-evidence / a1 — offline KVM capture qualification

## Source evidence

- Repository: oguirado/OpenSuperficies, explicitly read at ref bridge/integration through the GitHub connector.
- Actual ref head resolved before branch creation: 69f02c5b0745eac7d14ddf54f78ee702fe45502d.
- Read .wavemind/bridge/inbox/chatgpt/os-f-w8-3-01-kvm-evidence/a1/task.md and task.json, docs/design/W8_WORKER_BANK.md, src/w8seat/README.md, src/w8seat/probes.go, and src/displaybook/microvm/vgates.go with the explicit bridge/integration ref.
- Source-binding discrepancy: task.md/task.json mention the earlier commit f12821e24f24e540bea5fba46986bd9ff52c7d34, but the actually resolved bridge/integration HEAD was 69f02c5b0745eac7d14ddf54f78ee702fe45502d. The branch was created from the resolved HEAD, not from the stale metadata commit.
- Source guidance: W8_WORKER_BANK.md §8 limits /dev/kvm to the microVM phase; §10 requires separately measured containment and negative checks. src/w8seat/README.md distinguishes unit fixture observations from actual live daemon qualification. The existing probes.go and vgates.go were read for context and not modified.
- No unapproved device, host, process, VM, environment or credential observation was performed by this worker.

## Evidence answers

- E0 (request_index 0), SHA-256 of exact docs/design/W8_WORKER_BANK.md bytes read at bridge/integration: f2a2be99493a3fd8a813b7e47ba16a97c2f096d707f58f73bd61eaff7d319eb5
- E1 (request_index 1), SHA-256 of exact src/w8seat/README.md bytes read at bridge/integration: add124c78d41fbe7f89a1190c967835ec52c670a77115fac475b6c850c7d4544

## Changes

- src/w8evidence/kvmcapture/kvmcapture.go: pure stdlib capture parser, caller-pinned policy and provenance, bounded exact-key text fields, identity/digest/time binding, separate inventory and behavioral qualification, fail-closed HOLD/AUSENTE and deterministic source-digested JSON. No host IO or live probe.
- src/w8evidence/kvmcapture/kvmcapture_test.go: one positive mapped non-root captured lifecycle; 24 independently mutated must-FAIL cases; ten separately rejected malformed/contradictory capture cases; deterministic JSON and cross-scope checks.
- src/w8evidence/kvmcapture/README.md: exact capture field contract, trust boundary, and status semantics.
- .wavemind/bridge/outbox/chatgpt/os-f-w8-3-01-kvm-evidence/a1/report.md: this report.
- .wavemind/bridge/outbox/chatgpt/os-f-w8-3-01-kvm-evidence/a1/result.json: machine-readable evidence answers and collection signal.
- All writes limited to the exclusive new package path and this attempt's outbox. No changes to go.mod, go.sum, Makefile, sealed paths, source inbox, main, or bridge state.

## Test output observed

Environment: an isolated temporary copy of the new package, with a temporary local Go module matching the repository's opensuperficies.local/srf module path. Go version: go1.23.2. The repository itself was not checked out locally; the source/test Git blobs published through GitHub were checked against the locally tested exact bytes.

- GO111MODULE=off go test -race -count=1 ./src/w8evidence/kvmcapture/... => PASS, ok (1.015–1.019 s on successful runs; wall durations are local measurements).
- GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off go test -race -p 5 -count=1 -v ./src/w8evidence/kvmcapture/... => PASS, ok (1.018 s). One positive and 34 must-FAIL/invalid-input subtests passed.
- Positive: TestMatchingLifecycleQualifiesOnlyCapturedScope PASS: QUALIFIED only with matched non-root mapped identity, node, all three explicit behavioral results, source digests, provenance and live capture scope; deterministic JSON.
- Independent HOLD/AUSENTE must-FAIL mutations, each PASS: node present without proof; mismatched owner; mismatched account; mismatched process UID; mismatched VMM digest; missing ioctl; failing ioctl; failing open; failing cold boot; root policy; root capture; privileged mode; software emulation; administrator-only capture; extra node device; extra behavior device; world-writable device; wrong probe; stale scope; expired scope; missing policy; missing kernel digest; missing owner policy; missing process mapping.
- Input-rejection must-FAIL mutations, each PASS with error and zero Record: duplicate field; contradictory kind; conflicting acquisition; conflicting provenance; conflicting timestamps; oversized capture; unknown field; invalid decimal; malformed line; NUL/control byte.
- Static grep checks in the new package against disallowed container command snippets, JournalCreate and os/exec: PASS (no matches).
- Exact orchestration command's taskset -c 10-14 prerequisite: UNAVAILABLE in this local test environment; the current process affinity is only CPUs 0-4, and taskset returned Invalid argument. The orchestrator's actual gated environment must run the exact command. This is not reported as an observed pass.

## Limitations

This library qualifies assertions in caller-supplied text only. It cannot authenticate that a probe binary ran, verify a device was truly opened, verify an ioctl actually succeeded, attest that a guest cold-booted, or inspect the host. Those claims require separately trusted acquisition/probe provenance and verified capture integrity supplied by the higher-level controller. A source SHA-256 hash binds input text but is not an authenticity signature. The qualified decision applies only to the recorded scope and policy and does not qualify KVM availability beyond it. No CLI or script was added, so the required CLI exit-status mapping is not applicable.

## ABSENT

- Measured live KVM node, actual dedicated account membership, actual process mapping, external probe binary attestation, real open/ioctl/cold-boot execution: AUSENTE (offline-only task).
- Actual execution of the orchestrator's CPU-pinned acceptance gate on CPUs 10-14: AUSENTE due to unavailable local CPU affinity.
- Orchestrator collection or acceptance verdict, remote CI check outcome: AUSENTE; the pull request is for collection, not acceptance.
