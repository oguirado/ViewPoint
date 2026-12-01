# Builder report — p1-wc-score-seal / a1

**Status: collected, CI verified for the preceding PR head; final host acceptance remains authoritative.** Local VM gate is blocked by its partial staging tree, but GitHub Actions ran the six tests successfully on PR #260's complete integration-merge checkout. A PR is collection, not conductor acceptance.

## Source evidence

- GitHub connector `mcp__GitHub__fetch` resolved the exact ref `bridge/integration` to commit `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7` (tree `e10be0c155fb9f8906f16a86fa0f720190f6f112`).
- GitHub connector `mcp__GitHub__fetch_file` read, explicitly at `ref=bridge/integration`, `wender/learn/multiwin_scorecard.py` (1,182 source lines, 64,249 UTF-8 bytes; blob `a3d3adcbce6f0279c20e2f8cadd7bdc509d69b4f`), `wender/perceive/session_registry.py` (598 source lines, 23,858 UTF-8 bytes; blob `142c03c4f5d14b90d119489a43673ff8a086f93f`), and the task's `task.md` / `task.json`.
- Independent SHA-256 implementation over the returned exact UTF-8 source bytes was self-checked against the standard `abc` vector before calculating the requested file answers. No missing source answer is guessed. The task metadata contains a historical `7a42b2d...` commit; this report binds the live ref actually observed, not that historical claim.
- Public API/source anchors: `multiwin_scorecard.py:144-185, 246-253, 294-319, 502-526, 716-723, 823-831, 871-945, 948-951, 974-1003, 1015-1023, 1115-1182`; `session_registry.py:25, 58-73, 120-148, 152-171, 389-415, 450-453, 480-509, 579-590`.

## Evidence answers

- **E0 (request_index 0)** `23f5013c5fdbbbd2b0b2e3b52eff999ea60fa7467f575b04ffe071d8c1f089ef`
- **E1 (request_index 1)** exact source line 144: `class Scenario:`
- **E2 (request_index 2)** `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d`
- **E3 (request_index 3)** exact source line 25: `class RegistryError(ValueError):`

## Changes

1. `wender/learn/multiwin_scorecard.py`: align the scorecard's structural `handle_key` validator with the real positive-generation `SessionRegistry.Handle` contract, rejecting generation 0. Preserve the existing manifest-row seal recomputation at lines 998-1003 and the existing distinct torn-frame / pixel-mismatch paths.
2. `tests/test_p1_wc_score_seal_unit.py`: six undecorated `unittest` methods with lazy producer imports, real offline registries, leased locks, actual budget reservations/commits, real pixel-region detection, RAM-only frame ownership, independently constructed canonical/hash and integer confusion oracles, fresh isolated and interleaved replays, refusal-path assertions and a seven-case explicit semantic mutant denominator. Positive controls are asserted before mutants; an empty detector never claims settled.
3. `docs/spec/p1_wc_score_seal.md`: interface/order, source-line provenance, classification correction, target-only host budgets, refusals and missing evidence.
4. `.wavemind/bridge/outbox/chatgpt/p1-wc-score-seal/a1/report.md`: this source/evidence/test report.
5. `.wavemind/bridge/outbox/chatgpt/p1-wc-score-seal/a1/result.json`: canonical identifiers, nonce, observed ref, answers, changed paths with null hashes as required.

Only the five permitted paths were written on `bridge/p1-wc-score-seal/a1`. No writes to `main`, `bridge/integration`, inbox, bridge protocol/state or other workers' outboxes.

## Test output observed

- `python3 -m py_compile tests/test_p1_wc_score_seal_unit.py` in the local staging directory: exit status **0** (syntax check only).
- Exact `python3 -m unittest tests.test_p1_wc_score_seal_unit` in `/mnt/data/p1_wc_work` (partial staging directory, **not** a current full `bridge/integration` checkout): **Ran 6 tests; FAILED (errors=6); exit status 1**. Each failure was `ImportError: cannot import name 'multiwin_scorecard' from 'wender.learn' (unknown location)`, because the real producer source tree was not mounted into that local staging directory.
- Consequently runtime positive controls are **not observed green**; semantic kills are **AUSENTE**, not `0/7` and not `7/7`. Survivors, equivalents, invalid controls and missing anchors are all **AUSENTE** as observed results; crashes/import errors were **not counted as kills**. VM execution evidence against the complete authoritative checkout is **AUSENTE**. No host timing or budget was measured.

## Limitations

