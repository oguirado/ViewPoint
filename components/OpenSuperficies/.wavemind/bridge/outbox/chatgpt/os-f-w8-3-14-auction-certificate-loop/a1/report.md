# Offline auction-to-certificate loop adapter — attempt a1

## Source evidence

- Repository: `oguirado/OpenSuperficies`.
- Read the task card and task metadata at explicit ref `bridge/integration`.
- Resolved `bridge/integration` to commit `1372a80c59c8d3384c64adac49a735f6eb4bffc4`, then read all six bound source files using that exact commit as the explicit ref:
  - `src/orchestratorbook/gobernador/gobernador.go`
  - `src/orchestratorbook/arrendador/arrendador.go`
  - `src/orchestratorbook/wal/wal.go`
  - `src/orchestratorbook/wal/desenlace.go`
  - `src/workerbridge/json.go`
  - `docs/design/W8_WORKER_BANK.md`
- The task metadata stated the earlier commit `a7e30f085c7e0c54dfd7bff27d19d92dc621f2ef`; that is not the ref tip observed in this session. The worker branch was created from the observed current commit, not the earlier metadata SHA.
- Source request identifier: `PROMPT-ID os-f-w8-3-14-auction-certificate-loop a1 cff534b996004a02`.
- No default-branch source was used.

## Evidence answers

- E0 (request_index 0): exact UTF-8 file bytes of `src/orchestratorbook/gobernador/gobernador.go` at the observed source commit — SHA-256 `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50`.
- E1 (request_index 1): exact UTF-8 file bytes of `src/orchestratorbook/arrendador/arrendador.go` at the observed source commit — SHA-256 `e854fbb484827537d95e48ec8927ba552dfb060f05db89972edcafe97dab295d`.

## Changes

Only the following files were changed, on branch `bridge/os-f-w8-3-14-auction-certificate-loop/a1`:

1. `src/w8evidence/loopadapter/adapter.go` — pure injected ports Auction, Governor, LeaseJournal, Collector, Certificate and OriginVerifier; exact weighted inventory accounting; authenticated receipt review; proposal/admission/gang reservation checks; sequential boot permissions; replay and quarantine rules; cleanup-before-release.
2. `src/w8evidence/loopadapter/sidecar.go` — local speech-act carrier with exact field projection, authenticated byte binding, bounded out-of-order buffer, contiguous durable acknowledgement, changed-byte replay quarantine and a separate bounded STOP path.
3. `src/w8evidence/loopadapter/adapter_test.go` — synthetic in-memory ports, finite success control, nine mandatory negative fixtures and additional fail-closed tests.
4. `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-14-auction-certificate-loop/a1/report.md` — this source and test report.
5. `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-14-auction-certificate-loop/a1/result.json` — machine-readable evidence and artifact manifest.

All three Go files were read back on the explicit worker branch and compared byte-for-byte against the local tested sources. No files outside these five paths were modified by this task.

## Test output observed

Local temporary stdlib-only Go module (`module opensuperficies.local/srf`), using the same three Go file bytes subsequently confirmed on the branch:

- `go test -race -p 5 -count=1 -v ./src/w8evidence/loopadapter/...`: **PASS**, `ok opensuperficies.local/srf/src/w8evidence/loopadapter 1.016s`.
- Positive: `TestPositiveFiniteSyntheticLoop` **PASS**.
- Expected-refusal fixtures, each **PASS**: partial gang launch; stale sample; missing origin; copied evidence; failure relabeled success; foreign obligation; residual hidden by rounding; changed replay; release before cleanup.
- Additional **PASS**: invalid inventory; unclean stopping liability; unknown measurements; revoked authority; paid receipt replay mismatch; durable gap/replay/STOP handling; forged/unknown speech fields.
- `go vet ./src/w8evidence/loopadapter/...`: **PASS**.
- Forbidden-pattern checks for container launch/copy terms, reserved journal constructor, and process-exec import: **PASS**.
- Exact orchestrator CPU-pinned gate `taskset -c 10-14` was attempted locally but could not start: `taskset: failed to set pid's affinity: Invalid argument`; available affinity is CPUs `0-4`. This environment does **not** establish that the orchestrator's exact command passed.

## Limitations

- This is a unit-level, offline TARGET adapter only: no production authority, live reservation, launch, real signature verification or settlement writes.
- Integration, lease authority, and final acceptance are subject to later operator review and merge.
- Test evidence comes from the local isolated module, not a full OpenSuperficies checkout or host-side acceptance gate.
- An earlier attempt to publish `adapter.go` received a platform safety refusal. The user's subsequent explicit retry succeeded. All published files were verified by reading them back from the worker branch.

## ABSENT

- Measured production runtime, live host pressure/headroom, and actual production integration: **ABSENT**.
- Successful execution of the exact CPU-affinity-pinned orchestrator gate in this environment: **ABSENT**.
- External acceptance by the orchestrator: **ABSENT**.
