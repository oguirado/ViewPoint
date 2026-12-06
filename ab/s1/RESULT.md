# S1 · STUDIO_PRODGPU_INTEGRATION

The source product module renders the A2 Reaction shot through Cycles CUDA, guided OIDN, FFmpeg and a fresh Blender reopen. The production default is **8 samples [TARGET]**. The caller can select **4–16 [TARGET]** or request an EEVEE EGL preview. The scope reads back **14 GiB MemoryHigh, 16 GiB MemoryMax, zero swap and affinity 0–15 [TARGET]**. Gate-det uses **6 GiB / 8 GiB [TARGET]** and exact PNG identity. The MemAvailable floor for both is **20 GiB [TARGET]**. [Product entry point](../../components/studio/production/lib/viewpoint-studio/viewpoint/episode_local/episode.py) · [Scope runner](../../components/studio/production/lib/viewpoint-studio/viewpoint/episode_local/host.py)

## Reaction proof

The A2 binding uses frames **241–278**, **1920 × 1080** at **24 fps [CITED]**. The product checks the U3 worktree and source evidence pins, scene and audio SHA-256, frame and camera bindings, decoded A/V cadence and a fresh render of frame **256 [TARGET]**. Every rendered and reopened production frame carries a Cycles CUDA and OIDN CUDA readback. The renderer holds one OIDN device and reuses its filter and buffers at each resolution. It clamps the albedo guide to its documented range and retains Blender’s Mix factor **0.8600000143 [MEASURED]**, then applies the native AgX/sRGB save and dither. [Shot binding](../shot.json) · [A5B colour result](../a5b/RESULT.md) · [A5C clamp result](../a5c/RESULT.md)

| Run | Render plus encode wall s / footage s [MEASURED] | Including reopen and decode [MEASURED] | Encoder [MEASURED] |
|---|---:|---:|---|
| A5 warm legacy, 4 samples [CITED] | 41.21 | AUSENTE | libx264 |
| S1 cold, 8 samples [MEASURED] | 221.02 | 225.93 | h264_nvenc |
| S1 warm, 8 samples [MEASURED] | 52.54 | 57.77 | h264_nvenc |
| S1 warm, 4 samples [MEASURED] | 39.46 | 44.02 | h264_nvenc |

Cold began with an empty kernel cache. Warm started a fresh Blender process and recorded the compiled kernel digest from cold. The scoped gate-det replay ran concurrently with the S1 timings. The warm guided-filter calls took **1.52 s total [MEASURED]** across **38 frames [MEASURED]**. A5 reported **31.98 s [MEASURED]** for the separate per-frame OIDN CLI path at **4 samples [MEASURED]**, including launch, device initialization and PFM I/O. [A5 result](../a5/RESULT.md) · [Cold receipt](runs/optimized-cold/receipt.json) · [Warm receipt](runs/optimized-warm/receipt.json) · [Matched 4-sample warm receipt](runs/optimized-warm-4/receipt.json)

The receipt records the A5D repeatability envelope from **3 independent 256-sample replays over frames 252–269 [MEASURED]**. The reopen screen uses minimum SSIM **0.865249** and maximum decoded RGB8 MAE **3.366725 [TARGET]**, including stated margins. Cold reopened at **0.999717 SSIM / 0.019854 MAE [MEASURED]**. Warm reopened at **0.999719 SSIM / 0.019789 MAE [MEASURED]**. These measurements screen for gross changes. REA and the operator retain the visual decision. [A5D result](../a5d/RESULT.md) · [Envelope](../a5d/runs/envelope.json) · [Reopen policy](../../components/studio/production/lib/viewpoint-studio/viewpoint/episode_local/reopen.py)

The encoded cold candidate measured minimum and mean SSIM **0.960061 / 0.972716 [MEASURED]** against the converged A5D reference across the full Reaction window. [Decoded SSIM rows](runs/optimized-cold/ssim-a5d.log)

