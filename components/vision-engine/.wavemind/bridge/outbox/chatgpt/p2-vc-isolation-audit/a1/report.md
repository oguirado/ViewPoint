# P2/VC isolation audit — chatgpt-f / a1

## Source evidence

Repository: `oguirado/vision-engine`. Read `.wavemind/bridge/inbox/chatgpt/p2-vc-isolation-audit/a1/task.md` and `task.json`, then both pinned source files, with the GitHub connector and explicit ref `bridge/integration`. The ref resolved in this session to commit `f4e0b4a7457078d520336f012b0f42e7e7a6681d`; the task metadata's older `ad12c0a...` was **not** substituted for that live resolved ref. This is an observed commit ID, not a claimed host execution result.

- `vadapt/xfb.py`: exact byte SHA-256 `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`.
- `tests/test_jq3_r_r1_j23_mutkill_xfb_ramws_rtring_str_fda281.py`: exact byte SHA-256 `75b3899134744331a1f2784f59c8fc0fa11c8936175f97058aa11e7388f0c0f6`.
- Original poisoned `TestRealAssertions.test_m_vadapt_xfb_2_real` (test file lines 100–124) aliases `xfb.os.open` to process `os.open` and restores the already-modified value. The separate paired repair owns that path. No ungranted original was edited.

## Evidence answers

| Request | Answer |
|---|---|
| E0 (0), exact SHA-256 of `vadapt/xfb.py` | `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05` |
| E1 (1), verbatim source line 38 | `class XwdError(Exception):` |
| E2 (2), exact SHA-256 of original poisoned test file | `75b3899134744331a1f2784f59c8fc0fa11c8936175f97058aa11e7388f0c0f6` |
| E3 (3), verbatim test file line 80 | `class TestRealAssertions(unittest.TestCase):` |

## Changes

- `eval/v2eval/p2_isolation_audit.py`: new, stdlib-only spawned-child unittest protocol executor with 60 s / 2 GiB maximum boundary, before/after process-state snapshots and finally-restoration; deterministic solo/coupled original-body comparisons; source-pinned structural AST mutant construction; immutable ordered `p2.ast_site/v1` and `p2.mutation_trial/v1` records; frozen selected/eligible/raw populations and receipt reconciliation; strict semantic-kill classification.
- `tests/test_p2_vc_isolation_audit_unit.py`: 13 gate tests covering positive scoped patches (also exception cleanup), independent predicate poison fixtures, unmodified legacy original, skip/XFAIL/XPASS/exception retention, AST uniqueness/source staleness, strict rejection codes, selected/generated/kill denominators and proof rules. Fixture methods are deliberately excluded from outer unittest discovery using `load_tests`; they run as real `TestCase` bodies in fresh processes.
- `docs/spec/p2_vc_isolation_audit.md`: full ordered interfaces, source/file/line citations, domains and refusals, budgets, control definitions, distinct leak and semantic outcomes, limitations and remaining `AUSENTE`.
- `.wavemind/bridge/outbox/chatgpt/p2-vc-isolation-audit/a1/report.md`: this source/test evidence and limitations.
- `.wavemind/bridge/outbox/chatgpt/p2-vc-isolation-audit/a1/result.json`: one-line machine-readable collection receipt; nonce and four evidence answers.

All five paths are the only intended task-branch writes. GitHub's per-file contents API creates sequential per-file commits, not one atomic multi-file commit. No main writes, merges or foreign repairs.

## Test output observed

Exact command, run from the root of a **local Python 3.13 surrogate checkout** (not the full bridge/integration source tree):

```text
$ python3 -m unittest tests.test_p2_vc_isolation_audit_unit
.............
----------------------------------------------------------------------
Ran 13 tests in 31.294s

OK
```

The local surrogate contains a minimal `vadapt.xfb` and a poison-test method matching the pinned original's aliasing mechanism; the production and new test files were read back from GitHub with matching Git blob SHA-1 hashes. **Do not mistake this local test for the full checkout, Python 3.12 CI, or aarch64 host acceptance.** An earlier local draft gate failed one raw-vs-eligible census assertion; the input fixture was corrected, and the exact final gate above passed. No false PASS or manufactured semantic kill is claimed for the failure.

