# Report: wa1-spark-vision-adapter (attempt a1)

## Source evidence
Read repository `oguirado/wender-agent` at ref `bridge/integration` (observed head commit `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9`, task card base commit `62cf2776c5d6ef4b0f8bf9e5af3f1f8121e4649d`) via the connected GitHub MCP server (`gemini-spark-mcp`):
- `.wavemind/bridge/inbox/gemini-spark/wa1-spark-vision-adapter/a1/task.md` (blob SHA `1d9f8a4bfa1ee16fbb48badf9e5d5d8002e7fd86`)
- `.wavemind/bridge/inbox/gemini-spark/wa1-spark-vision-adapter/a1/task.json` (blob SHA `f6798187648baf6fd1cdf56e540adcd5b1f1c53b`)
- `llms.txt` (blob SHA `544c1174230a627f204c2aa8772afbd8cbe03ba1`)
- `AGENTS.md` (blob SHA `58379f6aa4545cf3281e7bd8896105b35229f968`)
- `docs/STATE.md` (blob SHA `b3fef5fc8824c19a049a28db02dfb6b9d6963968`)
- `hyperbooks/HB-WA-a0-arch/book.md` (blob SHA `1b76f95fa5d63f72b5ae35fa2972a5ce2d38e63b`)
- `wender/state/schema.py` (blob SHA `29811dd9c5c4bcd64a68a54c177edb3c485a5e00`)
- `tests/test_repo_conventions.py` (blob SHA `a74b31d94dce838ddb83d852a3da169e16d8217b`)
- `tests/test_layers.py` (blob SHA `941dfce19d8750bb31c9eb9f2f182c201b7242e5`)
- `tools/anchors.py` (blob SHA `6ff5646b5a6544cd29b2f06aea9f15113485383a`)
- `wender/perceive/vision_bridge.py` (blob SHA `a34a83a6be2bec0832a8b78966a3996ef3d56a40`, 881 bytes)
- `wender/perceive/ladder.py` (blob SHA `91e4509f46d527c401511295fb5328c638387b6e`)
- `wender/perceive/browser.py` (blob SHA `bb17bba78a788417ac17347f08b3e7ab3c14ab19`)

PROMPT-ID: `PROMPT-ID wa1-spark-vision-adapter a1 1398eb1e82c73bc7`

Conflict note: The prose in `OBJECTIVE` / `task.md` mentions a generic branch template `web/TOOL/TASK-ID`, while `WRITE RULE` and `task.json` (`writer_branch`) explicitly specify `bridge/wa1-spark-vision-adapter/a1`. Following the explicit `WRITE RULE`, all commits are made on `bridge/wa1-spark-vision-adapter/a1`. In addition, `task.md` lists commit `62cf2776c5d6ef4b0f8bf9e5af3f1f8121e4649d` while ref `bridge/integration` at read time pointed to commit `c0a8df9ec8809f38ab3f6d9d18f776a7cdfb39b9` (`wender/perceive/vision_bridge.py` is identical at both commits).

## Evidence answers
- **E0 (`request_index: 0`)**: `771dfa2baf90c552e6d9c9310d5fb253da461824bd925032af9497f5ccd14358`
- **E1 (`request_index: 1`)**: `def changed_regions(prev_frame_rgb, frame_rgb):`

## Changes
- `wender/perceive/vision_adapter.py`:
  - Added module `wa.perceive.vision_adapter` (layer 2, owner `PERCEIVE`, deps `["wa.state.schema"]`, book `HB-WA-s1-perceive`) with unique `@anchor` tags for `Frame`, `VisionEngineAdapter`, `FakeVisionEngine`, and `fuse_regions`.
  - Implemented `Frame` as a frozen dataclass `(width, height, data)` validating positive integer dimensions and `bytes` data of length `width * height * 3` (RGB24 row-major in RAM).
  - Implemented `VisionEngineAdapter` ABC with abstract methods `screen_identity(frame)` and `changed_regions(prev, cur)`.
  - Implemented `FakeVisionEngine(tile=16, threshold=8)` using Python 3.11 stdlib integer arithmetic only: `screen_identity` returns the first 16 lowercase hex characters of SHA-256 over the frame size and the integer per-channel mean of each tile (including partial edge tiles); `changed_regions` identifies tiles whose integer mean absolute per-channel difference is at least `threshold`, merges 4-connected changed tiles into bounding rectangles clipped to the frame, and sorts regions by `(y, x)`.
  - Implemented `fuse_regions(state, regions, dpr_ppm=1000000)` mapping device-pixel regions to CSS px via `(x * 1000000) // dpr_ppm`, computing intersections with non-null STATE node boxes, returning `{"hits": [...], "unmatched_regions": [...]}` with hits sorted by `(region, not actionable, -overlap, node)`, and verifying canonical integer-only serialization via `wender.state.schema.dumps`.
- `tests/test_vision_adapter.py`:
  - Added unit tests with tiny synthetic in-memory frames covering `Frame` validation/immutability, `VisionEngineAdapter` abstract contract, `FakeVisionEngine.screen_identity` equality and single-tile sensitivity, single changed pixel block, two distant blocks in `(y, x)` order, 4-connectivity vs diagonal separation, partial edge tiles, dimension mismatch `ValueError`, and `fuse_regions` with `wender.state.schema.build_state`, `dpr_ppm=2000000` coordinate halving, null-box skipping, hit sorting, and canonical integer-only JSON output.
- `.wavemind/bridge/outbox/gemini-spark/wa1-spark-vision-adapter/a1/result.json`: Task result record.
- `.wavemind/bridge/outbox/gemini-spark/wa1-spark-vision-adapter/a1/report.md`: Task report.

## Test output observed
1. Acceptance gate suite (`python3 -m unittest tests.test_vision_adapter tests.test_layers tests.test_repo_conventions`):
```
$ python3 -m unittest tests.test_vision_adapter tests.test_layers tests.test_repo_conventions
.......................
----------------------------------------------------------------------
Ran 23 tests in 1.346s [VM]

OK
```
2. Full test discovery (`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t .`):
```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t .
....................s...........................................
----------------------------------------------------------------------
Ran 64 tests in 2.126s [VM]

OK (skipped=1)
```

## Limitations
- All timings reported above are `[VM]` timings from the sandbox VM, not `[MEASURED]` host hardware timings.
- The external `vision-engine` runtime is not a dependency of this repository and is not wired here; `wender/perceive/vision_bridge.py` remains untouched as a v0 stub raising `NotImplementedError` as pinned by `tests/test_layers.py`.

## ABSENT
- Real `vision-engine` entry point and host frame source for the production bridge remain `AUSENTE` (tracked under `HB-WA-a0-arch` Q1).
