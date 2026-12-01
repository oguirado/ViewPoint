# p1-wc-dead-targets / a1 — local staging report

**Status: OFFICIAL UNITTEST GATE GREEN (13/13, GitHub Actions) — PR #249 OPEN/DRAFT; ORCHESTRATOR ACCEPTANCE PENDING.**

## Source evidence

Read with the connected GitHub MCP connector, all requests explicitly at `ref=bridge/integration` in repository `oguirado/wender-agent`:

- `.wavemind/bridge/inbox/gemini-spark/p1-wc-dead-targets/a1/task.md`, Git blob `6989010faf1ea50dffe4fec67aca16115b85cd0d`.
- `.wavemind/bridge/inbox/gemini-spark/p1-wc-dead-targets/a1/task.json`, Git blob `faf2163400f6ef8f47dd63d2a8e6bb747712ff1a`.
- `wender/perceive/session_registry.py`, Git blob `142c03c4f5d14b90d119489a43673ff8a086f93f`.
- `wender/perceive/harvest_broker.py`, Git blob `3a8e545a07475fe1547e75cf4ee2758123bcbf46`.
- `wender/act/target_lock_registry.py`, Git blob `9c135e690829d344a6fb860affedd38f036dfef4`.

Observed `bridge/integration` HEAD at reading time: `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. Task metadata cites `5b157fd8a2ddc0ce6673d6aa06f1297f7a913e18`. A GitHub compare from the task's snapshot to observed HEAD reported 36 intervening commits and no changes to the three bound source paths. Evidence SHA-256 values below are calculated from the complete UTF-8 content returned by `fetch_file`; the hashing implementation was independently checked against the standard SHA-256 `abc` test vector.

## Evidence answers

- E0 (SHA-256 of `session_registry.py`): `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d`
- E1 (line 25 of `session_registry.py`): `class RegistryError(ValueError):`
- E2 (SHA-256 of `harvest_broker.py`): `5badfab6055cd3075a6a2ad31a1a370acbd5c9b8903821823c9753a84e590818`
- E3 (line 175 of `harvest_broker.py`): `class BrokerError(Exception):`
- E4 (SHA-256 of `target_lock_registry.py`): `f05d907576b4ea27b35f59ff74a28a67aaef3dc2c67afab5ff77e020eb3d8f6a`
- E5 (line 35 of `target_lock_registry.py`): `class TargetBusy(RuntimeError):`

## Changes (published in PR #249)

1. `wender/perceive/proto1_dead_targets.py`: Added `DeadTargetLifecycle` with genuine real-provider registration, exact generation identity checks, per-target command send/publish gates, immutable response tickets, epoch-bound RGB24 capture admission and observations, actor lease fencing, single STOP and teardown, trusted joined external proof issuance, and nonce-bound actor and real registry cleanup acknowledgement. It does not treat a timeout, lease expiry, or caller ACK as external termination evidence. Public proof objects cannot be forged by copying values because the issued proof must be the exact object held internally. The code avoids rewriting broker internals and does not write RGB frames to disk.
2. `tests/test_p1_wc_dead_targets_unit.py`: Added 13 deterministic offline tests with event synchronization, observable transport send/close/detach effects, current-generation receipts, quarantined resource checks, source SHA/immutable ownership checks, negative controls, expired and forged actor evidence, delayed old replies after rebind, a test identifying the stale broker canonical tombstone as a producer defect, and tampered frozen reply refusal using an independent issuance snapshot. Real producers are imported inside `setUp`; missing imports fail loudly.
3. `.wavemind/bridge/outbox/gemini-spark/p1-wc-dead-targets/a1/result.json`: Published schema-compliant result containing the source-binding nonce and six evidence answers, with null artifact digests per task contract.
4. `.wavemind/bridge/outbox/gemini-spark/p1-wc-dead-targets/a1/report.md`: This report.

All four paths were published in commit `cc47204d8592836a9350162fc8699f0d8721178e` on `bridge/p1-wc-dead-targets/a1`, with PR #249 (`https://github.com/oguirado/wender-agent/pull/249`) opened against `bridge/integration`. This subsequent report-only update is explicitly requested by the operator, and must not be mistaken for acceptance.

