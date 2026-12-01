# Task Report: jq1-a7-holder-order / a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Read paths: `wender/act/actor.py`, `docs/spec/WA_S2_ACT_CONTRACTS.md`, `tests/test_layers.py`

## Evidence answers
- E0 (request_index 0): `02f32224d78f97bb0c770b7052a28bdf287ccf856a0fb38a3c89533e230f09a3`
- E1 (request_index 1): `    def release(self):`

## Changes
- Created `tests/test_jq1_a7_holder_order.py`:
  - Defined `InstrumentedPrimitive` wrapping `threading.Lock` to hook the release lifecycle boundary while still locked.
  - Added `test_nominal_actor_lock_lifecycle` verifying standard acquire, contention (`ActorBusy`), and release lifecycle.
  - Added `test_holder_retained_until_primitive_release_completes` under `@unittest.expectedFailure` reproducing defect F-ACT-04 (holder metadata cleared before primitive release completes).
  - Added `test_acquire_none_raises_value_error` under `@unittest.expectedFailure` pinning proposed identity policy requiring `lock.acquire(None)` to raise `ValueError` before primitive acquisition.
- Created `.wavemind/bridge/outbox/jules/jq1-a7-holder-order/a1/result.json` in canonical JSON format.
- Created `.wavemind/bridge/outbox/jules/jq1-a7-holder-order/a1/report.md` documenting task execution.

## Test output observed
```
python3 -m unittest tests.test_jq1_a7_holder_order
xx.
----------------------------------------------------------------------
Ran 3 tests in 0.001s

OK (expected failures=2)
```

Full test suite execution:
```
python3 -m unittest discover -s tests -t .
----------------------------------------------------------------------
Ran 186 tests in 3.930s

OK (skipped=10, expected failures=6)
```

## Limitations
- Timings reported above are VM timings.
- The tests pin diagnostics and expected failure behavior at controlled lifecycle boundaries without changing production `ActorLock` implementation.

## ABSENT
- No missing establishing evidence or inaccessible files.
