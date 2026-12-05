# prod-gpu A/B bench (3D render profiles)

This tree is the measured work behind the `prod-gpu` render profile. It is built on `v0.3.4-rc.4` and the studio changes live in `components/studio` and `components/blender-visual-qa`.

| Unit | Question | Outcome |
|---|---|---|
| A2 | `gate-det` (EEVEE CPU) vs `prod-gpu` (Cycles CUDA 48 samples) | Accepted. Cost falls from 907 to 207 s per footage s cold [MEASURED] |
| A3 | EEVEE GPU and adaptive Cycles vs Cycles 48 | HOLD_QUALITY. The prereg threshold was tighter than the replay noise |
| A4 | EEVEE GPU vs EEVEE CPU, same engine | About 21x faster, SSIM mean 0.9966 [MEASURED]. The exact-match prereg held it |
| A5, A5B | Cycles 4/8/16 samples + Intel OIDN 2.5.1 (CUDA, external) | HOLD. The screen measured against a grainy 48-sample reference |
| A5C | Diagnosis of frames 255-263 | Reference grain confirmed: vs 256 samples, 4 samples + OIDN reaches SSIM 0.922 and raw 48 reaches 0.735 [MEASURED] |

Acceptance rule R6: the A/A floor is the envelope of at least 3 replays, metrics only screen for gross defects, and the visual judge is REA plus the operator's blind viewing.

Notes:
- Blind clips and their keys are not published.
- `runs/` keeps receipts only.
- Absolute local paths were rewritten to `~/` or `<repo>/` for publication, so receipt SHA-256 pins refer to the unscrubbed local originals.
- OIDN is not bundled. Build it locally (Apache-2.0) at `~/.local/opt/oidn-build/install`.
