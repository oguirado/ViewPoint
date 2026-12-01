# p1-wc-work-metrics / a1 — implementation submitted, qualification outstanding

## Source evidence

- Repository: `oguirado/wender-agent`, requested ref `bridge/integration`; observed head `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`.
- Read `.wavemind/bridge/inbox/gemini-spark/p1-wc-work-metrics/a1/task.md` and `task.json` at this ref through GitHub MCP, followed by all six bound producer source files at the same explicit ref.
- SHA-256 values below were computed from the exact UTF-8/ASCII source contents read through the connector; hashes are source file evidence, **not** runtime host-speed measurements. The task card referenced the earlier source commit `f379981bfcae81465ac7ed74c36e39c7c37064fe`; the currently observed branch head is above.

## Evidence answers

| Request | Bound source / line | Exact answer |
| --- | --- | --- |
| E0 | `wender/act/window_scheduler.py` SHA-256 | `403f7ccf00ef47ce69b0fc940e14131795b9586aed41d4fc126b6222ee4705d0` |
| E1 | `wender/act/window_scheduler.py` line 156 | `class InvalidRequest(ValueError):` |
| E2 | `wender/learn/multiwin_scorecard.py` SHA-256 | `23f5013c5fdbbbd2b0b2e3b52eff999ea60fa7467f575b04ffe071d8c1f089ef` |
| E3 | `wender/learn/multiwin_scorecard.py` line 144 | `class Scenario:` |
| E4 | `wender/perceive/session_registry.py` SHA-256 | `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d` |
| E5 | `wender/perceive/session_registry.py` line 25 | `class RegistryError(ValueError):` |
| E6 | `wender/act/target_lock_registry.py` SHA-256 | `f05d907576b4ea27b35f59ff74a28a67aaef3dc2c67afab5ff77e020eb3d8f6a` |
| E7 | `wender/act/target_lock_registry.py` line 35 | `class TargetBusy(RuntimeError):` |
| E8 | `wender/act/focus_policy.py` SHA-256 | `8d9adf6ac8c15cb86aa55bc7e70757495902b5c493daf198a9e8edbc3fd45d1c` |
| E9 | `wender/act/focus_policy.py` line 60 | `class FocusRefused(ValueError):` |
| E10 | `wender/act/budget_governor.py` SHA-256 | `15ec1056b147e21e7e2493765d9b0ecd243e1d1002f76cacbd8e597230d2c2c3` |
| E11 | `wender/act/budget_governor.py` line 35 | `class BudgetError(RuntimeError):` |

## Changes

- `wender/learn/proto1_work_metrics.py`: portable integer nanosecond CPU/wall sampling using actual `monotonic_ns` and `thread_time_ns` or `process_time_ns`; strict population and identity checks; per-stage queue/capture/description/scheduler/provider/action-ack/live-app separation; nearest-rank p95 estimator; owned immutable RAM RGB24 SHA capture; bounded operation counts; exact five-field metric contracts; four live-window host targets labeled TARGET only. Contains strict real-provider translations and an explicit `real_scheduler_probe` that *requires* genuine detector settlement evidence.
- `tests/test_p1_wc_work_metrics_unit.py`: focused unittest controls, independent SHA/arithmetic/quantile oracles, bounded real CPU loops and real registry/budget/lock/focus refusal tests, plus four 640x360 RGB24 offline fixture windows. No skips or xfails; lazy producer imports.
- `.wavemind/bridge/outbox/gemini-spark/p1-wc-work-metrics/a1/result.json`: bridge-result-v1 metadata, twelve evidence answers and all four owned artifact paths. Every `sha256` field of the result schema stays null by task request.
- `.wavemind/bridge/outbox/gemini-spark/p1-wc-work-metrics/a1/report.md`: this source/test/outstanding-qualification evidence report.

## Test output observed

