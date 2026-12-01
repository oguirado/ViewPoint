# p1-wc-change-route — a1 — evidence and local draft report

**Status:** Published as a worker-branch pull request for review. The local VM gate remains blocked by an incomplete checkout, but the genuine full-tree GitHub Actions bridge-gate passed (see CI evidence). **Conductor host acceptance remains AUSENTE.** The branch and PR can be independently checked on GitHub.
The four exclusive-path artifacts below are being delivered in one commit on the exclusive worker branch.
This is not a collection-accepted or release-certified result.

## Source evidence

- Repository: `oguirado/wender-agent`.
- Requested and read ref: `bridge/integration` (explicit on each `fetch_file` call using the connected GitHub MCP plugin).
- Observed head of `refs/heads/bridge/integration`: `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`, read directly via `.../git/ref/heads/bridge/integration` and checked again during preparation.
- Task card and metadata: `.wavemind/bridge/inbox/gemini-spark/p1-wc-change-route/a1/task.md` and `task.json`, both read at requested ref before bound source files.
- Bound source files read in entirety: `wender/perceive/session_registry.py` (Git blob SHA `142c03c4f5d14b90d119489a43673ff8a086f93f`), `wender/perceive/parallel_perceive.py` (Git blob SHA `e9ae3893e1b6bb6c9a8b69f69fcbcfbdca48d779`), and `wender/perceive/vision_adapter.py` (Git blob SHA `b9f72e0446b1289c722fe0df96d7f540a4c9266d`).
- The task metadata recorded an earlier source commit `b4c7de950d94f50eb6f1d4d699ae463c227bc8c2`. The live branch was observed at `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`; a GitHub commit comparison confirms it is 37 commits ahead and 0 behind. No older-commit binding is inferred.
- Source hashes below were calculated over UTF-8 content supplied by GitHub `fetch_file`, independently of Git blob SHA identifiers. The SHA-256 calculator was cross-checked against the standard `abc` known-answer vector.

## Evidence answers

| index | answer |
|---:|---|
| 0 | `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d` |
| 1 | `class RegistryError(ValueError):` |
| 2 | `181702a905799c1b467a80ce3f87ca4c14724b21f8e1b1583b39266a704e74f6` |
| 3 | `class ObservationError(ValueError):` |
| 4 | `f0b5e9ac8644f29c29f444cd3376fb6ad2ece70062ad7efb67d6b01075856374` |
| 5 | `class Frame:` |

## Changes

1. `wender/perceive/proto1_change_route.py` — **included in worker branch commit**. Adds documented public `ChangeEvidenceRouter.route`, `route_many` and `c_score_identity_preconditions`. Uses real `SessionRegistry`, strict `FrameRef` and `Observation` contracts, exact structural full-identity keys, authoritative registry epoch/sequence admission, owned immutable RGB24 and independent SHA recomputation. It refuses unsupported kinds, booleans, retired generations, same-epoch resize, epoch regression, frame gaps, digest conflicts, and tampered buffers. Bounded routing groups and per-lane history, a work admission ceiling, failure-closed detector exceptions, and an exactly-once no-resend claim are present. It does not infer settled or a C-score from unavailable calibration.
2. `tests/test_p1_wc_change_route_unit.py` — **included in worker branch commit**. Adds 15 focused offline unittest methods covering strict field order and raw bytes, source detachment, two different kinds with shared IDs, reverse lane completion, refusal with unchanged sibling sends/history, geometry/epoch/generation fences and cleanup, gaps, booleans, buffer tampering, digest mismatch, injected detector exhaustion, exactly-once parallel duplicate claims, uncertain publisher callbacks, bound C-score identity prerequisites, and genuine producer parallel-perception interaction.
3. `.wavemind/bridge/outbox/gemini-spark/p1-wc-change-route/a1/result.json` — **included in worker branch commit**, skeleton-compatible metadata with SHA-256 answers and null artifact SHA placeholders.
4. `.wavemind/bridge/outbox/gemini-spark/p1-wc-change-route/a1/report.md` — **included in worker branch commit**, this evidence report.

No inbox, protocol, state, unrelated worker output, or other repository paths were changed. The four permitted files are proposed in one worker-branch commit for one pull request; no merge is requested.

## Test output observed