Actual local specimen observations (all one fully qualified `_OriginalBodies.test_*` ID, all executed once with inner `PASS`, `restored=True`, except where indicated):

| Original body / negative predicate | Audit code | Detected process-state effects |
|---|---|---|
| `test_clean`, `test_scoped_patch`, `test_scoped_patch_exception` | PASS (positive) | 0 each; process `os.open` original identity restored |
| `test_leak_os_open` | ISOLATION_FAILURE | `os.open=1` |
| `test_leak_environment` | ISOLATION_FAILURE | `environment=1` |
| `test_leak_module` | ISOLATION_FAILURE | `module_cache=1` |
| `test_leak_thread` | ISOLATION_FAILURE | `threads=1, locks=1, weak_references=1` |
| `test_leak_weak_reference` | ISOLATION_FAILURE | `weak_references=2` |
| `test_leak_lock` | ISOLATION_FAILURE | `locks=1` |
| Unmodified `TestRealAssertions.test_m_vadapt_xfb_2_real` (local surrogate) | ISOLATION_FAILURE | `os.open=1, module_globals=1`; inner PASS |

Additional one-ID specimens: `test_semantic_failure` => `ASSERTION_FAILURE` with original-body `AssertionError`; `test_bad_error` => `ERROR` with `RuntimeError`; `test_expected_failure` => `XFAIL`; `test_unexpected_success` => `XPASS`; `test_skipped` => `SKIPPED`. All preserved inner outcomes and `restored=True`; none accepted as a positive original nor called semantic kills.

The freeze/reducer test proved `selected = generated + stale + deferred`, `generated = invalid + executed`, and `executed = killed + survived + equivalent + infrastructure + baseline_red`. The unit corpus's receipt labels are synthetic **validation fixtures**, not an empirical production mutation score; production mutation scores remain `AUSENTE`.

## CI evidence

GitHub connector observed **completed/success** `bridge-gate` for head commit `cd8c2f1a09fa0ce5d1fcdfdd19d11a7e43eb0af0` on PR #306 into `bridge/integration` (base `7e50d6e2d1c647953eff809524df3bd08b33e50b`): [PR check run](https://github.com/oguirado/vision-engine/actions/runs/39611084157/job/119259789336), [workflow](https://github.com/oguirado/vision-engine/actions/runs/39611084157). Gate job ID `119259789336`, status `completed`, conclusion `success`, check completed 2026-10-21T13:47:49Z; all reported job steps, including **Run the task acceptance gate**, had `success`. The companion [push check](https://github.com/oguirado/vision-engine/actions/runs/39611024590/job/119259586243) was also `completed/success`. `bridge-gate` workflow is configured to execute the acceptance command `python3 -m unittest tests.test_p2_vc_isolation_audit_unit` on Python 3.12. The GitHub PR REST endpoint reported `mergeable=true`, `mergeable_state=clean` at observation time.

**Last lines of the CI log: AUSENTE.** The connector returned an empty response for the workflow logs and rejected the GitHub job-log URL as an unsupported endpoint; check-run `output.summary` and `output.text` were null. Thus the CI **conclusion and check URL were independently read**, but no line-level log transcript or exact CI test count was available. No log tail has been invented. A later outbox evidence update may create another check; the final observed head check should be read again after that push. The conductor's host/aarch64 gate remains authoritative.

## Limitations

The VM used for the above test contained a minimal local surrogate, not a complete copy of all current `bridge/integration` modules. Local test time is a VM observation, **not** host performance. The task doesn't grant repair of the original poisoned file, unpinning unrelated vision tests, modifying proprietary runtimes, persistent output, or changing CI workflow logic. Snapshotting `/dev/shm` sees candidate name changes but cannot independently attribute ownership to the specimen when other processes create names. A leaked live thread/lock cannot safely be force-reaped; the spawned process is disposed instead.

## ABSENT

Authoritative conductor/aarch64 gate; upstream paired repair; end-to-end production mutation denominators/scores; independently bound SHM owner receipts; unrelated historical host OOM; raw CI check log tail (unavailable through connector).
