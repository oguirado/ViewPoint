# jq2b-j5-failure-taxonomy / a1 — builder report

## Source evidence

GitHub connector reads passed explicit `ref=bridge/integration` for:
- `wender/learn/multiwin_scorecard.py` (Git blob `a3d3adcbce6f0279c20e2f8cadd7bdc509d69b4f`)
- `wender/perceive/godot.py` (Git blob `d1ccbf9633728b5769e2d19877298865cb83f017`)
- `tests/test_jq2a_m7_c1_replay_scorecard_implementation.py` (Git blob `7d38eed43b308d3e90e985ec6daf463f7baf9bac`)

Read `.wavemind/bridge/inbox/chatgpt/jq2b-j5-failure-taxonomy/a1/task.md` and `task.json` at the same explicit ref. Task metadata names older dispatch commit `e88ef3d1e7a9a5163f5733c4ff532b03d1cdff1a`; a direct GitHub ref read resolved `bridge/integration` to `8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944` when this branch was created. These are not interchangeable revision claims.

Source path:line anchors inspected: `multiwin_scorecard.py:143-185,948-995,1156-1183`; `godot.py:63-70,770-799`; `test_jq2a_m7_c1_replay_scorecard_implementation.py:212-272`. Source content was retrieved through the GitHub connector, not the local host specification.

## Evidence answers

- E0 (request_index 0), SHA-256 of exact UTF-8 bytes of `wender/learn/multiwin_scorecard.py` at `bridge/integration`: `23f5013c5fdbbbd2b0b2e3b52eff999ea60fa7467f575b04ffe071d8c1f089ef`.
- E1 (request_index 1), verbatim line 144 without terminator: `class Scenario:`.

## Changes

- `wender/learn/failure_taxonomy.py`: closed 22-code T2 engine taxonomy and disjoint 29-code harness taxonomy; bounded-digest unknowns; accepted-outcome/reason mismatch; independent episode battery audit, nullable denominators, complete/refused/incomplete accounting, declared rational gates and descriptive AUSENTE confidence. No Godot/CDP/backend imports.
- `tests/test_jq2b_j5_failure_taxonomy_implementation.py`: 18 substantive offline tests against production APIs, exact T2/harness controls, healthy CDP + Holdings fixtures, missing/duplicate/foreign evidence mutations, accepted-with-reason and unknown-reason failures, unsupported/excluded cohorts, no pixel persistence, optional structural Scorecard.
- `docs/spec/jq2b_j5_failure_taxonomy.md`: APIs, source lines, invariants, policy separation, dependency limits and blocked live claims.
- `.wavemind/bridge/outbox/chatgpt/jq2b-j5-failure-taxonomy/a1/report.md`: observed source/test evidence and limitations.
- `.wavemind/bridge/outbox/chatgpt/jq2b-j5-failure-taxonomy/a1/result.json`: orchestrator-bound one-line collection result; file hashes remain null as requested.

## Test output observed

In an isolated Python VM mirror, using `python3 -m unittest tests.test_jq2b_j5_failure_taxonomy_implementation`:
- Initial 17-test run: `FAILED (failures=1)`. Test assertion erroneously expected 31 harness codes; the enumerated contract has 29. Fixed only the expectation.
- Subsequent 17-test run: `Ran 17 tests ... OK`.
- After adding CDP/T2 disjoint-refusal test: 18-test run `FAILED (failures=1)` because test fixture still demanded 2/3 economic completions after changing a second outcome into a correct refusal. Fixed the fixture's explicit completion target to 1/3.
- Final run: `Ran 18 tests in 0.006s\n\nOK`; no skipped tests, expected failures or unexpected successes reported. Healthy fixture passes; the named adversarial mutations disagree.
- Readback Git blob SHA-1 matched the VM file for each committed implementation, test, and design-note file. This verifies matching byte content but is not an independent host execution.
- Existing JQ2-A source regression module was read at ref, but **not executed in this isolated VM** because the full source dependency tree was not materialized. No result is fabricated.

## Limitations

Offline structural fixtures only, not real Godot or CDP, native capture, X server, brokered IPC, operating-system process, network, model invocation, or live environment. Optional host-spec anchors `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:447,501,509,517,525,760,764,780` are contract citations, not opened host files. No raw frames, hook receipts, opaque checkpoint bytes, or UI dumps are persisted. Numeric fixture thresholds are authored targets. No host time or resource measurements claimed. The named JQ2-A vision scorecard is an unmerged prerequisite for composition, not an existing source citation; pending scheduler/focus/discovery/driver modules are not imported. A PR is collection, not acceptance.

## ABSENT

Conductor admission binding; revision-bound earlier-wave owner gate receipts; host gate results; live engine, production score, native replay, truthful live UI tree, independent confidence method/bounds; source regression execution in this VM. Dispatch is held until the conductor proves admission. Reward is null (DESIGNING); confidence is AUSENTE, not a probability theorem.
