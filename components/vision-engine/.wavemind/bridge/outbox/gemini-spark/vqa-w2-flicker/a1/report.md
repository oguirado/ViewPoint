# Report: vqa-w2-flicker / attempt a1

## Source evidence

All repository reads were performed via the connected GitHub MCP server (`gemini-spark-mcp`) against `oguirado/vision-engine` with `ref="bridge/integration"` passed explicitly:

- **Observed branch head commit on `bridge/integration`**: `a7a3cf99b06a73f453557d0342c972391d74017e`
- **Task dispatch commit on `bridge/integration`**: `c5a4cda456eb5801cb078208e82797766293abd9`
- **Task card `observed_source_commit`**: `601c3cb19e30dd0839563c597401f3288457321d`
- **Files read at `ref="bridge/integration"`**:
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w2-flicker/a1/task.md` (git blob SHA-1 `ffbe5a2ee00ab580d529c07ba47d632664bad08f`)
  - `.wavemind/bridge/inbox/gemini-spark/vqa-w2-flicker/a1/task.json` (git blob SHA-1 `8ee0c6515708fc79aa7bab484f6da7c46b926110`)
  - `visioncore/change.py` (git blob SHA-1 `5434abe9d29c50b0602e789383c9dc5c900b8333`, 455 lines, 21164 bytes; SHA-256 `a0c4c4c1874ba152f7c68b54130f6bd31bc102e90b5264ce4fcebca17a16b251`)
  - `AGENTS.md` (git blob SHA-1 `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825`)
  - Directory listings of `eval/` and `tests/`, and commit patches for `eval/gui_synth/labels.py`, `eval/gui_synth/scenes.py`, `eval/gui_synth/run.py`, `eval/gui_synth/score.py`, and `tests/test_gui_synth_jfxp1.py` (never reading or generating `GATE` or `TEST` splits).

## Evidence answers

- **E0 (`request_index: 0`) — SHA-256 of `visioncore/change.py` at ref `bridge/integration`**:
  `a0c4c4c1874ba152f7c68b54130f6bd31bc102e90b5264ce4fcebca17a16b251`
- **E1 (`request_index: 1`) — Verbatim line 39 of `visioncore/change.py` at ref `bridge/integration`**:
  `C_UNCHANGED, C_JITTER, C_CHANGED, C_MOVED, C_FLICKER, C_FROZEN, C_DRIFT = range(7)`

## Changes

- `eval/v2proto_flicker.py`: Added `FlickerTracker(n_tiles, max_half=64)`, a deterministic, integer-only, NumPy-vectorised per-tile state machine that takes one descriptor hash per tile per frame via `update(hashes)` and returns `(states, half_periods)`. It tracks two-state periodic toggling with half-period in `1..max_half` frames, tolerates `+/-1` frame half-period jitter around a common integer half-period, declares `FLICKER` (`4`) after 2 full periods (4 half-periods) returning the measured half-period, and drops back immediately to `CHANGED` (`2`) with `half_period=0` on any third state or to `UNCHANGED` (`0`) with `half_period=0` when a run exceeds `max_half` or stalls past `half_period + 1`.
- `tests/test_v2proto_flicker.py`: Added unit tests covering 500 ms caret blink at 30 fps (15 frames per phase) and 60 fps (30 frames per phase), in-memory synthetic RGB24 caret-blink frames (no disk writes), boundary half-periods 1 and 64, `+/-1` frame jittered periods (and rejection of excessive jitter), third-state interruption, stall drop-back, `A-B-B-C` non-flicker, slow two-state toggling above `max_half`, and simultaneous vectorised tracking across 256 tiles.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w2-flicker/a1/result.json`: Single-line JSON result metadata and evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/vqa-w2-flicker/a1/report.md`: This builder report.

## Test output observed

1. Command: `python3 -m unittest tests.test_v2proto_flicker`
   - Exit code: `0`
   - Timing: `0.157s [VM]` (10 tests)
   - Output:
     ```text
     ..........
     ----------------------------------------------------------------------
     Ran 10 tests in 0.157s [VM]

     OK
     ```

2. Command: `python3 -m unittest discover -s tests -p 'test_gui_synth_scenes*.py'`
   - Exit code: `0`
   - Timing: `0.000s [VM]` (0 tests matched pattern `test_gui_synth_scenes*.py` in `tests/`)
   - Output:
     ```text
     ----------------------------------------------------------------------
     Ran 0 tests in 0.000s [VM]

     OK
     ```

## Limitations

- All test timings (`0.157s [VM]`, `0.000s [VM]`) were observed inside the builder sandbox VM and are tagged `[VM]`, never `[MEASURED]`.
- At `ref="bridge/integration"` (`a7a3cf99b06a73f453557d0342c972391d74017e`), the `tests/` directory contains `test_gui_synth_gen.py`, `test_gui_synth_labels.py`, `test_gui_synth_splits.py`, etc., but no file matching the pattern `test_gui_synth_scenes*.py`, so `unittest discover -s tests -p 'test_gui_synth_scenes*.py'` discovers 0 tests and exits with code `0`.
- `FlickerTracker` operates on exact integer descriptor hashes per tile; sub-threshold pixel noise that changes descriptor hashes without pre-filtering would appear as distinct hashes unless canonicalised upstream.

## ABSENT

- None. All bound source files (`visioncore/change.py`, `AGENTS.md`) and task files (`task.md`, `task.json`) at `ref="bridge/integration"` were read and verified against their exact Git blob SHA-1s, and both evidence items (`E0`, `E1`) were established exactly.
