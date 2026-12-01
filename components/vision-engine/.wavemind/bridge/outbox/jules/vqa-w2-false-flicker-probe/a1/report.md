# Task vqa-w2-false-flicker-probe / Attempt a1 Report

## Source evidence
- Requested ref: `bridge/integration`
- Cloned commit: `05f98d8426c99470ee7af941ae3020c0f0d74d95`
- PROMPT-ID: `PROMPT-ID vqa-w2-false-flicker-probe a1 a494b055d28a5c89`
- Nonce: `a494b055d28a5c89`

## Evidence answers
- **E0 (request_index 0)**: `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- **E1 (request_index 1)**: `    flicker = active & (r2 <= t_exit) & (r1 > t_enter)`
- **E2 (request_index 2)**: `    elif kind=='canvas_anim':`

## Changes
- `tools/false_flicker_probe.py`: Created CLI diagnostic tool that runs `visioncore.pipeline.analyze` on RAM sources, derives ground truth via `eval.gui_synth.labels.derive`, records tile position, edge boundary status, global motion vector publication, truth motion vectors, and categorizes false FLICKER predictions into cause buckets (`moved_large_displacement`, `moved_small`, `changed_texture`, `other`).
- `tests/test_false_flicker_probe.py`: Created unit tests using `quick_selection` and a monkeypatched `analyze` function to test cause bucket logic and JSON determinism, plus a end-to-end smoke test on a real DEV scene.
- `.wavemind/bridge/outbox/jules/vqa-w2-false-flicker-probe/a1/result.json`: Bridge task metadata, evidence answers, and artifact manifest.
- `.wavemind/bridge/outbox/jules/vqa-w2-false-flicker-probe/a1/report.md`: Task summary report.

## Test output observed
```
..
----------------------------------------------------------------------
Ran 2 tests in 4.681s

OK
```

## Limitations
- Performance wall times measured inside virtualized environment are labeled as `VM` tag.

## ABSENT
- None. All requirements were established.
