# Report for Task vqa-v1-adv-fl-caret-scenes / Attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `2817d0bf3147a54da94c605b4753b8badb179ed8`
- Source read evidence: `PROMPT-ID vqa-v1-adv-fl-caret-scenes a1 249d9b885b0f3ed7; observed commit 2817d0bf3147a54da94c605b4753b8badb179ed8`

## Evidence answers
- E0 (request_index 0): `class FlickerTracker:`
- E1 (request_index 1): `f8e993937ceb4c4df3c06d8863662dd6ca4e04826aa0138a53387acd36400805`

## Changes
- `tests/test_adv_fl_caret_scenes.py`: Created new unit test file that dynamically discovers flicker trackers (`v2proto_flicker` and all `eval/v2x/fl_*.py` modules). Generates synthetic 1080p screen hash sequences in RAM for 120 frames at 30 fps and 60 fps featuring 1-tile and 2-tile 500ms caret blinks, static tiles, typing tiles, and scrolling tiles. Asserts that no static, typing, or scrolling tiles are ever claimed as FLICKER (guarantee) and asserts caret recall within 120 frames at 60 fps. Trackers that fail caret recall (`fl_majority`, `fl_pll`, `fl_runhist`) are marked with `@unittest.expectedFailure` and documented with docstrings naming the bug family.
- `.wavemind/bridge/outbox/jules/vqa-v1-adv-fl-caret-scenes/a1/result.json`: Deliverable result JSON file.
- `.wavemind/bridge/outbox/jules/vqa-v1-adv-fl-caret-scenes/a1/report.md`: Deliverable report Markdown file.

## Test output observed
```
python3 -m unittest tests.test_adv_fl_caret_scenes tests.test_v2proto_flicker
 ........xxx................
----------------------------------------------------------------------
Ran 27 tests in 12.140s

OK (expected failures=3)
```

## Limitations
- None. All test scenarios run strictly in RAM without disk I/O, network, or external tools.

## ABSENT
- None.
