# Mutation Kill Report: jq3-r-r1-j23-mutkill-xfb-ramws-rtring-str-fda281

## Source evidence
Read files at ref `bridge/integration` (commit `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`).
Prompt ID evidence: `PROMPT-ID jq3-r-r1-j23-mutkill-xfb-ramws-rtring-str-fda281 a1 069df88184a2ebc1`

## Evidence answers
- E0 (request_index 0): `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1 (request_index 1): `    if len(argv) != 2 or argv[0] != "read":`

## Changes
- `tests/test_jq3_r_r1_j23_mutkill_xfb_ramws_rtring_str_fda281.py`:
  - Added unit test suite covering real assertions and AST mutation killing tests for all 7 named catalogue mutants:
    - M-vadapt-xfb-1: main argv operator flip (`!=` / `or` logic)
    - M-vadapt-xfb-2: read_screen `getattr(os, "O_NOFOLLOW", 0)` default arg boundary increment
    - M-vadapt-xfb-3: parse_header format string argument order swap
    - M-vadapt-ramws-1: `_swap_used` operator flip (`t - f` vs `t + f`)
    - M-vadapt-ramws-2: `_swap_used` conversion boundary increment (`1024` vs `1025`)
    - M-vadapt-ramws-3: `HOST_MAX` constant boundary increment (`16 * GIB` vs `17 * GIB`)
    - M-vadapt-window-stream-bank-1: `_staging` drop check `if raw is None:`
  - Documented alignment proof for `rtring.data_off` and its explicit exclusion as an equivalent mutation site.
  - Implemented clean teardown and private module isolation (`sys.dont_write_bytecode = True`).

## Test output observed
```text
python3 -m unittest tests.test_jq3_r_r1_j23_mutkill_xfb_ramws_rtring_str_fda281
..............
----------------------------------------------------------------------
Ran 14 tests in 0.205s

OK
```

## Limitations
- None.

## ABSENT
- None.