- **Exact requested command in available VM, with local draft code only:** `python3 -m unittest tests.test_p1_wc_change_route_unit` — `Ran 15 tests`; **FAILED (errors=15)**. Each errors at the import of `wender.perceive.session_registry`: `ModuleNotFoundError: No module named 'wender.perceive.session_registry'`. These import errors are *not* kills or verification passes.
- **Separate local contract-simulator smoke test, NOT acceptance:** with `PYTHONPATH` pointing to isolated stand-in contract modules outside the four delivery paths, `python3 -m unittest tests.test_p1_wc_change_route_unit` — `Ran 15 tests ... OK` in VM. Simulated contract classes cannot replace the genuine current repository checkout. No production regression claim follows from this run.
- **Semantic negative-input mutation controls:** 9 explicitly named, locally simulated cases; 9/9 refused. Local input-case survivors 0; equivalents 0; invalid controls 0; missing anchors 0. This is input-evidence mutation sensitivity, **not** a valid code-mutation-score denominator. Genuine code semantic kills, survivors, equivalents and invalid controls: **AUSENTE** pending full-checkout validation.
- VM-only unittest wall-clock reporting is development diagnostics, not host-performance measurement. No skips, expected failures, unexpected successes or zero-test gate outcomes were treated as passes.

## Limitations

- The task metadata declares a Gemini Spark custom MCP surface (`gemini-spark-mcp`), whereas this session provides the ChatGPT GitHub connector. Identifiers in `result.json` are copied from the task, not an attestation that the named Gemini execution surface was used. Execution-surface equivalence: **AUSENTE**.
- The available VM contains the user-provided prompt and two new local files but **not a full checkout** of `bridge/integration`. Repository sources were read through GitHub MCP, which does not expose a mounted checkout. Therefore the mandatory strict-constructor full-tree gate has not passed.
- The operator explicitly requested publication in this conversation after providing the task. The four exact destination paths were enumerated before publication. All other paths remain excluded.
- `VisionEngineAdapter` at the read ref exposes `screen_identity` and `changed_regions`, but no calibrated C-score or trustworthy detector operation-exhaustion telemetry. C-score and real detector-level operation budget verdicts are **AUSENTE**; this draft enforces admission ceilings and propagates detector exhaustion explicitly, without an inferred settled result.
- All numerical performance constraints are **TARGET**, not measured: four 640 × 360 windows; capture-to-description p95 50 ms; mean CPU 8 ms per window; scheduler p95 1 ms per round; offline transport p95 100 ms per round. Actual queue wait, real CPU service time, provider latency, application outcome latency, live capsules, UI-image evidence and network quota are **AUSENTE**.
- No host-performance or service-level target was converted into a passing VM assertion. Pixel buffers stayed in RAM in tests; no screenshots, encoded RGB fixtures, pixels in logs, X connection, Docker process, or network transport was exercised by tests.

## ABSENT

- Task-declared Gemini Spark custom execution surface: **AUSENTE**.
- Full current `bridge/integration` checkout in this VM: **AUSENTE**.
- Successful exact gate on the genuine GitHub Actions pull-request checkout: **CITED** by bridge-gate run 39585792080; the separate conductor host-gate verdict is **AUSENTE**.
- Further independent per-file operator confirmations: **AUSENTE**; publication was expressly requested by the operator in the conversation.
- GitHub worker branch and PR #252: verified by GitHub connector; GitHub CI result: **success** on commit 80ed247; orchestrator collection acceptance: **AUSENTE**.
- Calibrated C-score producer, detector operation exhaustion accounting, host timing distributions and live cross-platform window measurements: **AUSENTE**.
- Independently verified external `PRODUCTION_DEFECT`: **AUSENTE**. No unrelated production module was modified or diagnosed as defective without direct evidence.

Publication and the required GitHub Actions full-checkout acceptance command are **verified**. The conductor's independent host gate and collection acceptance remain **AUSENTE**. The local simulator cannot substitute for that authoritative acceptance.

## Local exact-gate recheck (2026-10-21, available VM)

Command (executed in `/mnt/data/p1-wc-change-route`): `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_p1_wc_change_route_unit`.
Environment: CPython 3.13.5; NumPy 2.3.5; incomplete local source layout. Exit code **1**. The **exact full combined stdout/stderr** captured in `/mnt/data/local-gate-20261021.log` is:

