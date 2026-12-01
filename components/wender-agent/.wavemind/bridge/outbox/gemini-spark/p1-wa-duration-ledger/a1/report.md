# p1-wa-duration-ledger / a1 — local implementation report

## Source evidence

- Actual reader: **ChatGPT's connected GitHub MCP**, not the task-assigned Gemini Spark custom MCP. No assertion of Gemini model execution is made here. The `gemini-spark` metadata copied into `result.json` denotes the **assigned task identity**, not the worker that executed this local preparation.
- Repository: `oguirado/wender-agent`, requested and read ref `bridge/integration`. Branch HEAD observed from GitHub API: `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. Task metadata mentions older `6cf42e8e4d52e820540f2811feead1b849f2a17b`.
- Read at ref explicitly: `.wavemind/bridge/inbox/gemini-spark/p1-wa-duration-ledger/a1/task.md`, `task.json`, `PROMPT.md`, `tests/test_layers.py`, `wender/learn/multiwin_scorecard.py`, `tests/__init__.py`, `wender/learn/__init__.py`, `wender/__init__.py`.
- Bound blobs: `tests/test_layers.py` SHA-1 Git blob `34b72a97b53dffd3fcd28145bf9a478bb0b1cd4d`; `wender/learn/multiwin_scorecard.py` Git blob `a3d3adcbce6f0279c20e2f8cadd7bdc509d69b4f`.
- `PROMPT-ID p1-wa-duration-ledger a1 cda6c4750d26cb28` was fetched verbatim from the bound `PROMPT.md`.

## Evidence answers

- E0 (`tests/test_layers.py` exact UTF-8 bytes at ref): `7538e73d7398e18c6d54f1f13b9f563e32a882cd4ed6088abf703f7f7baaaaa1`.
- E1 exact first line: `"""Unit tests for the small real pieces of PERCEIVE (atspi, ladder), ACT, REMEMBER and LEARN."""`

## Changes (publication scope)

- `wender/learn/proto1_durations.py`: independent stdlib-only measured unittest collector, strict sample/digest/pin parser and validator, immutable conserved ledgers and fail-closed balanced plans.
- `tests/test_p1_wa_duration_ledger_unit.py`: 19 positive/refusal tests; independent expected bytes/hash; real two-case unittest baseline; barrier-and-seed concurrency; exact fail codes; mutation-sensitive checks.
- `docs/spec/p1_wa_duration_ledger.md`: contract, public API, source-line citations, invalid cases, evidence accounting and limitations.
- `.wavemind/bridge/outbox/gemini-spark/p1-wa-duration-ledger/a1/result.json`: structured assigned-task metadata and two evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/p1-wa-duration-ledger/a1/report.md`: this report.

## Test output observed

**Initial red discovery:** the module-level failing-probe `unittest.TestCase` helpers were unintentionally collected as top-level tests: `Ran 26 tests ... FAILED (failures=1, errors=1, skipped=1, expected failures=1, unexpected successes=1)`. Fixed by moving all bad-probe TestCase classes inside the invoking test method, so the main suite stays all-green and still verifies refusals against real unittest run results.

**Final local VM command from isolated local worktree root (reconfirmed before GitHub publication):**

```text
$ python3 -m unittest tests.test_p1_wa_duration_ledger_unit
...................
----------------------------------------------------------------------
Ran 19 tests in 0.047s

OK
```

No skipped tests, expected failures, unexpected successes, reported errors or failures in final run. A separate direct real `unittest` baseline (VM, pin `9c418c4...`, `tests.tiny_baseline`) observed `case_count=2`, `elapsed_ns=143390`, `cpu_ns=139659`, `outcome=PASS`, and SHA-256 `dec058a12007cb4a24f3aa04a6fdc6c0fa3e2e0bb812e42f57aad938f93318c4`. These are VM-local clock readings, **not** host metrics or official benchmark results; the synthetic 7 ns and 19 ns samples are validation fixtures, not timing measurements.

**Semantic mutants:** 8 killed / 8 attempted / 8 eligible; each failure was checked with the full unittest command. Tested mutants: accept bool as integer, ignore stale pin, ignore duplicate JSON keys, bypass sample digest comparison, permit zero case counts, change missing duration's exact refusal, reverse balancing priority, and accept negative elapsed. All mutants restored; final green gate above ran against restored production code.

**Named MUST-FAIL controls observed:** `DURATION_MISSING`, `PROBE_FAILED`, `STALE_SOURCE_PIN`, `NEGATIVE_ELAPSED_NS`, `NEGATIVE_CPU_NS`, `INVALID_CASE_COUNT`, `INVALID_ELAPSED_NS`, `INVALID_CPU_NS`, `DUPLICATE_JSON_KEY`, `DUPLICATE_SAMPLE`, `SAMPLE_DIGEST_MISMATCH`, `CAPABILITY_EVIDENCE_MISSING`, `UNMEASURED_CLOCK`, `LEDGER_INTEGRITY`. Corrupt input produces neither a ledger nor an accepted plan/serialized ledger.

## Limitations

