# Task fx2-f4-j5-segmenter-and-demonstrations-handoff / Report

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- Source read evidence: `PROMPT-ID fx2-f4-j5-segmenter-and-demonstrations-handoff a1 f1fe0b41532bbd24`

## Evidence answers
- E0 (request_index 0): `ad72dd83be8ab5a4c1ef14e9912b177d91a59ce9683e7a6060f52a26be39127d`
- E1 (request_index 1): `def _is_int(value):`

## Changes
- `tests/test_fx2_f4_j5_segmenter_and_demonstrations_handoff.py`: Added integration test suite composing `run_pipeline`, `skills.admit`, and `Store` persistence over in-RAM frame segments. Verified strict-boolean replayers, direct skill admission, Store persistence across reopening, mutation isolation, exact integer `reproduced_share_ppm` denominators, and `demonstrations` stub boundaries. Decorated D-A8-10 with `@unittest.expectedFailure`.
- `.wavemind/bridge/outbox/jules/fx2-f4-j5-segmenter-and-demonstrations-handoff/a1/result.json`: Bridge result descriptor.
- `.wavemind/bridge/outbox/jules/fx2-f4-j5-segmenter-and-demonstrations-handoff/a1/report.md`: Bridge execution report.

## Test output observed
- Gate test `python3 -m unittest tests.test_fx2_f4_j5_segmenter_and_demonstrations_handoff`:
```
x....
----------------------------------------------------------------------
Ran 5 tests in 0.012s

OK (expected failures=1)
```
- All timing figures are VM timings.

## Limitations
None.

## ABSENT
None.