```text
EEEEEEEEEEEEEEE
======================================================================
ERROR: test_batch_invalid_item_cannot_poison_valid_sibling (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_batch_invalid_item_cannot_poison_valid_sibling)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_bool_epoch_sequence_generation_refused (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_bool_epoch_sequence_generation_refused)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_c_score_identity_requirements_and_absent_score (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_c_score_identity_requirements_and_absent_score)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_detector_exhaustion_never_publishes_unchanged_or_settled (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_detector_exhaustion_never_publishes_unchanged_or_settled)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_digest_tampering_and_mutable_root_fail_closed (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_digest_tampering_and_mutable_root_fail_closed)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_failed_publisher_consumes_uncertain_claim (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_failed_publisher_consumes_uncertain_claim)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_geometry_resize_same_epoch_requires_explicit_bump (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_geometry_resize_same_epoch_requires_explicit_bump)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_idempotent_claim_and_conflicting_content (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_idempotent_claim_and_conflicting_content)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_old_epoch_stop_and_retired_generation_are_fenced (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_old_epoch_stop_and_retired_generation_are_fenced)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_real_parallel_perception_grouping_matches_full_identity (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_real_parallel_perception_grouping_matches_full_identity)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_real_reference_fields_and_independent_digest_ownership (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_real_reference_fields_and_independent_digest_ownership)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_serialized_stale_gap_cannot_absorb_sibling_lane (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_serialized_stale_gap_cannot_absorb_sibling_lane)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_threaded_duplicate_claims_only_publish_once (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_threaded_duplicate_claims_only_publish_once)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_two_kinds_shared_id_reverse_completion_preserves_submission (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_two_kinds_shared_id_reverse_completion_preserves_submission)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

======================================================================
ERROR: test_valid_semantic_mutants_all_refused_with_independent_sibling (tests.test_p1_wc_change_route_unit.TestChangeRoute.test_valid_semantic_mutants_all_refused_with_independent_sibling)
Count explicit *input* semantic mutants, not import crashes as kills.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/p1-wc-change-route/tests/test_p1_wc_change_route_unit.py", line 62, in setUp
    from wender.perceive.session_registry import SessionRegistry
ModuleNotFoundError: No module named 'wender.perceive.session_registry'

----------------------------------------------------------------------
Ran 15 tests in 0.003s

FAILED (errors=15)
```

All 15 exceptions occurred in `setUp` before real constructors or the router ran. Import failure is **not** an acceptance pass, a semantic kill, or a diagnosed product defect. The full merged GitHub Actions gate must be checked separately.

## CI evidence

- **Check run:** https://github.com/oguirado/wender-agent/actions/runs/39585792080 (GitHub Actions `bridge-gate`, workflow run id `39585792080`, event `pull_request`).
- **Job/check URL:** https://github.com/oguirado/wender-agent/actions/runs/39585792080/job/119174219817 (`gate`, check id `119174219817`).
- **Conclusion:** `success` (`completed`) on PR #252 at head commit `80ed247defba43267e3053aafdd0432a8b4b9002`; the job step `Run the task acceptance gate` also concluded `success`.
- **Exact task acceptance command:** `python3 -m unittest tests.test_p1_wc_change_route_unit`, with real source checkout on GitHub's Ubuntu 24.04 runner, Python 3.12.15.
- **Observed gate output (verbatim lines from downloaded GitHub job log):**

```text
2026-10-21T10:36:25.7341277Z ##[group]python3 -m unittest tests.test_p1_wc_change_route_unit
2026-10-21T10:36:26.0463018Z ...............
2026-10-21T10:36:26.0463980Z ----------------------------------------------------------------------
2026-10-21T10:36:26.0471927Z Ran 15 tests in 0.112s
2026-10-21T10:36:26.0472558Z 
2026-10-21T10:36:26.0472924Z OK
2026-10-21T10:36:26.0474347Z ##[endgroup]
```

- **Last lines of the downloaded job log** (post-job cleanup follows the passing task gate):

```text
2026-10-21T10:36:26.3845951Z [command]/usr/bin/git config --local --name-only --get-regexp http\.https\:\/\/github\.com\/\.extraheader
2026-10-21T10:36:26.3898471Z http.https://github.com/.extraheader
2026-10-21T10:36:26.3930285Z [command]/usr/bin/git config --local --unset-all http.https://github.com/.extraheader
2026-10-21T10:36:26.3981196Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'http\.https\:\/\/github\.com\/\.extraheader' && git config --local --unset-all 'http.https://github.com/.extraheader' || :"
2026-10-21T10:36:26.4361133Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:36:26.4425668Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:36:26.4952543Z Cleaning up orphan processes
2026-10-21T10:36:26.5334929Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

- The Node.js action deprecation warning occurred **after** the successful test; it did not fail the gate.
- A new push containing this CI evidence will itself trigger another check; do not equate the previous green run with unobserved future checks. The conductor's host gate remains authoritative, and release/collection acceptance remains **AUSENTE** until the conductor confirms it.
