# Report for os-f-x3-ab1-py-s2 attempt a1

## Source evidence
Read files at ref `bridge/integration` / commit `cdc8fd910cc2ca766779b629afb99cd85f8946d0`:
- `docker/cu/tests/fixtures/cdp/fake_chromium.py`
- `bench/oracle/tests/fixtures/oracle_ax_focus.json`
- `bench/oracle/tests/fixtures/oracle_snapshot_basic.json`
- `docker/cu/oracle/allowlist.json`
- `docker/cu/tests/test_cdp_proxy.py`
- `docker/cu/oracle/cdp_proxy.py`

## Evidence answers
- E0: 545399b26589537b80b3f32d282e5e4cb0708be8a822464f78d836fd75271434
- E1: import json, os, sys

## Changes
- `bench/oracle/x3/py_s2/client.py`: Implemented CDPClient over fake chromium process pipes (fd 3 / fd 4), handshake, framing and local allowlist checks, pure AX tree and DOM snapshot parsing functions, and action planning (`plan_click`) with retry logic and sensitivity refusals.
- `bench/oracle/x3/py_s2/test_client.py`: Implemented unit tests covering handshake, logging, local method refusal, oversize frame handling, coordinate calculation, retry exhausting, AX focus detection, sensitive attribute refusal, empty pipe results, and deterministic byte-identical plan generation.
- `bench/oracle/x3/py_s2/README.md`: Documented scroll conventions and open questions.

## Test output observed
```
python3 -B -m unittest discover -s bench/oracle/x3/py_s2 -p test_client.py
..........
----------------------------------------------------------------------
Ran 10 tests in 0.143s

OK
```

## Limitations
- VM timing is VM, never MEASURED.

## ABSENT
- None.
