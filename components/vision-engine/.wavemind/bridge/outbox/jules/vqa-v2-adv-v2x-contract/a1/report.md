# Report for task vqa-v2-adv-v2x-contract attempt a1

## Source evidence
Read files at ref `bridge/integration` from commit `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d` in VM clone mode.
Evidence prompt ID line: `PROMPT-ID vqa-v2-adv-v2x-contract a1 cf9817d97e53beed`.

## Evidence answers
- E0: `f8e993937ceb4c4df3c06d8863662dd6ca4e04826aa0138a53387acd36400805`
- E1: `"""Claim-only postpasses over S2 tiles, with frames supplied in RAM.`

## Changes
- `tests/test_adv_v2x_contract.py`: Created adversarial contract test suite for all variants in `eval/v2x` (discovered dynamically by prefix `gm_`, `fl_`, `st_`).
- `.wavemind/bridge/outbox/jules/vqa-v2-adv-v2x-contract/a1/result.json`: Created result deliverable.
- `.wavemind/bridge/outbox/jules/vqa-v2-adv-v2x-contract/a1/report.md`: Created report deliverable.

## Test output observed
Executed VM test command:
`python3 -m unittest tests.test_adv_v2x_contract`

Output observed (timing VM):
```
...
----------------------------------------------------------------------
Ran 3 tests in 0.409s

OK
```

All 21 variants across `gm_*` (7), `fl_*` (9), and `st_*` (5) were tested against the complete adversarial attack suite (shapes 1x1, 1xW, Hx1, 17x33, tile size larger than frame, max_d zero, identical frames, all-0 and all-255 luma, non-contiguous/read-only arrays, last partial tile, fl hashes equal/distinct/max_u64, n_tiles 1, max_half 1). Currently all variants pass all contract requirements without any bugs found in `KNOWN_VIOLATIONS`.

## Limitations
None observed.

## ABSENT
None.
