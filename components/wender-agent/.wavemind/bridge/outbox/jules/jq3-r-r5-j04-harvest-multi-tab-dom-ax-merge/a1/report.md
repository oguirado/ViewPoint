# Task Report: jq3-r-r5-j04-harvest-multi-tab-dom-ax-merge (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`
- Files read:
  - `wender/perceive/harvest.py` (SHA-256: `e8c222898af58a7e8294a866676b66dc264f22638767a7403e1d8373e0a7879f`)
  - `.wavemind/bridge/inbox/jules/jq3-r-r5-j04-harvest-multi-tab-dom-ax-merge/a1/task.md`
  - `.wavemind/bridge/inbox/jules/jq3-r-r5-j04-harvest-multi-tab-dom-ax-merge/a1/task.json`

## Evidence answers
- **E0 (request_index 0)**: `e8c222898af58a7e8294a866676b66dc264f22638767a7403e1d8373e0a7879f`
- **E1 (request_index 1)**: `            if expected_site is not None and lease_token.site != _coerce_origin_key(expected_site):`

## Changes
- `tests/test_jq3_r_r5_j04_harvest_multi_tab_dom_ax_merge.py`:
  - Implemented unit tests for multi-tab AX extraction, event provenance filtering, incomplete AX tree handling, shared lease site/navigation epoch checks.
  - Implemented seeded property-based random loops (64 valid cases with shrink attempts).
  - Implemented multithreaded shared-state concurrency checks across 32 schedules (4 threads, barriers, 2-second join timeouts).
  - Implemented in-memory AST prove harness targeting catalog mutation obligations `M-wender-perceive-harvest-1` (line 326) and `M-wender-perceive-harvest-2` (line 778), proving baseline positive control on real code and mutation kills on transformed AST.
- `.wavemind/bridge/outbox/jules/jq3-r-r5-j04-harvest-multi-tab-dom-ax-merge/a1/result.json`: Task result deliverable.
- `.wavemind/bridge/outbox/jules/jq3-r-r5-j04-harvest-multi-tab-dom-ax-merge/a1/report.md`: Task summary report deliverable.

## Test output observed
```
python3 -m unittest tests.test_jq3_r_r5_j04_harvest_multi_tab_dom_ax_merge
..........
----------------------------------------------------------------------
Ran 10 tests in 0.394s

OK
```

## Limitations
None.

## ABSENT
None.
