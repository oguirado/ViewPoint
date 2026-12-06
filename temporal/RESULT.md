# T1 · TEMPORAL

`PASS` on `prodgpu/temporal`. The branch started this fix at `98f0d64885b02191a16fe145ea926cf4daf1d86a`, the existing T1 commit after S1 base `d735024240a1c3e32e6024953aa94f980eb6cab7` [MEASURED]. The final decoded A2 Reaction take and the retained guided CUDA OIDN take passed the gross-defect screen [MEASURED]. The OIDN input's **4-sample** setting is recorded upstream [CITED]. R6b limits T1 to defect screening. A validated substitute for REA or a blind decision is **AUSENTE — no inventar**. [Check receipt](runs/positive-jw6zpspv/check.json) · [A5D source](../../vp3d-prodgpu/ab/a5d/RESULT.md)

## Screen

[adapter.py](adapter.py) reads encoded picture data in presentation order. It estimates bidirectional Farnebäck flow at quarter resolution and resamples it for half-resolution alignment [TARGET]. Bounds, round-trip disagreement and local structural disagreement mask unreliable motion correspondence and disocclusions. The centered residual measures the third strongest same-sign RGB deviation across up to four neighboring frames [TARGET]. Repeated adjacent-frame residuals in the same tile flag sustained variation. An isolated adjacent-frame spike remains in the report for inspection. Scene cuts reset the window, including on an inter-frame-coded frame. Known edit boundaries can be supplied with `--cut-frame`.

Reports retain the decoded index, PTS, time base, available sample fraction, RGB8 residual, and peak and flagged tile coordinates. Decoded keyframe markers index encoded GOPs. `visioncore.gop.plan_gops` supplies analysis ranges. `visioncore.layout` and `visioncore.ids` supply grid and field IDs. `visioncore.cite.is_vision_check` verifies the registered `render.flicker` check. The local MP4, MOV and MKV reader keeps a bounded synchronous flow window. `vadapt/rtring.py` serves live producer/consumer capture. Vision-engine edits are **AUSENTE — no inventar**. [GOP planner](../components/vision-engine/visioncore/gop.py) · [Citation registry](../components/vision-engine/visioncore/cite.py) · [Live frame ring](../components/vision-engine/vadapt/rtring.py)

[controls.json](controls.json) was frozen at `55393336dc6a30eee401c2df79f9e6722c86c09bbd0b4af9158a88f6a76cfd11` [MEASURED] before the rerun. R6a uses **3 independent cold A5D renders at 256 samples [MEASURED]**. The envelope verifies the movie and its render receipt, decoded timestamps, source-frame roster and distinct cold cache, cgroup and start time for each replay. Source frames **252–269 [MEASURED]** are common to all. Each limit uses the largest reference tile residual plus half the largest paired spread on comparable tiles plus **2 RGB8 [TARGET]**. The limits are **48.241590 RGB8** for centered flicker and **66.196273 RGB8** for sustained transitions [MEASURED]. This calibration covers the **1920 × 1080 [MEASURED]** Reaction picture. A broader shot calibration and the **5-replay [TARGET]** short-window witness from R6d are **AUSENTE — no inventar**. The contact control measures observable motion correspondence against the preceding frame. Persistent occlusion and physical contact remain outside that measurement. [A/A envelope](runs/positive-jw6zpspv/envelope.json)

## Verification

| Invocation | Exit [MEASURED] | Result |
|---|---:|---|
| `./check.sh positive` | 0 | `PASS`. Held-out A2 motion passed. The planted edit produced `HOLD_TEMPORAL` at decoded frames **17–18 [MEASURED]**, source frames **258–259 [MEASURED]**, encoded GOP `g1`, tile **(30, 14) [MEASURED]**, fields `f17:t01fc` and `f18:t01fc`. The hard cut reset at decoded frame **20 [MEASURED]**, inside encoded GOP `g1`, with no residual or finding at the cut. The standalone Studio opt-in and off-by-default route were exercised. |
| `./check.sh [negative] missed-flicker` | 1 | `HOLD_COVERAGE`. The same planted movie retains the measured pulse, and the raised threshold removes its expected witness. [Long form](runs/missed-flicker-wotm3ovg/check.json) · [Short form](runs/missed-flicker-jcaf_30e/check.json) |
| `./check.sh [negative] cut-rejected` | 1 | `HOLD_CUT`. The boundary is still identified. With the reset disabled, the evaluator exposes a cross-boundary residual. [Long form](runs/cut-rejected-r7fhux8x/check.json) · [Short form](runs/cut-rejected-c0mg458x/check.json) |
| `./check.sh [negative] occluded-contact` | 1 | `HOLD_CONTACT`. The synthetic protected ROI went from **100% to 6.25% [MEASURED]** valid correspondence. [Long form](runs/occluded-contact-lk0_umpc/check.json) · [Short form](runs/occluded-contact-4h06rr4y/check.json) |
| `./check.sh`, `./check.sh invalid`, `./check.sh negative` | 2 | Usage. |