**LOCAL SPARSE VM CONTROL ONLY:** Five selected stdlib-only unittest cases on the authored instrumentation completed OK. Command:
```
python3 -m unittest \
  tests.test_p1_wc_work_metrics_unit.WorkMetricsContracts.test_record_field_contract_and_status \
  tests.test_p1_wc_work_metrics_unit.WorkMetricsContracts.test_nearest_rank_independent_integer_oracle \
  tests.test_p1_wc_work_metrics_unit.WorkMetricsContracts.test_bounded_work_is_deterministic_and_budgeted \
  tests.test_p1_wc_work_metrics_unit.WorkMetricsContracts.test_nearest_rank_mutant_is_semantically_killed \
  tests.test_p1_wc_work_metrics_unit.WorkMetricsContracts.test_metric_record_mutant_is_semantically_killed

Ran 5 tests in 0.006s — OK
```
The exact requested full-checkout gate `python3 -m unittest tests.test_p1_wc_work_metrics_unit` **has not been executed** against a full current `bridge/integration` checkout. The local sandbox has no full checkout and no DNS access to github.com; no full-gate passing claim or test count is made. GitHub CI gate status must be checked after publication.

**Mutation controls (local synthetic edits only):** valid-mutant denominator 2; semantic differences detected 2/2, survivors 0, equivalents 0, invalid controls 0. This is not a complete mutation campaign, and other anchors are unqualified/AUSENTE. Originals were checked immediately before each synthetic mutant. Crashes/import errors were not counted as kills.

## Limitations / PRODUCTION_DEFECT

The base `WindowScheduler` provider ports differ from the concrete `SessionRegistry`, `TargetLockRegistry`, `FocusPolicy`, and `BudgetGovernor` APIs. An owned strict translation is included, using these real instances (never permissive registry, lock or budget stand-ins). A genuine `chain.is_settled` detector/reducer authority must still be provided; code refuses rather than treating constant pixels or insufficient evidence as settled. Producer PR merge state and complete current-branch gate remain unverified. An offline fake external transport is allowed only when that genuine detector is available; the path has not been certified through an acknowledged real scheduler send in this VM.

The four 640x360 fixtures and numeric targets are TARGET/VM, not live-host evidence. No X, docker, network, or images on disk. Host measured CPU, host wall, live-app latency and eligible host scheduler visits remain AUSENTE. A PR is collection only, not acceptance or merge.

## ABSENT

- **AUSENTE**: full current integration gate output and total executed/eligible test count.
- **AUSENTE**: successful real-scheduler path gated by genuine detector settlement.
- **AUSENTE**: verified named producer merge and green gate proofs.
- **AUSENTE**: host p95 capture-to-description, mean CPU/frame, p95 scheduler round and p95 offline transport round qualification (targets are 50/8/1/100 ms respectively).
- **AUSENTE**: live/host eligible visit counts; complete semantic mutant campaign beyond the two documented local controls; live capsule/UI/network quotas.

## CI recheck — 2026-10-21 (follow-up)

- Original submitted head `414f64417c80d4e6481b3a0f426c51318265207f`: GitHub REST returned `total_count=0` for commit check runs and repository workflow runs, and zero individual commit statuses. A combined state of `pending` with zero statuses **is not a test run**.
- Integration gained `.github/workflows/bridge-gate.yml`. At base commit `1de536df14aa11237d4dd67e037a421dd412ccc7` it runs on `pull_request` `opened/synchronize/reopened`, supports worker branches created earlier, checks out the proposed integration merge and invokes the task manifest's exact gate.
- A local sparse execution in `/mnt/data/work_metrics` of `python3 -m unittest tests.test_p1_wc_work_metrics_unit -v` reported `Ran 32 tests in 0.017s` and `FAILED (errors=27)`. All 27 errors came from missing `wender.perceive` or `wender.act` packages **in that partial local directory**; the other five pure tests completed. This is NOT evidence that the full checkout gate fails or passes.
- This report update is intended to trigger the base branch's `pull_request synchronize` workflow. A green CI result must be observed, with commit/check-run ID and actual logs, before the gate may be represented as passed.
- Live host performance and real app qualifications remain **AUSENTE**. No fake CPU-clock measurements, synthetic host PASS or inferred eligibility counts are reported.

## CI attempt 1 — failing gate, log output blocked

