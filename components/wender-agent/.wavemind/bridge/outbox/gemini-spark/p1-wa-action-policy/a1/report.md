# p1-wa-action-policy / a1 — builder evidence and delivery report

**Outcome: PR #251 open/draft, GitHub Actions bridge-gate SUCCESS (17 tests OK), conductor host acceptance NOT certified.**

## Source evidence

- Repository: `oguirado/wender-agent`, requested/read ref: `bridge/integration`.
- Actual observed GitHub head: `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7` (queried twice).
- Task metadata's older recorded source commit: `dfbd97722a730154c1d0f9f332518d852deca888`; not silently substituted for the current ref.
- Explicit GitHub MCP reads at that ref: `.wavemind/bridge/inbox/gemini-spark/p1-wa-action-policy/a1/task.md`, `task.json`, `wender/act/coordinates.py`, `wender/act/cdp_executor.py`, `wender/act/actor.py`, `wender/perceive/ax.py`, `wender/act/focus_policy.py`, and supporting current owners `wender/perceive/session_registry.py`, `wender/act/target_lock_registry.py`, `wender/act/w8u_fence.py`, `wender/act/budget_governor.py`, `wender/act/window_scheduler.py`, and relevant specs/tests.
- `coordinates.py` GitHub blob SHA-1: `e9f0d13cc61f50b10f8078b030bce6ba225630fc`. Exact UTF-8 content length: 5542 ASCII bytes, final newline present. The 64-hex SHA-256 below was computed over those source bytes using a locally implemented SHA-256 calculator with independent known `abc` fixture check.
- Bound prompt marker: `PROMPT-ID p1-wa-action-policy a1 c4b6beca82eb42a4`.
- The prompt-assigned metadata calls the surface `gemini-spark-mcp`; the actual connected read is ChatGPT GitHub MCP. The metadata is preserved verbatim, but no Gemini execution identity is claimed.

## Evidence answers

- **E0 / request_index 0:** `1853ee7e5e56693fcbeace13de9f2df5bad87e516a75fd2a987c45f1a97c0ccd`
- **E1 / request_index 1:** `# @module {"id":"wa.act.coordinates","layer":1,"owner":"ACT","deps":["wa.state.schema"],"book":"HB-WA-s2-act"}`

## Changes (published in authorized branch)

1. `wender/act/proto1_action_policy.py` — New, closed canonical UTF-8 action protocol/parser, separate adapter frame+handle binding, precise refusal categories, dynamic route gating for actual CDP operations, reversible calibrated coordinate fallback only with previous unique AX grounding, typed-only real W8UFence preparation/send, replay ledger with independent mint-time stamps and no new-ID recovery after send uncertainty. No shell or network APIs.
2. `tests/test_p1_wa_action_policy_unit.py` — One real-owner-focused unittest module requiring the merged SessionRegistry, AX planner, TargetLockRegistry, FocusPolicy, W8UFence and BudgetGovernor. Only an external typed exec boundary and independent RAM-only proof issuers are test-side declared. Includes positive controls, must-FAIL paths, actual W8U custody, real focus and budget, idempotence, quarantine and concurrent arrivals with a barrier. Producer imports are lazy and cannot be skipped.
3. `docs/spec/p1_wa_action_policy.md` — Contract details, closed verb/argument shapes, public methods, statuses/return codes, source links with pinned revisions, restrictions, refusal matrix and outstanding AUSENTE prerequisites.
4. `.wavemind/bridge/outbox/gemini-spark/p1-wa-action-policy/a1/result.json` — One-line machine result containing all unchanged identifiers, exact nonce, two source evidence answers and five artifact paths with null SHA-256 fields.
5. `.wavemind/bridge/outbox/gemini-spark/p1-wa-action-policy/a1/report.md` — This report.

Only these five paths are included. The authorized publication branch is `bridge/p1-wa-action-policy/a1` targeting `bridge/integration`. Publication and PR creation have been verified with the GitHub connector: PR #251 is open/draft; the acceptance gate has now passed in GitHub Actions. This does not assert conductor host acceptance.