- **BLOCKED: FULL_CHECKOUT_UNAVAILABLE.** The GitHub connector supports exact-ref source reads, branch creation, explicit-branch writes and a PR, but this local VM lacks the full private checkout needed for an authoritative gate. The orchestrator/owner must run `python3 -m unittest tests.test_p1_wc_score_seal_unit` against the full current integration checkout and confirm `OK` with nonzero tests before accepting.
- **PRODUCTION_DEFECT (outside permitted write paths):** `tests/test_jq2a_m7_c1_replay_scorecard_implementation.py:60-65` constructs a purported torn frame by `dataclasses.replace(frame, digest='0'*64)`; strict `FrameRef.__post_init__` rejects that in the constructor, whereas that older test expects a later scorecard `torn_frame`. It was not edited. The focused new test makes a valid frame first, then corrupts the delivered digest, and separately checks the constructor rejection path.
- A uniform seal is deterministic integrity evidence, not a secret signature against a forger who can re-sign an entirely fabricated manifest. This scope tests content binding and refuses absent comparators/denominators rather than claiming authentication.

## ABSENT

- Full-checkout gate **in this local VM**; independent mutation campaign results beyond the focused test's assertions; external conductor/host acceptance. The preceding PR head's GitHub Actions gate is verified green (details under CI evidence).
- Native capture, live image/profile, network quota and live transport outcomes.
- Host measurements for four 640×360 windows: capture-to-description p95 ≤50 ms, mean CPU ≤8 ms/window, scheduler p95 ≤1 ms/round, offline-transport round p95 ≤100 ms. All are **TARGET**, not measured; queue wait, real CPU service, provider time and application outcome latency are **AUSENTE**, never synthetic zero.
- No X, Docker, network or frame bytes were used by the offline fixture; source retrieval and publication occurred only via the authenticated GitHub connector.

## Local VM gate rerun (exact output)

Command in `/mnt/data/p1_wc_work`: `python3 -m unittest tests.test_p1_wc_score_seal_unit`.
Exit status: `1`. This environment contains only a partial staging directory; the producer's `wender/learn/multiwin_scorecard.py` is not mounted here. The **verbatim complete stderr/stdout** follows; import failures are not counted as semantic kills.

```text
EEEEEE
======================================================================
ERROR: test_c_lanes_caller_mutation_after_admission_and_structural_generation (tests.test_p1_wc_score_seal_unit.TestP1ScoreSeal.test_c_lanes_caller_mutation_after_admission_and_structural_generation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 405, in test_c_lanes_caller_mutation_after_admission_and_structural_generation
    m, reg, gov, locks, vision = self._providers()
                                 ~~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 213, in _providers
    from wender.learn import multiwin_scorecard as m
ImportError: cannot import name 'multiwin_scorecard' from 'wender.learn' (unknown location)

======================================================================
ERROR: test_c_lanes_constructor_rejection_torn_rgb_pixel_and_foreign_generation (tests.test_p1_wc_score_seal_unit.TestP1ScoreSeal.test_c_lanes_constructor_rejection_torn_rgb_pixel_and_foreign_generation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 359, in test_c_lanes_constructor_rejection_torn_rgb_pixel_and_foreign_generation
    m, reg, _, _, original, positive = self._positive(lanes=1, events_per_lane=1)
                                       ~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 221, in _positive
    m, reg, gov, locks, vision = self._providers()
                                 ~~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 213, in _providers
    from wender.learn import multiwin_scorecard as m
ImportError: cannot import name 'multiwin_scorecard' from 'wender.learn' (unknown location)

======================================================================
ERROR: test_c_lanes_isolated_independent_interleaved_replay_real_sends_and_cleanup (tests.test_p1_wc_score_seal_unit.TestP1ScoreSeal.test_c_lanes_isolated_independent_interleaved_replay_real_sends_and_cleanup)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 263, in test_c_lanes_isolated_independent_interleaved_replay_real_sends_and_cleanup
    m, reg, scenario, adapters, report, card = self._positive()
                                               ~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 221, in _positive
    m, reg, gov, locks, vision = self._providers()
                                 ~~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 213, in _providers
    from wender.learn import multiwin_scorecard as m
ImportError: cannot import name 'multiwin_scorecard' from 'wender.learn' (unknown location)

======================================================================
ERROR: test_c_score_content_seal_mutant_matrix (tests.test_p1_wc_score_seal_unit.TestP1ScoreSeal.test_c_score_content_seal_mutant_matrix)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 313, in test_c_score_content_seal_mutant_matrix
    m, reg, _, _, report, good = self._positive()
                                 ~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 221, in _positive
    m, reg, gov, locks, vision = self._providers()
                                 ~~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 213, in _providers
    from wender.learn import multiwin_scorecard as m
ImportError: cannot import name 'multiwin_scorecard' from 'wender.learn' (unknown location)

======================================================================
ERROR: test_c_score_fields_hash_bytes_integer_pool_and_per_target_denominators (tests.test_p1_wc_score_seal_unit.TestP1ScoreSeal.test_c_score_fields_hash_bytes_integer_pool_and_per_target_denominators)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 229, in test_c_score_fields_hash_bytes_integer_pool_and_per_target_denominators
    m, reg, _, _, report, card = self._positive()
                                 ~~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 221, in _positive
    m, reg, gov, locks, vision = self._providers()
                                 ~~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 213, in _providers
    from wender.learn import multiwin_scorecard as m
ImportError: cannot import name 'multiwin_scorecard' from 'wender.learn' (unknown location)

======================================================================
ERROR: test_empty_detector_support_never_dispatches_or_spends (tests.test_p1_wc_score_seal_unit.TestP1ScoreSeal.test_empty_detector_support_never_dispatches_or_spends)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 385, in test_empty_detector_support_never_dispatches_or_spends
    m, reg, _, adapters, report, card = self._positive(
                                        ~~~~~~~~~~~~~~^
        lanes=1, events_per_lane=1, mode="no_regions")
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 221, in _positive
    m, reg, gov, locks, vision = self._providers()
                                 ~~~~~~~~~~~~~~~^^
  File "/mnt/data/p1_wc_work/tests/test_p1_wc_score_seal_unit.py", line 213, in _providers
    from wender.learn import multiwin_scorecard as m
ImportError: cannot import name 'multiwin_scorecard' from 'wender.learn' (unknown location)

----------------------------------------------------------------------
Ran 6 tests in 0.002s

FAILED (errors=6)
```