A product EEVEE preview at frames **255–257 [MEASURED]** read NVIDIA GB10/PCIe through EGL, encoded with h264_nvenc and reopened with **1.0 SSIM / 0 RGB8 MAE [MEASURED]**. [Preview receipt](runs/preview-egl/receipt.json) · [A4 result](../a4/RESULT.md)

The DRIVE cube journal published source frames **1, 5 and 9** and **one still [MEASURED]**. Its render metadata records Cycles CUDA, OIDN CUDA, the effective production scope, CUDA preflight, kernel overlay and a passing NVENC probe. [DRIVE capture receipt](runs/drive-smoke/capture.receipt.json) · [DRIVE device record](runs/drive-smoke/render/drive.meta.json)

Gate-det matched all **38 PNGs and 38 decoded RGB frames [MEASURED]**, decoded audio SHA-256, frame timestamps and original movie SHA-256 **2cbdd3e5263b56376a9d66bcbc32fc2041e7a72a91bf0c0c1a825c1e5e3c8a47 [MEASURED]**. The fresh reopen of frame **256 [MEASURED]** matched its first-render PNG exactly. [Gate-det receipt](runs/gate-det/receipt.json) · [A2 gate-det receipt](../runs/reaction/gate-det/cold/receipt.json)

## Checks and release boundaries

| Invocation | Exit [MEASURED] | Result |
|---|---:|---|
| ab/s1/check.sh positive | 0 | PASS_S1, including all 5 S1 unit tests [MEASURED] |
| ab/s1/check.sh gate-det-16g | 1 | HOLD_SCOPE |
| ab/s1/check.sh cpu-denoise | 1 | HOLD_DEVICE |
| ab/s1/check.sh exact-reopen-gpu | 1 | HOLD_REOPEN |
| ab/s1/check.sh silent-config | 1 | HOLD_CONFIG |
| ab/s1/check.sh invalid | 2 | Usage |
| ab/check.sh positive | 1 | PASS_PROFILE_DEFAULTS followed by HOLD_PAIR because the frozen A2 receipts pin the earlier product files |
| ab/a5/check.sh positive | 1 | HOLD_COLOR, the recorded bypass result |
| ab/a5c/check.sh positive | 0 | PASS_A5C_DIAGNOSIS |
| Studio launcher, installation and gate-det episode tests in a scratch reseal | 0 | All 3 selected tests passed [MEASURED] |
| Targeted motion scene and Look tests | 0 | All 4 selected tests passed [MEASURED] |

The checkout’s production release seal and launcher digest pin are outside S1’s write surface. The source launcher refuses with registry_stale until the release is resealed. The existing generator validated installation, render, conform and restore in the ignored S1 scratch copy. The A3, A4, A5B and A5D legacy positive checks were outside this verification because they access blind evidence or write benchmark smoke artifacts. [A2 verifier output](runs/a2-positive.log) · [Resealed scratch tests](runs/resealed-production-fixed-tests.log) · [S1 check](check.sh) · [Positive output](runs/check-positive.log) · [Negative output](runs/check-negatives.log)

## First-round reproduction

From the repository root, set PYTHONPATH to components/studio/production/lib/viewpoint-studio and run python3 -B -m viewpoint.episode_local.episode. Use --shot ab/shot.json, --source-root ~/Documentos/vp3d-pilot and --witness-frame 256 [TARGET]. The first round wrote prod-gpu runs to ab/s1/runs/optimized-cold and ab/s1/runs/optimized-warm using --cache ab/s1/runs/qualified-cache for both. The gate-det run used ab/s1/runs/gate-det. The product launches media commands inside the verified systemd scopes.

## Review repair

