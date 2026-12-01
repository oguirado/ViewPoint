# Report for fx2-f5-j3-gm-constellation-voter-adversarial / attempt a1

## Source evidence
Read commit `f4cf3965493a052afbb7b704f94e531c98b84d30` at ref `bridge/integration`.
Evidence nonce: `8eb5a9f3dfa78d22`.

## Evidence answers
- E0 (request_index 0): `99717b023ae9ac178a3d98c148cca9e636219367576d9939575462ad8bcdf0d5`
- E1 (request_index 1): `### 7.2 Test-local constellation: exact luma signatures`

## Changes
- `tests/test_fx2_f5_j3_gm_constellation_voter_adversarial.py`: Created adversarial unit test suite targeting the upcoming production `eval.v2x.gm_constellation` module owned by fix `fx2-f5-gm-bands-hv-v21-and-constellation`. Tests are decorated with `@unittest.expectedFailure` until the production module lands.

## Test output observed
Executed in VM:
```
$ python3 -m unittest tests.test_fx2_f5_j3_gm_constellation_voter_adversarial
xxxxx
----------------------------------------------------------------------
Ran 5 tests in 0.003s

OK (expected failures=5)
```

## Limitations
None.

## ABSENT
`eval.v2x.gm_constellation` module is currently absent (owned by `fx2-f5-gm-bands-hv-v21-and-constellation`), so test cases targeting `eval.v2x.gm_constellation` are decorated with `@unittest.expectedFailure`.
