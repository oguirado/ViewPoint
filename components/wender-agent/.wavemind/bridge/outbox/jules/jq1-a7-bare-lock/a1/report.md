# Task Report: jq1-a7-bare-lock / attempt a1

## Source evidence
Read files at ref `bridge/integration` / observed commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`:
- `wender/act/actor.py`
- `docs/spec/WA_S2_ACT_CONTRACTS.md`
- `tests/test_layers.py`

## Evidence answers
- E0 (request_index 0): SHA-256 of `wender/act/actor.py` at `bridge/integration`: `02f32224d78f97bb0c770b7052a28bdf287ccf856a0fb38a3c89533e230f09a3`
- E1 (request_index 1): Verbatim line 45 of `wender/act/actor.py` at `bridge/integration`: `    def __enter__(self):`

## Changes
- `tests/test_jq1_a7_bare_lock.py`: Created test suite pinning proposed F-ACT-01 policy for `ActorLock`. Includes a passing nominal control test for pre-acquired context and exception propagation, and expected failure tests asserting that bare `with ActorLock():` entry must reject unowned entry with `ActorBusy` before executing the body and not replace body exceptions with unlocked release errors.
- `.wavemind/bridge/outbox/jules/jq1-a7-bare-lock/a1/report.md`: This task report.
- `.wavemind/bridge/outbox/jules/jq1-a7-bare-lock/a1/result.json`: Machine-readable bridge result metadata.

## Test output observed
VM test execution of `python3 -m unittest tests.test_jq1_a7_bare_lock`:
```
xx.
----------------------------------------------------------------------
Ran 3 tests in 0.002s

OK (expected failures=2)
```

## Limitations
- VM timing labeled as VM, never MEASURED.
- Design choice for bare context entry policy pinned test-first under `expectedFailure`; production implementation of F-ACT-01 in `wender/act/actor.py` is unchanged in this task.

## ABSENT
- No network, browser, GPU or desktop dependencies were used.
