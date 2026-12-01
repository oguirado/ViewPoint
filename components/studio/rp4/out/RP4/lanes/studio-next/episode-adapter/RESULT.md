# SN-C-EPISODE · STRATEGY_1127C Wave E

**Fixture technical PASS. Panel READY_FOR_DEPTH_0. Factory integration PENDING.** The sealed cold run consumed `viewpoint.assemble-resolved/v1` per shot and rendered `approach` and `press-and-wake` through `episode.py pipeline` and `episode_shot.py` on CPU Eevee with llvmpipe. The gate repair reused that cold run. An isolated reconform reproduced the movie, timeline, editorial receipt, cues and captions byte-for-byte. [Movie](out/episode.mp4) · [Cold pipeline](evidence/pipeline.json) · [Technical receipt](out/technical.json) · [Repair receipt](evidence/gate-repair.json)

| Measurement | Result |
|---|---|
| Cut | 84 source frames with 12 handles. 72 ordered frames decoded to EOF at 640 × 360, 24 fps, 3.00 s [MEASURED]. Maximum source-to-cut RGB error was 1.83 levels, against 14.54 for the closest wrong shot [MEASURED]. |
| Cold render | 1,323.779 s scoped render time, 1.28 GiB peak memory and 42.07 GiB post-reservation headroom [MEASURED]. Both saved scenes replayed one frame each byte-for-byte [MEASURED]. |
| CRT and captions | A pinned, zero-emission Blender reopen frame measured 23.525 RGB levels in the registered screen region. The decoded CRT first lights at edit frame 38, with 152.39 levels of on/off separation [MEASURED]. Caption onsets are 30, 38 and 47 [MEASURED]. The editorial receipt binds the corrected captions to the untouched render binding. [Witness](fixture/calibration/crt-off.json) · [Editorial receipt](out/editorial.json) |
| Gates | `./check.sh positive` rc 0 with `MANIFEST_VERIFIED`. `./check.sh negative` rc 1 with 35 intended refusals [MEASURED]. The timeline gate rejected dropped or reordered shots, a wrong source-frame mapping and a stale movie digest. The manifest gate rejected a stale review digest, omitted review pins, omitted `check.sh` and omitted `RESULT.md`. [Positive](evidence/check-positive.json) · [Negative](evidence/check-negative.json) · [Timeline](out/timeline.json) · [Manifest](MANIFEST.json) |

`MANIFEST.json` requires each archived Astra review role, path and SHA-256. Latest review `b1645b4abf09a5403e160c1a84ae21a4eb0b968bc51a19ca0977f14665e4e746` came from `REV-studio-next/episode-adapter/review.json`. The earlier `314e31f3…` and `2aa7e241…` reviews remain pinned. [Review archive](evidence/reviews) · [Latest review](evidence/reviews/b1645b4abf09a5403e160c1a84ae21a4eb0b968bc51a19ca0977f14665e4e746.json)

Pack `c5362102fc81f379` replayed as `REPLAY_IDENTICAL`. The bound panel package passed primary and reserve job listing with rc 0 [MEASURED]. From this lane the depth-zero orchestrator command is `./run-panel.sh`. [Review receipt](review/receipt.json) · [Panel handoff](PANEL_HANDOFF.md)

Full-speed first views, visual verdict and admitted Wave D take are AUSENTE. The `viewpoint.edit-intent/v1` lane fixture and proposed production cut are stubs. The Discovery and Reaction cameras, the `GEM-PIPELINE-PREP/render_blender.py` resolved-shot invocation receipt and the `SN-C-EPISODE` row in `RP4_UNITS.jsonl` are AUSENTE. [Edit fixture](fixture/edit.json) · [Proposed cut](proposal/short-4shot.json)