- [GitHub Actions run 39585032914](https://github.com/oguirado/wender-agent/actions/runs/39585032914), job `119171716196`; PR head `ac956a06c60632f84c64c4b8f805d3fe8510e512`; synthetic merge checkout `db675ab2d511348ad6d5e6b8c1304cef594478e2`.
- Host: GitHub-hosted `ubuntu-24.04`, Python `3.12.15`, installation of `numpy>=2.0` and `websocket-client` succeeded; checkout succeeded.
- Exact requested gate `python3 -m unittest tests.test_p1_wc_work_metrics_unit` was launched. Result `failure`, process exit code `1`. **Number of executed CI tests and error trace: AUSENTE**, because the workflow redirected output to `gate.log` and bash's implicit `-e` exited before `cat gate.log`.
- **PRODUCTION_DEFECT (external CI observability):** the existing workflow's `bash -e` / redirected output blocked failing unittest diagnostics. Not an assertion that the module itself is correct. No external CI file is modified by this worker.
- Integration has since fixed the workflow in commit `6ab006a7c293c9bd37c0e7b6e0ad2a886c2084a6` with `set +e -uo pipefail`; a new pull-request-synchronize run can now expose the real gate output. Host performance and eligible live visits still AUSENTE.

## CI attempt 2 — full checkout unittest trace, one false-positive assertion

- [Actions run 39585658720](https://github.com/oguirado/wender-agent/actions/runs/39585658720), job `119173782581`; worker commit `ff5733755e9ba67035533d32a412aef620b47e81`. CI: `failure`.
- The gate ran **32 tests in 0.207 s**, with **31 passed, 1 failure, 0 errors**, on a full GitHub-hosted checkout with Python 3.12.15. Full log was visible after the upstream `set +e` fix.
- Only failing test: `test_metrics_no_raw_rgb_or_encoded_frame_material`, line 319, `self.assertNotIn("rgb24", manifest)`. The serialized manifest rightly includes the textual workload identity `offline-rgb24-TARGET-v1` and the host TARGET description `RGB24`. Those are format metadata, not pixels. The test wrongly treated the word itself as encoded frame bytes.
- **Focused test repair (owned test file only):** retain the independently computed `expected.hex()` oracle, add the independent `base64.b64encode(expected)` oracle, keep digest/SHA/source checks, and remove the erroneous ban on the literal format word. No production file, runtime behavior, external detector, registry, lock or budget is modified.
- A passing third CI run is necessary before marking the full unittest gate green. Performance qualification and native/live evidence remain **AUSENTE**.

## CI attempt 3 — PASS (full current integration merge checkout)

- [GitHub Actions run 39585880993](https://github.com/oguirado/wender-agent/actions/runs/39585880993); job `119174524017`; tested PR head `de49685afc7ae87821a7e786cb8b8c72aa879301`; event `pull_request`; conclusion **success**.
- Runner OS `ubuntu-24.04`; Python `3.12.15`; `numpy>=2.0`, `websocket-client` installed successfully; checkout via `actions/checkout@v4`.
- **Exact acceptance gate:** `python3 -m unittest tests.test_p1_wc_work_metrics_unit`.
- **Raw observed gate terminal:**
  ```text
  ................................
  ----------------------------------------------------------------------
  Ran 32 tests in 0.283s

  OK
  ```
- Pass count **32/32**; **0 failures, 0 errors**; no skipped/xfail/unexpected-success marks. This is **GitHub-hosted CI functional unit gate evidence**, not a host-performance certification.
- This success follows a correction **only in the owned unit-test file**: replacing an unsound `"rgb24"`-string exclusion with independent hex and Base64 pixel-byte checks. The production module remains unchanged from the original PR commit.
- Known limitations: **AUSENTE**: live four-window 640×360 host p95 capture→description, real per-window CPU mean, scheduler round p95 and offline transport round p95; live eligible visit counts; full semantic mutation campaign, verified detector-backed positive dispatch and app outcome latency. Targets remain `TARGET`, not `MEASURED`.
- This report-only follow-up changes the PR head and triggers another CI run. Keep the PR as draft until that new head's gate has also been observed green; do not infer approval/merge from collection.
