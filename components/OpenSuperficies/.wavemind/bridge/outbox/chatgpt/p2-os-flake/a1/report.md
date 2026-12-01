# p2-os-flake / a1 — Area F builder report

## Source evidence

- Repository: `oguirado/OpenSuperficies`; requested ref: `bridge/integration`.
- Live source commit resolved from `refs/heads/bridge/integration`: `94bafd1d57513712492289096bfe5f67640c4687`. Task metadata recorded an earlier commit, `fd82761bcf0a48df4da798b74ab75d1f9e59195f`; this implementation is pinned to the **observed current ref**, not that stale dispatch SHA.
- GitHub connector `fetch_file` with explicit `ref="bridge/integration"` read `.wavemind/bridge/inbox/chatgpt/p2-os-flake/a1/task.md`, `task.json`, `src/w8wave/aggregator/aggregator.go`, `src/workerbridge/json.go`, `go.mod`, and the CI workflow. All required bound files exist remotely; none is local-only.
- `go.mod:1` declares `opensuperficies.local/srf`; `go.mod:3` requires Go 1.26.0. `src/workerbridge/json.go:25-32` provides source `Reject` class/code behavior; `src/w8wave/aggregator/aggregator.go:324` declares `ComputeIdentity`. Frozen API contracts and source coordinates are in `docs/spec/p2_os_flake.md`.
- Source nonce: `PROMPT-ID p2-os-flake a1 60c64b2a24c1b00a`.

## Evidence answers

- E0, request_index 0: exact SHA-256 of the 55,062 UTF-8 bytes of `src/w8wave/aggregator/aggregator.go` at `bridge/integration`: `17ab3a799cfaed79e2bb740a21ab6167b0b640f6ceef10a053bac18956167507` (independent SHA-256 computation, self-checked against the standard `abc` vector).
- E1, request_index 1: line 324 verbatim without terminator:

```go
func ComputeIdentity(r ReproRecord, hashFn HashFunc) (ReproIdentity, error) {
```

## Changes

- `src/w8wave/p2flake/contract.go` — new pure standard-library classifier, strict closed-schema observation/inventory parser, independent sample accounting, correlated retry/leaked state refusals, comparability and baseline verdicts, deterministic Clopper–Pearson 95% intervals.
- `src/w8wave/p2flake/p2_unit_test.go` — `TestProto2Unit`, 17 positive controls and 13 must-fail refusal controls with fixed oracles, permutation checks and exact boundary/polynomial checks; dead-instrument counts assert 17/13 were actually executed.
- `docs/spec/p2_os_flake.md` — frozen consumer API, wire fields, verdict semantics, source coordinates, errors and numerical methodology.
- `.wavemind/bridge/outbox/chatgpt/p2-os-flake/a1/report.md` — this evidence and limitations.
- `.wavemind/bridge/outbox/chatgpt/p2-os-flake/a1/result.json` — source-bound result manifest including both evidence answers.

Only these five authorized paths were modified; all writes target `bridge/p2-os-flake/a1`. PR: https://github.com/oguirado/OpenSuperficies/pull/78 (collection, not acceptance). No changes to `main` or the integration branch.

## Test output observed

- Isolated local harness command (unmodified production package and tests, with a transcribed subset of the actual `workerbridge.Decode/Parse` parser, Go module set to 1.23 only in the temporary harness):
  `env GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off go test -count=1 -v ./src/w8wave/p2flake/ -run '^TestProto2Unit$'`
- Observed output last lines: `--- PASS: TestProto2Unit (0.03s)`, positive 17/17, negative 13/13, `PASS`, `ok opensuperficies.local/srf/src/w8wave/p2flake 0.025s`; process exit code 0.
- CI's **exact-name** test-selection gate is defined in the task manifest. The exact repository-root gate cannot run against this checkout's required Go 1.26.0 with the local Go 1.23.2 toolchain; local result is **not** a production gate attestation. GitHub `bridge-gate` will provide Go-1.26-compatible PR evidence once the outbox files trigger CI.