## Test output observed

### VM-local parser/adapter gate (subset only; **not** the integration acceptance gate)

```text
$ python3 /mnt/data/p1_wa_parser_local_gate.py
.......................
----------------------------------------------------------------------
Ran 23 tests in 0.006s

OK
MUTANT oversized_body KILLED
MUTANT button_upper_bound KILLED
MUTANT utf8_text_cap KILLED
MUTANT duplicate_object_key KILLED
MUTANT bool_epoch KILLED
MUTANTS: 5 / 5 attempted / 5 eligible
.......................
----------------------------------------------------------------------
Ran 23 tests in 0.006s

OK
POST_MUTANT_GREEN: True
```

Mutants were injected into ephemeral in-memory modules, not into the staged source file, and the original module was reloaded for the post-mutant pass. These 23 tests establish schema/adapter parsing only; they do not show real W8U custody success.

### Syntax

`python3 -m py_compile` on production and test modules: completed without syntax errors.

### Required full-repository integration gate (attempted, **not green**)

```text
$ cd /mnt/data/wender-agent-stage
$ python3 -m unittest tests.test_p1_wa_action_policy_unit
ModuleNotFoundError: No module named 'wender.perceive'
----------------------------------------------------------------------
Ran 17 tests in 0.037s

FAILED (errors=17)
```

This local stage has only the granted new files, not a full checkout of `bridge/integration`. GitHub MCP exposes file reads but not a mounted full checkout or executable repository VM. Missing imports fail loudly; they are **not** skipped or counted green. It would be false to claim the named gate passed against the real merged revision. The integration-gate has subsequently been run on GitHub Actions in a complete checkout; see CI evidence below.

No semantic mutants of full W8U admission/dispatch were verified on a full checkout; the only observed count is parser-specific `5/5` above. No app/X server/Docker/network was launched; all generated test frame bytes are runtime-only RAM values. All observed execution durations are **VM/local**, not host latency or MEASURED host metrics.

## Limitations / blockers

1. **Publication authorization:** The operator explicitly requested publication on GitHub after the five permitted paths and planned writer branch were listed. This report covers only the authorized branch, one commit containing these five paths and one draft PR; no merge, default-branch write or unrelated mutation is authorized.
2. **Missing full checkout and gate:** The authoritative command could only be attempted in a partial local stage, where external owner imports were unavailable. Therefore there is no verified integration green run or production acceptance. The pull request, if successfully opened, is a **draft**, explicitly awaiting the revision-bound gate.
3. **Cross-owner protocol dependencies:** A W8U owner receipt validator, an accepted real OS attestation/pin, external session/focus/budget/transport owners, and full host operator controls are not synthesized in this policy. Generic API and drag/scroll/down/up mappings are deliberately unavailable rather than guessed.
4. **No host confirmation:** The task refers to moving holdings screens and external owners but provides no live endpoint, accepted receipt bytes or real frame-calibration proof. None was fabricated.
5. **PRODUCTION_DEFECT:** No independent external production defect was verified by the named gate. Do not infer absence of defects from the local parser subset.

## ABSENT / AUSENTE

- Real accepted cross-owner owner-receipt schema and validator, signed receipt bytes, authoritative cleanup and END/stream numeric taxonomy.
- Accepted revision-pinned host/OS calibration vectors and native drag, scroll, key down/up and extended key translations.
- Full **local** `bridge/integration` VM checkout, semantic mutants for full action dispatch, host measurements. GitHub Actions named gate green is proven separately in CI evidence.
- Pull request #251 and branch head `de9fec56efa916bbeda2738e315150601a3da965` were verified by GitHub MCP before this follow-up commit. CI ran the exact task gate green against its PR merge checkout; conductor host acceptance is still AUSENTE.

## Exact named-gate rerun — 2026-10-21 (local VM / partial checkout)

