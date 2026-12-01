# Task Report: jq1-a8-demonstrations-stubs-and-ppm-laws (Attempt a1)

## Source evidence
Read bound source files `wender/learn/demonstrations.py` and `docs/spec/WA_S4_LEARN_CONTRACTS.md` from local VM clone at ref `bridge/integration` (commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`).

## Evidence answers
- **E0 (request_index 0)**: `865f8bd2add10be129c0b5bd735a8c5acd3b22ee9cc92e0a0516547a65faca1d`
- **E1 (request_index 1)**: `def segment(video):`

## Changes
- `tests/test_jq1_a8_demonstrations_stubs_and_ppm_laws.py`: Created unit test suite covering `wender.learn.demonstrations` stub exception contracts (`NotImplementedError` for `segment`, `label_intent`, `map_to_actions`, `replay_and_verify`) and strict boolean PPM laws for `reproduced_share_ppm` (4-element strict boolean cohort yielding 250,000 ppm, ratio thirds 333,333 / 666,666 / 1,000,000, permutation invariance, and zero-contribution for missing `verified` flag or nested skill-shaped evidence).
- `.wavemind/bridge/outbox/jules/jq1-a8-demonstrations-stubs-and-ppm-laws/a1/result.json`: Bridge attempt result manifest.
- `.wavemind/bridge/outbox/jules/jq1-a8-demonstrations-stubs-and-ppm-laws/a1/report.md`: Task report deliverable.

## Test output observed
```
$ python3 -m unittest tests.test_jq1_a8_demonstrations_stubs_and_ppm_laws
.....
----------------------------------------------------------------------
Ran 5 tests in 0.000s (VM timing)

OK
```

Full test suite execution:
```
$ python3 -m unittest discover -s tests -t .
..............................................s........xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 188 tests in 1.395s (VM timing)

OK (skipped=10, expected failures=4)
```

## Limitations
None.

## ABSENT
No missing evidence or unfulfilled requirements.