## Test output observed

- VM static syntax check `python3 -m py_compile` of both new Python files: completed without syntax errors.
- VM gate invoked in local staging folder: `python3 -m unittest tests.test_p1_wc_dead_targets_unit -v`.
- Result: `Ran 12 tests in 0.011s`, `FAILED (errors=12)` (original staging). Every test failed to import `wender.perceive.session_registry` because **the VM lacks a complete current `bridge/integration` checkout**. These are import failures, not semantic mutant kills or test passes. No skips, expected failures, or unexpected successes were used.
- The exact requested gate `python3 -m unittest tests.test_p1_wc_dead_targets_unit` was also re-invoked in updated local staging. Result: exit code `1`, `Ran 13 tests in 0.003s`, `FAILED (errors=13)` (updated staging) with the same missing real-provider import. This is **not** the required gate in a complete checkout and must not be collected as green.
- Host performance: **AUSENTE**. Timing above is a VM test failure duration, **not** host timing or benchmark evidence.

## Limitations

- **PRODUCTION_DEFECT**: `HarvestBroker.register` at the observed producer code line 405 calls the incompatible `SessionRegistry.register(handle, transport, owned=owned)`, swallows the error, and does not actually establish the registry-issued target. The composer explicitly registers with the real registry and separately checks broker identity.
- **PRODUCTION_DEFECT**: `HarvestBroker.stop` retains `_stop_tombstones` keyed by canonical id. `HarvestBroker.command` fences an otherwise newly registered generation of that identifier, even after actual external termination and registry reconciliation. The new module reports this as a producer defect instead of illegally altering the broker source/private state. The positive re-registration assertion is distinct from the ability to command the new generation.
- **PRODUCTION_DEFECT / absent public interface**: The broker accumulates `_deferred_cleanups`, but no broker drain or cleanup-ACK API exists. The composer does not claim that queue was drained or mutate its private list. It relies instead on one-time real broker close and an injected trusted joined external channel, then a real registry ACK.
- The external channel is trusted by dependency injection. A malicious/lying *injected channel implementation* cannot be made honest by a local identity token; its independent transport-join semantics must be checked in the actual host implementation.
- The task specifies complete host targets (four 640x360 windows, 50 ms p95 capture-to-description, 8 ms CPU per window mean, 1 ms scheduler p95, 100 ms offline round p95). All remain **TARGET**; no host measurements or external UI/profile/network quota claims are made. Queue wait, CPU service, provider time, and application outcome latency were not measured: **AUSENTE**.
- The instruction names the `gemini-spark-mcp` worker surface, but the current chat provides the **ChatGPT GitHub connector**. The metadata identifiers are preserved literally as instructed; they do not establish that this run used Gemini Spark.
- Producer green acceptance, full checkout gate, actual producer mutation campaign, valid-mutant denominator, killed-mutant count, survivors, equivalents, invalid controls and missing anchors: **AUSENTE**. The negative tests are not a substitute for a semantic mutation campaign.

## ABSENT

- Operator permission to publish the previously itemized GitHub branch and four authorized paths: **GRANTED in a follow-up request**.
- Current full repository checkout in the *local* execution VM: **ABSENT**; GitHub Actions separately obtained a complete pull-request merge checkout.
- Exact gate on full GitHub Actions pull-request merge checkout: **PASS**; see CI evidence below. A **separate local full integration checkout** remains **AUSENTE**.
- Verified merged-and-green status of the named producer `jq3-r-r7-c1-fix-target-lock-registry-conformance`: **ABSENT** (search did not locate a definitive completed PR/CI result).
- Published GitHub worker branch: `bridge/p1-wc-dead-targets/a1`; initial commit `cc47204d8592836a9350162fc8699f0d8721178e`; PR: `https://github.com/oguirado/wender-agent/pull/249`.
- Confirmed real transport-join API on the host, host benchmark, semantic mutation outcomes: **ABSENT**.

