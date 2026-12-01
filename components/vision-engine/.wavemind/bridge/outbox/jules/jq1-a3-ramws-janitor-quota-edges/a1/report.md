# Report: jq1-a3-ramws-janitor-quota-edges (attempt a1)

## Source evidence
- Task card read at ref `bridge/integration` (commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`).
- Bound file `vadapt/ramws.py` read at commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.
- Bound file `tests/test_ramws.py` read at commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.
- Bound file `tests/test_ramws_share.py` read at commit `9ad5c5181fdd1d013eac069631d5db0e1557aedc`.

## Evidence answers
- E0 (request_index 0): `46d8e3060b0414f31aad06ce39d922c64f3f7f0f19d9a4b651b2d8fe5db59a17`
- E1 (request_index 1): `def sweep(tool, root=ROOT):`

## Changes
- `tests/test_jq1_a3_ramws_janitor_quota_edges.py`: Created unit test suite verifying `ramws` reserve atomicity refusals (invalid types/values `-1`, `True`, `False`, `float`, run quota overflow, `HOST_MAX` overflow, `FREE_MIN` floor violation), pin boundary acceptances at exact edge limits, and janitor sweep state combinations with orphan run directories (missing `owner.json` young vs old, missing `.lock` with valid current-boot owner vs stale `boot_id`).

## Test output observed
```
......
----------------------------------------------------------------------
Ran 6 tests in 0.017s

OK
```

## Limitations
- VM timings labeled VM, never MEASURED.
- Tests executed against `/dev/shm` tmpfs in VM environment.

## ABSENT
- None.
