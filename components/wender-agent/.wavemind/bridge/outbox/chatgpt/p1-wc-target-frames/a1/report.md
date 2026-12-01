# p1-wc-target-frames / a1 — ChatGPT builder report

## Source evidence

- Read task.md and task.json at explicit `bridge/integration` using the
  connected GitHub `fetch_file` interface.
- Independently resolved live `bridge/integration` head via GitHub branch
  GET: `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`.
  The task metadata's recorded `60fdf74177f9c366b40f29e65585b0dc01e316b9`
  is an **earlier**, different commit; source was not guessed from it.
- Read all four bound source files explicitly at `bridge/integration`,
  then computed UTF-8 byte SHA-256 with an independently verified SHA-256
  implementation (standard `abc` and non-ASCII `café` vectors).
- Bound source blob SHAs: `godot_window_target.py` `ecfdbb7e16a4d5bb0dc77831c785972d622f9ee4`;
  `session_registry.py` `142c03c4f5d14b90d119489a43673ff8a086f93f`;
  `godot_executor.py` `64a3dc6647687bf56d318f70275e437e170830e2`;
  `godot.py` `d1ccbf9633728b5769e2d19877298865cb83f017`.
- Worker branch: `bridge/p1-wc-target-frames/a1`, created from the
  observed head, with all file changes restricted to that branch.

## Evidence answers

| Request | Bound path / source | Answer |
| --- | --- | --- |
| E0 | `wender/perceive/godot_window_target.py` SHA-256 | `6e18c46a9b89e9c264acb7d9c38fc203e76c84ec6cde500533e7d1305540bb2b` |
| E1 | Same, line 44 | `class GodotReceipt:` |
| E2 | `wender/perceive/session_registry.py` SHA-256 | `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d` |
| E3 | Same, line 25 | `class RegistryError(ValueError):` |
| E4 | `wender/act/godot_executor.py` SHA-256 | `2dc917d17c36cce1f339031045ef460861e34835edfe541834f2f05b4740d127` |
| E5 | Same, line 122 | `def map_ui_action(action_or_cmd: dict[str, Any] | str, args: dict[str, Any] | None = None) -> Any:` |
| E6 | `wender/perceive/godot.py` SHA-256 | `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858` |
| E7 | Same, line 79 | `class GodotError(ValueError):` |

## Changes

- `wender/perceive/godot_window_target.py` — reject generation zero,
  foreign captures and old epochs; require live SessionRegistry; fence
  lifecycle and actor dispatch; copy and register immutable real RGB24;
  preserve metadata-only return; add status/pixel snapshot, rebind, close
  and quarantined STOP; correlate actual final outcomes only.
- `tests/test_p1_wc_target_frames_unit.py` — deterministic independent
  SHA/RGB, four 640x360 TARGET windows, RAM codecs/sinks, exact send/byte
  and sequence counts; test absent frame, stale identity, digest mismatch,
  old outcome, queue and STOP/rebind barriers, close-inside-gate and
  admitted-versus-applied distinction. Original producers are lazy-imported,
  without fallback code.
- `docs/spec/p1_wc_target_frames.md` — interface and refusal contract,
  source/line citations, concurrency limitation, host TARGET budgets and
  CI/host measurement separation.
- `.wavemind/bridge/outbox/chatgpt/p1-wc-target-frames/a1/report.md` —
  this independently sourced report.
- `.wavemind/bridge/outbox/chatgpt/p1-wc-target-frames/a1/result.json` —
  machine-readable identifiers, source binding and exact evidence answers.

No edits to `bridge/integration`, executor, `godot.py`, inbox,
PROTOCOL.md or STATE.json. GitHub writes used explicit branch names.

## Test output observed

Local sandbox exact command:
```text
$ python3 -m unittest tests.test_p1_wc_target_frames_unit
ERROR: tests (unittest.loader._FailedTest.tests)
ModuleNotFoundError: No module named 'tests'
Ran 1 test in 0.000s
FAILED (errors=1)
```
**No local full checkout:** local exit code 1 is an import failure,
not substantive execution and not a mutation kill. The actual current
acceptance unittest suite was subsequently run in a clean GitHub Actions
checkout and passed (see CI evidence below). The local execution remains
noncomparable to that CI result.

## CI evidence

**Checked through the connected GitHub API** (workflow jobs and decoded job
logs; not inferred from PR state alone):

- Workflow: `bridge-gate`, job `gate`.
- Branch: `bridge/p1-wc-target-frames/a1`; PR #254 into
  `bridge/integration`.
- Checked commit: `a5780e314554f702e02b6690d5590638789017d3`.
- Run URL: https://github.com/oguirado/wender-agent/actions/runs/39588904758
- Job/check URL: https://github.com/oguirado/wender-agent/actions/runs/39588904758/job/119184620207
- Final status: `completed`; conclusion: **`success`**.
- Exact acceptance gate: `python3 -m unittest tests.test_p1_wc_target_frames_unit`.
- Nonempty tests: **9**, no skipped/expectedFailure/unexpectedSuccess or
  disabled diagnostic test names; complete runner result **OK**.
- Source correction: test helper `_outcome` collided with
  `unittest.TestCase._outcome`, producing three `TypeError:
  '_Outcome' object is not callable` errors on earlier CI. Renaming the
  helper to `_make_outcome` fixed all three without changing held sources.

Last gate-command log lines from this completed successful check:
```text
2026-10-21T11:02:00.7276175Z ##[group]python3 -m unittest tests.test_p1_wc_target_frames_unit
2026-10-21T11:02:01.0939948Z .........
2026-10-21T11:02:01.0944824Z ----------------------------------------------------------------------
2026-10-21T11:02:01.0945782Z Ran 9 tests in 0.252s
2026-10-21T11:02:01.0946038Z
2026-10-21T11:02:01.0946167Z OK
2026-10-21T11:02:01.0947039Z ##[endgroup]
```

End of the same job log, after test completion:
```text
2026-10-21T11:02:01.5930549Z [command]/usr/bin/git config --local --show-origin --name-only --get-regexp remote.origin.url
2026-10-21T11:02:01.6754869Z Cleaning up orphan processes
2026-10-21T11:02:01.7059814Z ##[warning]Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
```

A later outbox commit can retrigger CI; its check is to be read separately,
rather than retroactively replacing this verified run. The conductor's
host gate remains authoritative. All reported gate timings are GitHub CI
VM, not host performance.

## Limitations

- Cross-thread `SessionRegistry.close` between the last active check
  and executor's synchronous emission is outside this target's shared
  lock boundary. Owner-provided atomic actor fencing is not established.
- Local VM performance and host performance are **AUSENTE**; 640x360,
  50 ms, 8 ms, 1 ms and 100 ms are TARGET fixture/budget values only.
  No network/UI frame bytes were consumed or stored by the offline tests.
- Mutation operators were not executed: valid-mutant denominator,
  semantic kills, survivors, equivalents and invalid-control counts are
  **AUSENTE**, not zero. Test import/crash cannot count as a kill.
- A pull request is collection, not conductor acceptance.

## ABSENT

Full local checkout (CI gate green), host latency and CPU samples,
scheduler and provider timings, live UI frames/profile/capsule,
network quotas, all conductor-side acceptance, cross-thread atomic
registration-to-executor emission, and a measured mutation matrix
remain **AUSENTE**.
