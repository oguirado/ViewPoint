# Report: S1/S2 Native Parity Host Instrument (`vqa-s1-j-parity-s12` attempt a1)

## Source evidence
- **Requested ref**: `bridge/integration`
- **Observed commit**: `9637587da02809d2600a8cef0dc99b596e36a046`
- **PROMPT-ID evidence**: `PROMPT-ID vqa-s1-j-parity-s12 a1 1c12d4bfde4205d8`
- **Source reading**: Read via direct file inspection (`visioncore/change.py`, `visioncore/desc.py`, `visioncore/grid.py`, `tests/test_k_s2_sadwin.py`) at local commit `9637587da02809d2600a8cef0dc99b596e36a046`.

## Evidence answers
- **E0 (request_index 0)**: `2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`
- **E1 (request_index 1)**: `def _tile_sad_windows(y_cur, y_prev, c, s, tx, ty):`
- **E2 (request_index 2)**: `def describe_padded(padded, grid, words_prev=None, prev_xh64=None, p=None, prev_tiles=None, y_plane=None, lazy_xh=False):  # @anchor:vc.s1.describe_padded`

## Changes
1. **`eval/native_parity_s12.py`**:
   - Implemented `parity(candidate, seed, sizes)` function evaluating candidate module/object against reference functions in `visioncore.change` and `visioncore.desc`.
   - Evaluates all eight kernel/descriptor entry points: `_tile_sad_windows`, `_tile_sad`, `_tile_sad_clip`, `global_vector`, `_tile_sums`, `_islands`, `island_vector`, `describe_padded_tiles`.
   - Generates deterministic fixed-seed test fixtures covering sizes (`16x16`, `63x45`, `320x180`, `1920x1080`), plane types (`flat`, `random`, `shifted-copy`, `saturated`), and boundary tile coordinates (`tx`, `ty`).
   - Missing candidate entry points are explicitly recorded as `ABSENT`.
   - CLI options (`--module`, `--so`, `--seed`) load candidate targets via `importlib`, print JSON reports, label VM timing as `VM never MEASURED`, and exit with code 1 on any mismatch/ABSENT or 0 on complete match.

2. **`tests/test_native_parity_s12.py`**:
   - Unit tests covering reference shim delegation, missing candidate functions (`ABSENT`), mutant detection (off-by-one SAD, swapped dx/dy, dropped island, flipped descriptor byte), and CLI execution.

3. **Outbox deliverables**:
   - `.wavemind/bridge/outbox/jules/vqa-s1-j-parity-s12/a1/result.json`
   - `.wavemind/bridge/outbox/jules/vqa-s1-j-parity-s12/a1/report.md`

## Test output observed
- Executed `python3 -m unittest tests.test_native_parity_s12` with output:
  `Ran 7 tests in 22.391s - OK`

## Limitations
- None.

## ABSENT
- None.
