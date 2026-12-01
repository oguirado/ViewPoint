# Report: wa1-spark-learn-segmenter (attempt a1)

## Source evidence
Read repository `oguirado/wender-agent` at ref `bridge/integration` (observed head commit `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`, task card dispatch commit `61d68f7af227d88a073adad846ce000624957015`) via the connected GitHub MCP server (`gemini-spark-mcp`):
- `.wavemind/bridge/inbox/gemini-spark/wa1-spark-learn-segmenter/a1/task.md` (blob SHA `8cdcb31d022b83e90be455fbeaac6a331a4af496`)
- `.wavemind/bridge/inbox/gemini-spark/wa1-spark-learn-segmenter/a1/task.json` (blob SHA `92a491ebca552c1880b2aefa5defe224138ae9d9`)
- `llms.txt` (blob SHA `544c1174230a627f204c2aa8772afbd8cbe03ba1`)
- `AGENTS.md` (blob SHA `58379f6aa4545cf3281e7bd8896105b35229f968`)
- `docs/STATE.md` (blob SHA `b3fef5fc8824c19a049a28db02dfb6b9d6963968`)
- `hyperbooks/HB-WA-a0-arch/book.md` (blob SHA `1b76f95fa5d63f72b5ae35fa2972a5ce2d38e63b`)
- `wender/state/schema.py` (blob SHA `29811dd9c5c4bcd64a68a54c177edb3c485a5e00`)
- `tests/test_repo_conventions.py` (blob SHA `a74b31d94dce838ddb83d852a3da169e16d8217b`)
- `tests/test_layers.py` (blob SHA `941dfce19d8750bb31c9eb9f2f182c201b7242e5`)
- `tools/anchors.py` (blob SHA `6ff5646b5a6544cd29b2f06aea9f15113485383a`)
- `wender/learn/demonstrations.py` (blob SHA `824b38d78c2bc890951eb9e5093284a62786dac4`)
- `wender/remember/skills.py` (blob SHA `4f4ac75894e782fe42b938dad962f44dd441d356`)
- `hyperbooks/HB-WA-s4-learn/book.md` (blob SHA `d59c9201e55463105d613555c1efb00dd6eedc85`)
- `wender/perceive/ladder.py` (blob SHA `91e4509f46d527c401511295fb5328c638387b6e`)

PROMPT-ID: `PROMPT-ID wa1-spark-learn-segmenter a1 b4430cabc93f078c`

Note on prompt/card branch instruction conflict: the generic objective text mentions `web/TOOL/TASK-ID`, whereas the explicit `WRITE RULE (exclusive surface)` in this prompt and `writer_branch` in `task.json` specify `bridge/wa1-spark-learn-segmenter/a1` opened against `bridge/integration`. Per the SAFETY rule, the explicit `WRITE RULE` (`bridge/wa1-spark-learn-segmenter/a1`) was followed.

## Evidence answers
- **E0 (`request_index: 0`)**: `def reproduced_share_ppm(segments):`
- **E1 (`request_index: 1`)**: `865f8bd2add10be129c0b5bd735a8c5acd3b22ee9cc92e0a0516547a65faca1d`

## Changes
- `wender/learn/segmenter.py`:
  - Added module `wa.learn.segmenter` (`layer: 2`, `owner: "LEARN"`, `deps: ["wa.learn.demonstrations"]`, `book: "HB-WA-s4-learn"`), without importing `wender.perceive.vision_adapter`.
  - Implemented private stdlib `_TileDiffEngine(tile=8, threshold=1)` over in-RAM RGB24 frame objects (`width`, `height`, `data` bytes) returning `[{"x": int, "y": int, "w": int, "h": int, "tiles": int}]`.
  - Implemented `segment_frames(frames, engine, hi=4, lo=1, quiet=3, min_len=2)` (`@anchor:wa.learn.segmenter.segment_frames`) computing per-pair changed tile counts, opening at `>= hi`, closing after `quiet` consecutive pairs `<= lo`, dropping segments shorter than `min_len` pairs, and returning deterministic integer-only dicts (`start`, `end`, `peak_tiles`, `total_tiles`, and union `bbox`).
  - Implemented `run_pipeline(frames, engine, labeler, mapper, replayer)` (`@anchor:wa.learn.segmenter.run_pipeline`) passing each segment and only its in-RAM frame slice (`frames[start:end+1]`) to `labeler`, validating `mapper` action paths (`api`, `ax`, `coordinates`), passing actions and segment to `replayer`, catching `NotImplementedError` or any exception to mark `reproduced=False, verified=False` with the failing stage name in `error`, and computing `reproduced_share_ppm` exclusively via `wender.learn.demonstrations.reproduced_share_ppm`.
- `tests/test_segmenter.py`:
  - Built synthetic 30-frame 64x48 RGB24 sequences in memory (still screen, 4-frame panel opening, stillness, second change, and single-frame flicker dropped by `min_len=2`), asserting exact boundaries, union bboxes, and canonical JSON determinism.
  - Tested `run_pipeline` with fake stages where one segment verifies, one reproduces without verification, and one stage raises (`reproduced_share_ppm == 333333`), and verified that the untouched `wender.learn.demonstrations` stub stages yield `0`.
- `.wavemind/bridge/outbox/gemini-spark/wa1-spark-learn-segmenter/a1/result.json`: Task result record.
- `.wavemind/bridge/outbox/gemini-spark/wa1-spark-learn-segmenter/a1/report.md`: Task report.

## Test output observed
```
$ python3 -m unittest tests.test_segmenter tests.test_layers tests.test_repo_conventions
.....................
----------------------------------------------------------------------
Ran 21 tests in 1.330s [VM]

OK
```

Full test discovery and anchor check in VM:
```
$ python3 -m unittest discover -s tests -t .
....................s.........................................
----------------------------------------------------------------------
Ran 62 tests in 2.137s [VM]

OK (skipped=1)

$ python3 tools/anchors.py --q segmenter
wa.learn.segmenter.segment_frames  wender/learn/segmenter.py:123
wa.learn.segmenter.run_pipeline  wender/learn/segmenter.py:202
```

## Limitations
- All test execution timings reported above are `[VM]` timings in the sandbox environment, never `[MEASURED]`.
- Real vision-engine integration and multimodal/reasoner/replay backends remain `AUSENTE` (stubs in `wender/learn/demonstrations.py` left untouched per specification).

## ABSENT
None. All bound source files and evidence requests (E0, E1) were established from `oguirado/wender-agent` at ref `bridge/integration`.
