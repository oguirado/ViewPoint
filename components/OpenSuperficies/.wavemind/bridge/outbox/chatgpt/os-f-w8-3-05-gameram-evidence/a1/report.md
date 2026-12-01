# Game RAM evidence parser / attempt a1

## Source evidence
- Repository: `oguirado/OpenSuperficies`. GitHub connector read `bridge/integration` explicitly on 2026-10-20, including `task.md`, `task.json`, and all four bound sources.
- Observed head: `53df5672ba3b018db1c9ce5bc29317e5eee94676` from the GitHub ref API. The task card named earlier commit `bd9703309006fb76dac573f354740d83d4204091`; this discrepancy is disclosed and the observed head is the branch base.
- Bound sources read at `bridge/integration`: `src/orchestratorbook/gobernador/gobernador.go`, `src/w8seat/probes.go`, `src/w8seat/receipt.go`, `docs/design/W8_WORKER_BANK.md`.
- SHA-256 answers below were calculated from the UTF-8 bytes returned by the connector; exact repository-byte correspondence depends on the connector preserving the file contents. The SHA-256 implementation passed the standard `abc` test vector.
- GitHub branch `bridge/os-f-w8-3-05-gameram-evidence/a1` was created from the observed commit. The four Go files were committed using branch-explicit `create_file` calls and subsequently read back using branch-explicit `fetch_file`; every Git blob SHA matched the locally tested source file exactly.

## Evidence answers
- E0 (`src/orchestratorbook/gobernador/gobernador.go`): `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50`.
- E1 (`src/w8seat/probes.go`): `0c8426881ed2492b61132b73d261ec2d0e67441157385130ae4c9c13cc5185ab`.

## Changes
- `src/w8evidence/ramcapture/types.go`: explicit workload and instance identity, phase, scope, baseline, units, outcome, separate host/client/seat/collector demands and caller policy.
- `src/w8evidence/ramcapture/parser.go`: bounded parsing with checked integer conversion, overflow rejection, exact scaled decimal PSI and page-size provenance.
- `src/w8evidence/ramcapture/record.go`: append-only records with digest and reasons even for rejected, failed, OOM and censored runs; baseline, monotonic, freshness, scope and counter checks; incremental current and peak cgroup bytes, planning incompleteness without admission.
- `src/w8evidence/ramcapture/ramcapture_test.go`: positive phases, policy, parsing, overflow, resets and required MUST-FAIL fixtures, offline.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-05-gameram-evidence/a1/report.md`: source evidence, published changes, observed tests and limitations.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-05-gameram-evidence/a1/result.json`: canonical one-line bridge collection result, committed after this report.

## Test output observed
- `GO111MODULE=off go test -race -p 5 -count=1 -v .` from the local package copy: exit 0, PASS, Go 1.23.2 (linux/amd64); repeated after publication of Go files. The four GitHub Go blob hashes equal the local tested file hashes.
- Positive PASS: `TestPositivePhases` (baseline, boot, THINK, collection), `TestPreserveFailedOOMCensored`, `TestMissingAllowedStillIneligible`, `TestParsers`, `TestPolicyAndMonotonic`, `TestSafetyReserve`.
- MUST-FAIL fixtures PASS by correctly rejecting: cap-as-measurement, unit-confusion, scope-mismatch, stale-sample, peak-below-current, missing-peak, missing-outcome-reason, unmatched-baseline, baseline-scope-mismatch, aux-scope-mismatch, meminfo-wrong-unit, memory-overflow, pressure-overflow, trailing-current-units, duplicate-events, hugepage-no-provenance, oversized-sample.
- Counter-reset MUST-FAIL PASS: events reset and peak reset.
- Local forbidden-pattern grep over the package returned no matches for the declared patterns involving docker, JournalCreate or os/exec.

## Limitations
- The previous session's GitHub upload safety interception was resolved by retrying with plain UTF-8 source files. The first attempt did not write files; this attempt has confirmed GitHub commits and branch reads.
- The orchestrator's complete repository gate (including its taskset binding and `go test ./src/w8evidence/ramcapture/...` in repository context), CI checks and acceptance have NOT been observed.
- No real host/game memory was captured; the package processes caller-supplied text only. It grants no admission or fixed per-instance capacity and does not subtract unrelated scopes.
- The requested source ref points to a newer commit than the old commit stated in the task card. No old version was silently substituted.

## ABSENT
- Measured host/game workload data: AUSENTE.
- Orchestrator-side acceptance: AUSENTE.
- Repository-wide CI outcome at report-writing time: AUSENTE.