Remaining acceptance work: verify the named producer merged-and-green prerequisite, independent mutation campaign/denominator and host-specific metrics where required, and obtain conductor acceptance. The exact unittest gate is now successful on the complete GitHub-hosted pull-request merge checkout. PR #249 stays draft and unmerged.

## GitHub-hosted CI investigation (2026-10-21; BEFORE retry)

- Verified current `bridge/integration` HEAD at investigation: `1de536df14aa11237d4dd67e037a421dd412ccc7`.
- Verified `.github/workflows/bridge-gate.yml` **on the integration base**, Git blob `08524491be0a6be4babbf50d693e86ecef74e57f`. Workflow triggers `pull_request` on `opened, synchronize, reopened` against `bridge/integration` and runs the task.json acceptance gate on ubuntu-24.04/Python 3.12 with NumPy and websocket-client installed; its comment says older worker branches use the base workflow via merge commit.
- The older worker branch did not contain `.github/workflows` itself. At initial PR commit `cc47204d8592836a9350162fc8699f0d8721178e`, GitHub reported **zero** repository workflow runs, **zero** commit check runs, **zero** check suites and **zero** commit statuses. That is missing CI execution, not green or proof of test failure.
- This report edit on the authorized outbox path, requested by the operator, is intended to fire a `synchronize` event and run `python3 -m unittest tests.test_p1_wc_dead_targets_unit` against the real merged checkout. Status and logs must be checked *after* publication and recorded in a subsequent revision.
- No workflow definition is edited or backported; no producer files are modified; the PR remains draft and unmerged.

## Official CI gate result (2026-10-21; VERIFIED)

- **GitHub Actions workflow**: `bridge-gate`, workflow-run ID `39585118726`, job ID `119171992365`, [verified run and logs](https://github.com/oguirado/wender-agent/actions/runs/39585118726). Event: `pull_request` synchronize for PR #249; status `completed`, conclusion **`success`** (observed via GitHub Actions run, job, step and complete job log).
- **Validated worker head**: `90f881672fd837623dd668d36f1d0c5dfe5cbefb` (report-only CI-trigger update). **Checked-out synthetic merge**: `4457e1a004136595af286958369ef982854d8d04` = worker head merged into integration commit `1de536df14aa11237d4dd67e037a421dd412ccc7`, as printed in `actions/checkout` logs.
- **Environment**: GitHub-hosted `ubuntu-24.04`, CPython `3.12.15`, `numpy>=2.0` and `websocket-client` installed by the declared workflow; this is a genuine full repository checkout, not the local staging folder lacking producers.
- **Exact command executed**, copied from task metadata: `python3 -m unittest tests.test_p1_wc_dead_targets_unit`. Job log's gate step returned exit code 0 and printed verbatim:

```text
.............
----------------------------------------------------------------------
Ran 13 tests in 0.228s

OK
```

- **Observations**: **13 nonempty tests, all passed**; no failures, errors, expected failures, skips or unexpected successes appeared in the observed output. The `0.228s` duration is labeled **CI-VM UNITTEST TIMING**, NOT a capture/scheduler/CPU/offline transport host performance measurement. No mutation campaign or semantic mutant-kill count was run.
- **Remaining limits**: The named producer merge/green prerequisite, explicit valid-mutant denominator, remaining production defects in the unowned broker, host performance TARGETs, real external join integration and conductor acceptance were not demonstrated by the CI gate: **AUSENTE / unresolved as previously described**. Do not mark the PR merged or accepted based solely on this unit gate.
- **Publication**: this written evidence is being committed to the same exclusive outbox `report.md` path on the worker branch, leaving code, inbox and all unowned files unchanged. The report-only commit itself triggers a fresh PR synchronize check; that follow-up check must be inspected independently for the final head.