The retained guided OIDN picture peaked at **40.112348 RGB8** centered and **57.198010 RGB8** adjacent [MEASURED]. The standalone `python3 -P` and headless Blender opt-ins produced byte-identical A2 reports [MEASURED]. A stale movie digest returned **2 [MEASURED]** before decode and created no report. A repeated cold receipt was rejected at the independence check [MEASURED]. The S1 `test_prodgpu.py` suite passed **5 tests [MEASURED]**. [Check receipt](runs/positive-jw6zpspv/check.json) · [Held-out motion](runs/positive-jw6zpspv/clean.json) · [Flicker](runs/positive-jw6zpspv/flicker.json) · [Cut](runs/positive-jw6zpspv/cut.json) · [Contact](runs/positive-jw6zpspv/contact.json) · [Standalone hook](runs/positive-jw6zpspv/studio-hook.json) · [Blender hook](runs/positive-jw6zpspv/blender-hook.json) · [OIDN output](runs/positive-jw6zpspv/oidn-4.json)

Read-only source base is `<repo>/ab`. `controls.json` pins `a5d/runs/reference/{01,02,03}/cold/take.mp4`, `runs/reaction/gate-det/cold/take.mp4` and `a5b/runs/ocio-repair/arm-4/take.mp4`, with the sibling `receipt.json` for each input. The supplied `positive-siy2fkbf/check.json` recorded the preceding positive pass. The previous OIDN report was a separate `positive-mfc4lfdy/oidn-4.json`. The new check receipt includes the digest of the OIDN report from the same run. [Source pins](controls.json) · [Prior check](runs/positive-siy2fkbf/check.json) · [Prior OIDN report](runs/positive-mfc4lfdy/oidn-4.json)

## PapersFast application

- FA-0001 C1 and FA-0003 C2–C5 bind closure to frozen controls, media and render receipts. A duplicate cold receipt and a stale candidate digest exercise those preconditions. [Controls](controls.json) · [A/A envelope](runs/positive-jw6zpspv/envelope.json)
- FA-0030 C1–C4 binds the final encoded take through decoded measurements to the reported frame, GOP and tile. FA-0019 C1 scopes T1's result to this screen. T1 REA and operator verdicts are **AUSENTE — no inventar**. [Studio report](runs/positive-jw6zpspv/studio-hook.json) · [Planted witness](runs/positive-jw6zpspv/flicker.json)
- FA-0006 C3–C8 applies to the bounded fix and its discriminating controls. This record supplies the implementation-to-receipt links required by FA-0037 C13/C15. Comparative delivery gains are **AUSENTE — no inventar**. [Check receipt](runs/positive-jw6zpspv/check.json)

## Studio opt-in

Run [episode_shot.py](../components/studio/production/adapter/episode_shot.py) in its explicit post-conform mode once the final movie exists. This mode delegates to [final_composite.py](../components/studio/production/adapter/final_composite.py). Run `temporal/check.sh positive` to generate a pinned envelope in the Git-ignored `temporal/runs/` directory.

```bash
awk '/^MemAvailable:/ {ok = ($2 >= 20 * 1024 * 1024)} END {exit !ok}' /proc/meminfo &&
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  taskset -c 0-15 env -u DISPLAY -u WAYLAND_DISPLAY python3 -B \
  components/studio/production/adapter/episode_shot.py --temporal-screen "$movie" \
  --movie-sha256 "$movie_sha256" --envelope "$envelope" --envelope-sha256 "$envelope_sha256" \
  --out "$report"
```

The opt-in returns **0 [TARGET]** for `PASS`, **1 [TARGET]** for a screen hold, and **2 [TARGET]** for an invalid invocation or pinned input. It writes one JSON report for a completed scan.