## CI evidence

GitHub connector supports reading the workflow runs, jobs and their decoded job logs. The preceding PR-head check is verified **green** (this section records an already completed check before the evidence-only push, so the new push requires its own independent follow-up):

- PR: https://github.com/oguirado/wender-agent/pull/260 (head `3f73e9baf243aac9f31d0c77ce5e92b6fed72424`, base `bridge/integration`)
- Workflow: `bridge-gate`, run URL https://github.com/oguirado/wender-agent/actions/runs/39586279439; **conclusion: `success`**.
- Job `gate`, job URL https://github.com/oguirado/wender-agent/actions/runs/39586279439/job/119175864162; **conclusion: `success`**.
- The job actually ran the task's gate on the GitHub-generated integration merge checkout, producing the following exact test-result lines:

```text
2026-10-21T10:40:27.8604458Z ##[group]python3 -m unittest tests.test_p1_wc_score_seal_unit
2026-10-21T10:40:28.1450280Z ......
2026-10-21T10:40:28.1450912Z ----------------------------------------------------------------------
2026-10-21T10:40:28.1459591Z Ran 6 tests in 0.198s
2026-10-21T10:40:28.1462273Z 
2026-10-21T10:40:28.1462534Z OK
2026-10-21T10:40:28.1463188Z ##[endgroup]
```

Last nonempty lines of the decoded job log, including the non-fatal Actions runtime warning:

```text
2026-10-21T10:40:28.4768285Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:40:28.4830370Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:40:28.5478780Z Cleaning up orphan processes
2026-10-21T10:40:28.5681057Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

**Boundary:** GitHub CI is verified for the cited run only; the conductor's host gate remains authoritative. The next evidence-only commit triggers another PR run and must itself be observed.

### Post-evidence-commit CI verification (PR head `93c3d21f9192bace1e01dde89a4d4726cedde315`)

- Workflow: `bridge-gate`, GitHub Actions run URL: https://github.com/oguirado/wender-agent/actions/runs/39588427252
- Workflow **conclusion: `success`**, status `completed`, run number `54`.
- Check job `gate`: https://github.com/oguirado/wender-agent/actions/runs/39588427252/job/119183027012 ; **conclusion: `success`**. The GitHub connector successfully read the job and its decoded log.
- Exact passing gate lines from the decoded job log:

```text
2026-10-21T10:58:08.6908472Z ##[group]python3 -m unittest tests.test_p1_wc_score_seal_unit
2026-10-21T10:58:09.2059441Z ......
2026-10-21T10:58:09.2064200Z ----------------------------------------------------------------------
2026-10-21T10:58:09.2065230Z Ran 6 tests in 0.391s
2026-10-21T10:58:09.2065669Z
2026-10-21T10:58:09.2065821Z OK
2026-10-21T10:58:09.2066819Z ##[endgroup]
```

The final nonempty lines of that same job's decoded log (nonfatal Actions runtime warning):

```text
2026-10-21T10:58:09.6401316Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:58:09.6403279Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:58:09.6956257Z Cleaning up orphan processes
2026-10-21T10:58:09.7236684Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

This attests that the evidence-only commit's integration merge passed CI; the current report-update commit will itself receive a subsequent check. The conductor's host gate remains authoritative.
