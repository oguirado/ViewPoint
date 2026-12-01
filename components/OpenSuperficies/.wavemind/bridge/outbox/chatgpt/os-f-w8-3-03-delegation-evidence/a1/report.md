# Delegation capture evidence — os-f-w8-3-03-delegation-evidence a1

## Source evidence

- Repository: `oguirado/OpenSuperficies`; every source read explicitly used `ref=bridge/integration` through the GitHub connector.
- Observed live `bridge/integration` ref: `69f02c5b0745eac7d14ddf54f78ee702fe45502d`. The task-card metadata mentions `aa947159f10fde9449c3f3d46bedcc41a4c339b5`, which differs from the ref resolved in this session; the branch was created from the **observed live commit**. This drift is recorded, not silently reconciled.
- Read `.wavemind/bridge/inbox/chatgpt/os-f-w8-3-03-delegation-evidence/a1/task.md` and `task.json`, plus each of the four bound source files: `docs/design/W8_WORKER_BANK.md`, `src/orchestratorbook/gobernador/gobernador.go`, `src/w8seat/policy.go`, `src/w8seat/profile.go`.
- The two requested SHA-256 digests were calculated from the UTF-8 content bytes returned at that explicit ref; the SHA-256 routine passed the standard empty-string and `abc` vectors.

## Evidence answers

- **E0 / request_index 0:** `f2a2be99493a3fd8a813b7e47ba16a97c2f096d707f58f73bd61eaff7d319eb5` — exact bytes of `docs/design/W8_WORKER_BANK.md` at `bridge/integration`.
- **E1 / request_index 1:** `e52e85f2b7bd7ee40286dfd49ded48356faed4bca46a7e1843cddc402dcc0b50` — exact bytes of `src/orchestratorbook/gobernador/gobernador.go` at `bridge/integration`.

## Changes

- `src/w8evidence/delegationcapture/evaluator.go`: pure Go evaluator for passive systemd Delegate/ControlGroup text and supplied full cgroup lineage; owner/unit/scope/timestamp/freshness binding; controller and effective subtree requirements; checked unexpanded CPU/NUMA ranges; finite-vs-unbounded memory, swap and PID limits; inherited limiting-ancestor reports; explicit approved worker and interactive CPU sets; fail-closed `HOLD` with `AUSENTE` for missing evidence and `CONTAINMENT` for proven policy violations.
- `src/w8evidence/delegationcapture/evaluator_test.go`: deterministic in-memory complete positive hierarchy, must-FAIL table, and range/limit arithmetic and overflow fixtures with an injected clock.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-03-delegation-evidence/a1/report.md`: this evidence and observed-results report.
- `.wavemind/bridge/outbox/chatgpt/os-f-w8-3-03-delegation-evidence/a1/result.json`: task identity, live-source binding, E0/E1 and changed-path artifact list (all schema sha256 slots null).

No existing host-oriented packages were imported or edited. No CLI was introduced, so CLI exit-code mapping is inapplicable; the evaluator returns a typed decision instead of a process exit status.

## Test output observed

Executed offline in an isolated local copy of the package using `go1.23.2`:

- `GO111MODULE=off go test -count=1 -v` => `PASS` and `ok _/mnt/data/delegationcapture 0.006s`.
- `GO111MODULE=off go test -race -count=1` => `PASS` and `ok _/mnt/data/delegationcapture 1.069s`.
- Local negative-text checks for `docker (run|cp)`, `"run"`, `JournalCreate`, and `"os/exec"` => no matches.
- Verified the two Go files exist after publication by reading them back using the explicit writer branch.

**Positive fixture (observed PASS):** complete, fresh owner-bound root-to-unit hierarchy with effective controllers and subtree delegation; worker CPU partition 4-5, interactive CPUs 0-1; inherited memory cap 2048 from `/workers.slice`, PID cap 64 from `/workers.slice`, and swap cap 0 from the unit; root `max` is retained as unbounded. All fixture numbers are synthetic test values, not host measurements.

**Must-FAIL fixtures (all observed PASS as negative tests, with evaluator HOLD):**

| Fixture | Observed refusal class |
|---|---|
| unavailable cpuset controller | AUSENTE |
| Delegate configured without effective delegation | AUSENTE |
| worker versus interactive overlap | CONTAINMENT |
| ignored parent memory limit | CONTAINMENT |
| ignored parent PID limit | CONTAINMENT |
| omitted ancestor | AUSENTE |
| unknown ancestor | AUSENTE |
| nonzero swap | CONTAINMENT |
| unbounded swap | CONTAINMENT |
| range overflow | AUSENTE |
| contradictory CPU snapshots | CONTAINMENT |
| contradictory timestamps | AUSENTE |
| misbound owner | AUSENTE |
| stale capture | AUSENTE |
| missing freshness policy | AUSENTE |
| missing zero-swap policy | AUSENTE |
| contradictory systemd ControlGroup | AUSENTE |

Additional range and limit tests passed, including uint64 maximum, overflow refusal and `max` versus finite 0.

## Limitations

- Evaluation is **offline and passive**. It can validate the internal completeness, binding and consistency of supplied snapshots, but cannot independently authenticate whether a caller actually collected them from its claimed owner or whether the host enforces them now. A trusted capture mechanism remains an external prerequisite.
- Captured `Delegate=yes` does **not** independently attest effective delegation: every parent must also evidence enabled cpuset, memory and pids subtree controls, and every ancestor must evidence the controller set.
- The package-local tests were run with the available Go 1.23.2 toolchain in a temporary isolated directory, rather than as the orchestrator's full `taskset -c 10-14 go test -race -p 5 -count=1 ./src/w8evidence/delegationcapture/...` gate in the Go 1.26.0 repository. No acceptance claim is made.
- No Docker, sudo, network, X11, os/exec, model invocation, sysfs read, systemd call, controller write, credentials or environment dump was used by the evaluator or test fixtures.

## ABSENT

- AUSENTE: host-proven control of the actual daemon/unit, host-measured delegation, and authentication of external snapshot provenance (not provided as inputs for this offline task).
- AUSENTE: an observed result for the exact orchestrator-side Go 1.26 repository gate. It remains for the conductor to run.
- AUSENTE: a claim of merge or acceptance. The pull request is for collection only.