Verified PR `https://github.com/oguirado/wender-agent/pull/251` open, draft, head `bridge/p1-wa-action-policy/a1`, base `bridge/integration`. The branch head before this CI evidence commit was `3a104f49985960ec4faaa1bfe0e3003aaf27bfc9`. The integration ref currently pointed to `6ab006a7c293c9bd37c0e7b6e0ad2a886c2084a6`; the prior observed source commit remains recorded separately and is not replaced.

Execution directory: `/mnt/data/wender-agent-stage` (partial local stage, not a complete checkout); runtime `Python 3.13.5`. Command `python3 -m unittest tests.test_p1_wa_action_policy_unit`. Exit status **1**. Exact stdout/stderr captured (no line elisions):

```text
EEEEEEEEEEEEEEEEE
======================================================================
ERROR: test_admits_ax_click_then_exactly_one_owned_send_and_replay (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_admits_ax_click_then_exactly_one_owned_send_and_replay)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_admits_insert_text_and_key_press_using_actual_cdp_vocabulary (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_admits_insert_text_and_key_press_using_actual_cdp_vocabulary)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_ambiguity_and_removed_target (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_ambiguity_and_removed_target)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_both_argument_boundaries_and_canonical_response (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_both_argument_boundaries_and_canonical_response)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_changed_replay_refuses_without_new_send_or_state_mutation (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_changed_replay_refuses_without_new_send_or_state_mutation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_closed_verb_and_transport_unavailability (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_closed_verb_and_transport_unavailability)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_concurrent_duplicate_arrivals_use_single_real_custody (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_concurrent_duplicate_arrivals_use_single_real_custody)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_duplicate_keys_bad_utf8_trailing_data_floats_oversize (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_duplicate_keys_bad_utf8_trailing_data_floats_oversize)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_exhausted_budget_keeps_sequence_focus_and_transport_intact (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_exhausted_budget_keeps_sequence_focus_and_transport_intact)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_invalid_shape_and_limits_do_not_open_exec (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_invalid_shape_and_limits_do_not_open_exec)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_irreversible_pixel_only_and_no_ax_proof (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_irreversible_pixel_only_and_no_ax_proof)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_lost_ack_never_retries_the_same_action (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_lost_ack_never_retries_the_same_action)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_read_only_local_routes_do_not_acquire_transport_or_budget (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_read_only_local_routes_do_not_acquire_transport_or_budget)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_stale_frame_expired_deadline_and_missing_focus (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_stale_frame_expired_deadline_and_missing_focus)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_structural_unavailable_reversible_fallback_and_missing_calibration (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_structural_unavailable_reversible_fallback_and_missing_calibration)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_unknown_extension_receipt_and_replay_schema (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_unknown_extension_receipt_and_replay_schema)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

======================================================================
ERROR: test_wrong_epoch_and_registered_generation (tests.test_p1_wa_action_policy_unit.ActionPolicyGate.test_wrong_epoch_and_registered_generation)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 164, in setUp
    p, ax, session, locks, budget, owner, scheduler = _owners()
                                                      ~~~~~~~^^
  File "/mnt/data/wender-agent-stage/tests/test_p1_wa_action_policy_unit.py", line 26, in _owners
    ax = importlib.import_module("wender.perceive.ax")
  File "/usr/lib/python3.13/importlib/__init__.py", line 88, in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1310, in _find_and_load_unlocked
  File "<frozen importlib._bootstrap>", line 488, in _call_with_frames_removed
  File "<frozen importlib._bootstrap>", line 1387, in _gcd_import
  File "<frozen importlib._bootstrap>", line 1360, in _find_and_load
  File "<frozen importlib._bootstrap>", line 1324, in _find_and_load_unlocked
ModuleNotFoundError: No module named 'wender.perceive'

----------------------------------------------------------------------
Ran 17 tests in 0.025s

FAILED (errors=17)
```