| Finding | Disposition | Check and failure control |
|---|---|---|
| S1-01 | Both DRIVE workers write `render/drive.meta.json`. The finalizer reads its backend and seeds. The capture inventory retains the file for both workers. | The gate-det Cube DRIVE publishes and matches the aarch64 golden. Missing metadata fails before publication. |
| S1-02 | `capture.inputs.json` records the effective render environment. DRIVE verifies the chosen Cycles and guided OIDN settings, then records scope, kernel, retry and encoder evidence before finalization. `capture.prod-gpu.json` binds `drive_meta_sha256` to the final v1 capture receipt. The CLI reports the companion digest for downstream pinning. | The verifier compares the recorded environment digests and receipt hashes. A changed device record fails `production_capture_binding`. The EEVEE EGL preview is available through the retained-shot entry point. |
| S1-03 | Motion-scene stage and run receipts hash the saved `plan.json` bytes. Production receipts carry a separate invocation record for profile, engine and samples. | Repeating the same invocation reuses the stage. An engine, sample or profile change fails `stage_invocation_changed`. |
| S1-04, S1-05 | Look workers record configuration retries in `witnesses.json` and `cameras.json`, release the renderer on error, and use raw alpha for registration masks with the same renderer. The production shaded pass applies its display transform after OIDN. | Targeted CPU Look fixtures preserve pose and silhouette readback. The GPU witness rows distinguish raw masks from guided frames. |
| S1-06 | Motion scene probes and encodes in the same profile environment. DRIVE substitutes the codec options before the common pixel-format, padding and mux flags. A missing encoder or unsuccessful probe selects libx264 and records the reason. | Encoder tests cover successful and failed probes and missing or failed listings. The clay movie fixture verifies frame cadence. |
| S1-07 | **INFO**, assigned to a future motion-scene scope regeneration. Production profile setup intentionally removes the CPU OMP pin and restores explicitly supplied CUDA visibility. Cross-scope reservations can be addressed at the next scope-policy review. | Existing admission uses the stated memory floor. |

The review binds the production evidence chain under FA-0030 C2 and records the changed dependency and its negative controls under FA-0037 C15. Full visual acceptance remains with REA and the operator.

## Fresh product replay

The source product replayed frames **241–278 at 1920 × 1080 and 24 fps [MEASURED]**. All guided renders and the reopened witness on frame **256 [MEASURED]** reported Cycles CUDA and OIDN CUDA. FFmpeg listed and successfully probed h264_nvenc for these runs.

| Reaction run | Render and encode wall seconds per footage second [MEASURED] | With reopen and decode [MEASURED] | Reopen SSIM / RGB8 MAE [MEASURED] |
|---|---:|---:|---:|
| Cold, 8 samples | 181.68 | 185.87 | 0.999719 / 0.019730 |
| Warm, 8 samples | 51.32 | 55.77 | 0.999715 / 0.019989 |
| Warm, 4 samples | 34.85 | 38.43 | 0.999712 / 0.020335 |
| A5 warm legacy, 4 samples [CITED] | 41.21 [CITED] | AUSENTE | AUSENTE |

The first warm **4-sample [MEASURED]** invocation reported `HOLD_DEVICE` after OIDN CUDA device commit returned out of memory through the bounded retry. A fresh invocation with the same cache and configuration completed. The R6 verifier also resolves the three distinct reference receipts and checks their **256-sample [MEASURED]** setting. [Cold receipt](runs/round2/optimized-cold/receipt.json) · [Warm receipt](runs/round2/optimized-warm/receipt.json) · [Matched warm receipt](runs/round2/optimized-warm-4-retry/receipt.json) · [Device hold and retry](runs/round2/optimized-warm-4/scope.json) · [R6 envelope](../a5d/runs/envelope.json)

The EEVEE preview used NVIDIA EGL on frames **255–257 [MEASURED]**. Its fresh frame **256 [MEASURED]** reopened at **1.0 SSIM and 0 RGB8 MAE [MEASURED]**. The production Cube DRIVE published **3 frames and 1 still [MEASURED]** with CUDA and OIDN CUDA readbacks, and the gate-det Cube DRIVE matched the aarch64 golden. [Preview receipt](runs/round2/preview-egl/receipt.json) · [Production DRIVE binding](runs/round2/drive-smoke/capture.prod-gpu.json) · [Production DRIVE device receipt](runs/round2/drive-smoke/render/drive.meta.json) · [Gate-det DRIVE receipt](runs/round2/drive-gate-det/capture.receipt.json)

