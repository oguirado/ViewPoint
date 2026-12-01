# Report for Task os-f-rd4-04-harvest-sub / Attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit: `cdc8fd910cc2ca766779b629afb99cd85f8946d0`
- Read evidence from PROMPT-ID `os-f-rd4-04-harvest-sub a1 a2c8a56dbede8771`

## Evidence answers
- **E0 (request_index 0)**: SHA-256 of `docker/cu/diag/harvest.sh`: `0ffdb7150ad57cc31e0ea4f2ab81abf2ad1474661821d6abb629b8e93dbdb2f6`
- **E1 (request_index 1)**: Line 13 of `docker/cu/diag/harvest.sh`: `[[ "$SUB" =~ ^[0-9]{1,9}$ ]] || { echo "harvest: bad CU_HARVEST_SUB" >&2; exit 2; }`

## Changes
- `docker/cu/tests/test_harvest_sub.py`: Created new Python unittest module to test `CU_HARVEST_SUB` validation in `docker/cu/diag/harvest.sh`. Tests bad `CU_HARVEST_SUB` values (`abc`, `1e5`, `-1`, `1234567890`, space), usage call with 1 argument, and empty container name. Asserts exit code 2 (never 1), empty OUTDIR, and that docker stub is never called.
- `.wavemind/bridge/outbox/jules/os-f-rd4-04-harvest-sub/a1/result.json`: Created result deliverable.
- `.wavemind/bridge/outbox/jules/os-f-rd4-04-harvest-sub/a1/report.md`: Created report deliverable.

## Test output observed
- Command: `python3 -B -m unittest discover -s docker/cu/tests -p test_harvest_sub.py`
- Exit Code: 0
- Execution Time (VM timing): ~0.031s
- Output:
```
..
----------------------------------------------------------------------
Ran 2 tests in 0.031s

OK
```

## Limitations
- VM timing labeled as VM timing. No live docker daemon or browser required.

## ABSENT
- None.