This local run used **only a minimal worktree** (producer, test, package initializer stubs) rather than a full checkout. A separate `git ls-remote https://github.com/oguirado/wender-agent.git refs/heads/bridge/integration` failed: `Could not resolve host: github.com`. The GitHub app connector succeeded for source reads, but local shell has no GitHub network. Therefore a full revision-bound repo gate is **not certified**. Task assignment is to `gemini-spark-mcp`; actual connected write surface here is ChatGPT GitHub MCP. Do not interpret the copied task metadata as an assertion that Gemini executed this code. The operator explicitly authorized GitHub publication in the current conversation; the write surface remains ChatGPT GitHub MCP, not the assigned Gemini Spark MCP.

Publishing the authorized files to a review branch and opening one pull request is **collection for review**, not an assertion of production acceptance. No claim of host performance, full-checkout execution, CI verification, merge, or acceptance of downstream consumers is made. The PR URL and resulting commit must be verified in GitHub after this report is committed.

## ABSENT

- Full cloned checkout gate against latest remote `bridge/integration`: **AUSENTE**.
- Host wall/CPU timings, independently attested host capability provenance: **AUSENTE**.
- Genuine Gemini Spark executor identity and assigned custom GitHub MCP surface: **AUSENTE**.
- Orchestrator acceptance and merge, downstream gates, host validation: **AUSENTE**. Repository publication and PR creation are independently verified after commit; this report is written before those GitHub actions.

## Acceptance gate re-run — 2026-10-21, local VM

Invocation from `/mnt/data/duration-work` (isolated minimal worktree):

```text
$ python3 -m unittest tests.test_p1_wa_duration_ledger_unit
...................
----------------------------------------------------------------------
Ran 19 tests in 0.046s

OK
exit_code=0
```

Observed Python `3.13.5`. The exact Python module and unit test files locally have Git blob SHAs `826723f98f64449897bdb59d900c8d6e64b9133f` and `02835ce75b4c87b6e36fdbd5eee8828489fa799d`, matching the files read from the PR branch. No skips, expected failures or unexpected successes. `git ls-remote https://github.com/oguirado/wender-agent.git refs/heads/bridge/integration` failed with `Could not resolve host: github.com` (exit code 128). Thus this local gate is **not a full-checkout or host gate**. The conductor's host gate remains authoritative. This append is the CI-triggering publication, not CI evidence; record the exact workflow run and log after GitHub Actions executes.

## CI evidence

- Workflow: `bridge-gate`; trigger: PR synchronization into `bridge/integration` (GitHub pull-request merge gate).
- Pull request: https://github.com/oguirado/wender-agent/pull/253
- Run URL: https://github.com/oguirado/wender-agent/actions/runs/39585784930
- Check job URL: https://github.com/oguirado/wender-agent/actions/runs/39585784930/job/119174195940
- Commit tested (PR head): `5d4752fbf28b2a24641c1514fa7b6eb0df40e0dd`.
- GitHub connector observation: job `gate`, status **`completed`**, conclusion **`success`**.
- Acceptance command: `python3 -m unittest tests.test_p1_wa_duration_ledger_unit`, executed on GitHub Actions runner Python 3.12.15 using the repository checkout/PR merge.
- Log shows `Ran 19 tests in 0.044s` and `OK`; no skipped tests or failures shown.

Exact gate lines extracted from the downloaded GitHub Actions job log:

```text
2026-10-21T10:36:21.9264635Z ##[group]python3 -m unittest tests.test_p1_wa_duration_ledger_unit
2026-10-21T10:36:22.1038760Z ...................
2026-10-21T10:36:22.1050531Z Ran 19 tests in 0.044s
2026-10-21T10:36:22.1053745Z OK
2026-10-21T10:36:22.1054957Z ##[endgroup]
```

Last 14 nonempty lines of the complete GitHub Actions job log (verbatim):

```text
2026-10-21T10:36:22.3984184Z git version 2.55.0
2026-10-21T10:36:22.4072568Z Temporarily overriding HOME='/home/runner/work/_temp/df38885a-b368-47c8-8594-226dfc4989cc' before making global git config changes
2026-10-21T10:36:22.4074047Z Adding repository directory to the temporary git global config as a safe directory
2026-10-21T10:36:22.4075472Z [command]/usr/bin/git config --global --add safe.directory /home/runner/work/wender-agent/wender-agent
2026-10-21T10:36:22.4181061Z [command]/usr/bin/git config --local --name-only --get-regexp core\.sshCommand
2026-10-21T10:36:22.4331325Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'core\.sshCommand' && git config --local --unset-all 'core.sshCommand' || :"
2026-10-21T10:36:22.5192759Z [command]/usr/bin/git config --local --name-only --get-regexp http\.https\:\/\/github\.com\/\.extraheader
2026-10-21T10:36:22.5311101Z http.https://github.com/.extraheader
2026-10-21T10:36:22.5370932Z [command]/usr/bin/git config --local --unset-all http.https://github.com/.extraheader
2026-10-21T10:36:22.5528516Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'http\.https\:\/\/github\.com\/\.extraheader' && git config --local --unset-all 'http.https://github.com/.extraheader' || :"
2026-10-21T10:36:22.6392373Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:36:22.6523981Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:36:22.7128493Z Cleaning up orphan processes
2026-10-21T10:36:22.7456057Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

This run checked the first outbox evidence commit; adding this CI-evidence section creates an additional PR revision and a new `bridge-gate` run. The final PR revision's CI must be independently checked. The conductor's host gate remains authoritative; CI success is collection evidence, not acceptance or merge.
