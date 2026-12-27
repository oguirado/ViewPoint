# LAND-L1

Landed `components/studio/look` in the ViewPoint worktree on `feat/studio-pipeline` at the checked-out `origin/main` commit. The local `main` ref differs and its tip is outside this branch's ancestry [MEASURED]. The product files are uncommitted.

The component includes BLOCKS remesh, fresh UVs, CPU PBR bake, independent GLB shell and atlas readback, paired silhouette and CIE76 metrics, panel-actor antenna and streak gates, and a contact sheet. It captures and gates same-camera rest pose, limb presence and visibility, and dark fragmentation. The file-based vision request binds the run and artifact digests and validates RGB samples and MAJOR/MINOR findings. Explicit pixel unavailability yields `MEASURED_ONLY` when all measured gates pass.

| Gate | Result |
|---|---|
| `./check.sh positive` | rc **0**, **7** passed in **30.639 s**, **27.32 GiB** projected headroom [MEASURED]. Two cold fixture builds had identical bundle bytes and a resumed call reused the bundle. |
| `./check.sh negative` | rc **1** after **5** controls passed in **0.521 s**, **26.58 GiB** projected headroom [MEASURED]. |
| `./check.sh invalid` | rc **2** with a structured harness error [MEASURED]. |

Both test modes verified `MemoryHigh=6G`, `MemoryMax=8G`, `MemorySwapMax=0`, affinity `0-15` and niceness `15` [MEASURED]. Blender `4.0.2` ran in background with CPU Cycles [MEASURED].

The source lanes reported `STUDIO-REMESH-BAKE` and `STUDIO-RENDER-FIX` as `PASS`, and the `GEM-PIPELINE-PREP` studio integration as `PASS_OFFLINE` [CITED: MANIFEST.json]. `LIVE-EVIDENCE-AUTO` and `run-jkjhxn64` remain `HOLD` on `live_evidence_missing:geometry_lod`. Production admission remains `WITHHELD` [CITED: MANIFEST.json]. The reviewer responses in the tests are synthetic. A fresh panel-actor production run and authenticated independent vision response are **AUSENTE**. The `LAND-L1` row is **AUSENTE** in `RP4_UNITS.jsonl` and `RP4_PLAN.md`. The shared pack's `wave/oneshot-inputs/task.md` supplied the mandate.
