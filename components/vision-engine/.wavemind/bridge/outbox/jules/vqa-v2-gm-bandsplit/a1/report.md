# Task vqa-v2-gm-bandsplit / attempt a1 Report

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit: `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`
- Source read method: Local repository clone at `bridge/integration`.

## Evidence answers
- E0 (request_index 0): `da741b7ffa18194263cb84780dc75fdd8a51fdf51af9e8415a558572310fd71a`
- E1 (request_index 1): `| Prefix | Exact API | Return contract |`

## Changes
- `eval/v2x/gm_bandsplit.py`: Implemented deterministic global motion estimator using FNV-1a 64-bit row and column hashing over middle band with vertical scroll `dy` and column shift `dx` verification, adhering to module-level `OPS` and `reset_ops()` counter API and `consensus_tiles()` API.
- `tests/test_v2x_gm_bandsplit.py`: Unit tests covering static top/bottom with scrolling middle, full-frame scroll, static pair, noise change returning `None`, horizontal pan, 1x1 and 2xW edge cases, and `OPS` tracking.
- `.wavemind/bridge/outbox/jules/vqa-v2-gm-bandsplit/a1/result.json`: Deliverable result file.
- `.wavemind/bridge/outbox/jules/vqa-v2-gm-bandsplit/a1/report.md`: Deliverable summary report.

## Test output observed
```
...............x.
----------------------------------------------------------------------
Ran 17 tests in 0.508s

OK (expected failures=1)
```

## Limitations
None.

## ABSENT
None.