## CI evidence

- **Current production gate: PASS.** GitHub Actions [bridge-gate run #30](https://github.com/oguirado/OpenSuperficies/actions/runs/39629241219) for [PR #78](https://github.com/oguirado/OpenSuperficies/pull/78), branch commit `820a07bf33bc47fdab9fc04eba7e221828f97554`, completed with `conclusion: success`. Job `gate` id `119322622326` also completed successfully.
- This fresh run used the current `bridge/integration` workflow with the runner permission fix `sudo mkdir -p /workspace && sudo chown "$(id -u):$(id -g)" /workspace`. The runner installed `go version go1.26.0 linux/amd64`.
- Exact-name gate and uncached test were observed in GitHub job logs:

```text
##[group]bash -c "env -u OS_CU_TEST taskset -c 10-14 env PATH=/usr/local/go/bin:$PATH bash -euo pipefail -c 'mkdir -p /workspace/.gotmp; export GOTMPDIR=/workspace/.gotmp; go test -list ^TestProto2Unit$ ./src/w8wave/p2flake/ | grep -Fx TestProto2Unit; go test -count=1 ./src/w8wave/p2flake/ -run ^TestProto2Unit$'"
TestProto2Unit
ok  	opensuperficies.local/srf/src/w8wave/p2flake	0.038s
```

- The `TestProto2Unit` test itself asserts 17 positive and 13 negative control groups; the gate runs this test against the real module. Neither this success nor the local 30-control harness constitutes a mutation-kill denominator or an aarch64 host receipt.
- Previous [run #14](https://github.com/oguirado/OpenSuperficies/actions/runs/39614291227) and [run #22](https://github.com/oguirado/OpenSuperficies/actions/runs/39619272356) correctly reported **failure** before the runner fix, both at `mkdir: cannot create directory ‘/workspace’: Permission denied`, prior to `go test`. Their failure is historical infrastructure evidence, not a production-code test failure.
- The conductor's authoritative host aarch64 gate and live fleet validation remain **AUSENTE**; GitHub's hosted `linux/amd64` runner is not the host.
- This report-only evidence update starts a *new* PR workflow run. Its status cannot be precommitted to this file; check the check run for the resulting report commit before accepting it.

## Limitations

- There are no live capsule launches, real farm trials, or observable admission/release, budget, frame or cleanup claims. All classification tests use synthetic host-observation fixtures.
- Source code derives comparability only from pinned inventory/observation contracts, never from same-wave producer imports. Unverified independence returns `INCONCLUSIVE`.
- Exact mutation instrumentation and semantic killed/valid denominators: **AUSENTE**; no semantic mutation kill rate is asserted.
- The task card calls for one atomic commit for all owned changes, whereas the explicitly permitted branch-specific GitHub content API makes one commit per created file; this PR contains only allowed file commits.

## ABSENT

- Exact host Go 1.26 gate from the local VM: **AUSENTE** (local Go 1.23.2).
- Live launcher, deadline authority, aarch64 host gate receipts, real fleet isolation/custody attestations, mutant denominators and observed VM-performance comparisons: **AUSENTE**.
- The prior CI workspace error is resolved in the integration workflow. The Go 1.26 GitHub-hosted gate **passed** in run #30; the authoritative aarch64 conductor gate and live host receipts remain **AUSENTE**.

## Retest conclusion

- Source ref `bridge/integration` advanced to `ba64b2b4dde7adc876800108b0820fe9951e34b8`, with the fixed CI runner precondition. A report-only commit on `bridge/p2-os-flake/a1` triggered GitHub run #30, which succeeded, and the exact-name listing plus Go test output were read from the job log.
- **Production defect discovered by CI:** none in the scoped `p2flake` package. **CI infrastructure defect:** historical `/workspace` permissions, fixed on integration, confirmed effective by run #30. No edits outside authorized paths or merges were performed.