The 17 imported test cases did not pass their `setUp` because a required real producer `wender.perceive` is absent from this partial stage. This cannot establish a policy-code regression or a green acceptance gate. No tests were skipped or marked expectedFailure. On the separately reported local parser subset 23 tests were green and 5/5 eligible semantic mutants were killed; that is NOT the named acceptance gate.

## CI evidence

- **Provider:** GitHub Actions, workflow `bridge-gate`, job `gate` for PR [#251](https://github.com/oguirado/wender-agent/pull/251) against `bridge/integration`.
- **Workflow run URL:** https://github.com/oguirado/wender-agent/actions/runs/39585975672
- **Check/job URL:** https://github.com/oguirado/wender-agent/actions/runs/39585975672/job/119174837927
- **Conclusion:** `success` (workflow and job completed); source branch head tested `de9fec56efa916bbeda2738e315150601a3da965`; run event `pull_request`.
- **CI environment:** GitHub-hosted Ubuntu 24.04, Python 3.12.15; workflow installs `numpy>=2.0` and `websocket-client` before the gate.
- **Actual gate:** `python3 -m unittest tests.test_p1_wa_action_policy_unit`. Exact gate summary shown by job log:

```text
2026-10-21T10:37:56.8895621Z ##[group]python3 -m unittest tests.test_p1_wa_action_policy_unit
2026-10-21T10:37:57.2553306Z .................
2026-10-21T10:37:57.2558970Z ----------------------------------------------------------------------
2026-10-21T10:37:57.2559774Z Ran 17 tests in 0.112s
2026-10-21T10:37:57.2560249Z 
2026-10-21T10:37:57.2560402Z OK
2026-10-21T10:37:57.2561228Z ##[endgroup]
```

- **Last 14 nonempty lines of the downloaded full job log (verbatim):**

```text
2026-10-21T10:37:57.5287008Z git version 2.55.0
2026-10-21T10:37:57.5368103Z Temporarily overriding HOME='/home/runner/work/_temp/e79134c8-a1df-4a1a-a3f4-3ffd6b7c8b21' before making global git config changes
2026-10-21T10:37:57.5369760Z Adding repository directory to the temporary git global config as a safe directory
2026-10-21T10:37:57.5371095Z [command]/usr/bin/git config --global --add safe.directory /home/runner/work/wender-agent/wender-agent
2026-10-21T10:37:57.5436378Z [command]/usr/bin/git config --local --name-only --get-regexp core\.sshCommand
2026-10-21T10:37:57.5496565Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'core\.sshCommand' && git config --local --unset-all 'core.sshCommand' || :"
2026-10-21T10:37:57.5836325Z [command]/usr/bin/git config --local --name-only --get-regexp http\.https\:\/\/github\.com\/\.extraheader
2026-10-21T10:37:57.5881209Z http.https://github.com/.extraheader
2026-10-21T10:37:57.5888621Z [command]/usr/bin/git config --local --unset-all http.https://github.com/.extraheader
2026-10-21T10:37:57.5969508Z [command]/usr/bin/git submodule foreach --recursive sh -c "git config --local --name-only --get-regexp 'http\.https\:\/\/github\.com\/\.extraheader' && git config --local --unset-all 'http.https://github.com/.extraheader' || :"
2026-10-21T10:37:57.6326350Z [command]/usr/bin/git config --local --name-only --get-regexp ^includeIf\.gitdir:
2026-10-21T10:37:57.6410959Z [command]/usr/bin/git submodule foreach --recursive git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T10:37:57.7470262Z Cleaning up orphan processes
2026-10-21T10:37:57.7743235Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

- **Comparison with local rerun:** the VM-local stage reported `FAILED (errors=17)` due to missing `wender.perceive`, while the actual complete GitHub checkout produced `Ran 17 tests in 0.112s — OK`. The earlier failure was an incomplete environment, not a verified production defect.
- **Scope of evidence:** A successful CI gate is not acceptance of the conductor's authoritative host gate. Semantic mutation totals outside the five parser-specific mutants and host measurements remain **AUSENTE**.

READY_FOR_COLLECTION p1-wa-action-policy a1