The Look pose fixture loaded a scene with a sequence editor. The production witness uses the active camera and rig, so both Look workers disable sequencer evaluation for these captures. The pose smoke recorded **3 guided images and 3 raw CUDA masks [MEASURED]**. The comparison worker recorded **28 guided images [MEASURED]** and the configuration retry roster. [Pose witnesses](runs/round2/look-pose-qualified/witness/witnesses.json) · [Comparison views](runs/round2/look-render/images/cameras.json)

The installed launcher reports `registry_stale` for the checkout’s release seal. The retained-shot evidence uses the source product entry point. The Look CLI wrapper supplies a CPU-only environment to its Blender children. Production Look changes cover the owned Blender worker scripts. [Launcher](../../components/studio/production/bin/viewpoint-studio) · [Look wrapper](../../components/studio/look/look.py) · [Retained-shot entry point](../../components/studio/production/lib/viewpoint-studio/viewpoint/episode_local/episode.py)

Use the first-round product invocation with `ab/s1/runs/round2` as the output root and `round2/qualified-cache` for both default GPU runs. The current gate requires `optimized-cold`, `optimized-warm`, `gate-det-fresh`, `preview-egl`, `drive-smoke` and `drive-gate-det` in that root. For the preview use `ab/s1/runs/preview-shot.json` with `--engine eevee-egl --profile prod-gpu`. For DRIVE use `components/blender-visual-qa/examples/cube3.blend` and `cube3.journal.json` through `blender_visual_qa.drive.launch`. Use `--still 1` for the production DRIVE capture and retain the CLI response as `round2/drive-smoke.log`. [Verifier](check.py)

## Round-two verification

The fresh gate-det product replay matched **38 PNGs, 38 decoded frames, decoded audio, frame timestamps and the A2 MP4 SHA-256 `2cbdd3e5263b56376a9d66bcbc32fc2041e7a72a91bf0c0c1a825c1e5e3c8a47` [MEASURED]**. The frame **256 [MEASURED]** reopen matched by exact SHA-256. The replay was admitted after an initial `ram_admission_hold`. [Fresh gate-det receipt](runs/round2/gate-det-fresh/receipt.json) · [A2 gate-det receipt](../runs/reaction/gate-det/cold/receipt.json)

| Invocation | Exit [MEASURED] | Result |
|---|---:|---|
| `ab/s1/check.sh positive` | 0 | `PASS_S1`, including **7 tests [MEASURED]** |
| `ab/s1/check.sh gate-det-16g` | 1 | `HOLD_SCOPE` |
| `ab/s1/check.sh cpu-denoise` | 1 | `HOLD_DEVICE` |
| `ab/s1/check.sh exact-reopen-gpu` | 1 | `HOLD_REOPEN` |
| `ab/s1/check.sh silent-config` | 1 | `HOLD_CONFIG` |
| `ab/s1/check.sh invalid` | 2 | Usage |
| `ab/check.sh positive` | 1 | `PASS_PROFILE_DEFAULTS` then the previously recorded `HOLD_PAIR` for frozen toolchain pins |
| `ab/a5c/check.sh positive` | 0 | `PASS_A5C_DIAGNOSIS` |

The targeted CPU Look pose and motion-scene movie fixtures both passed [MEASURED]. The A2–A5D tracked benchmark sources match the starting revision. Fresh A3, A4, A5, A5B and A5D legacy positive results are **AUSENTE — no inventar** under the run’s blind-media restriction. [S1 positive log](runs/round2/check-positive.log) · [S1 control log](runs/round2/check-negatives.log)
